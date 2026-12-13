"""`build-table --fire-methods`: which HMS fire detections reach the fire inputs."""

from datetime import date, datetime
from types import SimpleNamespace

import pandas as pd
import pytest

from serein.features import table

DAY = date(2022, 8, 18)
POINTS = pd.DataFrame({"point_id": ["a"], "lat": [45.0], "lon": [-120.0],
                       "gmt_offset": [-8.0], "kind": ["epa"]})


def _build(monkeypatch, **kw):
    fires = pd.DataFrame({
        "latitude": [45.01] * 3, "longitude": [-120.0] * 3, "frp": [1.0, 10.0, 100.0],
        "time_utc": [datetime(2022, 8, 18, 10)] * 3, "method": ["VIIRS", "MODIS", "FDC"],
    })
    base = pd.DataFrame({"issue_date": [DAY], "point_id": ["a"]})
    monkeypatch.setattr(table.airnow, "load_hourly", lambda days: pd.DataFrame({"x": [1]}))
    monkeypatch.setattr(table, "obs_daily_means", lambda *a: None)
    monkeypatch.setattr(table, "_obs_features", lambda *a: base)
    monkeypatch.setattr(table, "_model_features", lambda *a: pd.DataFrame())
    monkeypatch.setattr(table.firms, "load_cached", pd.DataFrame)
    monkeypatch.setattr(table.hms, "load_fires", lambda days: fires)
    monkeypatch.setattr(table.hms, "density_at_points", lambda d, p: [0.0])
    study = SimpleNamespace(raw={}, leads=[0], name="synthetic")
    return table.build_table(study, [DAY], POINTS, progress=False, **kw)


def test_default_keeps_viirs_and_modis_and_never_goes(monkeypatch):
    assert _build(monkeypatch).loc[0, "frp_50"] == pytest.approx(11.0)


def test_viirs_only_leaves_modis_out(monkeypatch):
    assert _build(monkeypatch, fire_methods=("VIIRS",)).loc[0, "frp_50"] == pytest.approx(1.0)


@pytest.mark.parametrize("bad", [(), ("FDC",), ("VIIRS", "GOES")])
def test_unknown_methods_are_refused(monkeypatch, bad):
    with pytest.raises(ValueError, match="fire_methods"):
        _build(monkeypatch, fire_methods=bad)
