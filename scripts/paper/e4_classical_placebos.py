"""E4: placebos and the 2026-08-03 structural break for the frozen classical books.

  1. Decision-bar placebo: the same books with the decision moved earlier in the session
     (n_bars - 11 = 15:19 is the original; 15:04, 14:19, 13:19, 12:19 on 375-bar days). If the
     reversal is a closing-price mechanism, the edge should be concentrated at the late bar.
  2. Symbol-shuffle placebo: every day the scores are randomly permuted across the 12 banks
     (one permutation per day, shared by all score types). This keeps turnover, holding periods,
     costs and market exposure, and destroys only the stock-level information. N shuffles give a
     null distribution for the gross OOS Sharpe.
  3. Structural break: last30 IC and ensemble pnl before / after the 360-bar session
     (2026-08-03), where the decision bar moves from 15:19 to 15:04.

    PYTHONPATH=src python scripts/paper/e4_classical_placebos.py [--shuffles 200]
"""
import argparse
import sys
import time

import numpy as np
import pandas as pd

sys.path[:0] = ["scripts/paper", "scripts"]
import classical_common as CC  # noqa: E402
from common import RUNS, md, nw_tstat, sharpe, write_report  # noqa: E402
from edge_vs_cost import panel  # noqa: E402
from edge_vs_cost.classical.evaluate import DESIGN_END  # noqa: E402
from edge_vs_cost.engine import Engine  # noqa: E402

OUT = RUNS / "e4"
OFFSETS = {"15:19 (orig)": 11, "15:04": 26, "14:19": 71, "13:19": 131, "12:19": 191}
BREAK = pd.Timestamp("2026-08-03")


def flat(df: pd.DataFrame) -> pd.DataFrame:
    df.columns = [" ".join(c) for c in df.columns]
    return df


def summarize(pnl: pd.Series) -> dict:
    d, o = pnl[pnl.index <= DESIGN_END], pnl[pnl.index > DESIGN_END]
    return {"sr_design": sharpe(d), "sr_oos": sharpe(o), "bps_day_oos": o.mean()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shuffles", type=int, default=200)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    p = panel.load()
    cols = [p.sym(s) for s in panel.BANKS]
    first = p.days[CC.CD.START]
    eng = Engine(p)
    lines = ["# E4: classical placebos and structural break", "",
             f"Frozen books (selected = {CC.SELECTED}; ensemble = 36 configs). Trading days "
             f"{first.date()} .. {p.days[-1].date()}; design <= {DESIGN_END}.", ""]

    # 1. decision-bar placebo
    rows = []
    for name, off in OFFSETS.items():
        sel, ens = CC.books(p, cols, offset=off)
        for cname, cst in [("gross", CC.GROSS), ("net", CC.ALLIN65)]:
            for b, v in CC.run(eng, sel, ens, cst, first).items():
                rows.append(dict(decision=name, book=b, costs=cname, **summarize(v)))
        ic = CC.last30_ic(p, cols, off)
        ic = ic[ic.index >= first]
        mu, _, t = nw_tstat(ic.dropna())
        rows.append(dict(decision=name, book="last30 IC", costs="-", sr_design=np.nan,
                         sr_oos=np.nan, bps_day_oos=np.nan, ic=mu, ic_t=t))
        print(name, "done", flush=True)
    dec = pd.DataFrame(rows)
    dec.to_csv(OUT / "decision_bar.csv", index=False)
    lines += ["## 1. Decision-bar placebo", "",
              "Clock times are for 375-bar days; on 360-bar days every bar is 15 minutes earlier.",
              "",
              md(flat(dec[dec.book != "last30 IC"].pivot_table(
                  index="decision", columns=["book", "costs"], values=["sr_design", "sr_oos"],
                  sort=False)), fmt="{:.2f}"),
              "", "Daily cross-sectional IC of -last30 vs next-day residual return (NW t):", "",
              md(dec[dec.book == "last30 IC"][["decision", "ic", "ic_t"]], index=False), ""]

    # 2. symbol-shuffle placebo
    rng = np.random.default_rng(7)
    D, S = len(p.days), p.c.shape[2]
    actual = {k: summarize(v) for k, v in CC.run_both(p, cols, first).items()}
    null = []
    t0 = time.time()
    for i in range(args.shuffles):
        perms = np.array([rng.permutation(cols) for _ in range(D)])

        def shuffle(sc, perms=perms):
            out = sc.copy()
            out[:, cols] = np.take_along_axis(sc, perms, axis=1)
            return out
        sel, ens = CC.books(p, cols, transform=shuffle)
        r = CC.run(eng, sel, ens, CC.GROSS, first)
        null.append({b: summarize(v)["sr_oos"] for b, v in r.items()}
                    | {f"{b}_design": summarize(v)["sr_design"] for b, v in r.items()})
        if i % 20 == 0:
            print(f"shuffle {i} ({time.time() - t0:.0f}s)", flush=True)
    null = pd.DataFrame(null)
    null.to_csv(OUT / "shuffle_null.csv", index=False)
    srows = []
    for b in ["selected", "ensemble"]:
        for per, col, key in [("design", f"{b}_design", "sr_design"), ("OOS", b, "sr_oos")]:
            a = actual[(b, "gross")][key]
            srows.append(dict(book=b, period=per, actual_gross_sr=a, null_mean=null[col].mean(),
                              null_sd=null[col].std(), null_p95=null[col].quantile(0.95),
                              p_value=(1 + (null[col] >= a).sum()) / (1 + len(null))))
    lines += ["## 2. Symbol-shuffle placebo (gross Sharpe)", "",
              f"{len(null)} within-day permutations of the scores across the 12 banks.", "",
              md(pd.DataFrame(srows), index=False, fmt="{:.3f}"), ""]

    # 3. structural break
    both = CC.run_both(p, cols, first)
    ic = CC.last30_ic(p, cols)
    brows = []
    windows = {"OOS before break (2024-07-01 .. 2026-07-31)": (pd.Timestamp("2024-07-01"), BREAK),
               "last 3 m before break (2026-05-01 .. 07-31)": (pd.Timestamp("2026-05-01"), BREAK),
               "after break (2026-08-03 ..)": (BREAK, pd.Timestamp("2100-01-01")),
               "paper's last 3 m (2026-07-06 ..)": (pd.Timestamp("2026-07-06"),
                                                    pd.Timestamp("2100-01-01")),
               "2026-07-06 .. 07-31 (pre-break part)": (pd.Timestamp("2026-07-06"), BREAK)}
    for wname, (a, b) in windows.items():
        m = lambda s: s[(s.index >= a) & (s.index < b)]  # noqa: E731
        icw = m(ic).dropna()
        mu, se, t = nw_tstat(icw)
        r = dict(window=wname, days=len(icw), ic=mu, ic_t=t)
        for key in [("ensemble", "gross"), ("ensemble", "net"), ("selected", "gross")]:
            x = m(both[key])
            mu_p, se_p, t_p = nw_tstat(x)
            r[f"{key[0]}_{key[1]}_bps_day"] = mu_p
            r[f"{key[0]}_{key[1]}_t"] = t_p
        brows.append(r)
    brk = pd.DataFrame(brows)
    brk.to_csv(OUT / "break.csv", index=False)
    lines += ["## 3. Structural break at 2026-08-03 (decision bar 15:19 -> 15:04)", "",
              md(brk, index=False, fmt="{:.2f}"), "",
              "A 15:04 decision before the break (row '15:04' in section 1) separates a clock-time "
              "effect from a closing-session change."]
    write_report("e4", lines)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
