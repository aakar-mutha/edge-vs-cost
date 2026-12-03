"""E15: does the random-score limit-fill null track the spread?

E10/E13 found that random scores earn a gross Sharpe of 0.16 (IT) to 0.85 (PHARMA) under the frozen
limit5/mkt entry, and ~0 under market entry. Hypothesis: bar-touch fills are optimistic by an amount
set by the bid-ask spread (a bar low printed at the bid "fills" a resting buy that a real queue
would not have filled), so the null should scale with each stock's spread.

Per stock, over the out-of-sample days, E15 replays the engine's limit5/mkt rule exactly for a buy
and a sell placed at every decision bar (rest 5 bps inside the decision close from the next bar;
fill at the open if it gaps through, else at the limit when a bar trades through it; after 30 bars,
which cross into the next session, convert to market at the next bar's open) and compares the fill
price with the market alternative (next bar's open). With a common exit, the gain of a limit order
over a market order is exactly the entry-price difference:

    A = 0.5 * [log(E_mkt / E_buy) + log(E_sell / E_mkt)]   (bps per order, random direction)

Under a martingale with no bounce, E[A] = 0 (optional stopping). Spread proxies from the same
1-minute bars: Abdi-Ranaldo (2017) close-high-low estimator, Roll (1984), and the empirical tick
(smallest positive price change) relative to price; 1-minute volatility as a control. Each is the
median over OOS days of a daily estimate from that day's bars. A cross-section of 48 stocks
(12 banks + 36 sector stocks) regresses A on spread. The per-sector prediction
null_bps_day ~= 2 * A * (limit orders per day) is checked against the E10/E13 nulls.

    PYTHONPATH=src python scripts/paper/e15_fill_spread.py
"""
import sys

import numpy as np
import pandas as pd
import yaml

sys.path[:0] = ["scripts/paper", "scripts"]
import classical_common as CC  # noqa: E402
from common import RUNS, hac_ols, md, write_report  # noqa: E402
from e5_sectors import CLEAN_SEC, LATEST_START, MIN_STOCKS, clean_sector  # noqa: E402
from edge_vs_cost import panel  # noqa: E402
from edge_vs_cost.classical import signals as sg  # noqa: E402
from edge_vs_cost.classical.evaluate import DESIGN_END  # noqa: E402
from edge_vs_cost.classical.portfolio import rank_book  # noqa: E402
from edge_vs_cost.config import CONFIGS, load_config  # noqa: E402

OUT = RUNS / "e15"
LIMIT_BPS, TTL = CC.CD.LIMIT["limit_bps"], CC.CD.LIMIT["ttl"]


def replay(p, s, d, slot):
    """(market price, buy fill, sell fill) for orders decided at the close of (d, slot)."""
    nb = p.n_bars
    bars = [(d, m) for m in range(slot + 1, nb[d])]
    if d + 1 < len(p.days):
        bars += [(d + 1, m) for m in range(nb[d + 1])]
    bars = bars[:TTL + 1]                     # TTL resting bars + the conversion bar
    if len(bars) < TTL + 1:
        return None
    c = p.c[d, slot, s]
    o = np.array([p.o[dd, m, s] for dd, m in bars])
    lo = np.array([p.l[dd, m, s] for dd, m in bars])
    hi = np.array([p.h[dd, m, s] for dd, m in bars])
    if not (np.isfinite(c) and np.isfinite(o).all()):
        return None
    mkt = o[0]
    out = []
    for buy in (True, False):
        lim = c * (1 - LIMIT_BPS * 1e-4) if buy else c * (1 + LIMIT_BPS * 1e-4)
        fill = np.nan
        for k in range(TTL):
            if (o[k] <= lim) if buy else (o[k] >= lim):
                fill = o[k]
                break
            if (lo[k] < lim) if buy else (hi[k] > lim):
                fill = lim
                break
        out.append(o[TTL] if np.isnan(fill) else fill)
    return mkt, out[0], out[1]


