import numpy as np
import pandas as pd
import pytest

from hr.stats import binomial_funnel, kaplan_meier, logrank, ols_robust, survival_at


def test_kaplan_meier_textbook_example():
    # 6 subjects: events at 1, 3 (x2); censored at 2, 4, 5
    km = kaplan_meier([1, 2, 3, 3, 4, 5], [1, 0, 1, 1, 0, 0])
    assert survival_at(km, 1) == pytest.approx(5 / 6)
    assert survival_at(km, 3) == pytest.approx(5 / 6 * (1 - 2 / 4))
    assert survival_at(km, 10) == survival_at(km, 3)


def test_km_no_events_stays_at_one():
    km = kaplan_meier([1, 2, 3], [0, 0, 0])
    assert km.survival.tolist() == [1.0]


def test_logrank_detects_difference_and_not_noise():
    rng = np.random.default_rng(0)
    a, b = rng.exponential(10, 400), rng.exponential(20, 400)
    t = np.r_[a, b]; g = np.r_[["a"] * 400, ["b"] * 400]; e = np.ones(800, int)
    assert logrank(t, e, g)[1] < 1e-6
    c = rng.exponential(10, 400)
    assert logrank(np.r_[a, c], e, g)[1] > 0.01


def test_ols_robust_recovers_coefficients():
    rng = np.random.default_rng(1)
    X = pd.DataFrame({"x": rng.normal(size=2000), "d": rng.integers(0, 2, 2000)})
    y = 1 + 2 * X.x - 0.5 * X.d + rng.normal(0, 1 + X.d, 2000)   # heteroskedastic noise
    r = ols_robust(y.to_numpy(), X)
    assert r.loc["x", "coef"] == pytest.approx(2, abs=0.1)
    assert r.loc["d", "lo"] < -0.5 < r.loc["d", "hi"]


def test_funnel_limits_narrow_with_n():
    lo, hi = binomial_funnel(np.array([10, 100, 1000]), 0.1)
    assert (np.diff(hi) < 0).all() and (np.diff(lo) > 0).all()
