"""Pre-registered summary of a finished backtest run (BACKTEST_PROTOCOL.md section 6).

Reads only the saved outputs of one run folder; it never trains, downloads or
scores anything new. Written before the final test so the final numbers are
summarized by code fixed in advance. It works on any run, so it is tested on
development runs.

    uv run python -m serein.eval.final_report outputs/backtest/west_us_final \
        --table data/processed/west_us/table_test.parquet

Writes ``final_summary.md`` and ``final_hashes.json`` into the run folder:

* primary criterion: per lead, RMSE(SmokeCast) - RMSE(noaa_best) with the day-block
  bootstrap 95% interval; PASS only if the interval is entirely below 0 at lead 1
  AND lead 2;
* the same comparison split by season year (2024 vs. 2025 for the final test);
* row counts and RMSE for every competitor at every lead on its own available rows;
* for a run with hidden monitors (``--holdout-sites 0.2``), both comparisons again on
  the hidden monitors only, which is secondary metric 0 of the protocol;
* SHA-256 of the files that reproduce the numbers.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from serein.eval.metrics import bootstrap_rmse_diff

COMPETITORS = (
    "noaa_best",
    "aqm_bc",
    "hrrr_smoke",
    "persistence",
    "persistence_morning",
    "climatology",
    "gbm",
    "smokecast_nograph",
)
PRIMARY_LEADS = (1, 2)
# Pre-registered leave-sites-out draw, the same as in ``backtest.run_backtest``. The run
# does not save the list, so it is redrawn here and checked against the run's own scores.
HIDDEN_FRACTION = 0.2
HIDDEN_SEED = 1234
# Every file ``backtest.run_backtest`` writes into the run folder. ``smokecast.pt`` alone
# cannot remake a forecast: the fitted preprocessing and conformal offsets are in
# ``artifacts.pkl``, and the warning and probability numbers use the calibration-row
# settings in the JSON files.
HASHED = (
    "predictions.parquet",
    "smokecast.pt",
    "artifacts.pkl",
    "model.json",
    "conformal.json",
    "warn_cutoffs.json",
    "prob_recal.json",
    "flag_width.json",
    "metrics.csv",
    "head_to_head.csv",
    "warn_dial.csv",
    "vs_epa_forecast.csv",
    "report.md",
    "FINAL_RUN_LOCK.json",
)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _leads(pred: pd.DataFrame) -> list[int]:
    return sorted(int(c[3:]) for c in pred.columns if c.startswith("y_L") and c[3:].isdigit())


def _rmse(p: np.ndarray, y: np.ndarray) -> tuple[float, int]:
    ok = np.isfinite(p) & np.isfinite(y)
    if not ok.any():
        return np.nan, 0
    return float(np.sqrt(np.mean((p[ok] - y[ok]) ** 2))), int(ok.sum())


def primary_table(pred: pd.DataFrame, n_boot: int = 1000) -> pd.DataFrame:
    """SmokeCast vs. noaa_best per lead on rows where both and the target exist."""
    dates = pred["issue_date"].to_numpy()
    rows = []
    for lead in _leads(pred):
        y = pred[f"y_L{lead}"].to_numpy(float)
        s = pred[f"smokecast_L{lead}"].to_numpy(float)
        b = pred[f"noaa_best_L{lead}"].to_numpy(float)
        ok = np.isfinite(y) & np.isfinite(s) & np.isfinite(b)
        ci = bootstrap_rmse_diff(s[ok], b[ok], y[ok], dates[ok], n_boot=n_boot) if ok.any() else {}
        rows.append(
            {
                "lead": lead,
                "n": int(ok.sum()),
                "rmse_smokecast": _rmse(s[ok], y[ok])[0],
                "rmse_noaa_best": _rmse(b[ok], y[ok])[0],
                "diff": ci.get("diff", np.nan),
                "ci_lo": ci.get("ci_lo", np.nan),
                "ci_hi": ci.get("ci_hi", np.nan),
            }
        )
    return pd.DataFrame(rows)


def verdict(primary: pd.DataFrame) -> str:
    """PASS only when the interval is entirely below 0 at every primary lead."""
    sub = primary.set_index("lead").reindex(list(PRIMARY_LEADS))
    if sub["ci_hi"].isna().any():
        return "NOT SCOREABLE (a primary lead has no interval)"
    return "PASS" if bool((sub["ci_hi"] < 0).all()) else "FAIL"


def by_year(pred: pd.DataFrame, n_boot: int = 1000) -> pd.DataFrame:
    years = pd.to_datetime(pred["issue_date"]).dt.year
    parts = []
    for year in sorted(years.unique()):
        t = primary_table(pred[years == year].reset_index(drop=True), n_boot=n_boot)
        t.insert(0, "year", int(year))
        parts.append(t)
    return pd.concat(parts, ignore_index=True)


def competitor_table(pred: pd.DataFrame) -> pd.DataFrame:
    """Every competitor on its own available rows (row counts differ by design)."""
    rows = []
    for lead in _leads(pred):
        y = pred[f"y_L{lead}"].to_numpy(float)
        for name in ("smokecast", *COMPETITORS):
            col = f"{name}_L{lead}"
            if col not in pred:
                continue
            r, n = _rmse(pred[col].to_numpy(float), y)
            rows.append({"lead": lead, "model": name, "n": n, "rmse": r})
    return pd.DataFrame(rows)


def hidden_monitors(run_dir: Path, pred: pd.DataFrame) -> set[str]:
    """Monitors this run hid from the model; empty for a run that hid none.

    Raises if the redrawn monitors do not reproduce the run's own ``unseen_sites`` row
    counts and RMSE, so a wrong list can never be reported as the hidden-monitor result.
    """
    path = run_dir / "metrics.csv"
    if not path.exists():
        return set()
    met = pd.read_csv(path)
    saved = met[(met["subset"] == "unseen_sites") & (met["model"] == "smokecast")]
    if saved.empty:
        return set()
    ids = np.array(json.loads((run_dir / "model.json").read_text(encoding="utf-8"))["node_ids"])
    draw = np.random.default_rng(HIDDEN_SEED).choice(
        len(ids), round(HIDDEN_FRACTION * len(ids)), replace=False)
    hidden = set(ids[draw].tolist())
    rows = pred[pred["point_id"].isin(hidden)]
    for rec in saved.itertuples():
        rmse, n = _rmse(rows[f"smokecast_L{rec.lead}"].to_numpy(float),
                        rows[f"y_L{rec.lead}"].to_numpy(float))
        if n != rec.n or (n and not np.isclose(rmse, rec.rmse, rtol=1e-4)):
            raise ValueError(f"hidden monitors do not match {path} at lead {rec.lead}: "
                             f"{n} rows, RMSE {rmse:.4f} vs. {rec.n} rows, {rec.rmse:.4f}")
    return hidden


def ablations(run_dir: Path) -> list[str]:
    """The run log's own notes on inputs it removed (e.g. ``--drop aqm_``)."""
    path = run_dir / "report.md"
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [line.removeprefix("ablation: ") for line in lines if line.startswith("ablation: ")]


