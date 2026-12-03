"""Cost-aware forward-return labels (plan §4)."""

import numpy as np
import pandas as pd


def make_labels(
    bars: pd.DataFrame,
    horizon: int = 15,
    round_trip_cost_bps: float = 6.5,
    k: float = 1.0,
) -> pd.DataFrame:
    """Return `fwd_ret` (log return close[t] -> close[t+horizon]) and a {-1, 0, +1} `label`.

    `bars` is one symbol's clean 1-minute bars indexed by bar-start timestamp. Labels whose
    horizon crosses the session close are NaN, so no trade is labelled with an overnight move.
    `label_end` is the timestamp the label depends on; the CV splitter purges on it.
    """
    close = bars["close"]
    day = bars.index.normalize()
    fut_close = close.groupby(day).shift(-horizon)
    fut_time = pd.Series(bars.index, index=bars.index).groupby(day).shift(-horizon)

    fwd_ret = np.log(fut_close / close)
    threshold = k * round_trip_cost_bps / 1e4
    label = pd.Series(np.select([fwd_ret > threshold, fwd_ret < -threshold], [1, -1], 0),
                      index=bars.index, dtype="float")
    label[fwd_ret.isna()] = np.nan

    return pd.DataFrame({"fwd_ret": fwd_ret, "label": label, "label_end": fut_time})


def barrier_labels(b: pd.DataFrame, vol60: np.ndarray, k: float, T: int) -> np.ndarray:
    """Triple-barrier label for every bar t (M5d): enter at open[t+1], barriers at
    entry * (1 +/- k * sigma) with sigma = vol_60 * sqrt(15) at t, vertical barrier T bars or the
    session close. +1 upper first, -1 lower first, 0 neither; the stop wins ties within a bar."""
    day = b.index.normalize(); n = len(b)
    pos = np.arange(n)
    end = pd.Series(pos, index=b.index).groupby(day).transform("max").to_numpy()
    o, h, l = (b[c].to_numpy(float) for c in ("open", "high", "low"))
    sg = vol60 * np.sqrt(15)
    e = pos + 1
    valid = (e <= end) & np.isfinite(sg) & (sg > 0)
    entry = np.where(valid, o[np.minimum(e, n - 1)], np.nan)
    up, dn = entry * (1 + k * sg), entry * (1 - k * sg)
    lab = np.where(valid, 0.0, np.nan)
    und = valid.copy()
    for d in range(T):
        j = e + d
        ok = und & (j <= end)
        jj = np.minimum(j, n - 1)
        hit_dn = ok & (l[jj] <= dn)
        hit_up = ok & (h[jj] >= up) & ~hit_dn                 # stop wins ties
        lab[hit_dn] = -1.0; lab[hit_up] = 1.0
        und &= ~(hit_dn | hit_up)
    return lab
