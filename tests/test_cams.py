from serein.data import cams


def test_request_covers_the_study_box_and_four_days_ahead():
    assert cams.AREA == [49, -125, 32, -114]
    assert cams.LEADS[0] == "0" and cams.LEADS[-1] == "96" and len(cams.LEADS) == 33


def test_monthly_files_are_named_by_year_and_month():
    assert cams.month_path(2023, 8).name == "cams_pm25_202308.nc"


def _fake_month(path, runs, lats, lons):
    import numpy as np
    import pandas as pd
    import xarray as xr

    periods = pd.to_timedelta(np.arange(0, 97, 3), unit="h")
    # Value (kg/m3) encodes the run day, the step and the cell, so the test can
    # check that each point reads its own cell of the right run.
    vals = np.zeros((len(periods), len(runs), len(lats), len(lons)), dtype="float64")
    for i in range(len(periods)):
        for j, run in enumerate(runs):
            for a in range(len(lats)):
                for b in range(len(lons)):
                    vals[i, j, a, b] = (run.day * 1000 + i * 10 + a * 2 + b) * 1e-9
    ds = xr.Dataset(
        {"pm2p5": (("forecast_period", "forecast_reference_time", "latitude", "longitude"), vals)},
        coords={"forecast_period": periods, "forecast_reference_time": runs,
                "latitude": lats, "longitude": lons},
    )
    ds.to_netcdf(path)


def test_point_forecasts_read_the_issue_day_run_at_the_nearest_cell(tmp_path, monkeypatch):
    from datetime import date

    import numpy as np
    import pandas as pd

    runs = pd.to_datetime(["2023-08-01", "2023-08-02"])
    _fake_month(tmp_path / "m.nc", runs, np.array([40.4, 40.0]), np.array([-120.0, -119.6]))
    monkeypatch.setattr(cams, "month_path", lambda y, m: tmp_path / "m.nc")
    pts = pd.DataFrame({"point_id": ["a", "b"], "lat": [40.35, 40.05], "lon": [-119.65, -120.1]})

    out = cams.point_forecasts([date(2023, 8, 2), date(2023, 8, 5)], pts)

    # 2023-08-05 is not in the file, so only the 02 run is returned: 33 steps x 2 points.
    assert len(out) == 66
    assert set(out["issue_date"]) == {date(2023, 8, 2)}
    first = out[out["valid_utc"] == pd.Timestamp("2023-08-02 00:00")].set_index("point_id")["value"]
    # a -> lat 40.4 (index 0), lon -119.6 (index 1); b -> lat 40.0 (1), lon -120.0 (0).
    assert np.isclose(first["a"], 2000 + 0 + 1)
    assert np.isclose(first["b"], 2000 + 2 + 0)
    last = out[out["valid_utc"] == pd.Timestamp("2023-08-06 00:00")].set_index("point_id")["value"]
    assert np.isclose(last["a"], 2000 + 320 + 1)


def test_point_forecasts_skip_months_without_a_file(tmp_path, monkeypatch):
    from datetime import date

    import pandas as pd

    monkeypatch.setattr(cams, "month_path", lambda y, m: tmp_path / "missing.nc")
    pts = pd.DataFrame({"point_id": ["a"], "lat": [40.0], "lon": [-120.0]})
    out = cams.point_forecasts([date(2023, 8, 2)], pts)
    assert out.empty and list(out.columns) == ["issue_date", "point_id", "valid_utc", "value"]
