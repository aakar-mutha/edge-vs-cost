"""ctypes wrapper for the C++ execution engine (`cpp/engine.cpp`, built with `make -C cpp`).

    eng = Engine(panel)
    res = eng.run(orders, costs=FUTURES)            # orders: DataFrame, see ORDER_COLS
    res.daily                                        # per-day pnl / gross / cost / carry / turnover

Every alpha source (classical signals, LightGBM scores, a decision model's probabilities) is
turned into the same order schedule and executed by the same engine, so results compare like
for like.
"""
import ctypes as ct
import os
import sys
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import pandas as pd

from edge_vs_cost.config import ROOT

_LIB_NAMES = {"win32": ["evcengine.dll"],
              "darwin": ["libevcengine.dylib", "libevcengine.so"]}.get(sys.platform, ["libevcengine.so"])


def _find_lib() -> Path:
    """Engine shared library: $EVC_ENGINE_LIB if set, else the first one `make -C cpp` built."""
    override = os.environ.get("EVC_ENGINE_LIB")
    if override:
        return Path(override)
    build = ROOT / "cpp" / "build"
    for name in _LIB_NAMES:
        if (build / name).exists():
            return build / name
    return build / _LIB_NAMES[0]


DLL = _find_lib()


class _Panel(ct.Structure):
    _fields_ = [("D", ct.c_int32), ("M", ct.c_int32), ("S", ct.c_int32),
                ("o", ct.POINTER(ct.c_double)), ("h", ct.POINTER(ct.c_double)),
                ("l", ct.POINTER(ct.c_double)), ("c", ct.POINTER(ct.c_double)),
                ("n_bars", ct.POINTER(ct.c_int32)), ("cal_gap", ct.POINTER(ct.c_int32))]


ORDER_DTYPE = np.dtype([("day", "<i4"), ("slot", "<i4"), ("sym", "<i4"), ("_pad", "<i4"),
                        ("target", "<f8"), ("type", "<i4"), ("_pad2", "<i4"),
                        ("limit_bps", "<f8"), ("ttl", "<i4"), ("on_expiry", "<i4"),
                        ("stop_bps", "<f8"), ("take_bps", "<f8"), ("max_hold", "<i4"),
                        ("_pad3", "<i4")])
ORDER_COLS = ["day", "slot", "sym", "target", "type", "limit_bps", "ttl", "on_expiry",
              "stop_bps", "take_bps", "max_hold"]


class _Order(ct.Structure):
    _fields_ = [("day", ct.c_int32), ("slot", ct.c_int32), ("sym", ct.c_int32),
                ("target", ct.c_double), ("type", ct.c_int32), ("limit_bps", ct.c_double),
                ("ttl", ct.c_int32), ("on_expiry", ct.c_int32), ("stop_bps", ct.c_double),
                ("take_bps", ct.c_double), ("max_hold", ct.c_int32)]


assert ct.sizeof(_Order) == ORDER_DTYPE.itemsize, (ct.sizeof(_Order), ORDER_DTYPE.itemsize)


class _Costs(ct.Structure):
    _fields_ = [("buy_bps", ct.c_double), ("sell_bps", ct.c_double), ("slip_bps", ct.c_double),
                ("carry_bps_day", ct.c_double), ("intraday_only", ct.c_int32)]


_RES_ARRAYS = ["day_pnl", "day_gross", "day_cost", "day_carry", "day_turnover",
               "day_gross_expo", "day_net_expo"]
_RES_COUNTS = ["n_fills", "n_limit_fills", "n_limit_expired", "n_stops", "n_takes"]


class _Result(ct.Structure):
    _fields_ = [(k, ct.POINTER(ct.c_double)) for k in _RES_ARRAYS] + \
               [(k, ct.c_int32) for k in _RES_COUNTS]


@dataclass(frozen=True)
class Costs:
    """Per-side costs in bps of traded notional.

    CASH_MIS: NSE intraday cash, the 6.5 bps round trip used since M4 (statutory ~3.5-4 bps,
    rest slippage), flattened every session.
    FUTURES: NSE stock/index futures. STT 0.02% on the sell side, exchange ~0.0017% per side,
    stamp 0.002% on buys, GST/SEBI on top -> ~2.7 bps statutory round trip; plus 1 bps per
    side slippage for market orders. Carry ~6.5%/yr on the futures basis -> ~1.8 bps per
    calendar day paid by longs (earned by shorts). Overnight holds allowed.
    """
    buy_bps: float
    sell_bps: float
    slip_bps: float
    carry_bps_day: float = 0.0
    intraday_only: bool = False

    @property
    def round_trip_taker(self):
        return self.buy_bps + self.sell_bps + 2 * self.slip_bps

    def scaled(self, k: float) -> "Costs":
        return replace(self, buy_bps=self.buy_bps * k, sell_bps=self.sell_bps * k,
                       slip_bps=self.slip_bps * k)


