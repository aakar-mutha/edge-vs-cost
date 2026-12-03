"""Raw Kotak candles -> clean regular-session 1min grid (plan §3.3, M1 step c).

    python -m edge_vs_cost.data.clean                 # every symbol under data/raw/kotak/
    python -m edge_vs_cost.data.clean BAJFINANCE

Writes data/clean/1min/{symbol}.parquet, a .csv copy, and a JSON validation report,
plus the untouched raw bars as data/raw/kotak/{symbol}.raw.csv.
"""

import argparse
import json

import numpy as np
import pandas as pd

from edge_vs_cost.config import CLEAN, CONFIGS, RAW, load_config

CLEAN_VERSION = 2
TZ = "Asia/Kolkata"


def load_raw(symbol: str, source: str = "kotak") -> pd.DataFrame:
    files = sorted((RAW / source / symbol).glob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"no raw files for {symbol}")
    df = pd.concat([pd.read_parquet(f) for f in files])
    if "fetched_at" in df:
        # overlapping fetches: keep the most recent download of each bar
        df = df.sort_values("fetched_at").drop(columns="fetched_at")
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df


def last_bar_by_day(days, last_bar) -> pd.Series:
    """Last bar start for each day.

    `last_bar` is "HH:MM" or a list of regimes `[{from: date|None, last_bar: "HH:MM"}, ...]`;
    the latest regime whose `from` is on or before the day wins.
    """
    days = pd.DatetimeIndex(days)
    if isinstance(last_bar, str):
        return pd.Series(last_bar, index=days, dtype=object)
    out = pd.Series(None, index=days, dtype=object)
    start = lambda r: pd.Timestamp(str(r.get("from") or "1900-01-01"))  # noqa: E731
    for r in sorted(last_bar, key=start):
        out[days >= start(r)] = r["last_bar"]
    if out.isna().any():
        raise ValueError(f"no session regime covers {out[out.isna()].index[0].date()}")
    return out


def session_grid(days, first_bar: str, last_bar) -> pd.DatetimeIndex:
    lb = last_bar_by_day(days, last_bar)
    parts = []
    for end, group in lb.groupby(lb):
        offsets = pd.timedelta_range(pd.Timedelta(f"{first_bar}:00"), pd.Timedelta(f"{end}:00"),
                                     freq="1min")
        parts.append((group.index.values[:, None] + offsets.values[None, :]).ravel())
    if not parts:
        return pd.DatetimeIndex([], tz=TZ)
    return pd.DatetimeIndex(np.sort(np.concatenate(parts))).tz_localize(TZ)


def to_session_grid(df: pd.DataFrame, first_bar="09:15", last_bar="15:29",
                    max_missing_frac=0.05) -> tuple[pd.DataFrame, dict]:
    """Keep regular-session bars, fill missing minutes, drop sparse days.

    `last_bar` may be a list of date regimes (see `last_bar_by_day`): from 2026-08-03 NSE F&O
    stocks stop continuous trading at 15:14, and minutes after that must not be padded.
    """
    df = df.tz_convert(TZ)
    df = df[df.index.dayofweek < 5]
    row_day = df.index.normalize().tz_localize(None)
    lb = last_bar_by_day(row_day.unique(), last_bar)
    minute = df.index.strftime("%H:%M")
    in_session = (minute >= first_bar) & (minute <= lb.reindex(row_day).to_numpy())
    out_of_session = int((~in_session).sum())
    df = df[in_session]

    days = df.index.normalize().tz_localize(None).unique()
    expected = session_grid(days, first_bar, last_bar).normalize().tz_localize(None).value_counts()
    present = df.groupby(df.index.normalize().tz_localize(None)).size()
    missing_frac = 1 - present / expected.reindex(present.index)
    keep_days = missing_frac[missing_frac <= max_missing_frac].index
    dropped = sorted(str(d.date()) for d in days.difference(keep_days))

    grid = session_grid(keep_days, first_bar, last_bar)
    out = df.reindex(grid)
    out["is_filled"] = out["close"].isna().astype("int8")

    day = out.index.normalize()
    prev_close = out["close"].groupby(day).ffill()
    # a missing first bar of the day takes the first real open
    prev_close = prev_close.fillna(out["open"].groupby(day).bfill())
    for c in ["open", "high", "low", "close"]:
        out[c] = out[c].fillna(prev_close)
    out["volume"] = out["volume"].fillna(0)
    if "oi" in out:
        out["oi"] = out["oi"].groupby(day).ffill()
    out.index.name = "timestamp"

    bars_per_day = out.groupby(day).size()
    stats = {
        "out_of_session_rows_dropped": out_of_session,
        "days_seen": len(days),
        "days_kept": len(keep_days),
        "days_dropped_sparse": dropped,
        "filled_bars": int(out["is_filled"].sum()),
        "filled_frac": round(float(out["is_filled"].mean()), 5) if len(out) else None,
        "days_by_bars_per_day": {int(k): int(v) for k, v in bars_per_day.value_counts().items()},
    }
    return out, stats


