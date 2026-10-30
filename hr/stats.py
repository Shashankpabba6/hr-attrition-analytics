"""Small, transparent implementations (no lifelines / statsmodels needed)."""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats


def kaplan_meier(durations, events) -> pd.DataFrame:
    """Survival curve with Greenwood 95% CI. durations in months, events 1 = left, 0 = censored."""
    d = pd.DataFrame({"t": np.asarray(durations, float), "e": np.asarray(events, int)})
    times = np.sort(d.loc[d.e == 1, "t"].unique())
    n_at_risk = np.array([(d.t >= t).sum() for t in times])
    deaths = np.array([((d.t == t) & (d.e == 1)).sum() for t in times])
    s = np.cumprod(1 - deaths / n_at_risk)
    with np.errstate(divide="ignore", invalid="ignore"):
        var = s ** 2 * np.cumsum(deaths / (n_at_risk * (n_at_risk - deaths)))
    se = np.sqrt(var)
    return pd.DataFrame({"t": np.r_[0, times], "survival": np.r_[1, s],
                         "lo": np.r_[1, np.clip(s - 1.96 * se, 0, 1)], "hi": np.r_[1, np.clip(s + 1.96 * se, 0, 1)],
                         "at_risk": np.r_[len(d), n_at_risk]})


def survival_at(km: pd.DataFrame, t: float) -> float:
    return float(km.loc[km.t <= t, "survival"].iloc[-1])


def logrank(durations, events, groups) -> tuple[float, float]:
    """k-group log-rank test. Returns (chi2, p)."""
    d = pd.DataFrame({"t": durations, "e": events, "g": groups})
    gs = sorted(d.g.unique())
    times = np.sort(d.loc[d.e == 1, "t"].unique())
    O = np.zeros(len(gs)); E = np.zeros(len(gs)); V = np.zeros((len(gs), len(gs)))
    for t in times:
        at_risk = d[d.t >= t]
        n = len(at_risk)
        dt = ((at_risk.t == t) & (at_risk.e == 1)).sum()
        if n < 2:
            continue
        n_g = np.array([(at_risk.g == g).sum() for g in gs])
        d_g = np.array([((at_risk.g == g) & (at_risk.t == t) & (at_risk.e == 1)).sum() for g in gs])
        O += d_g
        E += dt * n_g / n
        V += dt * (n - dt) / (n ** 2 * (n - 1)) * (np.diag(n_g * n) - np.outer(n_g, n_g))
    diff = (O - E)[:-1]
    chi2 = float(diff @ np.linalg.pinv(V[:-1, :-1]) @ diff)
    return chi2, float(stats.chi2.sf(chi2, len(gs) - 1))


def ols_robust(y: np.ndarray, X: pd.DataFrame) -> pd.DataFrame:
    """OLS with HC1 (heteroskedasticity-robust) standard errors."""
    Xm = np.column_stack([np.ones(len(X)), X.to_numpy(float)])
    beta, *_ = np.linalg.lstsq(Xm, y, rcond=None)
    resid = y - Xm @ beta
    n, k = Xm.shape
    bread = np.linalg.inv(Xm.T @ Xm)
    meat = Xm.T @ (Xm * resid[:, None] ** 2)
    cov = bread @ meat @ bread * n / (n - k)
    se = np.sqrt(np.diag(cov))
    t = beta / se
    return pd.DataFrame({"coef": beta, "se": se, "p": 2 * stats.t.sf(np.abs(t), n - k),
                         "lo": beta - 1.96 * se, "hi": beta + 1.96 * se}, index=["const", *X.columns])


def binomial_funnel(n: np.ndarray, p0: float, z: float = 1.96) -> tuple[np.ndarray, np.ndarray]:
    """Control limits for a rate around p0 given n trials (normal approximation)."""
    se = np.sqrt(p0 * (1 - p0) / np.maximum(n, 1))
    return np.clip(p0 - z * se, 0, 1), np.clip(p0 + z * se, 0, 1)
