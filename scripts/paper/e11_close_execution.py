"""E11: the frozen books executed at NSE's official close instead of at the decision bar.

From 2026-08-03 the cash close is a closing-auction price (CAS 15:15-15:35), and E7 showed it now
differs from the last 1-minute bar by ~25 bps (7 bps before). Re-marking alone cannot move total
pnl (pnl is fixed by the fill prices), so the question is execution: does the book survive if the
day's trades are done in the closing auction?

Same targets as the frozen books (decision at n_bars - 11, scores and rank rule unchanged). Each
day's target weights w_d are held from one execution price to the next; three prices:
  decision bar   close of the decision bar (~ the engine's next-bar market fill)
  last bar       close of the session's last 1-minute bar
  official close NSE bhavcopy ClsPric (data/raw/nse_cm_bhav, scripts/paper/fetch_cm_bhav.py)
Cost 3.25 bps per side on every unit traded (6.5 bps round trip); futures carry is left out (the
books are dollar-neutral, so it nets to ~0). The selected book is rebuilt with market orders here
(a limit fill has no meaning at an auction price; see E10 for the limit fill).

Before 2026-08-03 the official close is the 15:00-15:30 VWAP, which overlaps the 15:19 decision:
that row is shown for comparison only and is not an executable price. From 2026-08-03 the
auction price is executable for a decision taken at 15:04.

    PYTHONPATH=src python scripts/paper/e11_close_execution.py
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path[:0] = ["scripts/paper", "scripts"]
import classical_common as CC  # noqa: E402
from common import RUNS, md, nw_tstat, sharpe, write_report  # noqa: E402
from edge_vs_cost import panel  # noqa: E402
from edge_vs_cost.classical import signals as sg  # noqa: E402
from edge_vs_cost.classical.evaluate import DESIGN_END  # noqa: E402
from edge_vs_cost.classical.portfolio import rank_book  # noqa: E402
from edge_vs_cost.engine import Engine  # noqa: E402

OUT = RUNS / "e11"
SRC = Path("data/raw/nse_cm_bhav")
BREAK = pd.Timestamp("2026-08-03")
SIDE_COST = 3.25e-4


def weights(book: pd.DataFrame, D: int, S: int) -> np.ndarray:
    """Target weight held after day d's decision, (D, S)."""
    w = np.full((D, S), np.nan)
    w[book.day.to_numpy(), book.sym.to_numpy()] = book.target.to_numpy()
    return pd.DataFrame(w).ffill().fillna(0.0).to_numpy()


def book_pnl(w: np.ndarray, r_next: np.ndarray, days) -> pd.DataFrame:
    """Daily gross / cost (bps) of holding w_d over r_next[d] (return from d's execution to d+1's).
    Credited to day d+1, the day the holding period ends."""
    gross = np.nansum(w * r_next, axis=1)
    turn = np.abs(np.diff(w, axis=0, prepend=0.0)).sum(axis=1)
    df = pd.DataFrame({"gross": 1e4 * gross, "cost": 1e4 * SIDE_COST * turn}, index=days)
    df["gross"] = df["gross"].shift(1)
    return df


