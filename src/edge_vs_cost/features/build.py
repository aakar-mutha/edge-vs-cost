"""Feature families A-E (plan §5.1). One `build_features` for backtest and live.

Every feature at bar t uses only bars up to and including t (tests/test_features.py checks this
by appending future bars). Intraday windows never reach into the previous session: a feature
that needs w bars of history is NaN for the first bars of each day, and LightGBM handles NaN.
Daily-scale features read only earlier sessions.
"""

import numpy as np
import pandas as pd

from edge_vs_cost.data.clean import last_bar_by_day

RET_WINDOWS = [1, 2, 3, 5, 10, 15, 30, 60]
VOL_WINDOWS = [5, 15, 30, 60]
DAILY_LOOKBACKS = [1, 5, 20]
EMA_PAIRS = [(5, 20), (15, 60)]
RANGE_WINDOWS = [15, 60]
VOLUME_DAYS = 20          # same-minute-of-day volume profile
OPENING_RANGE = 15        # minutes
DEFAULT_LAST_BAR = [{"from": None, "last_bar": "15:29"}, {"from": "2026-08-03", "last_bar": "15:14"}]


def _in_day(s: pd.Series, bar_no: pd.Series, need: int) -> pd.Series:
    """NaN where the value would need more than `bar_no` earlier bars of the same session."""
    return s.where(bar_no >= need)


def _by_minute_profile(values: pd.Series, day, minute, n_days: int, min_days: int):
    """Mean / std of `values` at the same minute-of-day over the previous `n_days` sessions."""
    table = pd.DataFrame({"day": day, "minute": minute, "v": values.to_numpy()}) \
        .pivot(index="day", columns="minute", values="v")
    roll = table.rolling(n_days, min_periods=min_days)
    mean, std = roll.mean().shift(1), roll.std().shift(1)   # shift: earlier days only
    rows = pd.MultiIndex.from_arrays([day, minute])
    return (mean.stack().reindex(rows).to_numpy(), std.stack().reindex(rows).to_numpy())


def nominal_monthly_expiry(days: pd.DatetimeIndex) -> pd.Series:
    """NSE monthly F&O expiry: last Thursday of the month, last Tuesday from Sep 2025.

    Holiday shifts (expiry moves to the previous trading day) are not applied, because that
    needs an exchange holiday calendar we don't have yet.
    """
    month_end = days + pd.offsets.MonthEnd(0)
    weekday = np.where(days >= pd.Timestamp("2025-09-01"), 1, 3)
    back = (month_end.weekday - weekday) % 7
    return pd.Series(month_end - pd.to_timedelta(back, unit="D"), index=days)


