"""Download 1-minute history for the Nifty Bank constituents' *active* F&O contracts.

    python -m edge_vs_cost.data.fetch_fo                      # futures only, all bank underlyings
    python -m edge_vs_cost.data.fetch_fo --options 10         # + nearest-expiry options, ~21 calls + 21 puts around ATM
    python -m edge_vs_cost.data.fetch_fo HDFCBANK BANKNIFTY --options 10

Kotak only serves history for contracts that are still live (no expired contracts, no OI in
the candles), so this captures whatever the current futures series and option chain have since
listing. Contract tokens come from the option-chain endpoint (needs only the access token).
Candles go to data/raw/kotak_fo/<contract symbol>/, same half-month parquet layout as the cash
data; a chain snapshot (ltp, OI, lot size) is written per run to data/raw/kotak_fo/_chains/.
"""

import argparse
import time
from datetime import date

import pandas as pd
import requests

from edge_vs_cost.config import RAW, load_config
from edge_vs_cost.data.fetch import fetch_symbol
from edge_vs_cost.data.kotak import CandleClient, access_token

CHAIN_URL = "https://mis.kotaksecurities.com/market-data/1.0/watchlist/option-chain"
UNDERLYINGS = ["HDFCBANK", "ICICIBANK", "SBIN", "KOTAKBANK", "AXISBANK", "INDUSINDBK",
               "BANKBARODA", "PNB", "AUBANK", "FEDERALBNK", "CANBK", "IDFCFIRSTB", "BANKNIFTY"]
ROOT = "kotak_fo"


def chain(session, token, underlying, **params) -> dict:
    for attempt in range(6):
        time.sleep(2.5)
        r = session.get(CHAIN_URL, headers={"Authorization": token, "Content-Type": "application/json"},
                        params={"exchange": "nse_fo", "underlying": underlying, **params}, timeout=30)
        if r.status_code != 429:
            break
        wait = min(120, 10 * 2 ** attempt)
        print(f"  429 on chain {underlying}; waiting {wait}s", flush=True)
        time.sleep(wait)
    r.raise_for_status()
    return r.json()


def _rows(body: dict, kind_key: str, contracts: list[dict]) -> list[dict]:
    cd = body["common_data"]
    return [{"underlying": cd["unlSymbol"], "kind": c["inst"]["optType"] if kind_key == "opt" else "FUT",
             "lot": cd["mktLot"], "symbol": c["inst"]["symbol"], "neosymbol": c["inst"]["neoSymbol"],
             "expiry": c["inst"]["exp"], "strike": float(c["inst"]["strkPrc"]),
             "ltp": c["quote"]["ltp"], "oi": c["oi"]["cur"]} for c in contracts]


def future_contracts(body: dict) -> list[dict]:
    return _rows(body, "fut", body.get("future_contracts", []))


def option_contracts(body: dict) -> list[dict]:
    return _rows(body, "opt", body.get("call", []) + body.get("put", []))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("underlyings", nargs="*", default=UNDERLYINGS)
    ap.add_argument("--options", type=int, default=0, metavar="N",
                    help="also fetch nearest-expiry options, strike count per side around ATM (multiple of 10, gives 2N+1 per side)")
    ap.add_argument("--max-years", type=float, default=0.5, help="contracts live for months, not years")
    args = ap.parse_args()

    fcfg = load_config()["fetch"]
    cc = CandleClient(min_interval=fcfg["min_seconds_between_calls"], max_retries=fcfg["max_retries"])
    session, token = requests.Session(), access_token()

    contracts = []
    for u in args.underlyings:
        contracts += future_contracts(chain(session, token, u, instrument_type="fut"))
        if args.options:
            contracts += option_contracts(chain(session, token, u, count=args.options))
    snap = pd.DataFrame(contracts)
    snap_dir = RAW / ROOT / "_chains"
    snap_dir.mkdir(parents=True, exist_ok=True)
    snap.to_csv(snap_dir / f"{date.today()}.csv", index=False)
    print(f"{len(snap)} contracts ({(snap.kind == 'FUT').sum()} futures)", flush=True)

    for n, row in enumerate(snap.itertuples(), 1):
        print(f"[{n}/{len(snap)}] {row.symbol} ({row.neosymbol})", flush=True)
        fetch_symbol(cc, row.symbol, row.neosymbol, fcfg["interval"], args.max_years,
                     fcfg["stop_after_empty_windows"], root=ROOT)
    print(f"calls={cc.calls} rate_limit_hits={cc.rate_limit_hits}")


if __name__ == "__main__":
    main()
