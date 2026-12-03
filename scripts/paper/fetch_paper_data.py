"""Fetch the extra data the paper experiments need (one Kotak client, so one rate limit).

  1. E9 forward period: the 15 base symbols from 2026-10-01 on, into data/raw/kotak_fwd/ (the
     existing data/raw/kotak/ files are left untouched).
  2. E5 replication: 5 years of 1-minute bars for the sector baskets in configs/sectors.yaml,
     into data/raw/kotak/<symbol>/ like the banks.

    PYTHONPATH=src python scripts/paper/fetch_paper_data.py [--skip-forward] [--skip-sectors]
"""
import argparse

from edge_vs_cost.config import load_config
from edge_vs_cost.data.fetch import fetch_symbol
from edge_vs_cost.data.kotak import CandleClient


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-forward", action="store_true")
    ap.add_argument("--skip-sectors", action="store_true")
    args = ap.parse_args()
    base, sec = load_config(), load_config("sectors")
    f = base["fetch"]
    cc = CandleClient(min_interval=f["min_seconds_between_calls"], max_retries=f["max_retries"])
    jobs = []
    if not args.skip_forward:
        jobs += [(n, s, 0.06, "kotak_fwd") for n, s in base["symbols"].items()]
    if not args.skip_sectors:
        jobs += [(n, s, 5, "kotak") for n, s in sec["symbols"].items()]
    for name, spec, years, root in jobs:
        print(f"{name} ({spec['segment']}|{spec['token']}) -> {root}", flush=True)
        fetch_symbol(cc, name, f"{spec['segment']}|{spec['token']}", f["interval"], years,
                     f["stop_after_empty_windows"], root=root)
    print(f"calls={cc.calls} rate_limit_hits={cc.rate_limit_hits}", flush=True)


if __name__ == "__main__":
    main()
