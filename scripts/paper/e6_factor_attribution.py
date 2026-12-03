"""E6: factor attribution of the frozen classical books, OLS with Newey-West (HAC) errors.

Daily pnl (bps of capital) of the selected book and the 36-config ensemble, gross and net,
regressed on same-day factor returns (bps, close-to-close on day d, the day the overnight
position is held):

  NIFTYBANK, NIFTY50  : index returns;
  PSU_minus_private   : equal-weight PSU banks (SBIN, BANKBARODA, PNB, CANBK) minus the other 8;
  XS_reversal         : long the 6 banks with the lowest day d-1 close-to-close return, short the
                        6 highest (equal weight, dollar neutral) - a generic daily reversal factor
                        that the 15:19 last-30-minute signal should beat if it is something else.

The intercept is the daily alpha in bps; annualised alpha = 250 x const.

    PYTHONPATH=src python scripts/paper/e6_factor_attribution.py
"""
import sys

import numpy as np
import pandas as pd

sys.path[:0] = ["scripts/paper", "scripts"]
import classical_common as CC  # noqa: E402
from common import RUNS, hac_ols, md, write_report  # noqa: E402
from edge_vs_cost import panel  # noqa: E402
from edge_vs_cost.classical.evaluate import DESIGN_END  # noqa: E402

OUT = RUNS / "e6"
PSU = ["SBIN", "BANKBARODA", "PNB", "CANBK"]


def factors(p) -> pd.DataFrame:
    D = len(p.days)
    close = p.c[np.arange(D), p.n_bars - 1]                      # (D, S)
    r = pd.DataFrame(1e4 * np.diff(np.log(close), axis=0, prepend=np.nan),
                     index=p.days, columns=p.symbols)
    banks = r[panel.BANKS]
    priv = [b for b in panel.BANKS if b not in PSU]
    prev = banks.shift(1)
    rank = prev.rank(axis=1)
    long_, short_ = rank <= 6, rank >= 7
    rev = (banks.where(long_).mean(1) - banks.where(short_).mean(1)).where(prev.notna().all(1))
    return pd.DataFrame({"NIFTYBANK": r["NIFTYBANK"], "NIFTY50": r["NIFTY50"],
                         "PSU_minus_private": banks[PSU].mean(1) - banks[priv].mean(1),
                         "XS_reversal": rev})


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    p = panel.load()
    cols = [p.sym(s) for s in panel.BANKS]
    first = p.days[CC.CD.START]
    pnl = CC.run_both(p, cols, first)
    F = factors(p)
    rows, lines = [], ["# E6: factor attribution (OLS, Newey-West 5 lags)", "",
                       "Daily pnl in bps of capital on same-day close-to-close factor returns in "
                       "bps. const = daily alpha (bps).", ""]
    print("factor correlations:\n", F.corr().round(2), flush=True)
    for (book, cst), y in pnl.items():
        for per, mask in [("full", y.index >= first), ("OOS", y.index > DESIGN_END)]:
            yy = y[mask]
            X = F.reindex(yy.index)
            for spec, xc in [("market", ["NIFTYBANK"]),
                             ("all", ["NIFTYBANK", "NIFTY50", "PSU_minus_private", "XS_reversal"])]:
                res = hac_ols(yy.to_numpy(), X[xc], lags=5)
                row = dict(book=book, costs=cst, period=per, spec=spec, n=res.attrs["n"],
                           r2=res.attrs["r2"], raw_mean=yy.mean())
                for k in res.index:
                    row[f"{k}"] = res.loc[k, "coef"]
                    row[f"{k}_t"] = res.loc[k, "t"]
                rows.append(row)
    tab = pd.DataFrame(rows)
    tab.to_csv(OUT / "attribution.csv", index=False)
    for spec in ["market", "all"]:
        sub = tab[tab.spec == spec].drop(columns="spec").dropna(axis=1, how="all")
        lines += [f"## Spec: {spec}", "", md(sub, index=False, fmt="{:.3f}"), ""]
    lines += ["Factor correlations (full sample):", "", md(F.corr(), fmt="{:.2f}"), ""]
    write_report("e6", lines)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
