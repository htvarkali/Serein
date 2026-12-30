import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import torch

from serein.eval import transfer


@pytest.fixture(autouse=True)
def committed_code(monkeypatch):
    """These tests must also run while the code is being edited."""
    monkeypatch.setattr(transfer, "_code_is_dirty", lambda: False)


@pytest.fixture(autouse=True)
def west_cutoffs(tmp_path):
    """Every trained run folder holds the warning cut-offs the backtest tuned."""
    (tmp_path / "run").mkdir()
    (tmp_path / "run" / "warn_cutoffs.json").write_text(
        json.dumps({str(lead): 0.5 for lead in range(4)}))


@pytest.mark.parametrize("missing", [False, True])
def test_transfer_coverage_excludes_missing_intervals(monkeypatch, tmp_path, missing):
    tab = pd.DataFrame({
        "point_id": ["site", "site"], "kind": ["epa", "epa"],
        "issue_date": ["2023-06-01", "2023-06-02"], "y_L1": [10.0, 10.0],
    })
    points = pd.DataFrame({"point_id": ["site"], "lat": [40.0], "lon": [-75.0]})
    q = torch.log1p(torch.tensor([[[[5., 8., 10., 12., 15.]]],
                                [[[5., 8., 10., 12., 15.]]]]))
    q[1 if not missing else 0:] = torch.nan
    graph_data = SimpleNamespace(
        X=np.zeros((2, 1, 1)), wind=np.zeros((2, 1, 2)), base=np.zeros((2, 1, 1)),
        row_index=np.array([[0], [1]]),
    )
    calibration = SimpleNamespace(apply=lambda lo, hi, mid: (lo, hi))
    monkeypatch.setattr(transfer, "load_artifacts", lambda path: (
        lambda *args: q, None, calibration, None))
    monkeypatch.setattr(transfer.pd, "read_parquet", lambda path: tab.copy())
    monkeypatch.setattr(transfer, "load_points", lambda name: points)
    monkeypatch.setattr(transfer, "to_graph_data", lambda *args: graph_data)
    monkeypatch.setattr(transfer, "baselines", lambda *args: {})
    monkeypatch.setattr(transfer, "REPO_ROOT", tmp_path)
    study = SimpleNamespace(name="synthetic", raw={"graph": {"k_neighbors": 0, "max_km": 100}})
    monkeypatch.setattr(transfer, "processed_dir", lambda study: tmp_path)

    result = transfer.run_transfer(study, tmp_path / "run")

    if missing:
        assert "coverage90" not in result
    else:
        assert result.loc[0, "n"] == 1
        assert result.loc[0, "coverage90"] == pytest.approx(1.0)
        assert result.loc[0, "width90"] == pytest.approx(10.0)


