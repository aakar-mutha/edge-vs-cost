"""Resumable backward fetch of Kotak 1-minute candles (plan §3.1, M1 step b).

    python -m edge_vs_cost.data.fetch                       # all symbols with a token in configs/base.yaml
    python -m edge_vs_cost.data.fetch BAJFINANCE --max-years 3

Windows are fixed calendar half-months (1st-15th, 16th-end), so they are identical on every run
and stay under the 30-day per-request limit. Finished windows are skipped on re-runs; the window
containing today is always re-fetched, so running this daily after the close doubles as the
forward recorder for candles.
"""

import argparse
import json
from datetime import date, datetime, timedelta

import pandas as pd

from edge_vs_cost.config import RAW, load_config
from edge_vs_cost.data.kotak import CandleClient, KotakError


def half_month_windows(end: date, max_years: float):
    """Yield (start, end) half-month windows from the one containing `end` backwards."""
    stop = end - timedelta(days=int(365.25 * max_years))
    cur = end
    while cur >= stop:
        if cur.day >= 16:
            start = cur.replace(day=16)
            w_end = (pd.Timestamp(cur) + pd.offsets.MonthEnd(0)).date()
        else:
            start = cur.replace(day=1)
            w_end = cur.replace(day=15)
        yield start, w_end
        cur = start - timedelta(days=1)


def fetch_symbol(cc: CandleClient, name: str, neosymbol: str, interval: str,
                 max_years: float, stop_after_empty: int, root: str = "kotak") -> None:
    out_dir = RAW / root / name
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "_manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {"empty": []}
    manifest.update(neosymbol=neosymbol, interval=interval)

    today = date.today()
    empty_streak = 0
    for start, end in half_month_windows(today, max_years):
        path = out_dir / f"{start}_{end}.parquet"
        complete = end < today
        key = f"{start}_{end}"
        if complete and (path.exists() or key in manifest["empty"]):
            empty_streak = 0 if path.exists() else empty_streak + 1
            if empty_streak >= stop_after_empty:
                break
            continue

        try:
            df = cc.candles(neosymbol, interval, start, min(end, today))
        except KotakError as e:
            print(f"  {name} {key}: ERROR {e}")
            break

        if df.empty:
            print(f"  {name} {key}: empty")
            if complete and key not in manifest["empty"]:
                manifest["empty"].append(key)
            empty_streak += 1
            if empty_streak >= stop_after_empty:
                print(f"  {name}: {empty_streak} empty windows in a row, assuming start of history")
                break
            continue

        empty_streak = 0
        df["fetched_at"] = pd.Timestamp.now(tz="UTC")
        df.to_parquet(path)
        print(f"  {name} {key}: {len(df)} rows")

    manifest["last_run"] = datetime.now().isoformat(timespec="seconds")
    manifest_path.write_text(json.dumps(manifest, indent=2))


def main():
    cfg = load_config()
    ap = argparse.ArgumentParser()
    ap.add_argument("symbols", nargs="*", help="names from configs/base.yaml (default: all)")
    ap.add_argument("--max-years", type=float, default=5)
    args = ap.parse_args()

    fcfg = cfg["fetch"]
    cc = CandleClient(min_interval=fcfg["min_seconds_between_calls"],
                      max_retries=fcfg["max_retries"])
    names = args.symbols or list(cfg["symbols"])
    for name in names:
        spec = cfg["symbols"][name]
        if not spec.get("token"):
            print(f"{name}: no token in configs/base.yaml, run the probe with --search first")
            continue
        print(f"{name} ({spec['segment']}|{spec['token']})")
        fetch_symbol(cc, name, f"{spec['segment']}|{spec['token']}", fcfg["interval"],
                     args.max_years, fcfg["stop_after_empty_windows"])
    print(f"calls={cc.calls} rate_limit_hits={cc.rate_limit_hits}")


if __name__ == "__main__":
    main()
