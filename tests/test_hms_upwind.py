"""Upwind HMS smoke inputs (build-table --hms-upwind)."""

from datetime import date

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import box

from serein.data import hms


def test_upwind_point_lies_where_the_wind_comes_from():
    # Wind blowing toward the east (u > 0) comes from the west.
    la, lo = hms.upwind_points(np.array([40.0]), np.array([-120.0]), np.array([5.0]),
                               np.array([0.0]), 100.0, 0.0)
    assert abs(la[0] - 40.0) < 1e-9
    assert lo[0] < -120.0
    km = (-120.0 - lo[0]) * hms.KM_PER_DEG * np.cos(np.deg2rad(40.0))
    assert abs(km - 100.0) < 1e-6
    # Wind blowing toward the south (v < 0) comes from the north.
    la, lo = hms.upwind_points(np.array([40.0]), np.array([-120.0]), np.array([0.0]),
                               np.array([-3.0]), 100.0, 0.0)
    assert abs(la[0] - (40.0 + 100.0 / hms.KM_PER_DEG)) < 1e-9
    assert abs(lo[0] + 120.0) < 1e-9


def test_upwind_point_without_wind_is_missing():
    la, lo = hms.upwind_points(np.array([40.0, 40.0]), np.array([-120.0, -120.0]),
                               np.array([np.nan, 1.0]), np.array([1.0, 1.0]), 50.0, 30.0)
    assert np.isnan(la[0]) and np.isnan(lo[0])
    assert np.isfinite(la[1]) and np.isfinite(lo[1])


def test_upwind_density_sees_plume_upwind_only(monkeypatch):
    # Heavy plume about 75 km west of the point, light plume 250 km to the west.
    deg = 1.0 / (hms.KM_PER_DEG * np.cos(np.deg2rad(40.0)))
    plumes = gpd.GeoDataFrame(
        {"density_level": [3, 1]},
        geometry=[box(-120.0 - 110 * deg, 39.5, -120.0 - 40 * deg, 40.5),
                  box(-120.0 - 320 * deg, 39.0, -120.0 - 180 * deg, 41.0)],
        crs=4326)
    monkeypatch.setattr(hms, "read_day", lambda day: plumes)
    points = pd.DataFrame({"lat": [40.0, 40.0, 40.0], "lon": [-120.0, -120.0, -120.0]})
    u = np.array([4.0, -4.0, np.nan])  # from the west, from the east, unknown
    v = np.array([0.0, 0.0, 1.0])
    out = hms.upwind_density(date(2023, 8, 1), points, u, v)
    assert list(out.columns) == ["hms_up_near", "hms_up_far"]
    np.testing.assert_array_equal(out["hms_up_near"].to_numpy()[:2], [3.0, 0.0])
    np.testing.assert_array_equal(out["hms_up_far"].to_numpy()[:2], [1.0, 0.0])
    assert out.iloc[2].isna().all()


def test_upwind_density_missing_map_is_unknown_and_empty_map_is_clear(monkeypatch):
    points = pd.DataFrame({"lat": [40.0], "lon": [-120.0]})
    monkeypatch.setattr(hms, "read_day", lambda day: None)
    assert hms.upwind_density(date(2023, 8, 1), points, [1.0], [1.0]).isna().all().all()
    monkeypatch.setattr(hms, "read_day", lambda day: gpd.GeoDataFrame())
    out = hms.upwind_density(date(2023, 8, 1), points, [1.0], [1.0])
    assert (out.to_numpy() == 0).all()


def test_density_at_points_unchanged_by_refactor(monkeypatch):
    plumes = gpd.GeoDataFrame({"density_level": [2]}, geometry=[box(-123, 37, -121, 39)], crs=4326)
    monkeypatch.setattr(hms, "read_day", lambda day: plumes)
    points = pd.DataFrame({"lat": [38.0, 45.0], "lon": [-122.0, -122.0]})
    np.testing.assert_array_equal(hms.density_at_points(date(2023, 8, 1), points), [2.0, 0.0])


def _synthetic_build(monkeypatch, hms_upwind, wind):
    from types import SimpleNamespace

    from serein.features.table import build_table

    points = pd.DataFrame({"point_id": ["A"], "gmt_offset": [-8],
                           "lat": [40.0], "lon": [-120.0], "kind": ["epa"]})
    hourly = pd.DataFrame({"site_id": ["A"], "time_utc": ["2023-08-01T16:00:00"],
                           "pm25": [10.0]})
    monkeypatch.setattr("serein.features.table.airnow.load_hourly", lambda days: hourly)
    monkeypatch.setattr("serein.features.table.obs_daily_means", lambda *args: pd.DataFrame({
        "point_id": ["A"], "local_date": [date(2023, 8, 1)], "pm25_daily": [20.0]}))
    monkeypatch.setattr("serein.features.table._model_features", lambda *args: pd.DataFrame({
        "issue_date": [date(2023, 8, 1)], "point_id": ["A"],
        "wind_now_u10": [wind[0]], "wind_now_v10": [wind[1]]}))
    plumes = gpd.GeoDataFrame({"density_level": [2]}, geometry=[box(-121.5, 39.5, -120.3, 40.5)],
                              crs=4326)
    monkeypatch.setattr(hms, "read_day", lambda day: plumes)
    return build_table(SimpleNamespace(raw={}, leads=[0], name="synthetic"),
                       [date(2023, 8, 1)], points, use_firms=False, progress=False,
                       hms_upwind=hms_upwind)


def test_build_table_adds_upwind_columns_only_when_asked(monkeypatch):
    plain = _synthetic_build(monkeypatch, False, (4.0, 0.0))
    assert "hms_up_near" not in plain and "hms_up_far" not in plain
    up = _synthetic_build(monkeypatch, True, (4.0, 0.0))
    assert up["hms_up_near"].tolist() == [2.0]
    assert up["hms_up_far"].tolist() == [0.0]
    pd.testing.assert_frame_equal(up.drop(columns=["hms_up_near", "hms_up_far"]), plain)
    # Wind from the east: the plume to the west is downwind.
    assert _synthetic_build(monkeypatch, True, (-4.0, 0.0))["hms_up_near"].tolist() == [0.0]
