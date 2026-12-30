import json

import numpy as np
import pandas as pd
import pytest

from serein.eval import final_report


def _predictions(smokecast_error: float, seed: int = 0) -> pd.DataFrame:
    """Two seasons of synthetic site-days; SmokeCast misses by a fixed amount, NOAA by 5."""
    rng = np.random.default_rng(seed)
    dates = list(pd.date_range("2024-07-01", periods=30).date) + list(
        pd.date_range("2025-07-01", periods=30).date
    )
    rows = []
    for d in dates:
        for site in range(5):
            row = {"issue_date": d, "point_id": f"s{site}", "hms_prev": 0}
            for lead in range(4):
                y = 10 + rng.normal(0, 3)
                row[f"y_L{lead}"] = y
                row[f"smokecast_L{lead}"] = y + rng.choice([-1, 1]) * smokecast_error
                row[f"noaa_best_L{lead}"] = y + rng.choice([-1, 1]) * 5.0
                row[f"persistence_L{lead}"] = y + 7.0
            rows.append(row)
    return pd.DataFrame(rows)


def test_pass_needs_both_primary_leads_clearly_better():
    good = final_report.primary_table(_predictions(1.0), n_boot=200)
    assert final_report.verdict(good) == "PASS"
    tie = final_report.primary_table(_predictions(5.0), n_boot=200)
    assert final_report.verdict(tie) == "FAIL"


def test_one_missing_primary_lead_is_not_scoreable():
    pred = _predictions(1.0)
    pred["noaa_best_L2"] = np.nan
    table = final_report.primary_table(pred, n_boot=200)
    assert final_report.verdict(table).startswith("NOT SCOREABLE")


def test_year_split_covers_each_season_separately():
    years = final_report.by_year(_predictions(1.0), n_boot=100)
    assert sorted(years["year"].unique()) == [2024, 2025]
    assert (years.groupby("year")["n"].sum() == 30 * 5 * 4).all()


def test_competitors_keep_their_own_row_counts():
    pred = _predictions(1.0)
    pred.loc[:9, "persistence_L1"] = np.nan
    comp = final_report.competitor_table(pred).set_index(["lead", "model"])
    assert comp.loc[(1, "persistence"), "n"] == len(pred) - 10
    assert comp.loc[(1, "smokecast"), "n"] == len(pred)
    assert comp.loc[(1, "persistence"), "rmse"] == 7.0


def test_summary_files_record_hashes_of_what_was_scored(tmp_path):
    run = tmp_path / "west_us_final"
    run.mkdir()
    _predictions(1.0).to_parquet(run / "predictions.parquet", index=False)
    (run / "FINAL_RUN_LOCK.json").write_text("{}")
    table = tmp_path / "table_test.parquet"
    table.write_bytes(b"table bytes")
    text = final_report.summarize(run, table, n_boot=100)
    assert "FINAL test" in text and "PASS" in text
    saved = json.loads((run / "final_hashes.json").read_text())
    assert saved["table:table_test.parquet"] == final_report.sha256(table)
    assert saved["predictions.parquet"] == final_report.sha256(run / "predictions.parquet")
    assert (run / "final_summary.md").exists()


def test_hashes_cover_every_file_the_backtest_writes():
    # Protocol section 7: the archived hashes must cover the whole model export and the
    # calibration-row settings, so the reported numbers can be remade from the same files.
    import inspect
    import re

    from serein.eval import backtest
    from serein.models import infer

    written = set()
    for source in (inspect.getsource(backtest.run_backtest),
                   inspect.getsource(infer.save_artifacts)):
        written |= set(re.findall(r'out_dir / "([^"]+)"', source))
    assert "artifacts.pkl" in written and "predictions.parquet" in written
    assert written == set(final_report.HASHED)


def test_hashes_include_the_preprocessing_and_calibration(tmp_path):
    run = tmp_path / "west_us_final"
    run.mkdir()
    _predictions(1.0).to_parquet(run / "predictions.parquet", index=False)
    for name in ("artifacts.pkl", "warn_cutoffs.json", "prob_recal.json"):
        (run / name).write_bytes(name.encode())
    final_report.summarize(run, None, n_boot=100)
    saved = json.loads((run / "final_hashes.json").read_text())
    for name in ("artifacts.pkl", "warn_cutoffs.json", "prob_recal.json"):
        assert saved[name] == final_report.sha256(run / name)


def _hidden_run(tmp_path, seed=1234):
    """A leave-sites-out run: hidden monitors miss by 3, the others by 1."""
    run = tmp_path / "west_us_final_holdout"
    run.mkdir()
    pred = _predictions(1.0)
    ids = sorted(pred["point_id"].unique())
    hidden = {ids[i] for i in np.random.default_rng(seed).choice(5, 1, replace=False)}
    rows = pred["point_id"].isin(hidden)
    for lead in range(4):
        pred.loc[rows, f"smokecast_L{lead}"] = pred.loc[rows, f"y_L{lead}"] + 3.0
    pred.to_parquet(run / "predictions.parquet", index=False)
    (run / "model.json").write_text(json.dumps({"node_ids": ids}))
    pd.DataFrame([{"lead": lead, "subset": s, "model": "smokecast", "n": n, "rmse": r}
                  for lead in range(4) for s, n, r in (("all", 300, 1.612), ("unseen_sites", 60, 3.0))]
                 ).to_csv(run / "metrics.csv", index=False)
    return run, hidden


def test_hidden_monitor_run_reports_the_hidden_monitors_and_not_the_primary_verdict(tmp_path):
    run, hidden = _hidden_run(tmp_path)
    assert final_report.hidden_monitors(run, pd.read_parquet(run / "predictions.parquet")) == hidden
    text = final_report.summarize(run, n_boot=100)
    assert "Hidden monitors only (1 monitors" in text
    section = text.split("## Hidden monitors only")[1].split("## SmokeCast vs. noaa_best")[0]
    first = section.split("```")[1].strip().splitlines()[1].split()
    assert first[:4] == ["0", "60", "3.0", "5.0"]
    assert "does not decide the primary criterion" in text
    assert "Primary criterion (" not in text


def test_hidden_monitors_that_do_not_reproduce_the_runs_scores_are_refused(tmp_path):
    other = next(s for s in range(50) if np.random.default_rng(s).choice(5, 1, replace=False)
                 != np.random.default_rng(1234).choice(5, 1, replace=False))
    run, _ = _hidden_run(tmp_path, seed=other)
    with pytest.raises(ValueError, match="hidden monitors do not match"):
        final_report.summarize(run, n_boot=100)


def test_run_without_some_inputs_is_labelled_secondary(tmp_path):
    run = tmp_path / "west_us_final_no_aqm"
    run.mkdir()
    _predictions(1.0).to_parquet(run / "predictions.parquet", index=False)
    (run / "report.md").write_text("# log\nablation: dropped input groups ['aqm_']\n")
    text = final_report.summarize(run, n_boot=100)
    assert "Secondary run (dropped input groups ['aqm_'])" in text
    assert "Primary criterion (" not in text
