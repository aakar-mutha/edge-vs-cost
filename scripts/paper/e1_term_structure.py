"""E1: the edge-to-cost term structure, computed one way at every horizon.

Horizons: 1, 5, 15, 30, 60 minutes, midday-to-close, and 1, 2, 3, 5 days. Same 12-bank panel,
same two fixed-sign signals, same statistics everywhere:

  rev_h   : minus the return over a lookback equal to the horizon (pure short-term reversal)
  rev_30m : minus the last-30-minute return at the decision bar (the classical book's signal)

Decision bars and returns
  * intraday h: decisions every h bars (non-overlapping forwards), entry at open[t+1], exit at
    close[t+h], same session only;
  * midday -> close: decision at 12:15 (slot 180), lookback = since the open, exit at the close;
  * daily h: decision at the classical bar (n_bars - 11), entry at open[t+1], exit at the same
    fill bar h sessions later; decisions every h sessions.
Return versions: raw, and residual to NIFTYBANK with a rolling 60-day beta (lagged one day).

Statistics per (horizon, signal, version)
  * IC: Spearman rank IC per decision time across the 12 banks (cross-sectional), and pooled
    time-series Spearman per stock (averaged); Newey-West t on the per-period IC series;
  * mean |move| (bps): mean absolute forward return;
  * TS gross edge: trade sign(signal) on the top 10% |signal| of each stock (full-sample quantile;
    descriptive), mean side * forward return in bps per round trip;
  * XS gross edge: long the top 3 / short the bottom 3 of 12 at every decision, per-leg return
    relative to the cross-sectional mean, bps per leg round trip (full rebalance, worst case);
  * edge / cost with cost = 6.5 bps per round trip. Futures carry (1.8 bps/day on longs) is not
    included: it nets out in the dollar-neutral XS book and is noted for the TS rows.

    PYTHONPATH=src python scripts/paper/e1_term_structure.py
Writes runs/paper/e1/{table.csv, report.md, term_structure.png}.
"""
import sys

import numpy as np
import pandas as pd
from scipy.stats import rankdata

sys.path.insert(0, "scripts/paper")
from common import RUNS, md, nw_tstat, write_report  # noqa: E402
from edge_vs_cost import panel  # noqa: E402

COST = 6.5
Q = 0.10
K_XS = 3
OUT = RUNS / "e1"
INTRA = [1, 5, 15, 30, 60]
DAILY = [1, 2, 3, 5]
RECENT = pd.Timestamp("2025-01-01")


def betas(p, cols, nb):
    """Rolling 60-session beta of each bank on NIFTYBANK (close-to-close), lagged one day."""
    D = len(p.days)
    close = np.log(p.c[np.arange(D), p.n_bars - 1])
    r = pd.DataFrame(np.diff(close, axis=0, prepend=np.nan))
    m = r[nb]
    cov = r.rolling(60).cov(m)
    var = m.rolling(60).var()
    b = cov.div(var, axis=0).shift(1)
    return b.to_numpy()[:, cols]


