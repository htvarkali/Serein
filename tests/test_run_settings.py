"""Rebuilt calibration settings equal the ones the backtest saved for the same run."""

import json
from datetime import date
from types import SimpleNamespace

import pandas as pd
import pytest
import torch
from test_prob_recal_saved import _smoky_table

from serein.config import Study
from serein.eval import backtest, run_settings

FILES = run_settings.FILES


@pytest.fixture
def trained_run(tmp_path, monkeypatch):
    points = pd.DataFrame({"point_id": ["A", "B", "C"], "kind": "epa",
                           "lat": [38.0, 38.1, 38.2], "lon": [-121.0, -121.1, -121.2]})
    cache = tmp_path / "processed"
    cache.mkdir()
    _smoky_table(date(2021, 7, 1), 12, points).to_parquet(cache / "table_train.parquet", index=False)
    _smoky_table(date(2023, 7, 1), 28, points).to_parquet(cache / "table_calibrate.parquet", index=False)
    monkeypatch.setattr(backtest, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(run_settings, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(backtest, "processed_dir", lambda study: cache)
    monkeypatch.setattr(backtest, "load_points", lambda name: points.copy())
    monkeypatch.setattr(backtest, "load_forecasts", lambda days: pd.DataFrame())
    # rebuild() runs the saved model on the CPU; train there too so both sides match exactly
    monkeypatch.setattr("serein.models.train._device", lambda: torch.device("cpu"))
    study = Study({"name": "synthetic_settings", "leads": [0, 1],
                   "graph": {"k_neighbors": 2, "max_km": 300}})
    args = SimpleNamespace(final=False, tag="dev", train="train", calibrate="calibrate", test="test",
                           seed=4, seeds=2, epochs=3, hidden=16, layers=1, dropout=0.0,
                           smoke_weight=1.0, no_gbm=True, no_ablation=True)
    backtest.run_backtest(study, args)
    monkeypatch.setattr(run_settings, "load_study", lambda path: study)
    return tmp_path / "outputs" / "backtest" / "synthetic_settings_dev", study


def test_rebuilt_settings_equal_what_the_backtest_saved(trained_run):
    run, study = trained_run
    saved = {name: json.loads((run / name).read_text()) for name in FILES}
    rebuilt = run_settings.rebuild(study, run, "even")
    for name in FILES:
        assert json.loads(json.dumps(rebuilt[name])) == saved[name], name
    assert set(saved["prob_recal.json"]) == {"0", "1"}


def test_command_checks_then_writes_missing_files(trained_run, capsys):
    run, _ = trained_run
    with pytest.raises(SystemExit) as done:
        run_settings.main(["--run", run.name, "--check"])
    assert done.value.code == 0
    assert capsys.readouterr().out.count("identical") == 3
    saved = {name: (run / name).read_text() for name in FILES}
    with pytest.raises(SystemExit, match="already in"):
        run_settings.main(["--run", run.name])
    for name in FILES:
        (run / name).unlink()
    run_settings.main(["--run", run.name])
    for name in FILES:
        assert json.loads((run / name).read_text()) == json.loads(saved[name])


def test_check_tolerates_rounding_but_not_real_changes(trained_run, capsys):
    run, _ = trained_run
    path = run / "flag_width.json"
    saved = json.loads(path.read_text())
    nudged = json.loads(json.dumps(saved))
    nudged["log_width"]["0"] += 1e-7
    path.write_text(json.dumps(nudged))
    with pytest.raises(SystemExit) as done:
        run_settings.main(["--run", run.name, "--check"])
    assert done.value.code == 0
    assert "same up to rounding" in capsys.readouterr().out
    nudged["log_width"]["0"] += 0.01
    path.write_text(json.dumps(nudged))
    with pytest.raises(SystemExit) as done:
        run_settings.main(["--run", run.name, "--check"])
    assert done.value.code == 1
    assert "DIFFERENT" in capsys.readouterr().out


def test_largest_difference_flags_shape_changes():
    assert run_settings.largest_difference({"x": [1, 2]}, {"x": [1, 2]}) == 0.0
    assert run_settings.largest_difference({"x": [1, 2]}, {"x": [1, 2, 3]}) is None
    assert run_settings.largest_difference({"x": 1}, {"y": 1}) is None


def test_missing_run_is_refused(trained_run):
    with pytest.raises(SystemExit, match="no trained model"):
        run_settings.main(["--run", "does_not_exist"])
