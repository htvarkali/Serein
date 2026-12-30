"""A map point has no sensor, so its inputs must look like a sensor hidden in training."""

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
import torch

from serein.config import Study
from serein.data.points import save_points
from serein.features.graph import build_knn_graph
from serein.features.prepare import Prep, is_sensor_feature
from serein.models import infer
from serein.models.conformal import CQR
from serein.models.gnn import SmokeCastGNN
from serein.models.train import TrainConfig, Trainer

POINTS = pd.DataFrame({
    "point_id": ["A", "B", "C", "G1", "G2"], "kind": ["epa"] * 3 + ["grid"] * 2,
    "gmt_offset": -8, "lat": [38.4, 38.5, 38.6, 38.45, 38.55],
    "lon": [-121.6, -121.5, -121.4, -121.55, -121.45]})


def _table(days, points):
    parts = []
    for k, day in enumerate(days):
        f = points[["point_id", "kind", "lat", "lon"]].copy()
        sensor = f["kind"].eq("epa")
        pm = 10 + 3 * k + (f["lon"] + 122) * 5
        f["issue_date"], f["hms_prev"] = day, 0.0
        f["obs_last24"], f["obs_prevday"] = pm.where(sensor), (pm - 1).where(sensor)
        f["obs_n24"] = np.where(sensor, 24 - k, 0)  # build_table counts 0 hours at map points
        f["hrrr_u10_L0"], f["hrrr_v10_L0"] = 2.0, 1.0
        f["hrrr_smoke_mean_L0"] = 4.0 + k
        f["aqm_mean_L0"], f["y_L0"] = pm + 3, pm.where(sensor)
        parts.append(f)
    return pd.concat(parts, ignore_index=True)


@pytest.mark.parametrize("history", [1, 3])
def test_map_points_are_hidden_the_way_training_hides_a_sensor(tmp_path, monkeypatch, history):
    monkeypatch.setenv("SEREIN_DATA", str(tmp_path / "data"))
    save_points(POINTS, "toy")
    monitors = POINTS[POINTS["kind"] == "epa"]
    train = _table([date(2021, 8, 1) + timedelta(days=k) for k in range(4)], monitors)
    prep = Prep().fit(train)
    _, names = prep.transform(train)
    cfg = TrainConfig(hidden=8, layers=1, heads=2, dropout=0.0, history=history,
                      node_mask_frac=1.0, deterministic=False)
    model = SmokeCastGNN(len(names), 1, hidden=8, layers=1, heads=2, history=history)
    infer.save_artifacts(tmp_path / "run", prep, monitors["point_id"].to_list(), len(names), [0],
                         cfg, CQR(), model.state_dict())
    monkeypatch.setattr(infer, "build_table", lambda study, days, points, **kw: _table(days, points))
    study = Study({"name": "toy", "leads": [0], "graph": {"k_neighbors": 2, "max_km": 100}})
    inp = infer.build_inputs(study, date(2023, 8, 18), tmp_path / "run")

    # What training shows the model for a hidden sensor.
    g = build_knn_graph(monitors["lat"], monitors["lon"], k=2)
    hidden = Trainer(len(names), 1, g, names, cfg)._mask_nodes(
        torch.ones(1, 1, len(names), device="cuda" if torch.cuda.is_available() else "cpu"))[0]
    hidden = hidden[0, 0].cpu().numpy()
    sensor_cols = [i for i, n in enumerate(names) if is_sensor_feature(n)]
    other_cols = [i for i in range(len(names)) if i not in sensor_cols]
    assert {"obs_n24", "obs_n24__missing", "hrrr_pm_L0", "hrrr_pm_L0__missing",
            "site_bg__missing"} <= {names[i] for i in sensor_cols}
    for x in [inp.X] + ([inp.xh[:, k] for k in range(history - 1)] if history > 1 else []):
        for node in (3, 4):
            np.testing.assert_array_equal(x[node, sensor_cols], hidden[sensor_cols])

    # Monitors and the inputs every place has (NOAA, weather, location) are untouched.
    raw, _ = prep.transform(_table([date(2023, 8, 18)], POINTS))
    np.testing.assert_array_equal(inp.X[:3], raw[:3])
    np.testing.assert_array_equal(inp.X[:, other_cols], raw[:, other_cols])
