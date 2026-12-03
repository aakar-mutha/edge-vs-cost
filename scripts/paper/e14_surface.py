"""E14: the frozen E5 cell (last30, k_in 3, k_out 5) against the whole k_in / k_out surface.

Freezing the rule before fetching the sector data removes stock-selection bias, not
parameter-selection bias: k_in 3 / k_out 5 was the best-design-Sharpe cell of a 156-config sweep on
bank data. E14 reports every cell of a k_in x k_out surface on the 36 unseen stocks, so the reader
sees a shape rather than one chosen cell, and the same surface on banks for reference.

Surface: k_in in {1,2,3,4}, k_out in {k_in..6} (18 cells; shorts never overlap longs), market entry
(the E5 primary) for all four scores of the bank sweep (last30, prior, rev_only, wf), plus limit5/mkt
for last30. Panels exactly as E5 / E13 (day-varying sectors, legacy bank panel). Nothing is chosen
on the output.

    PYTHONPATH=src python scripts/paper/e14_surface.py
"""
import sys
import time

import numpy as np
import pandas as pd
import yaml

sys.path[:0] = ["scripts/paper", "scripts"]
import classical_common as CC  # noqa: E402
from common import RUNS, md, nw_tstat, sharpe, write_report  # noqa: E402
from e5_sectors import CLEAN_SEC, LATEST_START, MIN_STOCKS, clean_sector  # noqa: E402
from edge_vs_cost import panel  # noqa: E402
from edge_vs_cost.classical import signals as sg  # noqa: E402
from edge_vs_cost.classical.evaluate import DESIGN_END  # noqa: E402
from edge_vs_cost.classical.portfolio import rank_book  # noqa: E402
from edge_vs_cost.config import CONFIGS, load_config  # noqa: E402
from edge_vs_cost.engine import ALLIN65, Engine  # noqa: E402

OUT = RUNS / "e14"
CELLS = [(ki, ko) for ki in (1, 2, 3, 4) for ko in range(ki, 7)]
FROZEN = (3, 5)


def specs():
    out = [("last30", "market", ki, ko) for ki, ko in CELLS]
    out += [("last30", "limit5/mkt", ki, ko) for ki, ko in CELLS]
    out += [(s, "market", ki, ko) for s in ("prior", "rev_only", "wf") for ki, ko in CELLS]
    return out


def stats(g: pd.Series, n: pd.Series) -> dict:
    gd, go, no = g[g.index <= DESIGN_END], g[g.index > DESIGN_END], n[n.index > DESIGN_END]
    cost = (go - no).mean()
    return dict(sr_gross_design=sharpe(gd), sr_gross_oos=sharpe(go), t_gross_oos=nw_tstat(go)[2],
                sr_net_oos=sharpe(no), net_bps_day_oos=no.mean(),
                breakeven_oos=6.5 * go.mean() / cost if cost > 0 else np.nan)


