"""Daily cross-sectional reversal books on the 12 banks, simulated minute by minute in the C++ engine.

Protocol (fixed before looking at the OOS numbers):
  * every configuration is run on the full panel; trading starts at day 250 (warm-up for the
    walk-forward composite) so all books cover the same days;
  * costs: ALLIN65 (6.5 bps round trip on every fill, limit orders included, plus futures
    carry) is the headline; FUTURES (4.7 bps, limit fills skip slippage) is a sensitivity;
  * the single "selected" config is the one with the best design-period (<= 2024-06-30) net
    Sharpe under ALLIN65; its OOS numbers are the headline;
  * the "ensemble" is the equal-capital average of every multi-day market-order config. It
    involves no selection at all, so its OOS is the cleanest estimate;
  * the deflated Sharpe uses every config tried here as the trial count.

Run:  make -C cpp && PYTHONPATH=src python scripts/classical_daily.py
Writes runs/classical/{grid.csv, daily_selected.csv, daily_ensemble.csv, report.md}.
"""
import itertools
import time
from pathlib import Path

import numpy as np
import pandas as pd

from edge_vs_cost import panel
from edge_vs_cost.classical import signals as sg
from edge_vs_cost.classical.evaluate import DESIGN_END, by_year, deflated_sharpe, split_stats
from edge_vs_cost.classical.portfolio import rank_book
from edge_vs_cost.engine import ALLIN65, FUTURES, Costs, Engine, stats

OUT = Path("runs/classical")
START = 250
LIMIT = dict(type=1, limit_bps=5.0, ttl=30, on_expiry=1)   # 5 bps inside, market after 30 min
STOP = dict(stop_bps=300.0)


def build_scores(p, cols):
    sig = sg.raw_signals(p)
    y = sg.forward_residual(p, cols, "next_day")
    no_ovn = {k: v for k, v in sg.PRIOR_SIGNS.items() if k != "ovn60"}
    return {
        "prior": sg.composite(sig, cols),
        "rev_only": sg.composite(sig, cols, no_ovn),
        "wf": sg.composite_walk_forward(sig, y, cols),
        "last30": -sg.xs_z(sig["r_last30"], cols),
    }


def grid(scores, cols, slots):
    books, meta = [], []
    for (name, sc), k_in, extra in itertools.product(scores.items(), [2, 3, 4], [0, 2, 4]):
        for entry, stop in itertools.product(["market", "limit"], [False, True]):
            kw = {**(LIMIT if entry == "limit" else {}), **(STOP if stop else {})}
            books.append(rank_book(sc, cols, slots, k_in, k_in + extra, order_kw=kw, start=START))
            meta.append(dict(score=name, mode="multi", k_in=k_in, k_out=k_in + extra,
                             entry=entry, stop=stop))
        if extra == 0:
            books.append(rank_book(sc, cols, slots, k_in, k_in, overnight_exit_slot=0, start=START))
            meta.append(dict(score=name, mode="overnight", k_in=k_in, k_out=k_in,
                             entry="market", stop=False))
    return books, meta


