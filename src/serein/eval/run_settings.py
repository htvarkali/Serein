"""Rebuild a trained run's calibration settings without retraining it (task W-8).

The backtest saves three small files next to each trained model, fitted on that run's
own calibration rows:

- ``prob_recal.json``: the map from raw to calibrated chance of a USG day,
- ``warn_cutoffs.json``: the warning cut-off per lead,
- ``flag_width.json``: the width that marks a forecast "less certain than usual".

Runs trained before 2026-11-23, such as the live model ``west_us_live_v1``, lack them,
so the website cannot show those values. This command recomputes them from the run's
saved model and calibration offsets on the same calibration rows the backtest used
(even ISO weeks of the calibrate table for a development run, odd weeks for a final
run), with the backtest's own functions. Nothing is retrained and no test season is read.

    # check first on a recent all-monitor run that already has the files: each must say
    # "identical" or "same up to rounding" (a GPU-trained run differs by about 1e-7)
    uv run python -m serein.eval.run_settings --run west_us_base_20261209 --check
    # then write them for the live model
    uv run python -m serein.eval.run_settings --run west_us_live_v1

Only for runs trained on all monitors: a run with hidden monitors (``--holdout-sites``)
also hid their readings during calibration, which is not recorded with the model.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from serein.config import REPO_ROOT, load_study
from serein.eval import backtest
from serein.features.graph import build_knn_graph
from serein.features.prepare import history_from, leads_of, to_graph_data
from serein.models.conformal import calibrate_quantiles
from serein.models.gnn import QUANTILES
from serein.models.infer import load_artifacts

FILES = ("warn_cutoffs.json", "prob_recal.json", "flag_width.json")


def calibration_rows(cal: pd.DataFrame, weeks: str) -> pd.DataFrame:
    """The rows the backtest calibrated on: even ISO weeks in dev mode, odd in final."""
    parity = {"even": 0, "odd": 1}[weeks]
    return cal[backtest._week_parity(cal) == parity].reset_index(drop=True)


def calibrated_quantiles(study, run_dir: Path, conf: pd.DataFrame, history_tables=()):
    """The run's calibrated quantiles [rows, L, Q] (log1p) on conf, as the backtest made them:
    the ensemble's mean quantiles, then the run's saved conformal offsets."""
    model, prep, cqr, meta = load_artifacts(run_dir)
    node_ids = meta["node_ids"]
    pts = backtest.load_points(study.name).set_index("point_id")
    g = build_knn_graph(pts.loc[node_ids, "lat"], pts.loc[node_ids, "lon"],
                        k=study.raw["graph"]["k_neighbors"], max_km=study.raw["graph"]["max_km"])
    gd = to_graph_data(conf, prep, node_ids)
    k = int(meta.get("history", 1))
    if k > 1:
        full = to_graph_data(pd.concat(list(history_tables), ignore_index=True), prep, node_ids)
        gd.hist = history_from(full, gd.days, k)
    edges = (torch.as_tensor(g.src), torch.as_tensor(g.dst),
             torch.as_tensor(g.bearing, dtype=torch.float32), torch.as_tensor(g.edge_attr))
    outs = []
    with torch.no_grad():
        for s in range(0, len(gd.days), 16):
            idx = np.arange(s, min(s + 16, len(gd.days)))
            xh = torch.as_tensor(gd.hist[idx]) if k > 1 else None
            outs.append(model(torch.as_tensor(gd.X[idx]), torch.as_tensor(gd.wind[idx]),
                              torch.as_tensor(gd.base[idx]), *edges, xh).numpy())
    q = backtest._rows_from_graph(np.concatenate(outs, 0), gd, len(conf))
    return calibrate_quantiles(q, cqr, QUANTILES), meta


def settings(q_conf_cal: np.ndarray, obs_conf: np.ndarray, leads) -> dict[str, dict]:
    """The three files' contents, computed exactly as ``run_backtest`` does."""
    cutoffs, recal, flag_width = {}, {}, {}
    for li, lead in enumerate(leads):
        pc = backtest.prob_exceed(q_conf_cal[:, li], QUANTILES)
        cutoffs[str(lead)] = backtest.tune_warning_threshold(pc, obs_conf[:, li])
        iso = backtest.fit_probability_recalibration(pc, obs_conf[:, li])
        width = q_conf_cal[:, li, -1] - q_conf_cal[:, li, 0]
        flag_width[str(lead)] = float(np.nanquantile(width, backtest.FLAG_QUANTILE))
        if iso is not None:
            recal[str(lead)] = {"x": iso.X_thresholds_.tolist(), "y": iso.y_thresholds_.tolist()}
    return {
        "warn_cutoffs.json": cutoffs,
        "prob_recal.json": recal,
        "flag_width.json": {"quantile": backtest.FLAG_QUANTILE, "log_width": flag_width},
    }


