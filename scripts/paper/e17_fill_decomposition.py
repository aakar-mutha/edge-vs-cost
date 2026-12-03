"""E17: decomposition of E15's limit5/mkt fill advantage (A) by fill mechanism, post-fill
markouts, queue-adjusted A, and pre/post-2026-08-03 regime split.

Direct extension of scripts/paper/e15_fill_spread.py. Reuses E15's exact universe loading
(12 banks + IT/AUTO/PHARMA sector panels), OOS days (p.days > DESIGN_END, d >= CC.CD.START),
tradable mask, and limit5/mkt replay rule:
  * rest LIMIT_BPS (5 bps) inside the decision close from the next bar;
  * fill at the open if a bar opens through the limit, else at the limit if a bar trades
    strictly through it;
  * after TTL (30) bars (which cross into the next session), convert to market at the next
    bar's open.

For every valid (stock, day) and both buy (+1) and sell (-1) directions:
  1. Mutually exclusive, exhaustive fill-outcome classification:
       - same_day_gap:   same-session bar open through limit (filled at o[k])
       - overnight_gap:  first bar (m=0) of next session opens through limit (filled at o[k])
       - next_day_gap:   next-session bar m>0 opens through limit (filled at o[k]; ~0.3% of
                         orders, kept separate so overnight open auctions and limit touches
                         are uncontaminated)
       - same_day_touch: filled at limit by a same-session bar's low/high
       - next_day_touch: filled at limit by a next-session bar's low/high
       - expiry:         unfilled after TTL; converted to market at o[TTL]
     Uses E15's stock-equalized weighting (each stock in a sector has weight 1/12, evenly
     split across its 2 * D_s orders) so category contributions sum identically to E15's
     sector A_bps (BANKS 1.974, IT 0.641, AUTO 2.169, PHARMA 2.590).
  2. Post-fill markouts: signed return (bps, in the order's direction) from fill price to
     the close of the fill bar +0, +1, +5, +10 minutes (clipped at session end, nb[fd]-1),
     and to the next session's open (fd+1, 0) and close (fd+1, nb[fd+1]-1). Reported both
     for the limit fills and for the category-matched market-order baseline (filled at
     (d, slot+1) at o[0]), with day-clustered Newey-West SEs via common.nw_tstat on the
     daily delta-method influence series.
  3. Interpretation & queue-adjusted A:
       (i)  strict >= 1-tick touch replay using E15's empirical tick estimate (touch bars
            that trade < 1 tick past the limit do not fill; the order keeps resting);
       (ii) probabilistic touch fills with p = 0.5, reported under both exact per-bar DP
            (each touch bar fills with prob 0.5, else keeps resting) and conservative
            per-order touch probability (0.5 fill at limit, 0.5 miss -> expiry at o[TTL]).
     Implied null bps/day = A * traded_w_per_day (from runs/paper/e15/sectors.csv).
  4. Full OOS plus pre- (< 2026-08-03, 375-bar sessions) and post- (>= 2026-08-03, 360-bar
     closing-auction sessions) splits for every table.

    PYTHONPATH=src python scripts/paper/e17_fill_decomposition.py
"""
import sys
import time

import numpy as np
import pandas as pd
import yaml

sys.path[:0] = ["scripts/paper", "scripts"]
import classical_common as CC  # noqa: E402
from common import RUNS, md, nw_tstat, write_report  # noqa: E402
from e5_sectors import BREAK, CLEAN_SEC, LATEST_START, MIN_STOCKS, clean_sector  # noqa: E402
from edge_vs_cost import panel  # noqa: E402
from edge_vs_cost.classical import signals as sg  # noqa: E402
from edge_vs_cost.classical.evaluate import DESIGN_END  # noqa: E402
from edge_vs_cost.config import CONFIGS, load_config  # noqa: E402

OUT = RUNS / "e17"
LIMIT_BPS, TTL = CC.CD.LIMIT["limit_bps"], CC.CD.LIMIT["ttl"]
SECTORS = ["BANKS", "IT", "AUTO", "PHARMA"]
CATEGORIES = [
    "same_day_gap",
    "overnight_gap",
    "next_day_gap",
    "same_day_touch",
    "next_day_touch",
    "expiry",
]
GAP_CATS = {"same_day_gap", "overnight_gap", "next_day_gap"}
TOUCH_CATS = {"same_day_touch", "next_day_touch"}
HORIZONS = ["m0", "m1", "m5", "m10", "next_open", "next_close"]
HORIZON_LABELS = {
    "m0": "+0m",
    "m1": "+1m",
    "m5": "+5m",
    "m10": "+10m",
    "next_open": "next_open",
    "next_close": "next_close",
}
E15_EXPECTED_A = {"BANKS": 1.974, "IT": 0.641, "AUTO": 2.169, "PHARMA": 2.590}