def cases(p, cols, nb, beta):
    """Yield (label, minutes, days(P,), signals{name: (P,S)}, fwd_raw (P,S), fwd_idx (P,), beta (P,S))."""
    D = len(p.days)
    lc, lo = np.log(p.c), np.log(p.o)
    n = p.n_bars
    for h in INTRA:
        L = h
        dd, sig_h, sig30, fw, fi, bt = [], [], [], [], [], []
        for d in range(D):
            ts = np.arange(max(L, 30), n[d] - h, h)
            if len(ts) == 0:
                continue
            fwd = lc[d, ts + h] - lo[d, ts + 1]
            dd += [p.days[d]] * len(ts)
            sig_h.append(-(lc[d, ts] - lc[d, ts - L])[:, cols])
            sig30.append(-(lc[d, ts] - lc[d, ts - 30])[:, cols])
            fw.append(fwd[:, cols])
            fi.append(fwd[:, nb])
            bt.append(np.repeat(beta[d][None], len(ts), axis=0))
        yield (f"{h} min", h, pd.DatetimeIndex(dd),
               {"rev_h": np.vstack(sig_h), "rev_30m": np.vstack(sig30)},
               np.vstack(fw), np.concatenate(fi), np.vstack(bt))
    # midday -> close
    t = 180
    rows = np.arange(D)
    last = n - 1
    fwd = lc[rows, last] - lo[rows, t + 1]
    yield ("12:15 to close", int(np.median(n)) - 1 - t, p.days,
           {"rev_h": -(lc[:, t] - lo[:, 0])[:, cols], "rev_30m": -(lc[:, t] - lc[:, t - 30])[:, cols]},
           fwd[:, cols], fwd[:, nb], beta)
    # daily
    td = n - 11
    dec = lc[rows, td]
    fill = lo[rows, td + 1]
    for h in DAILY:
        ds = np.arange(h, D - h, h)
        fwd = fill[ds + h] - fill[ds]
        yield (f"{h} day", h * 375, p.days[ds],
               {"rev_h": -(dec[ds] - dec[ds - h])[:, cols],
                "rev_30m": -(dec[ds] - lc[ds, td[ds] - 30])[:, cols]},
               fwd[:, cols], fwd[:, nb], beta[ds])


def xs_ic(s, y):
    """Per-period Spearman across columns."""
    ok = np.isfinite(s) & np.isfinite(y)
    full = ok.all(axis=1)
    rs = np.apply_along_axis(rankdata, 1, s[full])
    ry = np.apply_along_axis(rankdata, 1, y[full])
    rs -= rs.mean(1, keepdims=True)
    ry -= ry.mean(1, keepdims=True)
    ic = (rs * ry).sum(1) / np.sqrt((rs ** 2).sum(1) * (ry ** 2).sum(1))
    out = np.full(len(s), np.nan)
    out[full] = ic
    return out


def ts_ic(s, y):
    v = []
    for j in range(s.shape[1]):
        ok = np.isfinite(s[:, j]) & np.isfinite(y[:, j])
        if ok.sum() > 50:
            v.append(np.corrcoef(rankdata(s[ok, j]), rankdata(y[ok, j]))[0, 1])
    return float(np.mean(v))


def ts_edge(s, y, mask=None):
    """Mean side * fwd (bps) on the top-Q |signal| per stock."""
    vals = []
    for j in range(s.shape[1]):
        ok = np.isfinite(s[:, j]) & np.isfinite(y[:, j]) & (s[:, j] != 0)
        cut = np.quantile(np.abs(s[ok, j]), 1 - Q)
        sel = ok & (np.abs(s[:, j]) >= cut)
        if mask is not None:
            sel &= mask
        vals.append(np.sign(s[sel, j]) * y[sel, j])
    return 1e4 * np.concatenate(vals).mean()


def xs_edge(s, y, mask=None):
    """Per-leg return of a top-K / bottom-K book relative to the cross-sectional mean (bps)."""
    ok = (np.isfinite(s) & np.isfinite(y)).all(axis=1)
    if mask is not None:
        ok &= mask
    s, y = s[ok], y[ok]
    order = np.argsort(-s, axis=1)
    rel = y - y.mean(1, keepdims=True)
    longs = np.take_along_axis(rel, order[:, :K_XS], 1)
    shorts = -np.take_along_axis(rel, order[:, -K_XS:], 1)
    return 1e4 * np.concatenate([longs, shorts], 1).mean()


