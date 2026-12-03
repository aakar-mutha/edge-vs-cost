"""Aligned minute panel: arrays of shape (days, 375, symbols) for the classical strategies.

Each session is placed on a 375-slot grid starting at 09:15. Sessions with 360 bars (from
2026-08-03) leave slots 360..374 as NaN, and `n_bars[d]` records the real length. Only days
that every symbol traded are kept, so cross-sectional rules always see the full universe.

The panel is also written as raw float64 binaries for the C++ engine (`cpp/`); see `export`.
"""
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from edge_vs_cost.config import CLEAN, DATA

BANKS = ["HDFCBANK", "ICICIBANK", "SBIN", "KOTAKBANK", "AXISBANK", "INDUSINDBK", "BANKBARODA",
         "PNB", "AUBANK", "FEDERALBNK", "CANBK", "IDFCFIRSTB"]
INDICES = ["NIFTYBANK", "NIFTY50"]
SLOTS = 375
PANEL_DIR = DATA / "panel"


@dataclass
class Panel:
    days: pd.DatetimeIndex          # session dates (naive)
    symbols: list[str]
    o: np.ndarray                   # (D, 375, S)
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray
    v: np.ndarray
    n_bars: np.ndarray              # (D,) real session length (375 or 360)

    def sym(self, name: str) -> int:
        return self.symbols.index(name)


def build_panel(symbols=BANKS + INDICES, clean_dir: Path = CLEAN / "1min",
                min_symbols: int | None = None, min_bars: int = 300) -> Panel:
    """Build a (D, 375, S) minute panel.

    When `min_symbols` is None (default), keep only days present in every symbol (intersection).
    When `min_symbols` is set, keep every full session (`n_bars >= min_bars`) with at least
    `min_symbols` present symbols; symbols missing on a day remain NaN for that day.
    """
    frames = {}
    for s in symbols:
        b = pd.read_parquet(Path(clean_dir) / f"{s}.parquet")
        t = b.index.tz_localize(None)
        b = b.assign(day=t.normalize(), slot=((t - t.normalize()).total_seconds() // 60 - 555)
                     .astype(int))
        frames[s] = b[(b.slot >= 0) & (b.slot < SLOTS)]
    if min_symbols is None:
        days = sorted(set.intersection(*(set(f.day.unique()) for f in frames.values())))
    else:
        counts: dict[pd.Timestamp, int] = {}
        for f in frames.values():
            for d in f.day.unique():
                counts[d] = counts.get(d, 0) + 1
        days = sorted(d for d, c in counts.items() if c >= min_symbols)
    days = pd.DatetimeIndex(days)
    di = {d: i for i, d in enumerate(days)}
    D, S = len(days), len(symbols)
    arr = {k: np.full((D, SLOTS, S), np.nan) for k in "ohlcv"}
    for j, s in enumerate(symbols):
        f = frames[s]
        f = f[f.day.isin(days)]
        r = f.day.map(di).to_numpy()
        m = f.slot.to_numpy()
        for k, col in zip("ohlcv", ["open", "high", "low", "close", "volume"]):
            arr[k][r, m, j] = f[col].to_numpy(float)
    # session length = last slot any stock has data, +1 (indices may carry stray late prints)
    stock_cols = [j for j, s in enumerate(symbols) if s not in INDICES] or list(range(S))
    has = ~np.isnan(arr["c"][:, :, stock_cols]).all(axis=2)
    n_bars = SLOTS - np.argmax(has[:, ::-1], axis=1)
    if min_symbols is not None:
        keep = has.any(axis=1) & (n_bars >= min_bars)
        if not keep.all():
            days = days[keep]
            n_bars = n_bars[keep]
            arr = {k: v[keep] for k, v in arr.items()}
            D = len(days)
    for d in range(D):
        for k in arr:
            arr[k][d, n_bars[d]:, :] = np.nan
    # forward-fill any interior gap per symbol (clean data already fills, this is a guard);
    # symbols absent for the entire day stay all-NaN
    for k in arr:
        a = arr[k]
        for d in range(D):
            df = pd.DataFrame(a[d, :n_bars[d]]).ffill().bfill()
            a[d, :n_bars[d]] = df.to_numpy()
    return Panel(days, list(symbols), arr["o"], arr["h"], arr["l"], arr["c"], arr["v"],
                 n_bars.astype(np.int32))


def save(p: Panel, path: Path = PANEL_DIR / "panel.npz"):
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, days=p.days.values.astype("datetime64[D]").astype(np.int64),
                        symbols=np.array(p.symbols), o=p.o, h=p.h, l=p.l, c=p.c, v=p.v,
                        n_bars=p.n_bars)


def load(path: Path = PANEL_DIR / "panel.npz") -> Panel:
    z = np.load(path)
    days = pd.DatetimeIndex(z["days"].astype("datetime64[D]"))
    return Panel(days, [str(s) for s in z["symbols"]], z["o"], z["h"], z["l"], z["c"], z["v"],
                 z["n_bars"])


def export(p: Panel, out_dir: Path = PANEL_DIR / "bin"):
    """Raw little-endian binaries for the C++ engine: meta.txt + one float64 file per field."""
    out_dir.mkdir(parents=True, exist_ok=True)
    D, M, S = p.c.shape
    with open(out_dir / "meta.txt", "w") as f:
        f.write(f"{D} {M} {S}\n")
        f.write(" ".join(p.symbols) + "\n")
        f.write(" ".join(d.strftime("%Y%m%d") for d in p.days) + "\n")
    for k in "ohlcv":
        np.ascontiguousarray(getattr(p, k), dtype=np.float64).tofile(out_dir / f"{k}.bin")
    p.n_bars.astype(np.int32).tofile(out_dir / "n_bars.bin")


if __name__ == "__main__":
    p = build_panel()
    save(p)
    export(p)
    print(p.c.shape, p.days[0].date(), p.days[-1].date(), np.bincount(p.n_bars)[[360, 375]])