def daily_tick_px(p: panel.Panel, s: int, d: int) -> tuple[float, float]:
    """E15's empirical tick (in price units and in bps of daily mean close) for (s, d)."""
    n = int(p.n_bars[d])
    c, h, lo = p.c[d, :n, s], p.h[d, :n, s], p.l[d, :n, s]
    ok = np.isfinite(c) & np.isfinite(h) & np.isfinite(lo)
    if ok.sum() < 200:
        return np.nan, np.nan
    c_ok, h_ok, lo_ok = c[ok], h[ok], lo[ok]
    px = np.concatenate([c_ok, h_ok, lo_ok])
    dp = np.abs(np.diff(np.sort(np.unique(np.round(px, 4)))))
    if not (dp > 1e-6).any():
        return np.nan, np.nan
    tick = float(dp[dp > 1e-6].min())
    return tick, float(1e4 * tick / c_ok.mean())


def markouts_from(p: panel.Panel, s: int, fd: int, fm: int, px: float, side: int) -> dict:
    """Signed post-fill returns (bps) from fill price `px` at bar `(fd, fm)`."""
    nb = p.n_bars
    n_fd = int(nb[fd])
    D = len(p.days)
    out = {}
    for h, key in [(0, "m0"), (1, "m1"), (5, "m5"), (10, "m10")]:
        tm = min(fm + h, n_fd - 1)
        tgt = p.c[fd, tm, s]
        out[key] = float(side * 1e4 * np.log(tgt / px)) if np.isfinite(tgt) and tgt > 0 else np.nan
        if h in (5, 10):
            out[f"clip_{key}"] = int(fm + h >= n_fd)
    if fd + 1 < D:
        no = p.o[fd + 1, 0, s]
        nc = p.c[fd + 1, int(nb[fd + 1]) - 1, s]
        out["next_open"] = float(side * 1e4 * np.log(no / px)) if np.isfinite(no) and no > 0 else np.nan
        out["next_close"] = float(side * 1e4 * np.log(nc / px)) if np.isfinite(nc) and nc > 0 else np.nan
    else:
        out["next_open"] = np.nan
        out["next_close"] = np.nan
    return out


