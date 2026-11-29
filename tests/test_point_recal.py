import numpy as np

from serein.eval.backtest import apply_point_line, fit_point_line


def test_line_recovers_known_slope_and_skips_missing():
    x = np.array([1.0, 2.0, 4.0, 8.0, np.nan, 3.0])
    y = 2.0 + 1.5 * x
    y[5] = np.nan
    a, b = fit_point_line(x, y)
    assert abs(a - 2.0) < 1e-9 and abs(b - 1.5) < 1e-9


def test_line_falls_back_to_identity_without_spread():
    assert fit_point_line(np.array([3.0, 3.0, 3.0]), np.array([1.0, 2.0, 5.0])) == (0.0, 1.0)
    assert fit_point_line(np.array([np.nan, 2.0]), np.array([1.0, np.nan])) == (0.0, 1.0)


def test_corrected_point_is_never_negative_and_keeps_missing():
    out = apply_point_line(np.array([0.0, 10.0, np.nan]), -3.0, 1.2)
    assert out[0] == 0.0 and abs(out[1] - 9.0) < 1e-12 and np.isnan(out[2])