def hashes(run_dir: Path, table: Path | None) -> dict[str, str]:
    out = {name: sha256(run_dir / name) for name in HASHED if (run_dir / name).exists()}
    if table is not None:
        out[f"table:{table.name}"] = sha256(table)
    return out


def _block(df: pd.DataFrame) -> str:
    """Plain-text table in a fenced block (no extra dependency for markdown tables)."""
    fence = "`" * 3
    return f"{fence}\n{df.round(3).to_string(index=False)}\n{fence}"


def summarize(run_dir: Path, table: Path | None = None, n_boot: int = 1000) -> str:
    pred = pd.read_parquet(run_dir / "predictions.parquet")
    primary = primary_table(pred, n_boot=n_boot)
    years = by_year(pred, n_boot=n_boot)
    comp = competitor_table(pred)
    digest = hashes(run_dir, table)
    lock = run_dir / "FINAL_RUN_LOCK.json"
    kind = "FINAL test" if lock.exists() else "development run (not the final test)"
    hidden = hidden_monitors(run_dir, pred)
    changed = ablations(run_dir)
    if hidden:
        changed.append(f"{len(hidden)} monitors hidden from the model")
    headline = f"Primary criterion (BACKTEST_PROTOCOL.md section 6): {verdict(primary)}"
    if changed:
        # Only the main run decides the primary criterion.
        headline = (f"Secondary run ({'; '.join(changed)}). It does not decide the primary "
                    f"criterion. The same test on all rows of this run gives: {verdict(primary)}")
    hidden_lines = []
    if hidden:
        sub = pred[pred["point_id"].isin(hidden)].reset_index(drop=True)
        hidden_lines = [
            f"## Hidden monitors only ({len(hidden)} monitors, secondary metric 0)",
            "",
            _block(primary_table(sub, n_boot=n_boot)),
            "",
            ("Both persistence baselines, and noaa_best where it falls back to persistence"
             " (lead 3), use the hidden monitor's own readings, which a place without a"
             " monitor does not have."),
            "",
            _block(competitor_table(sub)),
            "",
        ]
    lines = [
        f"# Summary of {run_dir.name} ({kind})",
        "",
        headline,
        ("PASS needs the 95% day-bootstrap interval of RMSE(SmokeCast) - RMSE(noaa_best)"
         " entirely below 0 at lead 1 and lead 2."),
        "",
        *hidden_lines,
        "## SmokeCast vs. noaa_best, all rows" if changed else "## Primary comparison, all rows",
        "",
        _block(primary),
        "",
        "## Split by season year",
        "",
        _block(years),
        "",
        "## Every competitor on its own rows",
        "",
        _block(comp),
        "",
        "## SHA-256 of the files behind these numbers",
        "",
        *[f"- `{k}`: {v}" for k, v in digest.items()],
        "",
    ]
    text = "\n".join(lines)
    (run_dir / "final_summary.md").write_text(text, encoding="utf-8")
    (run_dir / "final_hashes.json").write_text(json.dumps(digest, indent=1), encoding="utf-8")
    return text


def main(argv=None):
    ap = argparse.ArgumentParser(description="Pre-registered summary of a finished backtest run")
    ap.add_argument("run", type=Path, help="run folder in outputs/backtest/")
    ap.add_argument(
        "--table",
        type=Path,
        default=None,
        help="feature table the run scored, to hash (for the final test: table_test)",
    )
    ap.add_argument("--n-boot", type=int, default=1000)
    args = ap.parse_args(argv)
    print(summarize(args.run, args.table, args.n_boot))


if __name__ == "__main__":
    main()
