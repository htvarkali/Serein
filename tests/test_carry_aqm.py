import numpy as np
import pandas as pd

from serein.features.graph import build_knn_graph
from serein.features.prepare import GraphData, Prep, neighbor_base


def _table():
    # Row 0: AQM for days 0-2. Row 1: AQMv5-like, days 0-1 only. Row 2: no AQM at all.
    return pd.DataFrame({
        "issue_date": pd.to_datetime(["2023-08-01"] * 3), "point_id": ["A", "B", "C"],
        "kind": "epa", "obs_prevday": [4.0, 6.0, 8.0], "obs_last24": [4.0, 6.0, 8.0],
        "aqm_mean_L0": [10.0, 20.0, np.nan], "aqm_mean_L1": [11.0, 21.0, np.nan],
        "aqm_mean_L2": [12.0, np.nan, np.nan],
        "y_L0": [5.0, 5.0, 5.0], "y_L1": [5.0, 5.0, 5.0], "y_L2": [5.0, 5.0, 5.0],
        "y_L3": [5.0, 5.0, 5.0],
    })


def test_default_base_is_unchanged_and_carry_moves_aqm_one_day_forward():
    df = _table()
    leads = [0, 1, 2, 3]
    old = np.expm1(Prep().fit(df).base(df, leads))
    np.testing.assert_allclose(old, [[10, 11, 12, 4], [20, 21, 6, 6], [8, 8, 8, 8]], rtol=1e-5)
    new = np.expm1(Prep(carry_aqm=True).fit(df).base(df, leads))
    # Day 3 starts from day 2's AQM; under 48 h AQM day 2 starts from day 1's, but
    # day 3 is never filled with a value carried twice.
    np.testing.assert_allclose(new, [[10, 11, 12, 12], [20, 21, 21, 6], [8, 8, 8, 8]], rtol=1e-5)


def test_carry_is_off_when_aqm_inputs_are_dropped():
    df = _table()
    no_aqm = Prep(exclude=("aqm_",)).fit(df).base(df, [0, 1, 2, 3])
    carried = Prep(exclude=("aqm_",), carry_aqm=True).fit(df).base(df, [0, 1, 2, 3])
    np.testing.assert_array_equal(no_aqm, carried)


def test_neighbor_base_carries_aqm_the_same_way():
    df = _table()
    prep = Prep(carry_aqm=True).fit(df)
    graph = build_knn_graph([38.0, 38.1, 38.2], [-122.0, -122.1, -122.2], k=2, max_km=300)
    gd = GraphData(days=[df["issue_date"][0]], nodes=["A", "B", "C"],
                   X=np.zeros((1, 3, 1), np.float32), Y=np.zeros((1, 3, 4), np.float32),
                   base=prep.base(df, [0, 1, 2, 3])[None], wind=np.zeros((1, 3, 2), np.float32),
                   feat_names=["x"], row_index=np.array([[0, 1, 2]]))
    out = np.expm1(neighbor_base(gd, df, prep, graph))[0]
    np.testing.assert_allclose(out[0], [10, 11, 12, 12], rtol=1e-5)
    np.testing.assert_allclose(out[1, :3], [20, 21, 21], rtol=1e-5)
