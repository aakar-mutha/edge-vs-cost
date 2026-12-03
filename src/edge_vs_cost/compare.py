"""Run an external decision log (e.g. the Jev/Kev System-1 model) through the same engine and costs.

Decision log: CSV/parquet with one row per decision
    timestamp   IST wall-clock time the decision was made (tz-aware or naive IST)
    symbol      one of the panel symbols (e.g. HDFCBANK)
    and either
    target      signed weight of base capital to hold from now on (0 = flat), or
    p_up        model probability that the price goes up over its horizon
    optional:
    hold_min    exit after this many minutes (engine `max_hold`)
    stop_bps / take_bps   protective exits, same semantics as the classical books

Timing rule (no look-ahead): sub-minute stamps are rounded up to the next minute, the decision
is attached to the last bar that had fully closed by then, and the engine fills it at the next
bar's open. A decision at 10:00:00 is attached to the 09:59 bar and fills at the 10:00 open; a
decision at 10:00:30 is attached to the 10:00 bar and fills at the 10:01 open.
"""
import numpy as np
import pandas as pd

from edge_vs_cost.panel import Panel

SESSION_OPEN_MIN = 9 * 60 + 15


def decisions_to_orders(dec: pd.DataFrame, p: Panel, weight: float = 0.1,
                        margin: float = 0.0) -> pd.DataFrame:
    """Map a decision log onto engine orders.

    `p_up` rows become target = +/-weight when |p_up - 0.5| > margin, else flat.
    Decisions outside the panel's sessions or before the first closed bar are dropped.
    """
    d = dec.copy()
    def ist(x):                                             # naive stamps are taken as IST
        t = pd.Timestamp(x)
        return t.tz_convert("Asia/Kolkata").tz_localize(None) if t.tz is not None else t
    ts = pd.to_datetime(d["timestamp"].map(ist))
    ts = ts.dt.ceil("min")                                # sub-minute stamps -> next minute
    day = ts.dt.normalize()
    slot = ((ts - day).dt.total_seconds() // 60 - SESSION_OPEN_MIN).astype(int) - 1
    di = pd.Series(np.arange(len(p.days)), index=p.days)
    d["day"] = day.map(di)
    d["slot"] = slot
    d["sym"] = d["symbol"].map({s: i for i, s in enumerate(p.symbols)})
    if "target" not in d:
        edge = d["p_up"] - 0.5
        d["target"] = np.where(edge.abs() > margin, np.sign(edge) * weight, 0.0)
    if "hold_min" in d:
        d["max_hold"] = d["hold_min"].fillna(0).astype(int)
    ok = d["day"].notna() & d["sym"].notna() & (d["slot"] >= 0)
    ok &= d["slot"] < p.n_bars[d["day"].fillna(0).astype(int)] - 1
    dropped = int((~ok).sum())
    if dropped:
        print(f"decisions_to_orders: dropped {dropped} of {len(d)} rows (outside sessions/universe)")
    d = d[ok].astype({"day": int, "sym": int})
    keep = ["day", "slot", "sym", "target"] + [c for c in ["max_hold", "stop_bps", "take_bps"]
                                                 if c in d]
    return d[keep].sort_values(["day", "slot"], kind="stable").reset_index(drop=True)