def adjust_corporate_actions(df: pd.DataFrame, symbol: str, actions: pd.DataFrame | None = None,
                             tol: float = 0.25) -> tuple[pd.DataFrame, list]:
    """Back-adjust prices/volume before each ex-date.

    Applied only if the data actually shows the jump (prev close / next open ≈ factor),
    because the vendor may already deliver adjusted history.
    """
    if actions is None:
        path = CONFIGS / "corporate_actions.csv"
        if not path.exists():
            return df, []
        actions = pd.read_csv(path)
    actions = actions[actions["symbol"] == symbol]
    log = []
    df = df.copy()
    for _, a in actions.iterrows():
        ex = pd.Timestamp(a["ex_date"]).tz_localize(TZ)
        before, after = df[df.index < ex], df[df.index >= ex]
        if before.empty or after.empty:
            log.append({"ex_date": a["ex_date"], "applied": False, "reason": "ex-date outside data"})
            continue
        ratio = before["close"].iloc[-1] / after["open"].iloc[0]
        factor = float(a["price_factor"])
        applied = abs(ratio / factor - 1) < tol
        if applied:
            m = df.index < ex
            df.loc[m, ["open", "high", "low", "close"]] /= factor
            df.loc[m, "volume"] *= factor
        log.append({"ex_date": a["ex_date"], "factor": factor, "observed_ratio": round(ratio, 3),
                    "applied": bool(applied)})
    return df, log


def sanity(df: pd.DataFrame, sigma: float = 5.0) -> tuple[pd.DataFrame, dict]:
    df = df.copy()
    bad = (df["low"] > df[["open", "close"]].min(axis=1)) | (df["high"] < df[["open", "close"]].max(axis=1))
    df["bad_ohlc"] = bad.astype("int8")
    ret = np.log(df["close"]).diff()
    ret[df.index.normalize() != pd.Series(df.index.normalize(), index=df.index).shift(1)] = np.nan
    # robust scale: rolling median absolute deviation over ~5 days of bars
    mad = ret.abs().rolling(360 * 5, min_periods=360).median() * 1.4826
    df["ret_outlier"] = (ret.abs() > sigma * mad).astype("int8")

    day = df.index.normalize()
    daily = df.groupby(day).agg(open=("open", "first"), close=("close", "last"))
    gaps = (daily["open"] / daily["close"].shift(1) - 1).dropna()
    biggest = gaps.abs().sort_values(ascending=False).head(5)
    return df, {
        "bad_ohlc_rows": int(bad.sum()),
        "negative_volume_rows": int((df["volume"] < 0).sum()),
        "ret_outlier_rows": int(df["ret_outlier"].sum()),
        # an unlisted split/bonus shows up here as a huge gap
        "largest_overnight_gaps": {str(k.date()): round(float(gaps[k]), 4) for k in biggest.index},
    }


def clean_symbol(symbol: str, cfg: dict) -> dict:
    s = cfg["session"]
    raw = load_raw(symbol)
    # untouched Kotak bars (deduplicated only) as one CSV per symbol, IST timestamps
    raw.tz_convert(TZ).to_csv(RAW / "kotak" / f"{symbol}.raw.csv",
                              date_format="%Y-%m-%d %H:%M:%S%z")
    df, grid_stats = to_session_grid(raw, s["first_bar"], s["last_bar"], s["max_missing_frac"])
    df, ca_log = adjust_corporate_actions(df, symbol)
    df, checks = sanity(df)

    CLEAN.joinpath("1min").mkdir(parents=True, exist_ok=True)
    df.to_parquet(CLEAN / "1min" / f"{symbol}.parquet")
    # CSV copy for spreadsheets; timestamps stay ISO-8601 with the +05:30 offset
    df.to_csv(CLEAN / "1min" / f"{symbol}.csv", date_format="%Y-%m-%d %H:%M:%S%z")
    report = {
        "symbol": symbol, "clean_version": CLEAN_VERSION,
        "raw_rows": len(raw), "clean_rows": len(df),
        "first_day": str(df.index[0].date()) if len(df) else None,
        "last_day": str(df.index[-1].date()) if len(df) else None,
        **grid_stats, "corporate_actions": ca_log, **checks,
    }
    (CLEAN / "1min" / f"{symbol}.report.json").write_text(json.dumps(report, indent=2))
    return report


def main():
    cfg = load_config()
    ap = argparse.ArgumentParser()
    ap.add_argument("symbols", nargs="*")
    args = ap.parse_args()
    symbols = args.symbols or sorted(p.name for p in (RAW / "kotak").iterdir() if p.is_dir())
    for sym in symbols:
        r = clean_symbol(sym, cfg)
        print(f"{sym}: {r['clean_rows']} bars, {r['days_kept']}/{r['days_seen']} days kept, "
              f"{r['first_day']} .. {r['last_day']}, filled {r['filled_frac']}")


if __name__ == "__main__":
    main()
