"""E7: reconcile the futures assumptions with the NSE F&O bhavcopy (bank stock futures).

Input: data/raw/nse_fo_bhav (scripts/paper/fetch_fo_bhav.py): weekly Wednesday + next-session
pairs, 2024-07-10 .. 2026-10-15, FUTSTK rows of the 12 banks, all expiries.

  1. Carry. Engine assumption: 1.8 bps per calendar day on long futures (~6.5% a year).
       * near-month basis, (F_near / S - 1) / calendar days to expiry, near contracts with >= 5
         days left; F = futures close, S = underlying close (the official cash close);
       * calendar spread, (F_next / F_near - 1) / days between expiries - free of any
         futures-vs-cash closing-time mismatch.
  2. Tracking: same-contract near-month futures close-to-close return vs the cash close-to-close
     return over the sampled consecutive sessions (mean difference, sd, correlation).
  3. Closing prices: the official cash close (bhavcopy) vs the last 1-minute bar close in the
     research panel (the books mark and the E-scripts measure on bar closes).
  4. Liquidity of the near-month contract (turnover, open interest).
All split at 2026-08-03 (closing auction in cash; futures close = VWAP 15:10-15:40).

    PYTHONPATH=src python scripts/paper/e7_futures.py
"""
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, "scripts/paper")
from common import RUNS, md, nw_tstat, write_report  # noqa: E402
from edge_vs_cost import panel  # noqa: E402

OUT = RUNS / "e7"
SRC = "data/raw/nse_fo_bhav"
BREAK = pd.Timestamp("2026-08-03")
ASSUMED = 1.8


def load():
    from pathlib import Path
    df = pd.concat([pd.read_parquet(f) for f in sorted(Path(SRC).glob("*.parquet"))])
    df["date"] = pd.to_datetime(df.TradDt)
    df["xpry"] = pd.to_datetime(df.XpryDt)
    df["dte"] = (df.xpry - df.date).dt.days
    df = df.sort_values(["date", "TckrSymb", "xpry"])
    df["rank"] = df.groupby(["date", "TckrSymb"]).cumcount()
    return df


