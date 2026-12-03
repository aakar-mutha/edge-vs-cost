"""M1 step (a): find out what Kotak's historical_data actually gives us (plan §3.1).

    python -m edge_vs_cost.data.probe --neosymbol "nse_cm|317"

Checks recent bar quality, then steps back in time to find the 1min lookback depth.
A JSON report is written to data/probe/.
"""

import argparse
import json
from datetime import date, datetime, timedelta

import pandas as pd

from edge_vs_cost.config import DATA
from edge_vs_cost.data.kotak import CandleClient, KotakError, parse_candles

MONTHS_BACK = [0, 1, 2, 3, 6, 9, 12, 18, 24, 36, 48, 60]


def describe_recent(cc: CandleClient, neosymbol: str, days: int = 10) -> dict:
    end = date.today()
    body = cc.raw(neosymbol, "1min", end - timedelta(days=days), end)
    out = {"rate_limit_headers": cc.last_headers}
    try:
        df = parse_candles(body)
    except KotakError as e:
        out["error"] = str(e)
        return out
    if df.empty:
        out["rows"] = 0
        return out
    local = df.assign(t=df.index.tz_convert("Asia/Kolkata"))
    per_day = local.groupby(local["t"].dt.date).agg(
        bars=("close", "size"),
        first=("t", lambda t: t.min().strftime("%H:%M")),
        last=("t", lambda t: t.max().strftime("%H:%M")),
        volume=("volume", "sum"),
        zero_vol_bars=("volume", lambda v: int((v == 0).sum())),
    )
    bad_ohlc = int(((df["low"] > df[["open", "close"]].min(axis=1))
                    | (df["high"] < df[["open", "close"]].max(axis=1))).sum())
    out.update(
        rows=len(df),
        raw_timestamp_example=body["data"]["candles"][0][0],
        per_day={str(k): v for k, v in per_day.to_dict("index").items()},
        bad_ohlc_rows=bad_ohlc,
        duplicate_timestamps=int(df.index.duplicated().sum()),
        oi_all_zero=bool((df.get("oi", pd.Series([0])) == 0).all()),
    )
    return out


def probe_depth(cc: CandleClient, neosymbol: str) -> list[dict]:
    """Request a 5-day window at increasing distances into the past."""
    results = []
    today = date.today()
    for m in MONTHS_BACK:
        end = (pd.Timestamp(today) - pd.DateOffset(months=m)).date()
        start = end - timedelta(days=5)
        try:
            n = len(parse_candles(cc.raw(neosymbol, "1min", start, end)))
            res = {"months_back": m, "from": str(start), "to": str(end), "rows": n}
        except KotakError as e:
            res = {"months_back": m, "from": str(start), "to": str(end), "error": str(e)[:300]}
        print(f"  {m:>2} months back ({start} .. {end}): {res.get('rows', res.get('error'))}", flush=True)
        results.append(res)
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--neosymbol", required=True)
    ap.add_argument("--min-interval", type=float, default=2.5)
    args = ap.parse_args()

    report = {"run_at": datetime.now().isoformat(timespec="seconds")}
    cc = CandleClient(min_interval=args.min_interval)
    print(f"Recent 1min bars for {args.neosymbol}:", flush=True)
    recent = describe_recent(cc, args.neosymbol)
    print(json.dumps(recent, indent=2, default=str), flush=True)
    print("\nLookback depth:", flush=True)
    depth = probe_depth(cc, args.neosymbol)
    reached = [d["months_back"] for d in depth if d.get("rows")]
    print(f"\nDeepest window with data: {max(reached) if reached else 'none'} months back")
    print(f"calls={cc.calls} rate_limit_hits={cc.rate_limit_hits}")
    report.update(neosymbol=args.neosymbol, recent=recent, depth=depth,
                  calls=cc.calls, rate_limit_hits=cc.rate_limit_hits)

    out_dir = DATA / "probe"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"probe_{datetime.now():%Y%m%d_%H%M%S}.json"
    path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(f"\nreport: {path}")


if __name__ == "__main__":
    main()