def collect_sector_orders(p: panel.Panel, names: list[str], sector: str, tradable) -> tuple[pd.DataFrame, dict]:
    """Replay every OOS buy and sell order for all stocks in `sector`."""
    slots = sg.decision_slots(p)
    days = np.flatnonzero(p.days > DESIGN_END)
    days = days[days >= CC.CD.START]
    D = len(p.days)
    nb = p.n_bars

    # Precompute E15's empirical daily tick (price units & bps) for OOS days and d+1
    needed_days = sorted(set(int(d) for d in days) | {int(d + 1) for d in days if d + 1 < D})
    tick_px_map: dict[tuple[int, int], float] = {}
    stock_tick_bps_med: dict[int, float] = {}
    for name in names:
        s = p.sym(name)
        tbps_oos = []
        for dd in needed_days:
            tpx, tbps = daily_tick_px(p, s, dd)
            tick_px_map[(s, dd)] = tpx
            if dd in set(days) and np.isfinite(tbps):
                if tradable is None or tradable[dd, s]:
                    tbps_oos.append(tbps)
        stock_tick_bps_med[s] = float(np.nanmedian(tbps_oos)) if tbps_oos else np.nan

    records = []
    for name in names:
        s = p.sym(name)
        med_tbps = stock_tick_bps_med[s]
        for d in days:
            d = int(d)
            if tradable is not None and not tradable[d, s]:
                continue
            slot = int(slots[d])
            bars = [(d, m) for m in range(slot + 1, int(nb[d]))]
            if d + 1 < D:
                bars += [(d + 1, m) for m in range(int(nb[d + 1]))]
            bars = bars[: TTL + 1]
            if len(bars) < TTL + 1:
                continue
            c = float(p.c[d, slot, s])
            o = np.array([p.o[dd, m, s] for dd, m in bars], dtype=float)
            lo = np.array([p.l[dd, m, s] for dd, m in bars], dtype=float)
            hi = np.array([p.h[dd, m, s] for dd, m in bars], dtype=float)
            if not (np.isfinite(c) and np.isfinite(o).all()):
                continue

            mkt = float(o[0])
            day_ts = p.days[d]
            is_post = int(day_ts >= BREAK)
            tpx_bar = np.array([
                tick_px_map.get((s, dd), np.nan) for dd, _ in bars[:TTL]
            ], dtype=float)

            for buy in (True, False):
                side = 1 if buy else -1
                lim = c * (1.0 - LIMIT_BPS * 1e-4) if buy else c * (1.0 + LIMIT_BPS * 1e-4)
                lim_gain = float(side * 1e4 * np.log(mkt / lim))
                exp_gain = float(side * 1e4 * np.log(mkt / o[TTL]))
                med_tpx = lim * med_tbps * 1e-4

                # 1. Baseline E15 replay + category classification
                fill_px = float(o[TTL])
                fill_k = TTL
                fd, fm = bars[TTL]
                cat = "expiry"
                touch_ge_1tick = np.nan
                touch_through_ticks = np.nan

                for k in range(TTL):
                    dd, m = bars[k]
                    if (o[k] <= lim) if buy else (o[k] >= lim):
                        fill_px = float(o[k])
                        fill_k = k
                        fd, fm = dd, m
                        if dd == d:
                            cat = "same_day_gap"
                        elif m == 0:
                            cat = "overnight_gap"
                        else:
                            cat = "next_day_gap"
                        break
                    if (lo[k] < lim) if buy else (hi[k] > lim):
                        fill_px = float(lim)
                        fill_k = k
                        fd, fm = dd, m
                        cat = "same_day_touch" if dd == d else "next_day_touch"
                        tk = tpx_bar[k] if np.isfinite(tpx_bar[k]) else med_tpx
                        pen = (lim - lo[k]) if buy else (hi[k] - lim)
                        touch_through_ticks = float(pen / tk) if (np.isfinite(tk) and tk > 0) else np.nan
                        touch_ge_1tick = float(pen >= tk - 1e-9) if np.isfinite(tk) else np.nan
                        break

                gain_bps = float(side * 1e4 * np.log(mkt / fill_px))

                # 2. Adjusted replay (i): strict >= 1-tick through-rule for touch fills
                #    (a) daily empirical tick; (b) E15 stock-median tick_bps (sensitivity)
                fill_1tick = float(o[TTL])
                for k in range(TTL):
                    if (o[k] <= lim) if buy else (o[k] >= lim):
                        fill_1tick = float(o[k])
                        break
                    tk = tpx_bar[k] if np.isfinite(tpx_bar[k]) else med_tpx
                    if (lo[k] <= lim - tk + 1e-9) if buy else (hi[k] >= lim + tk - 1e-9):
                        fill_1tick = float(lim)
                        break
                gain_1tick_bps = float(side * 1e4 * np.log(mkt / fill_1tick))

                fill_1tick_med = float(o[TTL])
                for k in range(TTL):
                    if (o[k] <= lim) if buy else (o[k] >= lim):
                        fill_1tick_med = float(o[k])
                        break
                    if (lo[k] <= lim - med_tpx + 1e-9) if buy else (hi[k] >= lim + med_tpx - 1e-9):
                        fill_1tick_med = float(lim)
                        break
                gain_1tick_med_bps = float(side * 1e4 * np.log(mkt / fill_1tick_med))

                # 3. Adjusted replay (ii): touch fills count with probability 0.5
                #    (ii-a) Exact per-bar DP: each touch bar fills with prob 0.5, else rests
                surv = 1.0
                gain_p50_bar = 0.0
                for k in range(TTL):
                    if (o[k] <= lim) if buy else (o[k] >= lim):
                        gain_p50_bar += surv * float(side * 1e4 * np.log(mkt / o[k]))
                        surv = 0.0
                        break
                    if (lo[k] < lim) if buy else (hi[k] > lim):
                        gain_p50_bar += (surv * 0.5) * lim_gain
                        surv *= 0.5
                if surv > 0.0:
                    gain_p50_bar += surv * exp_gain

                #    (ii-b) Per-order touch coin-flip: 50% fill at limit, 50% miss -> expiry
                if cat in TOUCH_CATS:
                    gain_p50_order = 0.5 * gain_bps + 0.5 * exp_gain
                    gain_p50_static = 0.5 * gain_bps
                else:
                    gain_p50_order = gain_bps
                    gain_p50_static = gain_bps

                # 4. Post-fill markouts: limit fill and matched market baseline
                mo_lim = markouts_from(p, s, fd, fm, fill_px, side)
                mo_mkt = markouts_from(p, s, d, slot + 1, mkt, side)

                rec = dict(
                    sector=sector,
                    symbol=name,
                    day_idx=d,
                    date=day_ts,
                    is_post=is_post,
                    n_bars_d=int(nb[d]),
                    side=side,
                    category=cat,
                    fill_k=fill_k,
                    same_day_gap_k0=int(cat == "same_day_gap" and fill_k == 0),
                    mkt_px=mkt,
                    lim_px=lim,
                    fill_px=fill_px,
                    gain_bps=gain_bps,
                    exp_gain_bps=exp_gain,
                    gain_1tick_bps=gain_1tick_bps,
                    gain_1tick_med_bps=gain_1tick_med_bps,
                    gain_p50_bar_bps=gain_p50_bar,
                    gain_p50_order_bps=gain_p50_order,
                    gain_p50_static_bps=gain_p50_static,
                    touch_ge_1tick=touch_ge_1tick,
                    touch_through_ticks=touch_through_ticks,
                    clip_lim_m5=mo_lim["clip_m5"],
                    clip_lim_m10=mo_lim["clip_m10"],
                    clip_mkt_m5=mo_mkt["clip_m5"],
                    clip_mkt_m10=mo_mkt["clip_m10"],
                )
                for h in HORIZONS:
                    rec[f"lim_{h}"] = mo_lim[h]
                    rec[f"mkt_{h}"] = mo_mkt[h]
                records.append(rec)

    return pd.DataFrame(records), {
        "n_oos_days_panel": int(len(days)),
        "n_pre_days_panel": int((p.days[days] < BREAK).sum()),
        "n_post_days_panel": int((p.days[days] >= BREAK).sum()),
    }


def add_stock_weights(df: pd.DataFrame) -> np.ndarray:
    """Stock-equalized weights summing to 1 within `df` (matches E15's stock-level average)."""
    counts = df.groupby(["sector", "symbol"])["gain_bps"].transform("size").to_numpy(float)
    n_stocks = df.groupby(["sector", "symbol"]).ngroups
    return 1.0 / (n_stocks * counts)


