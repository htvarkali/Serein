"""Long-range message edges (B-16 development option, `backtest --far-sectors`)."""

from datetime import date, timedelta
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from serein.data.firms import bearing_rad, haversine_km
from serein.features.graph import add_far_edges, build_knn_graph


def _points(n=150, seed=0):
    rng = np.random.default_rng(seed)
    return rng.uniform(33, 48, n), rng.uniform(-124, -115, n)


def test_near_edges_are_kept_exactly():
    lat, lon = _points()
    g = build_knn_graph(lat, lon, k=10, max_km=300)
    f = add_far_edges(g, lat, lon, sectors=8, norm_km=300)
    E = g.n_edges
    assert f.n_edges > E
    for a, b in [(f.src, g.src), (f.dst, g.dst), (f.dist_km, g.dist_km),
                 (f.bearing, g.bearing), (f.edge_attr, g.edge_attr)]:
        assert np.array_equal(a[:E], b)


def test_far_edges_are_the_nearest_per_sector_in_the_band():
    lat, lon = _points()
    g = build_knn_graph(lat, lon, k=10, max_km=300)
    f = add_far_edges(g, lat, lon, sectors=8, min_km=150, max_km=800, norm_km=300)
    E = g.n_edges
    src, dst, d = f.src[E:], f.dst[E:], f.dist_km[E:]
    assert (src != dst).all()
    assert ((d >= 150) & (d <= 800)).all()
    pairs = list(zip(src.tolist(), dst.tolist()))
    assert len(set(pairs)) == len(pairs)
    assert not set(pairs) & set(zip(g.src.tolist(), g.dst.tolist()))
    n = len(lat)
    for i in range(0, n, 7):
        dd = haversine_km(lat, lon, np.full(n, lat[i]), np.full(n, lon[i]))
        bb = np.mod(bearing_rad(np.full(n, lat[i]), np.full(n, lon[i]), lat, lon), 2 * np.pi)
        sec = np.minimum((bb / (2 * np.pi) * 8).astype(int), 7)
        got = set(src[dst == i].tolist())
        near = set(g.src[g.dst == i].tolist())
        assert len(got) <= 8
        for s in range(8):
            cand = [j for j in range(n) if j != i and sec[j] == s and 150 <= dd[j] <= 800]
            if cand:
                best = min(cand, key=lambda j: dd[j])
                assert best in got or best in near
            else:
                assert not any(sec[j] == s for j in got)


def test_far_edge_features_follow_the_near_formula():
    lat, lon = _points()
    g = build_knn_graph(lat, lon, k=10, max_km=300)
    f = add_far_edges(g, lat, lon, sectors=4, norm_km=300)
    E = g.n_edges
    d, b = f.dist_km[E:], f.bearing[E:]
    want = np.stack([d / 300, np.log1p(d) / np.log1p(300), np.sin(b), np.cos(b)], 1)
    assert np.allclose(f.edge_attr[E:], want, atol=1e-6)
    assert f.edge_attr.dtype == np.float32


def test_far_edges_reject_bad_settings():
    lat, lon = _points(20)
    g = build_knn_graph(lat, lon, k=3, max_km=300)
    with pytest.raises(ValueError):
        add_far_edges(g, lat, lon, sectors=0)
    with pytest.raises(ValueError):
        add_far_edges(g, lat, lon, min_km=500, max_km=100)


def test_no_far_neighbors_returns_the_same_graph():
    lat = np.array([40.0, 40.1, 40.2])
    lon = np.array([-120.0, -120.1, -120.2])
    g = build_knn_graph(lat, lon, k=2, max_km=300)
    assert add_far_edges(g, lat, lon) is g


def _synthetic_table(start, n_days, points):
    """Same layout as the table in test_training_pipeline.py."""
    rows = []
    for offset in range(n_days):
        for site, point in points.iterrows():
            pm = 15 + 4 * np.sin(offset / 2) + site * 3
            rows.append({
                "issue_date": start + timedelta(days=offset), "point_id": point.point_id,
                "kind": "epa", "lat": point.lat, "lon": point.lon,
                "hms_prev": 3.0 if offset % 3 == 0 else 0.0, "obs_last3": pm,
                "obs_last24": pm - 1, "obs_prevday": pm - 2,
                "hrrr_u10_L0": 2.0, "hrrr_v10_L0": 0.0,
                **{f"aqm_mean_L{lead}": pm + lead + 4 for lead in (0, 1)},
                **{f"y_L{lead}": pm + lead for lead in (0, 1)},
            })
    return pd.DataFrame(rows)


def test_backtest_trains_on_far_edges_and_keeps_the_near_base(tmp_path, monkeypatch):
    """Only message passing gets the far edges; the neighbor base uses the near graph
    and the run writes no model export."""
    from serein.config import Study
    from serein.eval import backtest

    points = pd.DataFrame({
        "point_id": ["A", "B", "C", "D"], "kind": "epa",
        "lat": [38.0, 38.1, 38.2, 41.5], "lon": [-121.0, -121.1, -121.2, -121.0],
    })
    train = _synthetic_table(date(2021, 7, 1), 8, points)
    calibrate = _synthetic_table(date(2023, 7, 1), 21, points)
    cache = tmp_path / "processed"
    cache.mkdir()
    train.to_parquet(cache / "table_train.parquet", index=False)
    calibrate.to_parquet(cache / "table_calibrate.parquet", index=False)
    monkeypatch.setattr(backtest, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(backtest, "processed_dir", lambda study: cache)
    monkeypatch.setattr(backtest, "load_points", lambda name: points.copy())
    monkeypatch.setattr(backtest, "load_forecasts", lambda days: pd.DataFrame())
    graphs, bases = [], []
    real_trainer, real_base = backtest.Trainer, backtest.neighbor_base

    def record_trainer(n_feat, n_leads, graph, feat_names, cfg):
        graphs.append(graph)
        return real_trainer(n_feat, n_leads, graph, feat_names, cfg)

    def record_base(gd, df, prep, graph, sources=None):
        bases.append(graph)
        return real_base(gd, df, prep, graph, sources=sources)

    monkeypatch.setattr(backtest, "Trainer", record_trainer)
    monkeypatch.setattr(backtest, "neighbor_base", record_base)
    study = Study({"name": "synthetic_far", "leads": [0, 1],
                   "graph": {"k_neighbors": 2, "max_km": 300}})
    args = SimpleNamespace(final=False, tag="far", train="train", calibrate="calibrate",
                           test="test", seed=0, seeds=1, epochs=2, hidden=16, layers=1,
                           dropout=0.0, smoke_weight=1.0, no_gbm=True, no_ablation=True,
                           far_sectors=8)
    backtest.run_backtest(study, args)

    near = build_knn_graph(points.lat, points.lon, k=2, max_km=300)
    assert graphs and all(g.n_edges > near.n_edges for g in graphs)
    assert bases and all(np.array_equal(g.src, near.src) and np.array_equal(g.dst, near.dst)
                         for g in bases)
    run = tmp_path / "outputs" / "backtest" / "synthetic_far_far"
    assert (run / "predictions.parquet").exists()
    assert not (run / "smokecast.pt").exists() and not (run / "model.json").exists()