def official(p, cols):
    """(D, S) official closes aligned to the panel, with the panel's back-adjustment applied
    (ratio of panel last-bar close to official close, median per symbol-month, split at
    any >10% jump in the ratio, i.e. a split or bonus)."""
    b = pd.concat([pd.read_parquet(f) for f in sorted(SRC.glob("*.parquet"))])
    b["date"] = pd.to_datetime(b.TradDt)
    px = b.pivot_table(index="date", columns="TckrSymb", values="ClsPric")
    out = np.full(p.c.shape[::2], np.nan)
    last = p.c[np.arange(len(p.days)), p.n_bars - 1]
    for j in cols:
        s = p.symbols[j]
        if s not in px:
            continue
        o = px[s].reindex(p.days).to_numpy()
        ratio = pd.Series(last[:, j] / o, index=p.days)
        # a split/bonus moves the factor mid-month: start a new segment at any >10% jump
        jump = np.log(ratio).diff().abs().gt(0.1).cumsum()
        adj = ratio.groupby([jump, p.days.to_period("M")]).transform("median").to_numpy()
        out[:, j] = o * adj
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    p = panel.load()
    cols = [p.sym(s) for s in panel.BANKS]
    D, S = len(p.days), p.c.shape[2]
    slots = sg.decision_slots(p)
    scores = CC.CD.build_scores(p, cols)
    sel = rank_book(scores["last30"], cols, slots, 3, 5, start=CC.CD.START)
    ens = [rank_book(sc, cols, slots, k, k + extra, start=CC.CD.START)
           for sc in scores.values() for k in (2, 3, 4) for extra in (0, 2, 4)]

    px = {"decision bar": p.c[np.arange(D), slots],
          "last bar": p.c[np.arange(D), p.n_bars - 1],
          "official close": official(p, cols)}
    have = np.isfinite(px["official close"][:, cols]).all(axis=1)
    rets = {}
    for k, v in px.items():
        r = np.full((D, S), np.nan)
        r[:-1] = v[1:] / v[:-1] - 1
        rets[k] = r

    first = max(p.days[CC.CD.START], p.days[have][0] + pd.Timedelta(days=1))
    windows = {"OOS before break (to 2026-07-31)": (first, BREAK - pd.Timedelta(days=1)),
               "after break (2026-08-03 ..)": (BREAK, p.days[-1])}
    mask = pd.Series(have, index=p.days)
    rows, daily = [], {}
    for bname, books in [("selected (market)", [sel]), ("ensemble", ens)]:
        ws = [weights(b, D, S) for b in books]
        for pname, r in rets.items():
            parts = [book_pnl(w, r, p.days) for w in ws]
            g = sum(x.gross for x in parts) / len(parts)
            c = sum(x.cost for x in parts) / len(parts)
            daily[(bname, pname)] = g - c
            for wname, (a, z) in windows.items():
                m = (g.index >= a) & (g.index <= z) & mask.shift(1, fill_value=False).to_numpy() \
                    & mask.to_numpy()
                gg, nn = g[m].dropna(), (g - c)[m].dropna()
                mu, _, t = nw_tstat(nn)
                rows.append(dict(book=bname, price=pname, window=wname, days=len(nn),
                                 gross_bps=gg.mean(), cost_bps=c[m].mean(), net_bps=mu, net_t=t,
                                 net_sr=sharpe(nn)))
    tab = pd.DataFrame(rows)
    tab.to_csv(OUT / "execution.csv", index=False)
    pd.DataFrame({f"{b} | {q}": v for (b, q), v in daily.items()}).to_csv(OUT / "daily_net.csv")

    # check: the decision-bar version should track the engine (market entry, 6.5 bps, no carry)
    eng = Engine(p)
    er = eng.run_many([sel], CC.Costs(3.25, 3.25, 0))[0].pnl
    ours = daily[("selected (market)", "decision bar")]
    m = (er.index >= first) & (er.index > DESIGN_END)
    chk = (f"Check vs the engine (selected, market entry, 6.5 bps, no carry), {DESIGN_END} .. end: "
           f"engine {er[m].mean():.2f} bps/day, decision-bar approximation {ours[m].mean():.2f}; "
           f"daily correlation {er[m].corr(ours[m]):.3f}.")
    lines = ["# E11: execution at the official close (closing auction from 2026-08-03)", "",
             f"Official closes for {int(have.sum())} panel sessions ({p.days[have][0].date()} .. "
             f"{p.days[have][-1].date()}). Net = gross - 6.5 bps per unit round trip; bps of "
             "capital per day.", "", md(tab, index=False, fmt="{:.2f}"), "", chk, "",
             "Before the break the official close is a 15:00-15:30 VWAP that overlaps the decision "
             "bar, so its row is not an executable price."]
    write_report("e11", lines)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
