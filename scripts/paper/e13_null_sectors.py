"""E13: the E10 random-score audit on the 36 unseen non-bank stocks (E5 day-varying panels).

E10 measured, on the 12 banks only, that within-day random permutations of the last30 score earn
~0.75 gross Sharpe under the frozen limit5/mkt entry and ~0.1 under market entry. E13 repeats the
two-entry comparison on the IT, AUTO and PHARMA day-varying panels used by E5, with nothing
re-chosen: same score, same k_in 3 / k_out 5 book, same START, same design/OOS split. Scores are
permuted within each day across the stocks that are tradable and scored that day; held positions
in a missing stock are carried exactly as in E5. Non-banks (EW) averages the three sector books
day by day (shuffle i in each sector) on their common days, as in E5.

    PYTHONPATH=src python scripts/paper/e13_null_sectors.py [--shuffles 100]
"""
import argparse
import sys
import time

import numpy as np
import pandas as pd
import yaml

sys.path[:0] = ["scripts/paper", "scripts"]
import classical_common as CC  # noqa: E402
from common import RUNS, md, sharpe, write_report  # noqa: E402
from e5_sectors import CLEAN_SEC, LATEST_START, MIN_STOCKS, clean_sector  # noqa: E402
from edge_vs_cost import panel  # noqa: E402
from edge_vs_cost.classical import signals as sg  # noqa: E402
from edge_vs_cost.classical.evaluate import DESIGN_END  # noqa: E402
from edge_vs_cost.classical.portfolio import rank_book  # noqa: E402
from edge_vs_cost.config import CONFIGS, load_config  # noqa: E402
from edge_vs_cost.engine import Engine  # noqa: E402

OUT = RUNS / "e13"
ENTRIES = {"limit5/mkt (frozen)": CC.CD.LIMIT, "market": {}}


def stats(pnl: pd.Series) -> dict:
    d, o = pnl[pnl.index <= DESIGN_END], pnl[pnl.index > DESIGN_END]
    return dict(sr_design=sharpe(d), sr_oos=sharpe(o), bps_day_oos=o.mean())


def permute(score, cols, ok, rng):
    sc = score.copy()
    for d in range(score.shape[0]):
        idx = cols[ok[d]]
        if len(idx) > 1:
            sc[d, idx] = score[d, rng.permutation(idx)]
    return sc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shuffles", type=int, default=100)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    cfg = load_config()
    sec = yaml.safe_load((CONFIGS / "sectors.yaml").read_text())
    bhav = {k: v.get("bhav_close") for k, v in sec["symbols"].items()}
    rng = np.random.default_rng(13)
    actual, null = [], []
    daily = {}  # (sector, entry, shuffle or -1) -> gross pnl series
    for name, syms in sec["sectors"].items():
        cl, _ = clean_sector(syms, cfg, bhav)
        ok_syms = cl[(cl.status == "ok") & (pd.to_datetime(cl.first_day) <= LATEST_START)].symbol.tolist()
        if len(ok_syms) < MIN_STOCKS:
            print(name, "skipped", flush=True)
            continue
        p = panel.build_panel(ok_syms, CLEAN_SEC, min_symbols=MIN_STOCKS)
        cols = np.array([p.sym(s) for s in ok_syms])
        first = p.days[CC.CD.START]
        slots = sg.decision_slots(p)
        D = len(p.days)
        tradable = np.isfinite(p.c[np.arange(D), slots])
        score = CC.CD.build_scores(p, list(cols))["last30"]
        ok = np.isfinite(score[:, cols]) & tradable[:, cols]
        eng = Engine(p)

        def run(sc):
            bks = [rank_book(sc, list(cols), slots, 3, 5, order_kw=kw, start=CC.CD.START,
                             tradable=tradable) for kw in ENTRIES.values()]
            rr = eng.run_many(bks, CC.GROSS)
            return {e: r.daily["pnl"][r.daily.index >= first] for e, r in zip(ENTRIES, rr)}

        for e, pnl in run(score).items():
            daily[(name, e, -1)] = pnl
            actual.append(dict(sector=name, entry=e, **stats(pnl)))
        t0 = time.time()
        for i in range(args.shuffles):
            for e, pnl in run(permute(score, cols, ok, rng)).items():
                daily[(name, e, i)] = pnl
                null.append(dict(sector=name, entry=e, shuffle=i, **stats(pnl)))
            if i % 20 == 0:
                print(f"{name} shuffle {i} ({time.time() - t0:.0f}s)", flush=True)

    sectors = sorted({k[0] for k in daily})
    for e in ENTRIES:
        for i in [-1] + list(range(args.shuffles)):
            pn = pd.concat([daily[(s, e, i)] for s in sectors], axis=1, join="inner").mean(1)
            row = dict(sector="NON-BANKS (EW)", entry=e, **stats(pn))
            (actual if i < 0 else null).append(row if i < 0 else dict(row, shuffle=i))

    actual, null = pd.DataFrame(actual), pd.DataFrame(null)
    null.to_csv(OUT / "shuffle_runs.csv", index=False)
    g = null.groupby(["sector", "entry"], sort=False)
    summ = g[["sr_design", "sr_oos", "bps_day_oos"]].mean().add_prefix("null_mean_")
    summ["null_sd_sr_oos"] = g["sr_oos"].std()
    tab = actual.set_index(["sector", "entry"]).add_prefix("actual_").join(summ)
    tab["p_oos"] = [(1 + (null[(null.sector == s) & (null.entry == e)].sr_oos >= a).sum())
                    / (1 + args.shuffles) for (s, e), a in tab["actual_sr_oos"].items()]
    tab = tab.reset_index()
    tab.to_csv(OUT / "table.csv", index=False)
    lines = ["# E13: random-score audit on 36 unseen non-bank stocks (E5 day-varying panels)", "",
             f"last30, k_in 3 / k_out 5, decision bar as E5, gross (no costs). Null = {args.shuffles} "
             "within-day permutations of last30 across each day's tradable stocks. p_oos = share of "
             "null OOS Sharpes >= actual (with +1 correction).", "",
             md(tab, index=False, fmt="{:.3f}"), ""]
    write_report("e13", lines)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
