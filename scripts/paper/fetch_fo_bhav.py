"""Download NSE F&O UDiFF bhavcopies (2024-07-08 onward) for E7 and keep only the bank stock futures.

Sampling: every Wednesday and the following trading day (a close-to-close pair each week), plus
every expiry-week Thursday/Tuesday is covered by the weekly pattern. Rows kept: FUTSTK for the
12 banks, all expiries. Output: data/raw/nse_fo_bhav/fo_YYYYMMDD.parquet.

    python scripts/paper/fetch_fo_bhav.py
"""
import io
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pandas as pd

sys.path.insert(0, "src")
from edge_vs_cost.panel import BANKS  # noqa: E402

OUT = Path("data/raw/nse_fo_bhav")
URL = "https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_{d}_F_0000.csv.zip"
KEEP = ["TradDt", "FinInstrmTp", "TckrSymb", "XpryDt", "OpnPric", "HghPric", "LwPric", "ClsPric",
        "LastPric", "SttlmPric", "UndrlygPric", "OpnIntrst", "TtlTradgVol", "TtlTrfVal", "NewBrdLotQty"]


def get(day: pd.Timestamp) -> pd.DataFrame | None:
    r = subprocess.run(["curl", "-s", "-f", "-A", "Mozilla/5.0", "--max-time", "60",
                        URL.format(d=day.strftime("%Y%m%d"))], capture_output=True)
    if r.returncode != 0 or not r.stdout.startswith(b"PK"):
        return None
    with zipfile.ZipFile(io.BytesIO(r.stdout)) as z:
        df = pd.read_csv(z.open(z.namelist()[0]), usecols=lambda c: c in KEEP)
    return df[(df.FinInstrmTp == "STF") & df.TckrSymb.isin(BANKS)]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    wed = pd.date_range("2024-07-10", "2026-10-20", freq="W-WED")
    want = []
    for w in wed:
        want += [w, w + pd.Timedelta(days=1), w + pd.Timedelta(days=2)]  # Thu/Fri fall back on holidays
    got = 0
    for i, d in enumerate(want):
        f = OUT / f"fo_{d:%Y%m%d}.parquet"
        if f.exists():
            got += 1
            continue
        # fetch Fri only if Thu was a holiday
        if d.dayofweek == 4 and (OUT / f"fo_{d - pd.Timedelta(days=1):%Y%m%d}.parquet").exists():
            continue
        df = get(d)
        if df is not None and len(df):
            df.to_parquet(f)
            got += 1
        time.sleep(0.4)
        if i % 30 == 0:
            print(f"{d.date()} ({got} files)", flush=True)
    print(f"done: {got} files")


if __name__ == "__main__":
    main()
