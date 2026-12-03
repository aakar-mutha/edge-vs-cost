"""Honest evaluation helpers: design/OOS split, per-year tables, deflated Sharpe."""
import numpy as np
import pandas as pd
from scipy import stats as ss

from edge_vs_cost.engine import stats

DESIGN_END = "2024-06-30"      # configs are chosen on days <= this; later days are out of sample


def split_stats(pnl: pd.Series, start=None) -> dict:
    if start is not None:
        pnl = pnl[pnl.index >= start]
    d, o = pnl[pnl.index <= DESIGN_END], pnl[pnl.index > DESIGN_END]
    sd, so = stats(d), stats(o)
    return {"sr_design": sd["sharpe"], "sr_oos": so["sharpe"],
            "ret_design": sd["ann_ret_pct"], "ret_oos": so["ann_ret_pct"],
            "vol_oos": so["ann_vol_pct"], "dd_oos": so["max_dd_pct"]}


def by_year(pnl: pd.Series) -> pd.DataFrame:
    return pd.DataFrame({y: stats(g) for y, g in pnl.groupby(pnl.index.year)}).T[
        ["ann_ret_pct", "ann_vol_pct", "sharpe", "max_dd_pct", "hit_days"]]


def deflated_sharpe(pnl: pd.Series, trial_srs: np.ndarray) -> dict:
    """Bailey & Lopez de Prado (2014) deflated Sharpe ratio.

    `pnl` is the daily series of the chosen strategy; `trial_srs` are the (daily, non-annualised)
    Sharpe ratios of every configuration tried on the same sample. Returns the probability that
    the true Sharpe exceeds the best one expected from `len(trial_srs)` skill-less trials.
    """
    x = pnl.to_numpy(float)
    T = len(x)
    sr = x.mean() / x.std(ddof=1)
    N = len(trial_srs)
    g = 0.5772156649
    v = np.var(trial_srs, ddof=1)
    sr0 = np.sqrt(v) * ((1 - g) * ss.norm.ppf(1 - 1 / N) + g * ss.norm.ppf(1 - 1 / (N * np.e)))
    sk, ku = ss.skew(x), ss.kurtosis(x, fisher=False)
    z = (sr - sr0) * np.sqrt(T - 1) / np.sqrt(1 - sk * sr + (ku - 1) / 4 * sr ** 2)
    return {"sr_ann": sr * np.sqrt(250), "sr0_ann": sr0 * np.sqrt(250), "n_trials": N,
            "dsr": float(ss.norm.cdf(z))}