def spread_proxies(p, s, d):
    """Daily Abdi-Ranaldo, Roll, empirical-tick (bps) and 1-min vol (bps) for stock s on day d."""
    n = p.n_bars[d]
    c, h, lo, o = (np.log(x[d, :n, s]) for x in (p.c, p.h, p.l, p.o))
    ok = np.isfinite(c) & np.isfinite(h) & np.isfinite(lo)
    if ok.sum() < 200:
        return None
    c, h, lo = c[ok], h[ok], lo[ok]
    eta = 0.5 * (h + lo)
    ar = 4 * np.mean((c[:-1] - eta[:-1]) * (c[:-1] - eta[1:]))
    r = np.diff(c)
    cv = np.cov(r[1:], r[:-1])[0, 1]
    px = np.exp(np.concatenate([c, h, lo]))
    dp = np.abs(np.diff(np.sort(np.unique(np.round(px, 4)))))
    tick = dp[dp > 1e-6].min() if (dp > 1e-6).any() else np.nan
    return dict(ar=1e4 * np.sqrt(max(ar, 0.0)), roll=1e4 * 2 * np.sqrt(max(-cv, 0.0)),
                tick=1e4 * tick / np.exp(c).mean(), vol=1e4 * r.std())


def stock_rows(p, names, sector, cols, tradable):
    slots = sg.decision_slots(p)
    days = np.flatnonzero((p.days > DESIGN_END))
    days = days[days >= CC.CD.START]
    out = []
    for name in names:
        s = p.sym(name)
        a, fb, fs, sp = [], [], [], []
        for d in days:
            if tradable is not None and not tradable[d, s]:
                continue
            r = replay(p, s, d, slots[d])
            if r is None:
                continue
            mkt, eb, es = r
            a.append(0.5 * 1e4 * (np.log(mkt / eb) + np.log(es / mkt)))
            c = p.c[d, slots[d], s]
            fb.append(eb < c * (1 - LIMIT_BPS * 1e-4) * (1 + 1e-9))
            fs.append(es > c * (1 + LIMIT_BPS * 1e-4) * (1 - 1e-9))
            q = spread_proxies(p, s, d)
            if q:
                sp.append(q)
        sp = pd.DataFrame(sp).median()
        a = np.array(a)
        out.append(dict(sector=sector, symbol=name, days=len(a), A_bps=a.mean(),
                        A_se=a.std(ddof=1) / np.sqrt(len(a)),
                        fill_rate=0.5 * (np.mean(fb) + np.mean(fs)),
                        price=float(np.nanmedian(p.c[days, slots[days], s])), **sp.to_dict()))
    return out