CASH_MIS = Costs(buy_bps=0.6, sell_bps=3.1, slip_bps=1.4, intraday_only=True)      # 6.5 rt
FUTURES = Costs(buy_bps=0.35, sell_bps=2.35, slip_bps=1.0, carry_bps_day=1.8)       # 4.7 rt
FUTURES_FLAT65 = Costs(buy_bps=1.0, sell_bps=1.0, slip_bps=2.25, carry_bps_day=1.8)  # 6.5 rt
# project standard: 6.5 bps round trip on every fill, limit orders included, + futures carry
ALLIN65 = Costs(buy_bps=3.25, sell_bps=3.25, slip_bps=0.0, carry_bps_day=1.8)


@dataclass
class Result:
    daily: pd.DataFrame
    counts: dict

    @property
    def pnl(self) -> pd.Series:
        return self.daily["pnl"]


def _p(a, t):
    return a.ctypes.data_as(ct.POINTER(t))


class Engine:
    def __init__(self, panel, dll: Path = DLL):
        self.lib = ct.CDLL(str(dll))
        self.lib.evc_run.restype = ct.c_int
        self.lib.evc_run_many.restype = ct.c_int
        self.panel = panel
        self.days = panel.days
        D, M, S = panel.c.shape
        self._arrs = {k: np.ascontiguousarray(getattr(panel, k), dtype=np.float64)
                      for k in "ohlc"}
        self._nb = np.ascontiguousarray(panel.n_bars, dtype=np.int32)
        gap = np.ones(D, dtype=np.int32)
        gap[1:] = (panel.days[1:] - panel.days[:-1]).days
        self._gap = gap
        self._panel = _Panel(D, M, S, *(_p(self._arrs[k], ct.c_double) for k in "ohlc"),
                             _p(self._nb, ct.c_int32), _p(self._gap, ct.c_int32))

    @staticmethod
    def to_records(orders: pd.DataFrame) -> np.ndarray:
        o = orders.copy()
        defaults = dict(type=0, limit_bps=0.0, ttl=1, on_expiry=0, stop_bps=0.0, take_bps=0.0,
                        max_hold=0)
        for k, v in defaults.items():
            if k not in o:
                o[k] = v
        o = o.sort_values(["day", "slot"], kind="stable")
        rec = np.zeros(len(o), dtype=ORDER_DTYPE)
        for k in ORDER_COLS:
            rec[k] = o[k].to_numpy()
        return rec

    def _alloc(self):
        D = self.panel.c.shape[0]
        arrs = {k: np.zeros(D) for k in _RES_ARRAYS}
        res = _Result(*(_p(arrs[k], ct.c_double) for k in _RES_ARRAYS), *([0] * len(_RES_COUNTS)))
        return res, arrs

    def _wrap(self, res, arrs) -> Result:
        daily = pd.DataFrame({k.removeprefix("day_"): v for k, v in arrs.items()}, index=self.days)
        return Result(daily, {k: getattr(res, k) for k in _RES_COUNTS})

    def run(self, orders: pd.DataFrame, costs: Costs = FUTURES) -> Result:
        rec = self.to_records(orders)
        c = _Costs(costs.buy_bps, costs.sell_bps, costs.slip_bps, costs.carry_bps_day,
                   int(costs.intraday_only))
        res, arrs = self._alloc()
        rc = self.lib.evc_run(ct.byref(self._panel), rec.ctypes.data_as(ct.c_void_p),
                             ct.c_int32(len(rec)), ct.byref(c), ct.byref(res))
        assert rc == 0
        return self._wrap(res, arrs)

    def run_many(self, books: list[pd.DataFrame], costs: Costs = FUTURES,
                 threads: int = 0) -> list[Result]:
        recs = [self.to_records(b) for b in books]
        offsets = np.zeros(len(recs) + 1, dtype=np.int64)
        offsets[1:] = np.cumsum([len(r) for r in recs])
        allrec = np.concatenate(recs) if recs else np.zeros(0, ORDER_DTYPE)
        c = _Costs(costs.buy_bps, costs.sell_bps, costs.slip_bps, costs.carry_bps_day,
                   int(costs.intraday_only))
        outs = [self._alloc() for _ in recs]
        res_arr = (_Result * len(recs))(*[r for r, _ in outs])
        rc = self.lib.evc_run_many(ct.byref(self._panel), allrec.ctypes.data_as(ct.c_void_p),
                                  _p(offsets, ct.c_int64), ct.c_int32(len(recs)), ct.byref(c),
                                  res_arr, ct.c_int32(threads))
        assert rc == 0
        return [self._wrap(res_arr[i], outs[i][1]) for i in range(len(recs))]


def stats(daily_pnl_bps: pd.Series, periods: int = 250) -> dict:
    """Summary of a daily pnl series in bps of base capital."""
    x = daily_pnl_bps.astype(float)
    eq = x.cumsum()
    dd = (eq.cummax() - eq).max()
    sd = x.std()
    return {
        "total_bps": x.sum(), "bps_per_day": x.mean(), "ann_ret_pct": x.mean() * periods / 100,
        "ann_vol_pct": sd * np.sqrt(periods) / 100,
        "sharpe": x.mean() / sd * np.sqrt(periods) if sd > 0 else 0.0,
        "max_dd_pct": dd / 100, "hit_days": (x[x != 0] > 0).mean() if (x != 0).any() else 0.0,
    }