def rebuild(study, run_dir: Path, weeks: str = "even") -> dict[str, dict]:
    cal = backtest._load(study, "calibrate")
    conf = calibration_rows(cal, weeks)
    if conf.empty:
        raise SystemExit(f"no {weeks}-week rows in the calibrate table")
    history_tables = (backtest._load(study, "train"), cal)
    q, meta = calibrated_quantiles(study, run_dir, conf, history_tables)
    leads = leads_of(conf)
    if list(leads) != list(meta["leads"]):
        raise SystemExit(f"table leads {leads} differ from the run's {meta['leads']}")
    obs = conf[[f"y_L{lead}" for lead in leads]].to_numpy(dtype=float, copy=True)
    print(f"{run_dir.name}: {len(conf)} {weeks}-week calibration rows, {meta['n_members']} members")
    return settings(q, obs, leads)


ROUNDING = 1e-5  # GPU training vs. CPU rebuild differ only in float32 rounding, about 1e-7


def largest_difference(a, b) -> float | None:
    """Largest absolute difference between two JSON values of the same shape, or None
    when their structure, keys or lengths differ."""
    if isinstance(a, dict) and isinstance(b, dict):
        if a.keys() != b.keys():
            return None
        parts = [largest_difference(a[k], b[k]) for k in a]
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return None
        parts = [largest_difference(x, y) for x, y in zip(a, b)]
    elif isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b))
    else:
        return 0.0 if a == b else None
    return None if any(p is None for p in parts) else max(parts, default=0.0)


def compare(new: dict, run_dir: Path) -> bool:
    """Print, per file, identical / same up to rounding / DIFFERENT; True if none differ.
    A run trained on the GPU never matches the CPU rebuild bit for bit."""
    same = True
    for name, value in new.items():
        path = run_dir / name
        if not path.exists():
            print(f"  {name}: not in the run folder")
            same = False
            continue
        old = json.loads(path.read_text(encoding="utf-8"))
        gap = largest_difference(old, json.loads(json.dumps(value)))
        if gap == 0.0:
            print(f"  {name}: identical")
        elif gap is not None and gap <= ROUNDING:
            print(f"  {name}: same up to rounding (largest difference {gap:.1e})")
        else:
            print(f"  {name}: DIFFERENT" + ("" if gap is None else f" (largest difference {gap:.1e})"))
            same = False
    return same


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", required=True, help="folder name in outputs/backtest/")
    ap.add_argument("--config", default="configs/west_us.yaml")
    ap.add_argument("--weeks", choices=["even", "odd"], default="even",
                    help="calibration rows: even for a development run (default), odd for a final run")
    ap.add_argument("--check", action="store_true",
                    help="compare with the files already in the run folder; write nothing")
    ap.add_argument("--force", action="store_true", help="overwrite files that already exist")
    args = ap.parse_args(argv)
    run_dir = REPO_ROOT / "outputs" / "backtest" / args.run
    if not (run_dir / "model.json").exists():
        raise SystemExit(f"no trained model in {run_dir}")
    new = rebuild(load_study(args.config), run_dir, args.weeks)
    if args.check:
        raise SystemExit(0 if compare(new, run_dir) else 1)
    existing = [n for n in FILES if (run_dir / n).exists()]
    if existing and not args.force:
        raise SystemExit(f"{', '.join(existing)} already in {run_dir}; use --check, or --force")
    for name, value in new.items():
        (run_dir / name).write_text(json.dumps(value), encoding="utf-8")
        print(f"  wrote {run_dir / name}")


if __name__ == "__main__":
    main()