def orders_per_day(p, cols, tradable):
    """Mean |weight| traded per day by the frozen limit book under one random permutation
    (turnover is set by k_in/k_out and the score's churn; scores are permuted as in E10/E13)."""
    slots = sg.decision_slots(p)
    score = CC.CD.build_scores(p, list(cols))["last30"]
    rng = np.random.default_rng(15)
    tr = np.ones((len(p.days), p.c.shape[2]), bool) if tradable is None else tradable
    vals = []
    for _ in range(5):
        sc = score.copy()
        for d in range(score.shape[0]):
            idx = cols[np.isfinite(score[d, cols]) & tr[d, cols]]
            if len(idx) > 1:
                sc[d, idx] = score[d, np.random.default_rng(rng.integers(1 << 31)).permutation(idx)]
        bk = rank_book(sc, list(cols), slots, 3, 5, start=CC.CD.START, tradable=tradable)
        bk = bk.sort_values(["sym", "day"])
        bk["dw"] = bk.groupby("sym").target.diff().fillna(bk.target).abs()
        oos = bk[bk.day.map(lambda d: p.days[d] > pd.Timestamp(DESIGN_END))]
        n_oos = sum(p.days[CC.CD.START:] > DESIGN_END)
        vals.append(oos.dw.sum() / n_oos)
    return float(np.mean(vals))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    cfg = load_config()
    sec = yaml.safe_load((CONFIGS / "sectors.yaml").read_text())
    bhav = {k: v.get("bhav_close") for k, v in sec["symbols"].items()}
    rows, turn = [], {}
    pb = panel.build_panel()
    banks = [s for s in panel.BANKS if s in pb.symbols]
    cb = np.array([pb.sym(s) for s in banks])
    rows += stock_rows(pb, banks, "BANKS", cb, None)
    turn["BANKS"] = orders_per_day(pb, cb, None)
    print("BANKS done", flush=True)
    for name, syms in sec["sectors"].items():
        cl, _ = clean_sector(syms, cfg, bhav)
        ok = cl[(cl.status == "ok") & (pd.to_datetime(cl.first_day) <= LATEST_START)].symbol.tolist()
        if len(ok) < MIN_STOCKS:
            continue
        p = panel.build_panel(ok, CLEAN_SEC, min_symbols=MIN_STOCKS)
        cols = np.array([p.sym(s) for s in ok])
        tradable = np.isfinite(p.c[np.arange(len(p.days)), sg.decision_slots(p)])
        rows += stock_rows(p, ok, name, cols, tradable)
        turn[name] = orders_per_day(p, cols, tradable)
        print(name, "done", flush=True)

    st = pd.DataFrame(rows)
    st.to_csv(OUT / "stocks.csv", index=False)

    # cross-sectional regressions of A on spread proxies (OLS, White SEs via hac_ols lags=0)
    reg = []
    for xs in (["ar"], ["roll"], ["tick"], ["vol"], ["ar", "vol"], ["tick", "vol"], ["ar", "tick"]):
        res = hac_ols(st.A_bps.to_numpy(float), st[xs].astype(float), lags=0)
        row = dict(regressors=" + ".join(xs), n=res.attrs["n"], r2=res.attrs["r2"])
        for x in ["const", *xs]:
            row[f"b_{x}"] = res.loc[x, "coef"]
            row[f"t_{x}"] = res.loc[x, "t"]
        reg.append(row)
    reg = pd.DataFrame(reg)
    corr = st[["A_bps", "ar", "roll", "tick", "vol", "fill_rate", "price"]].corr(method="spearman")

    # sector level: predicted vs measured null (E10 banks, E13 sectors)
    e10 = pd.read_csv(RUNS / "e10" / "shuffle_runs.csv")
    e13 = pd.read_csv(RUNS / "e13" / "shuffle_runs.csv")
    meas = {}
    for sector, df, key in [("BANKS", e10, None), *[(s, e13, s) for s in turn if s != "BANKS"]]:
        d = df if key is None else df[df.sector == key]
        ecol = "entry"
        lim = d[d[ecol].str.startswith("limit5/mkt") & ~d[ecol].str.contains("through")]
        mk = d[d[ecol] == "market"]
        bcol = "bps_day_oos" if "bps_day_oos" in d.columns else "bps_day"
        meas[sector] = dict(null_bps_limit=lim[bcol].mean(), null_bps_market=mk[bcol].mean(),
                            null_sr_limit=lim["sr_oos"].mean())
    sec_tab = (st.groupby("sector", sort=False)
               .agg(stocks=("symbol", "size"), A_bps=("A_bps", "mean"), ar=("ar", "median"),
                    roll=("roll", "median"), tick=("tick", "median"), vol=("vol", "median"),
                    fill_rate=("fill_rate", "mean")))
    sec_tab["traded_w_per_day"] = pd.Series(turn)
    sec_tab["pred_null_bps_day"] = sec_tab.A_bps * sec_tab.traded_w_per_day
    for k in ("null_bps_limit", "null_bps_market", "null_sr_limit"):
        sec_tab[k] = pd.Series({s: v[k] for s, v in meas.items()})
    sec_tab["measured_excess"] = sec_tab.null_bps_limit - sec_tab.null_bps_market
    sec_tab["A_over_ar"] = sec_tab.A_bps / sec_tab.ar
    sec_tab.to_csv(OUT / "sectors.csv")

    lines = ["# E15: does the limit-fill null track the spread?", "",
             "A = mean gain (bps per order, random direction) of the engine's limit5/mkt fill over a "
             "market fill, replayed per stock on OOS days. Spread proxies (bps): ar = Abdi-Ranaldo, "
             "roll = Roll, tick = empirical tick / price; vol = 1-min return sd. Medians of daily "
             "estimates.", "",
             "## Sectors", "", "pred_null_bps_day = A x traded weight per day (random-score book); "
             "measured_excess = E10/E13 null bps/day, limit minus market.", "",
             md(sec_tab, fmt="{:.3f}"), "",
             "## Cross-section of 48 stocks: A on spread proxies (OLS, White t)", "",
             md(reg, index=False, fmt="{:.3f}"), "",
             "## Spearman correlations", "", md(corr, fmt="{:.2f}"), "",
             "## Stocks", "", md(st.sort_values("A_bps"), index=False, fmt="{:.2f}"), ""]
    write_report("e15", lines)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
