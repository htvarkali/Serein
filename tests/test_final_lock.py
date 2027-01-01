"""The one-time lock of the final test, on made-up tables only (no real season is read)."""

import json
from datetime import date, timedelta
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from serein.config import Study
from serein.eval import backtest

LOCK = "FINAL_RUN_LOCK.json"


def _table(start, n_days, points):
    rows = []
    for offset in range(n_days):
        for site, point in points.iterrows():
            pm = 15 + 4 * np.sin(offset / 2) + site * 3
            rows.append({
                "issue_date": start + timedelta(days=offset), "point_id": point.point_id,
                "kind": "epa", "lat": point.lat, "lon": point.lon, "hms_prev": 0.0,
                "obs_last3": pm, "obs_last24": pm - 1, "obs_prevday": pm - 2,
                "aqm_mean_L0": pm + 4, "y_L0": pm,
            })
    return pd.DataFrame(rows)


@pytest.fixture
def final_run(tmp_path, monkeypatch):
    points = pd.DataFrame({"point_id": ["A", "B", "C"], "kind": "epa",
                           "lat": [38.0, 38.1, 38.2], "lon": [-121.0, -121.1, -121.2]})
    cache = tmp_path / "processed"
    cache.mkdir()
    for name, start, n in (("train", date(2001, 7, 1), 8), ("calibrate", date(2003, 7, 1), 21),
                           ("test", date(2004, 7, 1), 8)):
        _table(start, n, points).to_parquet(cache / f"table_{name}.parquet", index=False)
    monkeypatch.setattr(backtest, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(backtest, "processed_dir", lambda study: cache)
    monkeypatch.setattr(backtest, "load_points", lambda name: points.copy())
    monkeypatch.setattr(backtest, "compare_with_epa", lambda *args: pd.DataFrame())
    monkeypatch.setattr(backtest, "_code_is_dirty", lambda: False)
    monkeypatch.setattr(backtest, "_git_rev", lambda: "abc1234")
    study = Study({"name": "synthetic", "graph": {"k_neighbors": 2, "max_km": 300},
                   "split": {"test": [2004]}})

    def run(force=False, final=True, tag=""):
        return backtest.run_backtest(study, SimpleNamespace(
            final=final, force=force, tag=tag, train="train", calibrate="calibrate", test="test",
            seed=0, seeds=1, epochs=1, hidden=8, layers=1, dropout=0.0, no_gbm=True,
            no_ablation=True))

    return run, tmp_path / "outputs" / "backtest" / "synthetic_final"


def _stop(*args, **kwargs):
    raise RuntimeError("stopped")


def test_a_crash_after_the_first_score_still_leaves_the_lock(final_run, monkeypatch):
    run, out = final_run
    monkeypatch.setattr(backtest, "compare_with_epa", _stop)
    with pytest.raises(RuntimeError, match="stopped"):
        run()
    assert (out / "metrics.csv").exists()   # test scores are on disk ...
    lock = json.loads((out / LOCK).read_text())   # ... so the lock must be too
    assert lock["code_version"] == "abc1234" and lock["test_split"] == [2004]
    with pytest.raises(SystemExit, match="already run"):
        run()


def test_a_crash_before_any_score_can_be_started_again(final_run, monkeypatch):
    run, out = final_run
    with monkeypatch.context() as m:
        m.setattr(backtest, "Trainer", _stop)
        with pytest.raises(RuntimeError, match="stopped"):
            run()
    assert not (out / LOCK).exists() and not (out / "metrics.csv").exists()
    run()
    assert (out / LOCK).exists()


def test_a_forced_rerun_keeps_the_earlier_results(final_run, monkeypatch):
    run, out = final_run
    run()
    (out / "final_summary.md").write_text("first result")
    first = {p.name: p.read_bytes() for p in out.iterdir()}
    run(force=True)
    kept = out.with_name("synthetic_final_run1")
    assert {p.name: p.read_bytes() for p in kept.iterdir()} == first
    # Nothing of the first run is mixed into the second one.
    assert not (out / "final_summary.md").exists()
    assert (out / "predictions.parquet").exists()
    assert json.loads((out / LOCK).read_text()) != json.loads((kept / LOCK).read_text())

    # A forced re-run that stops early stays locked, and a third run keeps both.
    with monkeypatch.context() as m:
        m.setattr(backtest, "Trainer", _stop)
        with pytest.raises(RuntimeError, match="stopped"):
            run(force=True)
    with pytest.raises(SystemExit, match="already run"):
        run()
    assert (out.with_name("synthetic_final_run2") / "metrics.csv").exists()
    assert {p.name: p.read_bytes() for p in kept.iterdir()} == first


@pytest.mark.parametrize("force", [False, True])
def test_a_development_run_cannot_write_over_a_final_result(final_run, force):
    """Forgetting ``--final`` while naming the final folder must not replace its scores."""
    run, out = final_run
    run()
    first = {p.name: p.read_bytes() for p in out.iterdir()}
    with pytest.raises(SystemExit, match="final test"):
        run(final=False, tag="final", force=force)
    assert {p.name: p.read_bytes() for p in out.iterdir()} == first
    run(final=False, tag="dev")   # any other folder is free
    assert not (out.with_name("synthetic_dev") / LOCK).exists()
