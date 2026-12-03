"""Download NSE cash (CM) UDiFF bhavcopies, every session 2024-07-01 .. 2026-10-21, for E11.

Rows kept: EQ series of the 12 banks. The official close (ClsPric) is the 15:00-15:30 VWAP before
2026-08-03 and the closing-auction price from then on. Output: data/raw/nse_cm_bhav/cm_YYYYMMDD.parquet.

    python scripts/paper/fetch_cm_bhav.py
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

OUT = Path("data/raw/nse_cm_bhav")
URL = "https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{d}_F_0000.csv.zip"
KEEP = ["TradDt", "TckrSymb", "SctySrs", "OpnPric", "HghPric", "LwPric", "ClsPric", "LastPric",
        "PrvsClsgPric", "TtlTradgVol", "TtlTrfVal"]


def get(day: pd.Timestamp) -> pd.DataFrame | None:
    r = subprocess.run(["curl", "-s", "-f", "-A", "Mozilla/5.0", "--max-time", "60",
                        URL.format(d=day.strftime("%Y%m%d"))], capture_output=True)
    if r.returncode != 0 or not r.stdout.startswith(b"PK"):
        return None
    with zipfile.ZipFile(io.BytesIO(r.stdout)) as z:
        df = pd.read_csv(z.open(z.namelist()[0]), usecols=lambda c: c in KEEP)
    return df[(df.SctySrs == "EQ") & df.TckrSymb.isin(BANKS)]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    got = 0
    for i, d in enumerate(pd.bdate_range("2024-07-01", "2026-10-21")):
        f = OUT / f"cm_{d:%Y%m%d}.parquet"
        if f.exists():
            got += 1
            continue
        df = get(d)
        if df is not None and len(df):
            df.to_parquet(f)
            got += 1
        time.sleep(0.4)
        if i % 50 == 0:
            print(f"{d.date()} ({got} files)", flush=True)
    print(f"done: {got} files")


if __name__ == "__main__":
    main()
