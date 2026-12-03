"""E10: where does the selected book's score-free gross return come from?

E4's symbol shuffle gave the selected book (last30, k_in 3, k_out 5, limit entry) a null mean
gross Sharpe of ~0.75 with random scores, against ~0 for the market-order ensemble. Candidate:
the entry rule. A buy limit 5 bps under the 15:19 close fills only after a dip, a sell limit only
after a rise; unfilled orders go to market 30 bars later (the next morning). So the book is net
long after the market falls into the close and net short after it rises: a market-timing bet
that the random scores do not remove.

Same random scores (within-day permutations across the 12 banks, as E4) under these entries:
  limit5/mkt   frozen: 5 bps inside, market after 30 bars
  ..., through Xbp  frozen, but a fill needs the bar to trade X bps beyond the limit (queue proxy)
  market       market order at the next bar
  limit5/cancel 5 bps inside, cancelled after 30 bars
  limit0/mkt   limit at the decision close, market after 30 bars
and the actual last30 score under the same entries. For each: gross Sharpe (design / OOS), net
exposure at the close, its correlation with the NIFTYBANK move from the decision bar to the
close, and the gross pnl after removing exposure x next-day NIFTYBANK return (HAC t).

    PYTHONPATH=src python scripts/paper/e10_limit_entry.py [--shuffles 100]
"""
import argparse
import dataclasses
import sys
import time

import numpy as np
import pandas as pd

sys.path[:0] = ["scripts/paper", "scripts"]
import classical_common as CC  # noqa: E402
from common import RUNS, hac_ols, md, sharpe, write_report  # noqa: E402
from edge_vs_cost import panel  # noqa: E402
from edge_vs_cost.classical import signals as sg  # noqa: E402
from edge_vs_cost.classical.evaluate import DESIGN_END  # noqa: E402
from edge_vs_cost.classical.portfolio import rank_book  # noqa: E402
from edge_vs_cost.engine import Engine  # noqa: E402

OUT = RUNS / "e10"
# name -> (order kwargs, trade-through bps required for a limit fill)
ENTRIES = {
    "limit5/mkt (frozen)": (CC.CD.LIMIT, 0),
    "limit5/mkt, through 2bp": (CC.CD.LIMIT, 2),
    "limit5/mkt, through 5bp": (CC.CD.LIMIT, 5),
    "market": ({}, 0),
    "limit5/cancel": (dict(CC.CD.LIMIT, on_expiry=0), 0),
    "limit0/mkt": (dict(CC.CD.LIMIT, limit_bps=0.0), 0),
}


def through(p, bps):
    """Panel whose limit fills need the bar to trade `bps` beyond the limit: lows raised and highs
    lowered by `bps`, never past the bar's open/close (a close through the limit still fills).
    The book has no stops, so the engine reads h/l only for limit fills."""
    if not bps:
        return p
    oc_lo, oc_hi = np.fmin(p.o, p.c), np.fmax(p.o, p.c)
    return dataclasses.replace(p, l=np.fmin(p.l * (1 + bps * 1e-4), oc_lo),
                               h=np.fmax(p.h * (1 - bps * 1e-4), oc_hi))


def index_moves(p):
    """NIFTYBANK log returns: decision bar -> close of day d, and close d -> close d+1 (bps)."""
    j = p.sym("NIFTYBANK")
    D = len(p.days)
    slots = sg.decision_slots(p)
    c_dec = p.c[np.arange(D), slots, j]
    c_cls = p.c[np.arange(D), p.n_bars - 1, j]
    late = 1e4 * np.log(c_cls / c_dec)
    nxt = np.full(D, np.nan)
    nxt[:-1] = 1e4 * np.log(c_cls[1:] / c_cls[:-1])
    return pd.Series(late, index=p.days), pd.Series(nxt, index=p.days)


def describe(res, late, nxt, first):
    d = res.daily[res.daily.index >= first]
    pnl, expo = d["pnl"], d["net_expo"]
    des, oos = pnl[pnl.index <= DESIGN_END], pnl[pnl.index > DESIGN_END]
    # pnl of day d+1 earns exposure at close d times the index move close d -> d+1
    timing = (expo * nxt.reindex(expo.index)).shift(1)
    resid = (pnl - timing).dropna()
    h = hac_ols(pnl.reindex(timing.dropna().index), timing.dropna().to_frame("timing"))
    return dict(sr_design=sharpe(des), sr_oos=sharpe(oos), bps_day=pnl.mean(),
                mean_abs_net_expo=expo.abs().mean(),
                corr_expo_late_move=expo.corr(late.reindex(expo.index)),
                timing_bps_day=timing.mean(), timing_beta=h.loc["timing", "coef"],
                ex_timing_sr_design=sharpe(resid[resid.index <= DESIGN_END]),
                ex_timing_sr_oos=sharpe(resid[resid.index > DESIGN_END]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shuffles", type=int, default=100)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    p = panel.load()
    cols = [p.sym(s) for s in panel.BANKS]
    first = p.days[CC.CD.START]
    engines = {b: Engine(through(p, b)) for b in sorted({t for _, t in ENTRIES.values()})}
    slots = sg.decision_slots(p)
    score = CC.CD.build_scores(p, cols)["last30"]
    late, nxt = index_moves(p)

    def runs(sc):
        for name, (kw, b) in ENTRIES.items():
            book = rank_book(sc, cols, slots, 3, 5, order_kw=kw, start=CC.CD.START)
            yield name, engines[b].run(book, CC.GROSS)

    rows = []
    for name, r in runs(score):
        rows.append(dict(score="actual last30", entry=name, **describe(r, late, nxt, first)))
    rng = np.random.default_rng(7)
    D = len(p.days)
    null = []
    t0 = time.time()
    for i in range(args.shuffles):
        perms = np.array([rng.permutation(cols) for _ in range(D)])
        sc = score.copy()
        sc[:, cols] = np.take_along_axis(score, perms, axis=1)
        for name, r in runs(sc):
            null.append(dict(shuffle=i, entry=name, **describe(r, late, nxt, first)))
        if i % 20 == 0:
            print(f"shuffle {i} ({time.time() - t0:.0f}s)", flush=True)
    null = pd.DataFrame(null)
    null.to_csv(OUT / "shuffle_runs.csv", index=False)
    nm = null.drop(columns="shuffle").groupby("entry", sort=False).mean().reset_index()
    nm.insert(0, "score", f"random (mean of {args.shuffles})")
    tab = pd.concat([pd.DataFrame(rows), nm], ignore_index=True)
    tab.to_csv(OUT / "entry_decomposition.csv", index=False)
    sd = null.groupby("entry", sort=False)[["sr_oos", "ex_timing_sr_oos"]].std()
    lines = ["# E10: the selected book's score-free return (entry rule)", "",
             "k_in 3 / k_out 5 book, decision 15:19, gross (no costs). Random = within-day "
             "permutation of last30 across the 12 banks, as in E4. timing = net exposure at "
             "close d x NIFTYBANK close d -> d+1, credited to day d+1; ex_timing = pnl minus "
             "timing.", "",
             md(tab, index=False, fmt="{:.3f}"), "",
             "Spread of the random runs (sd of OOS Sharpe):", "", md(sd, fmt="{:.3f}"), ""]
    write_report("e10", lines)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
