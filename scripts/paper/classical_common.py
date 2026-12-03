"""The frozen classical books (selected config + 36-config ensemble) on any panel / decision bar.

Frozen from runs/classical (scripts/classical_daily.py), nothing re-chosen:
  * selected: score last30, k_in 3, k_out 5, limit entry, no stop (best design Sharpe);
  * ensemble: every multi-day market-order config without a stop, equal capital
    (4 scores x k_in {2,3,4} x band {0,2,4} = 36 books).
"""
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, "scripts")
import classical_daily as CD  # noqa: E402
from edge_vs_cost.classical import signals as sg  # noqa: E402
from edge_vs_cost.classical.portfolio import rank_book  # noqa: E402
from edge_vs_cost.engine import ALLIN65, Costs, Engine  # noqa: E402

GROSS = Costs(0, 0, 0)
SELECTED = dict(score="last30", k_in=3, k_out=5, entry="limit", stop=False)


def books(p, cols, offset: int = sg.DECISION_OFFSET, transform=None, start: int = CD.START):
    """(selected_book, [ensemble_books]) with the decision bar at n_bars - offset.

    `transform(score) -> score` lets a placebo permute or replace the scores."""
    old = sg.DECISION_OFFSET
    sg.DECISION_OFFSET = offset
    try:
        slots = sg.decision_slots(p)
        scores = CD.build_scores(p, cols)
    finally:
        sg.DECISION_OFFSET = old
    if transform is not None:
        scores = {k: transform(v) for k, v in scores.items()}
    sel = rank_book(scores["last30"], cols, slots, 3, 5, order_kw=CD.LIMIT, start=start)
    ens = [rank_book(sc, cols, slots, k, k + extra, start=start)
           for sc in scores.values() for k in (2, 3, 4) for extra in (0, 2, 4)]
    return sel, ens


def run(eng, sel, ens, costs=ALLIN65, first=None) -> dict:
    """Daily pnl (bps of capital) of the selected book and the equal-capital ensemble."""
    rr = eng.run_many([sel] + ens, costs)
    out = {"selected": rr[0].pnl, "ensemble": pd.concat([r.pnl for r in rr[1:]], axis=1).mean(1)}
    if first is not None:
        out = {k: v[v.index >= first] for k, v in out.items()}
    return out


def run_both(p, cols, first=None, **kw) -> dict:
    """{(book, 'gross'|'net'): pnl} for one panel/decision bar."""
    eng = Engine(p)
    sel, ens = books(p, cols, **kw)
    out = {}
    for cname, cst in [("gross", GROSS), ("net", ALLIN65)]:
        for b, v in run(eng, sel, ens, cst, first).items():
            out[(b, cname)] = v
    return out


def last30_ic(p, cols, offset: int = sg.DECISION_OFFSET) -> pd.Series:
    """Daily cross-sectional Spearman IC of -last30 vs the next-day residual return."""
    old = sg.DECISION_OFFSET
    sg.DECISION_OFFSET = offset
    try:
        x = -sg.raw_signals(p)["r_last30"][:, cols]
        y = sg.forward_residual(p, cols, "next_day")[:, cols]
    finally:
        sg.DECISION_OFFSET = old
    ic = np.full(len(p.days), np.nan)
    for d in range(len(p.days)):
        ok = np.isfinite(x[d]) & np.isfinite(y[d])
        if ok.sum() >= 5:
            ic[d] = pd.Series(x[d, ok]).rank().corr(pd.Series(y[d, ok]).rank())
    return pd.Series(ic, index=p.days)