def weighted_nw(df: pd.DataFrame, val_col: str, w: np.ndarray, all_dates: np.ndarray,
                mask: np.ndarray | None = None) -> tuple[float, float, float, int]:
    """Weighted mean and day-clustered Newey-West SE/t-stat via daily influence series.

    Over all calendar dates in `all_dates` (length D), lets W_d = sum_{i in d} w_i and
    Y_d = sum_{i in d} w_i y_i for valid observations. The ratio estimator mu = sum(Y)/sum(W)
    has daily delta-method influence z_d = mu + (Y_d - mu * W_d) / mean(W), whose mean is mu
    and whose common.nw_tstat(z_d) gives the HAC SE clustered by day.
    """
    vals = df[val_col].to_numpy(float)
    ok = np.isfinite(vals)
    if mask is not None:
        ok = ok & mask
    n_obs = int(ok.sum())
    if n_obs == 0:
        return np.nan, np.nan, np.nan, 0
    wi = w[ok]
    yi = vals[ok]
    total_w = float(wi.sum())
    if total_w <= 0:
        return np.nan, np.nan, np.nan, 0
    mu = float(np.dot(wi, yi) / total_w)

    dates = df["date"].to_numpy()[ok]
    idx = np.searchsorted(all_dates, dates)
    D = len(all_dates)
    W_d = np.bincount(idx, weights=wi, minlength=D)
    Y_d = np.bincount(idx, weights=wi * yi, minlength=D)
    w_bar = total_w / D
    z_d = mu + (Y_d - mu * W_d) / w_bar
    mean_z, se, tstat = nw_tstat(z_d)
    return float(mean_z), float(se), float(tstat), n_obs


def contrib_nw(df: pd.DataFrame, val_col: str, w: np.ndarray, all_dates: np.ndarray,
               mask: np.ndarray) -> tuple[float, float, float]:
    """Contribution sum_{i in mask} w_i y_i and its day-clustered NW SE across `all_dates`."""
    vals = df[val_col].to_numpy(float)
    ok = mask & np.isfinite(vals)
    D = len(all_dates)
    if not ok.any():
        return 0.0, 0.0, np.nan
    dates = df["date"].to_numpy()[ok]
    idx = np.searchsorted(all_dates, dates)
    # Daily contribution scaled by D so its time-series mean equals sum_{i in ok} w_i y_i
    daily = D * np.bincount(idx, weights=w[ok] * vals[ok], minlength=D)
    mu, se, tstat = nw_tstat(daily)
    return float(mu), float(se), float(tstat)


def iter_slices(orders: pd.DataFrame):
    """Yield (period_name, sector_name, sub_df, all_dates) for full/pre/post x sectors+TOTAL."""
    periods = [
        ("full", np.ones(len(orders), dtype=bool)),
        ("pre", (orders["is_post"] == 0).to_numpy()),
        ("post", (orders["is_post"] == 1).to_numpy()),
    ]
    for pname, pmask in periods:
        p_df = orders.loc[pmask]
        for sec in [*SECTORS, "TOTAL"]:
            sub = p_df if sec == "TOTAL" else p_df.loc[p_df["sector"] == sec]
            all_dates = np.sort(sub["date"].unique())
            yield pname, sec, sub, all_dates