def md(df: pd.DataFrame) -> str:
    """Markdown table without the optional `tabulate` dependency."""
    df = df.reset_index()
    cell = lambda v: f"{v:.2f}" if isinstance(v, (float, np.floating)) else str(v)
    out = ["| " + " | ".join(map(str, df.columns)) + " |", "|" + "---|" * len(df.columns)]
    out += ["| " + " | ".join(cell(v) for v in row) + " |" for row in df.itertuples(index=False)]
    return "\n".join(out)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    p = panel.load()
    cols = [p.sym(s) for s in panel.BANKS if s in p.symbols]
    slots = sg.decision_slots(p)
    eng = Engine(p)
    first = p.days[START]

    books, meta = grid(build_scores(p, cols), cols, slots)
    t0 = time.time()
    runs = {c: eng.run_many(books, cst) for c, cst in
            [("gross", Costs(0, 0, 0)), ("allin65", ALLIN65), ("fut47", FUTURES)]}
    print(f"{len(books) * len(runs)} simulations in {time.time() - t0:.1f}s")

    rows = []
    for i, m in enumerate(meta):
        r = runs["allin65"][i]
        d = r.daily[r.daily.index >= first]
        rows.append({**m, **split_stats(d.pnl),
                     "sr_oos_gross": split_stats(runs["gross"][i].pnl, first)["sr_oos"],
                     "sr_oos_fut47": split_stats(runs["fut47"][i].pnl, first)["sr_oos"],
                     "turnover": d.turnover.mean(), "n_stops": r.counts["n_stops"],
                     "limit_fill_rate": r.counts["n_limit_fills"] /
                     max(1, r.counts["n_limit_fills"] + r.counts["n_limit_expired"])})
    g = pd.DataFrame(rows)
    g.to_csv(OUT / "grid.csv", index=False)

    # --- selected config: best design Sharpe (ALLIN65 costs)
    best = int(g.sr_design.idxmax())
    sel = runs["allin65"][best].pnl
    sel = sel[sel.index >= first]
    design_daily_srs = []
    for r in runs["allin65"]:
        x = r.pnl[(r.pnl.index >= first) & (r.pnl.index <= DESIGN_END)]
        design_daily_srs.append(x.mean() / x.std())
    dsr = deflated_sharpe(sel[sel.index <= DESIGN_END], np.array(design_daily_srs))

    # --- ensemble: every multi-day market-order config, equal capital, no selection
    ens_idx = [i for i, m in enumerate(meta) if m["mode"] == "multi" and m["entry"] == "market"
               and not m["stop"]]
    ens = {c: pd.concat([runs[c][i].pnl for i in ens_idx], axis=1).mean(axis=1) for c in runs}
    ens = {c: v[v.index >= first] for c, v in ens.items()}

    # --- cost sensitivity
    sens = {}
    for k in [0, 0.5, 1, 1.5, 2, 3]:
        cst = ALLIN65.scaled(k)
        rr = eng.run_many([books[best]] + [books[i] for i in ens_idx], cst)
        s_sel = rr[0].pnl[rr[0].pnl.index >= first]
        s_ens = pd.concat([r.pnl for r in rr[1:]], axis=1).mean(axis=1)
        s_ens = s_ens[s_ens.index >= first]
        sens[f"x{k}"] = {"selected_sr_oos": split_stats(s_sel)["sr_oos"],
                         "ensemble_sr_oos": split_stats(s_ens)["sr_oos"],
                         "ensemble_ret_oos": split_stats(s_ens)["ret_oos"]}
    sens = pd.DataFrame(sens).T

    # --- market exposure: correlation with the bank index
    nb = p.sym("NIFTYBANK")
    idx_ret = pd.Series(np.log(p.c[np.arange(len(p.days)), p.n_bars - 1, nb]),
                        index=p.days).diff() * 1e4
    corr = {"selected": sel.corr(idx_ret), "ensemble": ens["allin65"].corr(idx_ret)}

    pd.DataFrame({"pnl": sel}).to_csv(OUT / "daily_selected.csv")
    pd.DataFrame(ens).to_csv(OUT / "daily_ensemble.csv")

    fam = g.groupby(["mode", "entry", "stop"])[["sr_design", "sr_oos", "ret_oos", "turnover"]] \
        .median()
    by_score = g[g["mode"] == "multi"].groupby("score")[["sr_design", "sr_oos"]].median()
    oos_pos = (g.loc[g["mode"] == "multi", "sr_oos"] > 0).mean()

    lines = [
        "# Classical daily cross-sectional books: results",
        "",
        f"Trading days {first.date()} .. {p.days[-1].date()}; design <= {DESIGN_END}, OOS after.",
        f"{len(books)} configs x 3 cost models. ALLIN65 = 6.5 bps round trip on every fill + 1.8 bps/day "
        f"carry on longs (headline); FUT47 = 4.7 bps, limit fills skip slippage.",
        "",
        "## Selected config (best design Sharpe, ALLIN65 costs)",
        "",
        str(meta[best]),
        "",
        md(pd.DataFrame([g.loc[best, ["sr_design", "sr_oos", "ret_design", "ret_oos", "vol_oos",
                                      "dd_oos", "sr_oos_gross", "sr_oos_fut47", "turnover"]]])),
        "",
        f"Deflated Sharpe on the design period: SR {dsr['sr_ann']:.2f} vs. expected-max-of-"
        f"{dsr['n_trials']}-null {dsr['sr0_ann']:.2f} -> DSR = {dsr['dsr']:.3f}",
        "",
        "## Ensemble (all multi-day market configs, no selection)",
        "",
        md(pd.DataFrame({c: split_stats(v) for c, v in ens.items()}).T),
        "",
        "### Ensemble by year (ALLIN65)",
        "",
        md(by_year(ens["allin65"])),
        "",
        "### Selected by year (ALLIN65)",
        "",
        md(by_year(sel)),
        "",
        "## Cost sensitivity (ALLIN65 costs scaled; carry unchanged)",
        "",
        md(sens),
        "",
        f"Correlation of daily pnl with NIFTYBANK: selected {corr['selected']:.3f}, "
        f"ensemble {corr['ensemble']:.3f}",
        "",
        "## Robustness across the grid (medians)",
        "",
        md(fam),
        "",
        md(by_score),
        "",
        f"Share of multi-day configs with positive OOS net Sharpe: {oos_pos:.0%}",
    ]
    (OUT / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