def universe(p, cols, tradable):
    slots = sg.decision_slots(p)
    first = p.days[CC.CD.START]
    scores = CC.CD.build_scores(p, list(cols))
    sp = specs()
    bks = [rank_book(scores[s], list(cols), slots, ki, ko, start=CC.CD.START, tradable=tradable,
                     order_kw=CC.CD.LIMIT if e != "market" else {}) for s, e, ki, ko in sp]
    eng = Engine(p)
    out = {}
    for cname, cst in [("gross", CC.GROSS), ("net", ALLIN65)]:
        for spec, r in zip(sp, eng.run_many(bks, cst)):
            out[(spec, cname)] = r.pnl[r.pnl.index >= first]
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    cfg = load_config()
    sec = yaml.safe_load((CONFIGS / "sectors.yaml").read_text())
    bhav = {k: v.get("bhav_close") for k, v in sec["symbols"].items()}
    res = {}
    t0 = time.time()
    pb = panel.build_panel()
    res["BANKS"] = universe(pb, [pb.sym(s) for s in panel.BANKS if s in pb.symbols], None)
    print(f"BANKS done ({time.time() - t0:.0f}s)", flush=True)
    for name, syms in sec["sectors"].items():
        cl, _ = clean_sector(syms, cfg, bhav)
        ok_syms = cl[(cl.status == "ok") & (pd.to_datetime(cl.first_day) <= LATEST_START)].symbol.tolist()
        if len(ok_syms) < MIN_STOCKS:
            print(name, "skipped", flush=True)
            continue
        p = panel.build_panel(ok_syms, CLEAN_SEC, min_symbols=MIN_STOCKS)
        cols = np.array([p.sym(s) for s in ok_syms])
        slots = sg.decision_slots(p)
        tradable = np.isfinite(p.c[np.arange(len(p.days)), slots])
        res[name] = universe(p, cols, tradable)
        print(f"{name} done ({time.time() - t0:.0f}s)", flush=True)

    sectors = [s for s in res if s != "BANKS"]
    res["NON-BANKS (EW)"] = {
        (spec, c): pd.concat([res[s][(spec, c)] for s in sectors], axis=1, join="inner").mean(1)
        for spec in specs() for c in ("gross", "net")}

    rows = []
    for u, d in res.items():
        for spec in specs():
            s, e, ki, ko = spec
            rows.append(dict(universe=u, score=s, entry=e, k_in=ki, k_out=ko,
                             **stats(d[(spec, "gross")], d[(spec, "net")])))
    tab = pd.DataFrame(rows)
    tab.to_csv(OUT / "surface.csv", index=False)

    lines = ["# E14: k_in / k_out surface around the frozen cell", "",
             "Every cell of k_in {1..4} x k_out {k_in..6}; market entry unless stated. OOS = after "
             f"{DESIGN_END} (as E5). Frozen E5 cell = k_in 3 / k_out 5. Break-even in bps per "
             "round trip; 6.5 bps all-in for net.", ""]

    def grid(u, score, entry, col):
        g = tab[(tab.universe == u) & (tab.score == score) & (tab.entry == entry)]
        return g.pivot(index="k_in", columns="k_out", values=col)

    for u in ["NON-BANKS (EW)", *sectors, "BANKS"]:
        for col, lab in [("sr_gross_oos", "OOS gross Sharpe"), ("breakeven_oos", "OOS break-even (bps)")]:
            lines += [f"## {u}: last30, market, {lab}", "",
                      md(grid(u, "last30", "market", col), fmt="{:.2f}"), ""]
    lines += ["## BANKS: last30, market, DESIGN gross Sharpe (the period the cell was chosen on)", "",
              md(grid("BANKS", "last30", "market", "sr_gross_design"), fmt="{:.2f}"), ""]

    summ = []
    for (u, s, e), g in tab.groupby(["universe", "score", "entry"], sort=False):
        fz = g[(g.k_in == FROZEN[0]) & (g.k_out == FROZEN[1])].iloc[0]
        summ.append(dict(universe=u, score=s, entry=e, cells=len(g),
                         share_gross_pos=(g.sr_gross_oos > 0).mean(),
                         median_sr_gross=g.sr_gross_oos.median(),
                         min_sr_gross=g.sr_gross_oos.min(), max_sr_gross=g.sr_gross_oos.max(),
                         frozen_sr_gross=fz.sr_gross_oos,
                         frozen_rank=int((g.sr_gross_oos > fz.sr_gross_oos).sum() + 1),
                         share_be_gt_6_5=(g.breakeven_oos > 6.5).mean(),
                         median_be=g.breakeven_oos.median(), max_be=g.breakeven_oos.max(),
                         frozen_be=fz.breakeven_oos,
                         frozen_rank_design=int((g.sr_gross_design > fz.sr_gross_design).sum() + 1)))
    summ = pd.DataFrame(summ)
    summ.to_csv(OUT / "summary.csv", index=False)
    lines += ["## Surface summary (18 cells each)", "",
              "frozen_rank: rank of the k 3/5 cell by OOS gross Sharpe (1 = best); "
              "frozen_rank_design: its rank by design-period gross Sharpe.", "",
              md(summ, index=False, fmt="{:.2f}"), ""]
    write_report("e14", lines)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
