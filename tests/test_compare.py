"""Timing of external decision logs: no decision may see a bar that had not closed."""
import numpy as np
import pandas as pd

from edge_vs_cost.compare import decisions_to_orders
from edge_vs_cost.panel import Panel


def tiny_panel():
    D, M = 2, 375
    a = np.full((D, M, 2), 100.0)
    days = pd.DatetimeIndex(["2026-01-05", "2026-01-06"])
    return Panel(days, ["A", "B"], a, a, a, a, a, np.array([375, 360], np.int32))


def test_timestamp_to_slot():
    p = tiny_panel()
    dec = pd.DataFrame({
        "timestamp": ["2026-01-05 10:00:00", "2026-01-05 10:00:30+05:30",
                      "2026-01-05 04:30:00+00:00", "2026-01-06 09:15:00", "2026-01-07 10:00"],
        "symbol": ["A", "B", "A", "A", "A"],
        "p_up": [0.7, 0.2, 0.55, 0.9, 0.9],
    })
    o = decisions_to_orders(dec, p, weight=0.5, margin=0.1)
    # 10:00:00 -> 09:59 bar (slot 44); 10:00:30 -> 10:00 bar (45); 10:00 IST via UTC -> 44
    # 09:15:00 has no closed bar yet; 2026-01-07 is not in the panel
    assert len(o) == 3
    # output is sorted by (day, slot), stable in log order
    assert o.slot.tolist() == [44, 44, 45]
    assert o.sym.tolist() == [0, 0, 1]
    assert o.target.tolist() == [0.5, 0.0, -0.5]


def test_late_decisions_dropped_on_short_sessions():
    p = tiny_panel()
    dec = pd.DataFrame({"timestamp": ["2026-01-06 15:14:00", "2026-01-06 15:15:00"],
                        "symbol": ["A", "A"], "target": [0.1, 0.0]})
    o = decisions_to_orders(dec, p)
    # 360-bar day: last bar is slot 359 (15:14); a decision must leave a bar to fill on
    assert o.slot.tolist() == [358]