def build_features(bars: pd.DataFrame, last_bar=DEFAULT_LAST_BAR,
                   first_bar: str = "09:15") -> pd.DataFrame:
    """Features for one symbol's clean 1-minute bars (tz-aware index, one row per bar).

    Volume features are NaN for indices (volume is always 0).
    """
    o, h, l, c = (bars[k].astype(float) for k in ("open", "high", "low", "close"))
    v = bars["volume"].astype(float)
    idx = bars.index
    day = idx.tz_localize(None).normalize()
    day_s = pd.Series(day, index=idx)
    bar_no = pd.Series(np.arange(len(bars)), index=idx).groupby(day).cumcount()
    f = {}

    # ---- A. returns and momentum ------------------------------------------------------------
    logc = np.log(c)
    for w in RET_WINDOWS:
        f[f"ret_{w}"] = _in_day(logc.diff(w), bar_no, w)

    day_open = o.groupby(day).transform("first")
    f["ret_session"] = logc - np.log(day_open)

    daily_close = c.groupby(day).last()                 # session closes, by day
    prev_close = day_s.map(daily_close.shift(1))
    f["gap"] = np.log(day_open / prev_close)
    for n in DAILY_LOOKBACKS:
        f[f"ret_{n}d"] = logc - np.log(day_s.map(daily_close.shift(n)))

    for fast, slow in EMA_PAIRS:
        ema_f = c.ewm(span=fast, adjust=False).mean()
        ema_s = c.ewm(span=slow, adjust=False).mean()
        f[f"ema_{fast}_{slow}"] = ema_f / ema_s - 1

    # ---- B. volatility and range ------------------------------------------------------------
    r1 = _in_day(logc.diff(), bar_no, 1)
    hl2 = np.log(h / l) ** 2
    gk = 0.5 * hl2 - (2 * np.log(2) - 1) * np.log(c / o) ** 2
    for w in VOL_WINDOWS:
        f[f"vol_{w}"] = _in_day(r1.rolling(w).std(), bar_no, w)
        f[f"parkinson_{w}"] = _in_day(np.sqrt(hl2.rolling(w).mean() / (4 * np.log(2))), bar_no, w - 1)
        f[f"gk_{w}"] = _in_day(np.sqrt(gk.rolling(w).mean().clip(lower=0)), bar_no, w - 1)
    f["vol_ratio_5_60"] = f["vol_5"] / f["vol_60"]
    f["vol_ratio_15_60"] = f["vol_15"] / f["vol_60"]

    f["range"] = (h - l) / c
    prev_c = _in_day(c.shift(1), bar_no, 1).fillna(o)   # first bar of the day: no overnight gap
    tr = pd.concat([h, prev_c], axis=1).max(axis=1) - pd.concat([l, prev_c], axis=1).min(axis=1)
    f["atr_14"] = _in_day(tr.rolling(14).mean(), bar_no, 13) / c

    # ---- C. candle shape ---------------------------------------------------------------------
    rng = (h - l).where(h > l)
    f["body"] = (c - o) / rng
    f["upper_wick"] = (h - pd.concat([o, c], axis=1).max(axis=1)) / rng
    f["lower_wick"] = (pd.concat([o, c], axis=1).min(axis=1) - l) / rng
    f["close_loc"] = (c - l) / rng
    for w in RANGE_WINDOWS:
        hh, ll = h.rolling(w).max(), l.rolling(w).min()
        f[f"stoch_{w}"] = _in_day((c - ll) / (hh - ll).where(hh > ll), bar_no, w - 1)

    # ---- D. volume and liquidity ------------------------------------------------------------
    minute = bar_no.to_numpy()
    if (v > 0).any():
        logv = np.log1p(v)
        mean, std = _by_minute_profile(logv, day, minute, VOLUME_DAYS, VOLUME_DAYS // 2)
        f["vol_z_tod"] = (logv - mean) / np.where(std > 0, std, np.nan)

        cumv = v.groupby(day).cumsum()
        cum_mean, _ = _by_minute_profile(cumv, day, minute, VOLUME_DAYS, VOLUME_DAYS // 2)
        f["rel_volume"] = cumv / np.where(cum_mean > 0, cum_mean, np.nan)

        signed = v * np.sign(r1.fillna(0))
        for w in (15, 60):
            f[f"signed_vol_{w}"] = _in_day(signed.rolling(w).sum() / v.rolling(w).sum(), bar_no, w)

        amihud = (r1.abs() / (c * v)).replace(np.inf, np.nan) * 1e9   # per ₹1e9 traded
        f["amihud_30"] = _in_day(amihud.rolling(30, min_periods=10).mean(), bar_no, 30)

        tp = (h + l + c) / 3
        vwap = (tp * v).groupby(day).cumsum() / cumv.where(cumv > 0)
        f["vwap_dist"] = (c - vwap) / (f["vol_30"] * c)
    else:
        for k in ("vol_z_tod", "rel_volume", "signed_vol_15", "signed_vol_60", "amihud_30",
                  "vwap_dist"):
            f[k] = pd.Series(np.nan, index=idx)

    # ---- E. time and session ----------------------------------------------------------------
    lb = last_bar_by_day(day.unique(), last_bar)
    first = pd.Timedelta(f"{first_bar}:00")
    session_len = (pd.to_timedelta(lb + ":00") - first) / pd.Timedelta(minutes=1) + 1
    f["minute_of_day"] = bar_no.astype(float)
    f["minutes_to_close"] = day_s.map(session_len) - 1 - bar_no
    angle = 2 * np.pi * bar_no / 375
    f["tod_sin"], f["tod_cos"] = np.sin(angle), np.cos(angle)
    f["day_of_week"] = pd.Series(idx.dayofweek, index=idx).astype(float)
    f["is_open_30"] = (bar_no < 30).astype(float)
    f["is_last_30"] = (f["minutes_to_close"] < 30).astype(float)
    udays = day.unique()
    expiry = nominal_monthly_expiry(udays)
    f["is_expiry"] = day_s.map(pd.Series(expiry.index == expiry.to_numpy(), index=udays)).astype(float)

    or_done = bar_no >= OPENING_RANGE - 1                  # 09:29 bar has closed
    or_hi = h.where(bar_no < OPENING_RANGE).groupby(day).cummax().where(or_done)
    or_lo = l.where(bar_no < OPENING_RANGE).groupby(day).cummin().where(or_done)
    or_hi, or_lo = or_hi.groupby(day).ffill(), or_lo.groupby(day).ffill()
    or_rng = (or_hi - or_lo).where(or_hi > or_lo)
    f["orb_pos"] = (c - or_lo) / or_rng                   # <0 below the range, >1 above it
    f["orb_width"] = or_rng / c

    out = pd.DataFrame(f, index=idx)
    return out.replace([np.inf, -np.inf], np.nan).astype("float32")