def period(d):
    return np.where(d >= BREAK, "after 2026-08-03", "before 2026-08-03")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    df = load()
    near = df[df["rank"] == 0].set_index(["date", "TckrSymb"])
    nxt = df[df["rank"] == 1].set_index(["date", "TckrSymb"])

    # 1. carry
    n = near[near.dte >= 5]
    basis = (n.ClsPric / n.UndrlygPric - 1) / n.dte * 1e4
    j = near.join(nxt, rsuffix="_n", how="inner")
    spread = (j.ClsPric_n / j.ClsPric - 1) / (j.xpry_n - j.xpry).dt.days * 1e4
    c = pd.DataFrame({"basis": basis, "spread": spread}).reset_index()
    c["period"] = period(c.date)
    carry = (c.groupby("period")[["basis", "spread"]].agg(["mean", "median", "count"]))
    carry.columns = [" ".join(x) for x in carry.columns]
    per_bank = c.groupby("TckrSymb")[["basis", "spread"]].mean()

    # 2. tracking on consecutive sampled sessions, same contract
    days = sorted(df.date.unique())
    rows = []
    for d0, d1 in zip(days[:-1], days[1:]):
        if (d1 - d0).days > 4:
            continue
        a = df[(df.date == d0) & (df["rank"] == 0)].set_index("TckrSymb")
        b = df[df.date == d1].set_index(["TckrSymb", "xpry"])
        for s, r in a.iterrows():
            if (s, r.xpry) not in b.index or r.dte < 2:
                continue
            q = b.loc[(s, r.xpry)]
            rows.append(dict(date=d1, sym=s, fut=1e4 * np.log(q.ClsPric / r.ClsPric),
                             cash=1e4 * np.log(q.UndrlygPric / r.UndrlygPric),
                             cal_days=(d1 - d0).days))
    tr = pd.DataFrame(rows)
    tr["diff"] = tr.fut - tr.cash
    tr["period"] = period(tr.date)
    track = tr.groupby("period").apply(lambda g: pd.Series(dict(
        n=len(g), mean_diff_bps=g["diff"].mean(), t=nw_tstat(g["diff"])[2],
        mean_diff_per_cal_day=(g["diff"] / g.cal_days).mean(),
        sd_diff_bps=g["diff"].std(), corr=g.fut.corr(g.cash), sd_cash_bps=g.cash.std())),
        include_groups=False)

    # 3. official cash close vs last-bar close in the panel
    p = panel.load()
    last = pd.DataFrame(p.c[np.arange(len(p.days)), p.n_bars - 1], index=p.days, columns=p.symbols)
    cc = near.reset_index()[["date", "TckrSymb", "UndrlygPric"]]
    cc["bar_close"] = [last.at[d, s] if d in last.index else np.nan
                       for d, s in zip(cc.date, cc.TckrSymb)]
    cc = cc.dropna()
    cc["gap_bps"] = 1e4 * np.log(cc.bar_close / cc.UndrlygPric)
    # the panel is back-adjusted for splits/bonuses: remove the piecewise-constant factor with
    # the symbol-month median ratio, and drop months in which the factor changes
    g = cc.groupby([cc.TckrSymb, cc.date.dt.to_period("M")]).gap_bps
    cc = cc[(g.transform("max") - g.transform("min")) < 500].copy()
    cc["gap_bps"] -= cc.groupby([cc.TckrSymb, cc.date.dt.to_period("M")]).gap_bps.transform("median")
    cc["period"] = period(cc.date)
    close_gap = cc.groupby("period").gap_bps.agg(
        n="size", mean="mean", mean_abs=lambda x: x.abs().mean(), sd="std",
        p95_abs=lambda x: x.abs().quantile(0.95))

    # 4. liquidity
    nn = near.reset_index()
    nn["period"] = period(nn.date)
    liq = nn.groupby(["TckrSymb", "period"]).agg(
        turnover_cr=("TtlTrfVal", lambda x: x.median() / 1e7),
        oi_cr=("OpnIntrst", "median"), lot=("NewBrdLotQty", "last")).reset_index()
    liq["oi_cr"] = liq.oi_cr * nn.groupby(["TckrSymb", "period"]).UndrlygPric.median().to_numpy() / 1e7
    liq = liq.pivot(index="TckrSymb", columns="period", values="turnover_cr")

    for name, t in [("carry", carry), ("carry_by_bank", per_bank), ("tracking", track),
                    ("close_gap", close_gap), ("liquidity", liq)]:
        t.to_csv(OUT / f"{name}.csv")
    tr.to_csv(OUT / "tracking_pairs.csv", index=False)
    lines = ["# E7: futures reconciliation against the NSE F&O bhavcopy", "",
             f"{df.date.nunique()} sampled sessions {df.date.min().date()} .. {df.date.max().date()} "
             f"(Wednesday + next session each week), 12 bank stock futures. Engine assumption: "
             f"{ASSUMED} bps carry per calendar day on longs.", "",
             "## 1. Implied carry (bps per calendar day)", "",
             "basis = near-month close over cash close; spread = next over near month.", "",
             md(carry, fmt="{:.2f}"), "", "By bank (all sampled days):", "",
             md(per_bank, fmt="{:.2f}"), "",
             "## 2. Same-contract futures vs cash, close to close", "",
             md(track, fmt="{:.3f}"), "",
             "## 3. Official cash close vs the panel's last 1-minute bar close (bps)", "",
             "Net of the back-adjustment factor (symbol-month median removed).", "",
             md(close_gap, fmt="{:.2f}"), "",
             "## 4. Near-month futures turnover (median, Rs crore per day)", "",
             md(liq, fmt="{:.0f}"), ""]
    write_report("e7", lines)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