def build_decomposition(orders: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for pname, sec, sub, all_dates in iter_slices(orders):
        w = add_stock_weights(sub)
        cats = sub["category"].to_numpy()
        for cat in CATEGORIES:
            m = cats == cat
            share = float(w[m].sum())
            mean_g, mean_se, _, n_obs = weighted_nw(sub, "gain_bps", w, all_dates, mask=m)
            c_bps, c_se, _ = contrib_nw(sub, "gain_bps", w, all_dates, mask=m)
            # Check share * mean_g == c_bps whenever share > 0
            if share > 0 and np.isfinite(mean_g):
                assert abs(share * mean_g - c_bps) < 1e-10, (pname, sec, cat, share * mean_g, c_bps)
            rows.append(dict(
                period=pname, sector=sec, category=cat, n_orders=n_obs,
                share=share, mean_gain_bps=mean_g, mean_se=mean_se,
                contrib_bps=c_bps, contrib_se=c_se,
            ))
        # Total row
        a_mu, a_se, a_t, n_tot = weighted_nw(sub, "gain_bps", w, all_dates)
        rows.append(dict(
            period=pname, sector=sec, category="ALL", n_orders=n_tot,
            share=float(w.sum()), mean_gain_bps=a_mu, mean_se=a_se,
            contrib_bps=a_mu, contrib_se=a_se,
        ))
    return pd.DataFrame(rows)


def build_markouts(orders: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for pname, sec, sub, all_dates in iter_slices(orders):
        w = add_stock_weights(sub)
        cats = sub["category"].to_numpy()
        # 1. Limit fills by category (+ ALL)
        for cat in [*CATEGORIES, "ALL"]:
            m = np.ones(len(sub), dtype=bool) if cat == "ALL" else (cats == cat)
            n_obs = int(m.sum())
            for src, prefix in [("limit", "lim"), ("mkt_matched", "mkt")]:
                row = dict(period=pname, sector=sec, category=cat, source=src, n_orders=n_obs)
                for h in HORIZONS:
                    mu, se, tstat, _ = weighted_nw(sub, f"{prefix}_{h}", w, all_dates, mask=m)
                    row[f"{h}_mean"] = mu
                    row[f"{h}_se"] = se
                    row[f"{h}_t"] = tstat
                rows.append(row)
        # 2. Unconditional market baseline by side (buy-only and sell-only; all-orders is 0)
        sides = sub["side"].to_numpy()
        for label, s_val in [("MKT_BUY", 1), ("MKT_SELL", -1)]:
            m = sides == s_val
            row = dict(period=pname, sector=sec, category=label, source="mkt_side", n_orders=int(m.sum()))
            for h in HORIZONS:
                mu, se, tstat, _ = weighted_nw(sub, f"mkt_{h}", w, all_dates, mask=m)
                row[f"{h}_mean"] = mu
                row[f"{h}_se"] = se
                row[f"{h}_t"] = tstat
            rows.append(row)
    return pd.DataFrame(rows)


def build_interpretation(orders: pd.DataFrame, traded_w: dict[str, float]) -> pd.DataFrame:
    rows = []
    for pname, sec, sub, all_dates in iter_slices(orders):
        w = add_stock_weights(sub)
        cats = sub["category"].to_numpy()

        a_raw, a_se, _, n_tot = weighted_nw(sub, "gain_bps", w, all_dates)
        gap_m = np.isin(cats, list(GAP_CATS))
        ovn_m = cats == "overnight_gap"
        sdg_k0_m = sub["same_day_gap_k0"].to_numpy() == 1
        sdg_kpos_m = (cats == "same_day_gap") & ~sdg_k0_m
        touch_m = np.isin(cats, list(TOUCH_CATS))
        exp_m = cats == "expiry"

        touch_sub1 = touch_m & (sub["touch_ge_1tick"].to_numpy() == 0.0)
        touch_ge1 = touch_m & (sub["touch_ge_1tick"].to_numpy() == 1.0)

        gap_c, _, _ = contrib_nw(sub, "gain_bps", w, all_dates, gap_m)
        ovn_c, _, _ = contrib_nw(sub, "gain_bps", w, all_dates, ovn_m)
        sdg_kpos_c, _, _ = contrib_nw(sub, "gain_bps", w, all_dates, sdg_kpos_m)
        touch_c, _, _ = contrib_nw(sub, "gain_bps", w, all_dates, touch_m)
        exp_c, _, _ = contrib_nw(sub, "gain_bps", w, all_dates, exp_m)
        sub1_c, _, _ = contrib_nw(sub, "gain_bps", w, all_dates, touch_sub1)
        ge1_c, _, _ = contrib_nw(sub, "gain_bps", w, all_dates, touch_ge1)

        a_1t, a_1t_se, _, _ = weighted_nw(sub, "gain_1tick_bps", w, all_dates)
        a_1t_med, _, _, _ = weighted_nw(sub, "gain_1tick_med_bps", w, all_dates)
        a_p50_bar, a_p50_bar_se, _, _ = weighted_nw(sub, "gain_p50_bar_bps", w, all_dates)
        a_p50_ord, a_p50_ord_se, _, _ = weighted_nw(sub, "gain_p50_order_bps", w, all_dates)
        a_p50_st, a_p50_st_se, _, _ = weighted_nw(sub, "gain_p50_static_bps", w, all_dates)

        tw = traded_w[sec]
        touch_w = float(w[touch_m].sum())
        rows.append(dict(
            period=pname,
            sector=sec,
            n_days=len(all_dates),
            n_orders=n_tot,
            A_raw=a_raw,
            A_se=a_se,
            gap_share=float(w[gap_m].sum()),
            gap_contrib=gap_c,
            ovn_gap_share=float(w[ovn_m].sum()),
            ovn_gap_contrib=ovn_c,
            sdg_kpos_contrib=sdg_kpos_c,
            touch_share=touch_w,
            touch_contrib=touch_c,
            touch_sub1_frac_of_touch=float(w[touch_sub1].sum() / touch_w) if touch_w > 0 else np.nan,
            touch_sub1_contrib=sub1_c,
            touch_ge1_contrib=ge1_c,
            expiry_share=float(w[exp_m].sum()),
            expiry_contrib=exp_c,
            A_1tick=a_1t,
            A_1tick_se=a_1t_se,
            A_1tick_med=a_1t_med,
            A_p50_bar=a_p50_bar,
            A_p50_bar_se=a_p50_bar_se,
            A_p50_order=a_p50_ord,
            A_p50_order_se=a_p50_ord_se,
            A_p50_static=a_p50_st,
            A_p50_static_se=a_p50_st_se,
            traded_w_per_day=tw,
            null_raw=a_raw * tw,
            null_1tick=a_1t * tw,
            null_p50_bar=a_p50_bar * tw,
            null_p50_order=a_p50_ord * tw,
            null_p50_static=a_p50_st * tw,
        ))
    return pd.DataFrame(rows)


def fmt_mean_se(df: pd.DataFrame, horizons: list[str]) -> pd.DataFrame:
    """Format mean (se) strings for compact report tables."""
    out = df[["sector", "category", "n_orders"]].copy()
    for h in horizons:
        out[HORIZON_LABELS[h]] = [
            f"{m:+.2f} ({s:.2f})" if np.isfinite(m) and np.isfinite(s) else "nan"
            for m, s in zip(df[f"{h}_mean"], df[f"{h}_se"])
        ]
    return out


def format_decomp_table(decomp: pd.DataFrame, period: str) -> pd.DataFrame:
    sub = decomp[decomp["period"] == period].copy()
    sub["share_pct"] = 100.0 * sub["share"]
    cols = ["sector", "category", "n_orders", "share_pct", "mean_gain_bps", "mean_se",
            "contrib_bps", "contrib_se"]
    return sub[cols]


def format_interp_table(interp: pd.DataFrame, period: str) -> pd.DataFrame:
    sub = interp[interp["period"] == period].copy()
    sub["touch_sub1_pct"] = 100.0 * sub["touch_sub1_frac_of_touch"]
    cols = [
        "sector", "n_days", "A_raw", "gap_contrib", "ovn_gap_contrib", "touch_contrib",
        "expiry_contrib", "touch_sub1_pct", "touch_sub1_contrib",
        "A_1tick", "A_p50_order", "A_p50_static", "A_p50_bar",
        "traded_w_per_day", "null_raw", "null_1tick", "null_p50_order", "null_p50_static",
    ]
    return sub[cols]


def main():
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    cfg = load_config()
    sec_cfg = yaml.safe_load((CONFIGS / "sectors.yaml").read_text())
    bhav = {k: v.get("bhav_close") for k, v in sec_cfg["symbols"].items()}

    e15_sec = pd.read_csv(RUNS / "e15" / "sectors.csv").set_index("sector")
    e15_stk = pd.read_csv(RUNS / "e15" / "stocks.csv")
    traded_w = {s: float(e15_sec.loc[s, "traded_w_per_day"]) for s in SECTORS}
    traded_w["TOTAL"] = float(np.mean([traded_w[s] for s in SECTORS]))

    frames = []
    panel_meta = {}

    pb = panel.build_panel()
    banks = [s for s in panel.BANKS if s in pb.symbols]
    df_b, meta_b = collect_sector_orders(pb, banks, "BANKS", None)
    frames.append(df_b)
    panel_meta["BANKS"] = meta_b
    print(f"BANKS done: {len(df_b)} orders ({time.time() - t0:.1f}s)", flush=True)

    for name, syms in sec_cfg["sectors"].items():
        cl, _ = clean_sector(syms, cfg, bhav)
        ok = cl[(cl.status == "ok") & (pd.to_datetime(cl.first_day) <= LATEST_START)].symbol.tolist()
        if len(ok) < MIN_STOCKS:
            continue
        p = panel.build_panel(ok, CLEAN_SEC, min_symbols=MIN_STOCKS)
        tradable = np.isfinite(p.c[np.arange(len(p.days)), sg.decision_slots(p)])
        df_s, meta_s = collect_sector_orders(p, ok, name, tradable)
        frames.append(df_s)
        panel_meta[name] = meta_s
        print(f"{name} done: {len(df_s)} orders ({time.time() - t0:.1f}s)", flush=True)

    orders = pd.concat(frames, ignore_index=True)

    # --- Exact E15 reconciliation assertions (stock-level and sector-level) ---
    stk_a = orders.groupby(["sector", "symbol"]).agg(
        days=("day_idx", "nunique"),
        A_bps=("gain_bps", "mean"),
    ).reset_index()
    chk = stk_a.merge(e15_stk[["sector", "symbol", "days", "A_bps"]],
                      on=["sector", "symbol"], suffixes=("_e17", "_e15"))
    assert len(chk) == len(e15_stk) == 48, f"Expected 48 stocks, got {len(chk)}"
    assert (chk["days_e17"] == chk["days_e15"]).all(), "OOS day counts differ from E15"
    max_stk_diff = float((chk["A_bps_e17"] - chk["A_bps_e15"]).abs().max())
    assert max_stk_diff < 1e-10, f"Stock-level A mismatch vs E15: max diff {max_stk_diff}"

    decomp = build_decomposition(orders)
    markouts = build_markouts(orders)
    interp = build_interpretation(orders, traded_w)

    recon_rows = []
    for sec in SECTORS:
        sub_d = decomp[(decomp["period"] == "full") & (decomp["sector"] == sec) & (decomp["category"] != "ALL")]
        share_sum = float(sub_d["share"].sum())
        contrib_sum = float(sub_d["contrib_bps"].sum())
        e15_val = float(e15_sec.loc[sec, "A_bps"])
        pooled_a = float(orders.loc[orders["sector"] == sec, "gain_bps"].mean())
        assert abs(share_sum - 1.0) < 1e-12, f"{sec} shares sum to {share_sum}"
        assert abs(contrib_sum - e15_val) < 1e-10, f"{sec} contrib {contrib_sum} != E15 {e15_val}"
        assert round(contrib_sum, 3) == E15_EXPECTED_A[sec], (
            f"{sec}: rounded {contrib_sum:.3f} != expected {E15_EXPECTED_A[sec]:.3f}"
        )
        recon_rows.append(dict(
            sector=sec,
            n_stocks=12,
            n_orders=int((orders["sector"] == sec).sum()),
            e15_A_bps=e15_val,
            e17_sum_contrib=contrib_sum,
            abs_diff=abs(contrib_sum - e15_val),
            pooled_order_A_bps=pooled_a,
        ))
    tot_d = decomp[(decomp["period"] == "full") & (decomp["sector"] == "TOTAL") & (decomp["category"] != "ALL")]
    tot_contrib = float(tot_d["contrib_bps"].sum())
    tot_e15 = float(e15_sec["A_bps"].mean())
    assert abs(tot_contrib - tot_e15) < 1e-10
    recon_rows.append(dict(
        sector="TOTAL",
        n_stocks=48,
        n_orders=len(orders),
        e15_A_bps=tot_e15,
        e17_sum_contrib=tot_contrib,
        abs_diff=abs(tot_contrib - tot_e15),
        pooled_order_A_bps=float(orders["gain_bps"].mean()),
    ))
    recon = pd.DataFrame(recon_rows)

    # Sanity check: unconditional market-order baseline (paired buy+sell) is identically 0
    mkt_all_full = markouts[(markouts["period"] == "full") & (markouts["category"] == "ALL") &
                            (markouts["source"] == "mkt_matched")]
    for h in HORIZONS:
        max_sym = float(mkt_all_full[f"{h}_mean"].abs().max())
        assert max_sym < 1e-10, f"Paired MKT markout {h} not zero: {max_sym}"

    # Clipping stats for documentation
    clip_stats = (orders.groupby("category")[["clip_lim_m5", "clip_lim_m10", "clip_mkt_m5", "clip_mkt_m10"]]
                  .mean() * 100.0).reindex(CATEGORIES)
    k0_share = float(orders.loc[orders["category"] == "same_day_gap", "same_day_gap_k0"].mean())

    # Save CSVs + optional per-order parquet
    decomp.to_csv(OUT / "decomposition.csv", index=False)
    markouts.to_csv(OUT / "markouts.csv", index=False)
    interp.to_csv(OUT / "interpretation.csv", index=False)
    recon.to_csv(OUT / "reconciliation.csv", index=False)
    orders.to_parquet(OUT / "orders.parquet", index=False)

    # Build concise, thorough Markdown report
    elapsed = time.time() - t0
    lines = [
        "# E17: Fill-mechanism decomposition, post-fill markouts, and queue-adjusted A",
        "",
        "Direct extension of E15 on the same 48 stocks (12 banks + IT, AUTO, PHARMA), OOS days "
        f"(`p.days > {DESIGN_END}`, `d >= {CC.CD.START}`), tradable mask, and `limit5/mkt` replay "
        f"rule (`LIMIT_BPS = {LIMIT_BPS}`, `TTL = {TTL}`).",
        "",
        "**Weighting & categories.** Every stock in a sector receives equal weight (`1/12`, matching "
        "E15's stock-level average `A_bps`), evenly split across its `2 * D_s` OOS orders; `TOTAL` "
        "weights all 48 stocks equally. A small sixth category, `next_day_gap` (0.24%–0.38% of "
        "orders: bars `m >= 1` of the next session opening through the limit and filling at `o[k]`), "
        "is kept separate so `overnight_gap` (`m = 0` auction open) and `next_day_touch` (filled at "
        "the limit) stay exact. Among `same_day_gap` fills, "
        f"{100 * k0_share:.1f}% occur at `k = 0` (`o[0] == mkt`, 0 bps gain) and "
        f"{100 * (1 - k0_share):.1f}% at `k = 1..9`.",
        "",
        "**Markout conventions.** Signed return in the order's direction (bps: `+1e4*log(P/fill)` for "
        "buys, `-1e4*log(P/fill)` for sells; negative = adverse selection, positive = favorable "
        "bounce). Horizons `+0m, +1m, +5m, +10m` use the close of bar `min(fm + h, n_bars[fd] - 1)` "
        "in the fill session `fd` (clipped at session end: for `same_day_*` fills, `fm` is in the "
        "last 10 bars so `+10m` always clips to the session close and `+5m` clips on "
        f"{clip_stats.loc['same_day_touch', 'clip_lim_m5']:.1f}% of `same_day_touch` fills; "
        "next-day fills never clip). `next_open` and `next_close` are the open and close of session "
        "`fd + 1` (the session following the fill's session, avoiding look-back on next-day fills). "
        "SEs are Newey-West HAC clustered by day via `common.nw_tstat` on the daily delta-method "
        "influence series. The unconditional market-order baseline (all orders, paired buy+sell at "
        "`o[0]`) is identically 0.00 bps by symmetry; we report the **category-matched market "
        "baseline** (same `(stock, day, side)` orders evaluated from `mkt = o[0]` at `(d, slot+1)`) "
        "alongside limit markouts.",
        "",
        "**Queue-adjusted A definitions.**",
        "- **(i) `A_1tick`:** full replay where touch fills only execute when the bar trades "
        "strictly through the limit by `>= 1` empirical tick (E15's daily tick; `A_1tick_med` in "
        "`interpretation.csv` verifies near-identical results using E15's stock-median `tick_bps`). "
        "Bars touching by `< 1` tick do not fill; the order continues resting until a deeper bar, "
        "a gap-through, or expiry at `o[TTL]`.",
        "- **(ii-order) `A_p50_order`:** per-order queue coin-flip where baseline touch orders fill "
        "at `lim` with prob 0.5 and otherwise expire to market at `o[TTL]`.",
        "- **(ii-static) `A_p50_static`:** static 50% haircut on touch contributions (`gap_contrib + "
        "0.5 * touch_contrib + expiry_contrib`), equivalent to missed touches earning 0 bps vs "
        "market.",
        "- **(ii-bar) `A_p50_bar`:** exact DP replay where every touching bar fills with independent "
        "probability 0.5 and otherwise keeps resting under E15's rule. Note that `A_p50_bar` "
        "exceeds `A_raw` because missing an adverse touch defers the remaining survival mass into "
        "subsequent bar opens (`o[k+1]` or `overnight_gap`) where the bar-replay simulator grants "
        "price improvement beyond `lim`.",
        "- Implied null (bps/day) = `A * traded_w_per_day`, using `traded_w_per_day` from "
        "`runs/paper/e15/sectors.csv`.",
        "",
        "## 0. Reconciliation with E15 (asserted to < 1e-10 bps)",
        "",
        md(recon, index=False, fmt="{:.6f}"),
        "",
        f"Max stock-level |E17 - E15| across all 48 stocks: `{max_stk_diff:.2e}` bps. "
        f"Total runtime: `{elapsed:.1f}s`.",
        "",
        "## 1. Fill-outcome decomposition — Full OOS",
        "",
        md(format_decomp_table(decomp, "full"), index=False, fmt="{:.3f}"),
        "",
        "## 2. Post-fill markouts — Full OOS (mean (NW SE), bps)",
        "",
        "### 2a. Limit-order markouts (all sectors + TOTAL)",
        "",
        md(fmt_mean_se(markouts[(markouts["period"] == "full") & (markouts["source"] == "limit")],
                       HORIZONS), index=False),
        "",
        "### 2b. Category-matched market-order baseline markouts (Full OOS)",
        "",
        md(fmt_mean_se(markouts[(markouts["period"] == "full") & (markouts["source"] == "mkt_matched")],
                       HORIZONS), index=False),
        "",
        "### 2c. Unconditional market baseline by side (Full OOS; buy+sell average = 0 identically)",
        "",
        md(fmt_mean_se(markouts[(markouts["period"] == "full") & (markouts["source"] == "mkt_side")],
                       HORIZONS), index=False),
        "",
        "## 3. Interpretation & queue-adjusted A — Full OOS",
        "",
        md(format_interp_table(interp, "full"), index=False, fmt="{:.3f}"),
        "",
        "## 4. Pre- vs Post-2026-08-03 split (375-bar vs 360-bar closing-auction sessions)",
        "",
        "### 4a. Decomposition — Pre-break (`date < 2026-08-03`)",
        "",
        md(format_decomp_table(decomp, "pre"), index=False, fmt="{:.3f}"),
        "",
        "### 4b. Decomposition — Post-break (`date >= 2026-08-03`)",
        "",
        md(format_decomp_table(decomp, "post"), index=False, fmt="{:.3f}"),
        "",
        "### 4c. Interpretation & queue-adjusted A — Pre-break (`date < 2026-08-03`)",
        "",
        md(format_interp_table(interp, "pre"), index=False, fmt="{:.3f}"),
        "",
        "### 4d. Interpretation & queue-adjusted A — Post-break (`date >= 2026-08-03`)",
        "",
        md(format_interp_table(interp, "post"), index=False, fmt="{:.3f}"),
        "",
        "### 4e. Limit-order markouts — Pre-break (`date < 2026-08-03`, mean (NW SE), bps)",
        "",
        md(fmt_mean_se(markouts[(markouts["period"] == "pre") & (markouts["source"] == "limit")],
                       HORIZONS), index=False),
        "",
        "### 4f. Limit-order markouts — Post-break (`date >= 2026-08-03`, mean (NW SE), bps)",
        "",
        md(fmt_mean_se(markouts[(markouts["period"] == "post") & (markouts["source"] == "limit")],
                       HORIZONS), index=False),
        "",
        "### 4g. Category-matched market baseline markouts — Pre-break (`TOTAL` & sectors)",
        "",
        md(fmt_mean_se(markouts[(markouts["period"] == "pre") & (markouts["source"] == "mkt_matched")],
                       HORIZONS), index=False),
        "",
        "### 4h. Category-matched market baseline markouts — Post-break (`TOTAL` & sectors)",
        "",
        md(fmt_mean_se(markouts[(markouts["period"] == "post") & (markouts["source"] == "mkt_matched")],
                       HORIZONS), index=False),
        "",
        "### 4i. Intraday markout clipping rates (% of orders clipped at session end)",
        "",
        md(clip_stats.reset_index(), index=False, fmt="{:.1f}"),
        "",
    ]

    write_report("e17", lines)
    print(f"Wrote runs/paper/e17/report.md and CSVs in {elapsed:.1f}s")
    print("\n=== RECONCILIATION ===")
    print(recon.to_string(index=False))
    print("\n=== FULL OOS DECOMPOSITION (TOTAL) ===")
    print(format_decomp_table(decomp, "full").query("sector == 'TOTAL'").to_string(index=False))
    print("\n=== FULL OOS INTERPRETATION ===")
    print(format_interp_table(interp, "full").to_string(index=False))


if __name__ == "__main__":
    main()