@pytest.mark.parametrize(("issue_date", "expected_accuracy"), [
    ("2023-06-01", [1.0, 1.0, 1.0]),
    ("2024-05-04", [1.0, 1.0, 0.0]),
    ("2024-05-05", [1.0, 0.0, 0.0]),
])
def test_transfer_aqi_scale_uses_each_leads_valid_date(
    monkeypatch, tmp_path, issue_date, expected_accuracy,
):
    # 8 and 10 are both Good before May 6, 2024; afterward 10 is Moderate.
    tab = pd.DataFrame({
        "point_id": ["site"], "kind": ["epa"], "issue_date": [issue_date],
        "y_L0": [8.0], "y_L1": [8.0], "y_L2": [8.0],
    })
    points = pd.DataFrame({"point_id": ["site"], "lat": [40.0], "lon": [-75.0]})
    q = torch.log1p(torch.tensor([5., 8., 10., 12., 15.])).repeat(1, 1, 3, 1)
    graph_data = SimpleNamespace(
        X=np.zeros((1, 1, 1)), wind=np.zeros((1, 1, 2)), base=np.zeros((1, 1, 3)),
        row_index=np.array([[0]]),
    )
    calibration = SimpleNamespace(apply=lambda lo, hi, mid: (lo, hi))
    monkeypatch.setattr(transfer, "load_artifacts", lambda path: (
        lambda *args: q, None, calibration, None))
    monkeypatch.setattr(transfer.pd, "read_parquet", lambda path: tab.copy())
    monkeypatch.setattr(transfer, "load_points", lambda name: points)
    monkeypatch.setattr(transfer, "to_graph_data", lambda *args: graph_data)
    monkeypatch.setattr(transfer, "baselines", lambda *args: {"persistence": np.full((1, 3), 10.)})
    monkeypatch.setattr(transfer, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(transfer, "processed_dir", lambda study: tmp_path)
    study = SimpleNamespace(name="synthetic", raw={"graph": {"k_neighbors": 0, "max_km": 100}})

    result = transfer.run_transfer(study, tmp_path / "run")

    for model in ("smokecast", "persistence"):
        scores = result[result["model"] == model].sort_values("lead")
        assert scores["cat_acc"].tolist() == expected_accuracy
        assert scores["rmse"].tolist() == pytest.approx([2., 2., 2.])


def test_transfer_head_to_head_uses_identical_rows(monkeypatch, tmp_path):
    # Seven days at one monitor, observed 10 every day. SmokeCast misses day 6 badly and
    # has no forecast on day 7; persistence has no forecast on day 6 and misses day 7.
    # Protocol section 5 compares competitors on identical rows: days 1-5 only.
    days = pd.date_range("2023-06-01", periods=7).strftime("%Y-%m-%d").tolist()
    tab = pd.DataFrame({"point_id": ["site"] * 7, "kind": ["epa"] * 7,
                        "issue_date": days, "y_L1": [10.0] * 7})
    points = pd.DataFrame({"point_id": ["site"], "lat": [40.0], "lon": [-75.0]})
    medians = [12.0] * 5 + [40.0, np.nan]
    q = torch.log1p(torch.tensor([[[[m - 2, m - 1, m, m + 1, m + 2]]] for m in medians]))
    graph_data = SimpleNamespace(
        X=np.zeros((7, 1, 1)), wind=np.zeros((7, 1, 2)), base=np.zeros((7, 1, 1)),
        row_index=np.arange(7).reshape(7, 1),
    )
    calibration = SimpleNamespace(apply=lambda lo, hi, mid: (lo, hi))
    persistence = np.array([[14.0]] * 5 + [[np.nan], [50.0]])
    monkeypatch.setattr(transfer, "load_artifacts", lambda path: (
        lambda *args: q, None, calibration, None))
    monkeypatch.setattr(transfer.pd, "read_parquet", lambda path: tab.copy())
    monkeypatch.setattr(transfer, "load_points", lambda name: points)
    monkeypatch.setattr(transfer, "to_graph_data", lambda *args: graph_data)
    monkeypatch.setattr(transfer, "baselines", lambda *args: {
        "persistence": persistence, "aqm_bc": np.full((7, 1), np.nan)})
    monkeypatch.setattr(transfer, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(transfer, "processed_dir", lambda study: tmp_path)
    study = SimpleNamespace(name="synthetic", raw={"graph": {"k_neighbors": 0, "max_km": 100}})

    result = transfer.run_transfer(study, tmp_path / "run")

    # metrics.csv keeps each model's own rows (6 each here, not the same 6).
    own = result.set_index("model")
    assert own.loc["smokecast", "n"] == 6 and own.loc["persistence", "n"] == 6
    h2h = pd.read_csv(tmp_path / "outputs" / "transfer" / "synthetic_run" / "head_to_head.csv")
    assert h2h[["lead", "vs", "n"]].values.tolist() == [[1, "persistence", 5]]
    row = h2h.iloc[0]
    assert row["rmse_smokecast"] == pytest.approx(2.0, rel=1e-5)
    assert row["rmse_baseline"] == pytest.approx(4.0, rel=1e-5)
    assert row["skill"] == pytest.approx(0.5, rel=1e-5)
    assert row["diff"] == pytest.approx(row["rmse_smokecast"] - row["rmse_baseline"])
    assert row["ci_lo"] == pytest.approx(-2.0, rel=1e-5)
    assert row["ci_hi"] == pytest.approx(-2.0, rel=1e-5)


def test_transfer_warns_with_the_west_cutoffs(monkeypatch, tmp_path):
    # Five days at one monitor, forecast median 30 (below 35.5) with a wide upper range
    # on days 1-3, a clean forecast on day 4 and no forecast on day 5. Observed: smoke on
    # days 1, 2 and 5. The point forecast never warns; P(>= 35.5) is about 0.31 on days
    # 1-3, so a West cut-off of 0.25 warns there: 2 hits, 1 false alarm. Day 5 has no
    # forecast, so it is not scored as a missed warning.
    tab = pd.DataFrame({
        "point_id": ["site"] * 5, "kind": ["epa"] * 5,
        "issue_date": pd.date_range("2023-06-01", periods=5).strftime("%Y-%m-%d"),
        "y_L1": [50.0, 60.0, 10.0, 10.0, 80.0],
    })
    points = pd.DataFrame({"point_id": ["site"], "lat": [40.0], "lon": [-75.0]})
    smoky, clean = [10., 20., 30., 60., 90.], [4., 5., 6., 7., 8.]
    q = torch.log1p(torch.tensor([[[r]] for r in [smoky, smoky, smoky, clean, [np.nan] * 5]]))
    graph_data = SimpleNamespace(
        X=np.zeros((5, 1, 1)), wind=np.zeros((5, 1, 2)), base=np.zeros((5, 1, 1)),
        row_index=np.arange(5).reshape(5, 1),
    )
    calibration = SimpleNamespace(apply=lambda lo, hi, mid: (lo, hi))
    monkeypatch.setattr(transfer, "load_artifacts", lambda path: (
        lambda *args: q, None, calibration, None))
    monkeypatch.setattr(transfer.pd, "read_parquet", lambda path: tab.copy())
    monkeypatch.setattr(transfer, "load_points", lambda name: points)
    monkeypatch.setattr(transfer, "to_graph_data", lambda *args: graph_data)
    monkeypatch.setattr(transfer, "baselines", lambda *args: {})
    monkeypatch.setattr(transfer, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(transfer, "processed_dir", lambda study: tmp_path)
    study = SimpleNamespace(name="synthetic", raw={"graph": {"k_neighbors": 0, "max_km": 100}})

    def warnings_with(cutoff):
        (tmp_path / "run" / "warn_cutoffs.json").write_text(json.dumps({"1": cutoff}))
        # One output folder per cut-off: a second run into the same folder is refused.
        return transfer.run_transfer(study, tmp_path / "run",
                                     tag=f"cutoff_{cutoff}").set_index("model")

    res = warnings_with(0.25)
    assert res.loc["smokecast", "usg_pod"] == 0.0
    rule = res.loc["smokecast_warnrule"]
    assert (rule["n"], rule["usg_events"]) == (4, 2)
    assert rule["usg_pod"] == 1.0
    assert rule["usg_far"] == pytest.approx(1 / 3)
    assert rule["usg_csi"] == pytest.approx(2 / 3)
    # The cut-off comes from the run folder, not from a fixed number.
    assert warnings_with(0.8).loc["smokecast_warnrule", "usg_pod"] == 0.0

    # Without cut-offs the run stops before it writes a result.
    (tmp_path / "run" / "warn_cutoffs.json").unlink()
    with pytest.raises(FileNotFoundError):
        transfer.run_transfer(study, tmp_path / "run")


def test_transfer_runs_once_and_a_forced_rerun_keeps_the_first_result(monkeypatch, tmp_path):
    tab = pd.DataFrame({"point_id": ["site"], "kind": ["epa"],
                        "issue_date": ["2023-06-01"], "y_L1": [10.0]})
    points = pd.DataFrame({"point_id": ["site"], "lat": [40.0], "lon": [-75.0]})
    graph_data = SimpleNamespace(
        X=np.zeros((1, 1, 1)), wind=np.zeros((1, 1, 2)), base=np.zeros((1, 1, 1)),
        row_index=np.array([[0]]),
    )
    calibration = SimpleNamespace(apply=lambda lo, hi, mid: (lo, hi))
    scale = [1.0]

    def model(*args):
        return torch.log1p(scale[0] * torch.tensor([[[[5., 8., 12., 13., 15.]]]]))

    monkeypatch.setattr(transfer, "load_artifacts", lambda path: (model, None, calibration, None))
    monkeypatch.setattr(transfer.pd, "read_parquet", lambda path: tab.copy())
    monkeypatch.setattr(transfer, "load_points", lambda name: points)
    monkeypatch.setattr(transfer, "to_graph_data", lambda *args: graph_data)
    monkeypatch.setattr(transfer, "baselines", lambda *args: {})
    monkeypatch.setattr(transfer, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(transfer, "processed_dir", lambda study: tmp_path)
    monkeypatch.setattr(transfer, "_git_rev", lambda: "abc1234")
    study = SimpleNamespace(name="synthetic", raw={"graph": {"k_neighbors": 0, "max_km": 100}})
    out = tmp_path / "outputs" / "transfer" / "synthetic_run"

    def stop(*args, **kwargs):
        raise RuntimeError("stopped")

    def files(folder):
        return {p.name: p.read_bytes() for p in folder.iterdir()}

    # A crash before any score is saved can be started again.
    with monkeypatch.context() as m:
        m.setattr(transfer, "warning_scores", stop)
        with pytest.raises(RuntimeError, match="stopped"):
            transfer.run_transfer(study, tmp_path / "run")
    assert not out.exists()

    transfer.run_transfer(study, tmp_path / "run")
    lock = json.loads((out / "FINAL_RUN_LOCK.json").read_text())
    assert lock["code_version"] == "abc1234" and lock["west_run"] == "run"
    first = files(out)
    scale[0] = 2.0   # a second run would give other scores
    with pytest.raises(SystemExit, match="already run"):
        transfer.run_transfer(study, tmp_path / "run")
    assert files(out) == first

    # A forced re-run that stops early leaves the first result and its lock in place.
    with monkeypatch.context() as m:
        m.setattr(transfer, "warning_scores", stop)
        with pytest.raises(RuntimeError, match="stopped"):
            transfer.run_transfer(study, tmp_path / "run", force=True)
    assert files(out) == first

    transfer.run_transfer(study, tmp_path / "run", force=True)
    assert files(out.with_name("synthetic_run_run1")) == first
    assert (out / "metrics.csv").read_bytes() != first["metrics.csv"]
    assert (out / "FINAL_RUN_LOCK.json").exists()


def test_transfer_refuses_uncommitted_code_before_reading_anything(monkeypatch, tmp_path):
    def read(*args):
        raise AssertionError("the transfer test read its inputs")

    monkeypatch.setattr(transfer, "_code_is_dirty", lambda: True)
    monkeypatch.setattr(transfer, "load_artifacts", read)
    monkeypatch.setattr(transfer.pd, "read_parquet", read)
    monkeypatch.setattr(transfer, "REPO_ROOT", tmp_path)
    study = SimpleNamespace(name="synthetic", raw={})
    for force in (False, True):
        with pytest.raises(SystemExit, match="Commit"):
            transfer.run_transfer(study, tmp_path / "run", force=force)
    assert not (tmp_path / "outputs").exists()