def main():
    p = panel.load()
    cols = [p.sym(s) for s in panel.BANKS]
    nb = p.sym("NIFTYBANK")
    beta = betas(p, cols, nb)
    rows = []
    for label, minutes, days, sigs, fraw, fidx, bt in cases(p, cols, nb, beta):
        versions = {"raw": fraw, "resid": fraw - bt * fidx[:, None]}
        recent = days >= RECENT
        for sname, s in sigs.items():
            for vname, y in versions.items():
                ic = xs_ic(s, y)
                mu, se, t = nw_tstat(ic)
                ts_e, xs_e = ts_edge(s, y), xs_edge(s, y)
                rows.append(dict(
                    horizon=label, minutes=minutes, signal=sname, ret=vname,
                    n_periods=int(np.isfinite(ic).sum()),
                    ic_xs=mu, ic_xs_t=t, ic_ts=ts_ic(s, y),
                    abs_move_bps=1e4 * np.nanmean(np.abs(y)),
                    ts_edge_bps=ts_e, xs_edge_bps=xs_e,
                    ts_edge_recent=ts_edge(s, y, recent),
                    xs_edge_recent=xs_edge(s, y, recent),
                    ts_edge_over_cost=ts_e / COST, xs_edge_over_cost=xs_e / COST,
                    xs_edge_over_move=xs_e / (1e4 * np.nanmean(np.abs(y)))))
        print(label, "done", flush=True)
    tab = pd.DataFrame(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    tab.to_csv(OUT / "table.csv", index=False)
    plot(tab)

    show = ["horizon", "n_periods", "ic_xs", "ic_xs_t", "ic_ts", "abs_move_bps", "ts_edge_bps",
            "xs_edge_bps", "ts_edge_over_cost", "xs_edge_over_cost", "ts_edge_recent",
            "xs_edge_recent"]
    lines = ["# E1: edge-to-cost term structure", "",
             f"12 banks, {p.days[0].date()} .. {p.days[-1].date()} ({len(p.days)} sessions). "
             f"Cost {COST} bps per round trip (per leg for XS). TS = top {Q:.0%} |signal| per "
             f"stock; XS = top/bottom {K_XS} of 12, per-leg edge vs the cross-sectional mean. "
             f"'recent' = from {RECENT.date()}. Positive edge = reversal pays; negative = momentum "
             "would earn that amount (gross).", ""]
    for sname in ["rev_h", "rev_30m"]:
        for vname in ["raw", "resid"]:
            sub = tab[(tab.signal == sname) & (tab.ret == vname)][show]
            lines += [f"## Signal `{sname}`, {vname} returns", "", md(sub, index=False, fmt="{:.3f}"), ""]
    lines += ["![term structure](term_structure.png)"]
    write_report("e1", lines)
    print("\n".join(lines))


def plot(tab):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ink, muted, grid = "#0b0b0b", "#52514e", "#e4e3df"
    c1, c2 = "#2a78d6", "#eb6834"
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharey=True)
    for ax, sname, title in zip(axes, ["rev_h", "rev_30m"],
                                ["Reversal over a lookback = horizon", "Last-30-minute reversal"]):
        sub = tab[(tab.signal == sname) & (tab.ret == "resid")]
        x = np.arange(len(sub))
        for col, c, lab, mk in [("xs_edge_over_cost", c1, "Cross-sectional (per leg)", "o"),
                                ("ts_edge_over_cost", c2, "Time series (top 10%)", "s")]:
            ax.plot(x, sub[col], color=c, lw=2, marker=mk, ms=7,
                    markeredgecolor="white", markeredgewidth=1.5, label=lab)
        ax.axhline(1, color=ink, lw=1, ls="--")
        ax.axhline(0, color=muted, lw=0.8)
        ax.text(-0.2, 1.06, "break-even (6.5 bps)", ha="left", va="bottom",
                color=muted, fontsize=8)
        ax.set_xticks(x, sub.horizon, rotation=45, ha="right", fontsize=8, color=muted)
        ax.set_title(title, fontsize=10, color=ink, loc="left")
        ax.grid(axis="y", color=grid, lw=0.8)
        for s in ["top", "right"]:
            ax.spines[s].set_visible(False)
        for s in ["left", "bottom"]:
            ax.spines[s].set_color(grid)
        ax.tick_params(colors=muted, labelsize=8)
    axes[0].set_ylabel("gross edge / cost (reversal sign)", color=muted, fontsize=9)
    axes[0].legend(frameon=False, fontsize=8, loc="lower left")
    fig.suptitle("Gross edge per round trip over a 6.5 bps cost, NIFTYBANK-residual returns",
                 fontsize=11, color=ink, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(OUT / "term_structure.png", dpi=160, facecolor="#fcfcfb")


if __name__ == "__main__":
    main()
