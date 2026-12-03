"""E5: write configs/sectors.yaml -- NSE cash tokens for four F&O sector baskets.

Tokens are `FinInstrmId` of the EQ series in an NSE UDiFF CM bhavcopy (the same numbering Kotak
uses for nse_cm, checked against the pinned bank tokens). Every name must also have stock futures
in the matching F&O bhavcopy.

    python scripts/paper/make_sector_config.py CM_BHAVCOPY.csv FO_BHAVCOPY.csv
"""
import sys

import pandas as pd
import yaml

from edge_vs_cost.config import CONFIGS, load_config

SECTORS = {
    "IT": ["TCS", "INFY", "HCLTECH", "WIPRO", "TECHM", "LTM", "MPHASIS", "PERSISTENT", "COFORGE",
           "OFSS", "KPITTECH", "TATAELXSI"],
    "AUTO": ["MARUTI", "M&M", "BAJAJ-AUTO", "EICHERMOT", "HEROMOTOCO", "TVSMOTOR", "ASHOKLEY",
             "BHARATFORG", "MOTHERSON", "BOSCHLTD", "SONACOMS", "TIINDIA"],
    "PHARMA": ["SUNPHARMA", "DRREDDY", "CIPLA", "DIVISLAB", "LUPIN", "AUROPHARMA", "ZYDUSLIFE",
               "TORNTPHARM", "ALKEM", "BIOCON", "GLENMARK", "LAURUSLABS"],
    "METALS": ["TATASTEEL", "JSWSTEEL", "HINDALCO", "VEDL", "SAIL", "JINDALSTEL", "NMDC",
               "NATIONALUM", "HINDZINC", "APLAPOLLO", "COALINDIA"],
}


def main(cm_path, fo_path):
    cm = pd.read_csv(cm_path)
    fo = pd.read_csv(fo_path)
    eq = cm[cm.SctySrs == "EQ"].set_index("TckrSymb")
    futs = set(fo.loc[fo.FinInstrmTp == "STF", "TckrSymb"])
    banks = load_config()["symbols"]
    for s, spec in banks.items():                       # numbering check against pinned tokens
        if s in eq.index:
            assert str(eq.loc[s, "FinInstrmId"]) == spec["token"], s
    out = {"sectors": {}, "symbols": {}}
    for sec, names in SECTORS.items():
        missing = [n for n in names if n not in eq.index or n not in futs]
        assert not missing, (sec, missing)
        out["sectors"][sec] = names
        for n in names:
            out["symbols"][n] = {"segment": "nse_cm", "token": str(eq.loc[n, "FinInstrmId"]),
                                 "bhav_close": float(eq.loc[n, "ClsPric"])}
    out["source"] = f"NSE UDiFF bhavcopy {cm.TradDt.iloc[0]}"
    (CONFIGS / "sectors.yaml").write_text(yaml.safe_dump(out, sort_keys=False), encoding="utf-8")
    print(yaml.safe_dump(out["sectors"]))


if __name__ == "__main__":
    main(*sys.argv[1:3])
