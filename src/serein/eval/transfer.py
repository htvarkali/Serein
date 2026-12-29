"""Out-of-region transfer test (TODO D-6): West-trained SmokeCast, applied unchanged
to another region (default: Northeast US, June 2023 Canadian smoke).

Nothing is re-fitted: the scaler, conformal calibration, warning cut-offs and network
weights all come from the West run. Northeast monitors have no West history, so their site
climatology is "missing", exactly like an unseen site during training (node masking).

    uv run serein build-table --config configs/northeast_2023.yaml --split test
    uv run serein transfer --run west_us_final --config configs/northeast_2023.yaml

This is a TEST. Run it once, after the final West run, and report it as is. A lock file in
the output folder records the run; a second run needs --force and keeps the first result.
Like the final backtest, it refuses to run on uncommitted code.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from serein.config import REPO_ROOT, Study
from serein.data.points import load_points
from serein.eval.backtest import (
    _code_is_dirty,
    _git_rev,
    _keep_earlier_final_run,
    prob_exceed,
    warning_scores,
)
from serein.eval.metrics import bootstrap_rmse_diff, interval_metrics, point_metrics
from serein.features.graph import build_knn_graph
from serein.features.prepare import leads_of, to_graph_data
from serein.features.table import processed_dir
from serein.live import warn_cutoffs
from serein.models.baselines import baselines
from serein.models.conformal import calibrate_quantiles
from serein.models.gnn import QUANTILES
from serein.models.infer import load_artifacts


def run_transfer(study: Study, run_dir: Path, split: str = "test", tag: str = "",
                 force: bool = False) -> pd.DataFrame:
    out_dir = REPO_ROOT / "outputs" / "transfer" / f"{study.name}_{tag or run_dir.name}"
    lock = out_dir / "FINAL_RUN_LOCK.json"
    if lock.exists() and not force:
        raise SystemExit(f"Transfer test already run ({lock}). Re-running needs --force and "
                         "a note in docs/BACKTEST_PROTOCOL.md explaining why.")
    if _code_is_dirty():
        # Same rule as the final backtest: the commit is the proof of what was run.
        raise SystemExit("Commit (and push) the code before the transfer test: src/, configs/, "
                         "scripts/ or the lock files have uncommitted changes.")
    code_version = _git_rev()
    model, prep, cqr, _meta = load_artifacts(run_dir)
    cutoffs = warn_cutoffs(run_dir)
    tab = pd.read_parquet(processed_dir(study) / f"table_{split}.parquet")
    tab = tab[tab["kind"] == "epa"].reset_index(drop=True)
    leads = leads_of(tab)
    pts = load_points(study.name).set_index("point_id")
    nodes = sorted(n for n in tab["point_id"].unique() if n in pts.index)
    g = build_knn_graph(pts.loc[nodes, "lat"], pts.loc[nodes, "lon"],
                        k=study.raw["graph"]["k_neighbors"], max_km=study.raw["graph"]["max_km"])
    gd = to_graph_data(tab, prep, nodes)
    with torch.no_grad():
        q = model(torch.as_tensor(gd.X), torch.as_tensor(gd.wind), torch.as_tensor(gd.base),
                  torch.as_tensor(g.src), torch.as_tensor(g.dst),
                  torch.as_tensor(g.bearing, dtype=torch.float32),
                  torch.as_tensor(g.edge_attr)).numpy()
    rows_q = np.full((len(tab),) + q.shape[2:], np.nan, np.float32)
    t, n = np.where(gd.row_index >= 0)
    rows_q[gd.row_index[t, n]] = q[t, n]
    rows_q = calibrate_quantiles(rows_q, cqr, QUANTILES)
    pred = {"smokecast": np.expm1(rows_q[..., 2]), **baselines(tab, prep, leads)}
    obs = tab[[f"y_L{lead}" for lead in leads]].to_numpy(float)
    dates = tab["issue_date"].to_numpy()
    out, h2h = [], []
    for li, lead in enumerate(leads):
        valid_dates = pd.to_datetime(dates) + pd.Timedelta(days=lead)
        intervals = interval_metrics(np.expm1(rows_q[:, li, 0]),
                                     np.expm1(rows_q[:, li, -1]), obs[:, li])
        for m, p in pred.items():
            rec = {"lead": lead, "model": m, **point_metrics(p[:, li], obs[:, li], valid_dates)}
            if m == "smokecast":
                rec.update(intervals)
            elif np.isfinite(p[:, li]).any():
                ci = bootstrap_rmse_diff(pred["smokecast"][:, li], p[:, li], obs[:, li], dates)
                rec.update({f"vs_smokecast_{k}": v for k, v in ci.items()})
                if ci:
                    # Protocol section 5: competitors are scored on identical rows. Here
                    # SmokeCast can be missing too (a monitor outside the points registry).
                    ok = (np.isfinite(pred["smokecast"][:, li]) & np.isfinite(p[:, li])
                          & np.isfinite(obs[:, li]))
                    r_s = point_metrics(pred["smokecast"][ok, li], obs[ok, li])["rmse"]
                    r_b = point_metrics(p[ok, li], obs[ok, li])["rmse"]
                    h2h.append({"lead": lead, "vs": m, "n": int(ok.sum()), "rmse_smokecast": r_s,
                                "rmse_baseline": r_b, "skill": 1 - r_s / r_b, **ci})
            out.append(rec)
        # Protocol section 2: the West run's warning cut-offs, unchanged. A row without a
        # forecast is left out (NaN), not counted as a day without a warning.
        prob = prob_exceed(rows_q[:, li], QUANTILES)
        warn = np.where(np.isfinite(prob), prob >= cutoffs[lead], np.nan)
        out.append({"lead": lead, "model": "smokecast_warnrule",
                    "n": int((np.isfinite(warn) & np.isfinite(obs[:, li])).sum()),
                    **warning_scores(warn, obs[:, li])})
    res = pd.DataFrame(out)
    h2h = pd.DataFrame(h2h)
    if lock.exists():
        # Protocol section 7: a re-run after a bug fix reports BOTH results.
        print(f"earlier transfer run kept in {_keep_earlier_final_run(out_dir)}")
    out_dir.mkdir(parents=True, exist_ok=True)
    # Written before the first score, so scores are never on disk without the lock.
    lock.write_text(json.dumps(
        {"run_at": datetime.now().isoformat(), "code_version": code_version,
         "west_run": run_dir.name, "split": split}, indent=1))
    res.to_csv(out_dir / "metrics.csv", index=False)
    h2h.to_csv(out_dir / "head_to_head.csv", index=False)
    keep = tab[["issue_date", "point_id"] + [f"y_L{lead}" for lead in leads]].copy()
    for m, p in pred.items():
        for li, lead in enumerate(leads):
            keep[f"{m}_L{lead}"] = p[:, li]
    keep.to_parquet(out_dir / "predictions.parquet", index=False)
    if "rmse" in res:
        print(res.pivot_table(index="model", columns="lead", values="rmse").round(2).to_string())
    else:
        print("No paired predictions and observations to score.")
    print("\nUSG+ warnings (West cut-offs, model smokecast_warnrule)")
    print(res[res["model"] == "smokecast_warnrule"][
        ["lead", "n", "usg_events", "usg_pod", "usg_far", "usg_csi"]].round(3).to_string(index=False))
    if len(h2h):
        print("\nHead-to-head (same rows; skill = 1 - RMSE_smokecast/RMSE_baseline; "
              "CI = 95% day-bootstrap of RMSE diff)")
        print(h2h[["lead", "vs", "n", "rmse_smokecast", "rmse_baseline", "skill", "ci_lo", "ci_hi"]]
              .round(3).to_string(index=False))
    print(f"wrote {out_dir}")
    return res
