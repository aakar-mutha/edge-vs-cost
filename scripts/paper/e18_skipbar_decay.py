"""E18: separating bid-ask bounce from closing-window pressure using 1-minute OHLCV bars.

E11 showed that on pre-break sessions (before 2026-08-03; 375 bars, 09:15..15:29), waiting from the
15:19 decision bar to the 15:29 last bar removes ~68% of `selected_market`'s gross edge (5.78 to
1.86 bps/day). The paper noted two candidate mechanisms -- closing-VWAP/dealer-inventory pressure vs
15:19 bar-close bid-ask bounce -- and wrote that "OHLCV bars cannot separate the two".

This script tests that claim on pre-break 375-bar sessions (headline: OOS days > DESIGN_END;
secondary: full trading sample from START = 250) at the standard 6.5 bps round-trip cost (3.25 bps
per side, no futures carry, identical to E11):

  0. Bar-timestamp convention check (raw Kotak and clean 1-min files vs panel slots).
  1. Skip-bar test: compute signals through 15:18 only (slot n_bars - 12) and execute at 15:20 open
     and 15:20 close, skipping the 15:19 bar entirely; compare with the 15:19-signal baseline on
     the exact same code path (asserting E11 reproduction of 5.78 bps/day and 10.07 bps break-even).
  2. Minute-by-minute decay: fix signals at 15:19 close and 15:18 close; execute at bar closes
     15:19..15:29 (and 15:18 close for the 15:18 signal) and bar opens 15:20..15:29 (and 15:19 open
     for the 15:18 signal). Report gross, net @ 6.5, break-even cost, net Sharpe, NW t-stat, and
     daily Spearman IC against exec -> next-day-exec return; write runs/paper/e18/decay.png.
  3. Additive log-return P&L legs for the 15:19-signal/15:19-execution book:
     (i) closing window (15:19c -> 15:29c), split into bounce-sensitive gap (15:19c -> 15:20o) and
     rest (15:20o -> 15:29c), (ii) overnight (15:29c -> next 09:15o), and (iii) next day
     (next 09:15o -> next 15:19c), asserting exact daily additivity.
  4. Bounce diagnostic: lag-1 autocorrelation of 1-minute returns across 15:19 -> 15:20 vs other
     times of day, for selected (held / traded / extreme-last30) names vs the rest (raw and
     cross-sectionally demeaned returns).

    PYTHONPATH=src python scripts/paper/e18_skipbar_decay.py
"""
import sys
import warnings
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import rankdata

sys.path[:0] = ["scripts/paper", "scripts"]
import classical_common as CC  # noqa: E402
from common import RUNS, md, nw_tstat, sharpe, write_report  # noqa: E402
from edge_vs_cost import panel  # noqa: E402
from edge_vs_cost.classical import signals as sg  # noqa: E402
from edge_vs_cost.classical.evaluate import DESIGN_END  # noqa: E402
from edge_vs_cost.classical.portfolio import rank_book  # noqa: E402

OUT = RUNS / "e18"
BREAK = pd.Timestamp("2026-08-03")
RT_COST_BPS = 6.5
SIDE_COST = 3.25e-4
SCORE_NAMES = ("prior", "rev_only", "wf", "last30")


def slot_to_str(slot: int) -> str:
    hh, mm = divmod(555 + int(slot), 60)
    return f"{hh:02d}:{mm:02d}"


def check_timestamp_convention(p_pre: panel.Panel) -> dict:
    """Verify left-labeled bar timestamps from raw Kotak and clean 1-minute parquets."""
    assert (p_pre.n_bars == 375).all(), "Expected all pre-break sessions to have 375 bars"
    clean_path = Path("data/clean/1min/HDFCBANK.parquet")
    b = pd.read_parquet(clean_path)
    b_pre = b[b.index.tz_localize(None) < BREAK]
    hm_clean = b_pre.index.strftime("%H:%M")

    raw_dir = Path("data/raw/kotak/HDFCBANK")
    raw_files = sorted(raw_dir.glob("*.parquet"))
    # Pick a pre-break raw file (May 2026) and a post-break raw file (latest)
    raw_pre_file = [f for f in raw_files if "2026-05-16" in f.name][0]
    raw_pre = pd.read_parquet(raw_pre_file).tz_convert("Asia/Kolkata")
    hm_raw_pre = raw_pre.index.strftime("%H:%M")

    raw_post = pd.read_parquet(raw_files[-1]).tz_convert("Asia/Kolkata")
    hm_raw_post = raw_post.index.strftime("%H:%M")

    assert (hm_clean == "09:15").sum() > 0
    assert (hm_clean == "15:29").sum() > 0
    assert (hm_clean == "15:30").sum() == 0
    assert (hm_raw_pre == "15:30").sum() == 0
    assert (hm_raw_pre == "15:29").sum() > 0
    assert (hm_raw_post == "15:15").sum() == 0
    assert (hm_raw_post == "15:14").sum() > 0

    # Also check close[t] vs open[t+1] gap across all 12 banks on pre-break days
    cols = [p_pre.sym(s) for s in panel.BANKS]
    c = p_pre.c[:, :, cols]
    o = p_pre.o[:, :, cols]
    gap_bps = np.abs(np.log(o[:, 1:, :] / c[:, :-1, :])) * 1e4
    gap_1519 = np.abs(np.log(o[:, 365, :] / c[:, 364, :])) * 1e4

    return dict(
        pre_days=len(p_pre.days),
        first_day=str(p_pre.days[0].date()),
        last_day=str(p_pre.days[-1].date()),
        clean_min_hm=str(hm_clean.min()),
        clean_max_hm=str(hm_clean.max()),
        clean_n_1530=int((hm_clean == "15:30").sum()),
        raw_pre_file=raw_pre_file.name,
        raw_pre_min_hm=str(hm_raw_pre.min()),
        raw_pre_max_hm=str(hm_raw_pre.max()),
        raw_post_file=raw_files[-1].name,
        raw_post_min_hm=str(hm_raw_post.min()),
        raw_post_max_hm=str(hm_raw_post.max()),
        med_abs_co_gap_bps=float(np.nanmedian(gap_bps)),
        mean_abs_co_gap_bps=float(np.nanmean(gap_bps)),
        frac_zero_co_gap=float(np.nanmean(gap_bps == 0.0)),
        mean_abs_gap_1519_1520_bps=float(np.nanmean(gap_1519)),
        frac_zero_gap_1519_1520=float(np.nanmean(gap_1519 == 0.0)),
    )


def weights_matrix(book: pd.DataFrame, D: int, S: int) -> np.ndarray:
    """Target weight held after day d's decision, shape (D, S) (identical to E11)."""
    w = np.full((D, S), np.nan)
    w[book.day.to_numpy(), book.sym.to_numpy()] = book.target.to_numpy()
    return pd.DataFrame(w).ffill().fillna(0.0).to_numpy()


def book_pnl(w: np.ndarray, r_next: np.ndarray, days: pd.DatetimeIndex) -> pd.DataFrame:
    """Daily gross / cost (bps) of holding w_d over r_next[d], credited to day d+1 (E11)."""
    gross = np.nansum(w * r_next, axis=1)
    turn = np.abs(np.diff(w, axis=0, prepend=0.0)).sum(axis=1)
    df = pd.DataFrame({"gross": 1e4 * gross, "cost": 1e4 * SIDE_COST * turn}, index=days)
    df["gross"] = df["gross"].shift(1)
    return df


def build_books_at_offset(p: panel.Panel, cols: list[int], offset: int):
    """Build scores and frozen rank books (`selected_market`, `ensemble`) for decision offset."""
    old = sg.DECISION_OFFSET
    sg.DECISION_OFFSET = offset
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            slots = sg.decision_slots(p)
            scores = CC.CD.build_scores(p, cols)
    finally:
        sg.DECISION_OFFSET = old
    sel = rank_book(scores["last30"], cols, slots, 3, 5, start=CC.CD.START)
    ens = [rank_book(sc, cols, slots, k, k + extra, start=CC.CD.START)
           for sc in scores.values() for k in (2, 3, 4) for extra in (0, 2, 4)]
    D, S = len(p.days), p.c.shape[2]
    ws_sel = [weights_matrix(sel, D, S)]
    ws_ens = [weights_matrix(b, D, S) for b in ens]
    return slots, scores, ws_sel, ws_ens


def daily_spearman_ic(score: np.ndarray, r_next: np.ndarray, cols: list[int],
                      days: pd.DatetimeIndex) -> pd.Series:
    """Cross-sectional Spearman IC of score[d] vs r_next[d], credited to day d+1."""
    D = len(days)
    ic = np.full(D, np.nan)
    x_sub = score[:-1, cols]
    y_sub = r_next[:-1, cols]
    # Fast vectorized path for rows where all 12 banks are finite (virtually all active days)
    full_ok = np.isfinite(x_sub).all(axis=1) & np.isfinite(y_sub).all(axis=1)
    if full_ok.any():
        rx = rankdata(x_sub[full_ok], axis=1)
        ry = rankdata(y_sub[full_ok], axis=1)
        rx = rx - rx.mean(axis=1, keepdims=True)
        ry = ry - ry.mean(axis=1, keepdims=True)
        denom = np.sqrt((rx * rx).sum(axis=1) * (ry * ry).sum(axis=1))
        with np.errstate(invalid="ignore", divide="ignore"):
            ic[1:][full_ok] = np.where(denom > 0, (rx * ry).sum(axis=1) / denom, np.nan)
    # Fallback for any partial rows
    partial = np.flatnonzero(~full_ok)
    for d in partial:
        x, y = x_sub[d], y_sub[d]
        ok = np.isfinite(x) & np.isfinite(y)
        if ok.sum() >= 5:
            rx = rankdata(x[ok])
            ry = rankdata(y[ok])
            rx -= rx.mean()
            ry -= ry.mean()
            denom = np.sqrt((rx * rx).sum() * (ry * ry).sum())
            if denom > 0:
                ic[d + 1] = (rx * ry).sum() / denom
    return pd.Series(ic, index=days)


def evaluate_execution(ws: list[np.ndarray], scores_for_ic: list[np.ndarray],
                       px_mat: np.ndarray, cols: list[int],
                       days: pd.DatetimeIndex, mask: np.ndarray) -> dict:
    """Evaluate one (book, signal, execution price) over `mask` on a single unified code path."""
    D, S = px_mat.shape
    r_next = np.full((D, S), np.nan)
    r_next[:-1] = px_mat[1:] / px_mat[:-1] - 1.0

    parts = [book_pnl(w, r_next, days) for w in ws]
    g = sum(x["gross"] for x in parts) / len(parts)
    c = sum(x["cost"] for x in parts) / len(parts)
    net = g - c

    gg = g[mask].dropna()
    cc = c[mask].dropna()
    nn = net[mask].dropna()
    mu_g, se_g, t_g = nw_tstat(gg)
    mu_n, se_n, t_n = nw_tstat(nn)
    mean_cost = float(cc.mean())
    be = RT_COST_BPS * mu_g / mean_cost if mean_cost > 0 else np.nan

    ics = [daily_spearman_ic(sc, r_next, cols, days) for sc in scores_for_ic]
    ic_ser = sum(ics) / len(ics)
    ic_w = ic_ser[mask].dropna()
    mu_ic, se_ic, t_ic = nw_tstat(ic_w)

    return dict(
        days=len(nn),
        gross_bps=mu_g,
        gross_se=se_g,
        gross_t=t_g,
        cost_bps=mean_cost,
        net_bps=mu_n,
        net_se=se_n,
        net_t=t_n,
        net_sr=sharpe(nn),
        be_bps=be,
        ic=mu_ic,
        ic_t=t_ic,
    )


def compute_pnl_legs(p: panel.Panel, ws: list[np.ndarray], mask: np.ndarray) -> tuple[pd.DataFrame, float]:
    """Exact additive log-return P&L decomposition for 15:19-signal / 15:19-close execution."""
    D, S = len(p.days), p.c.shape[2]
    lc, lo = np.log(p.c), np.log(p.o)

    def make_ret(num, den):
        r = np.full((D, S), np.nan)
        r[:-1] = num - den
        return r

    r_tot = make_ret(lc[1:, 364], lc[:-1, 364])
    r_cw = make_ret(lc[:-1, 374], lc[:-1, 364])
    r_cw_gap = make_ret(lo[:-1, 365], lc[:-1, 364])
    r_cw_rest = make_ret(lc[:-1, 374], lo[:-1, 365])
    r_cw_early = make_ret(lo[:-1, 370], lo[:-1, 365])   # 15:20 open -> 15:25 open
    r_cw_late = make_ret(lc[:-1, 374], lo[:-1, 370])    # 15:25 open -> 15:29 close
    r_ovn = make_ret(lo[1:, 0], lc[:-1, 374])
    r_nxt = make_ret(lc[1:, 364], lo[1:, 0])

    # Simple-return total for comparison
    r_simple = np.full((D, S), np.nan)
    r_simple[:-1] = p.c[1:, 364] / p.c[:-1, 364] - 1.0

    def port_series(rmat):
        parts = [pd.Series(1e4 * np.nansum(w * rmat, axis=1), index=p.days).shift(1) for w in ws]
        return sum(parts) / len(parts)

    s_tot = port_series(r_tot)
    s_cw = port_series(r_cw)
    s_cw_gap = port_series(r_cw_gap)
    s_cw_rest = port_series(r_cw_rest)
    s_cw_early = port_series(r_cw_early)
    s_cw_late = port_series(r_cw_late)
    s_ovn = port_series(r_ovn)
    s_nxt = port_series(r_nxt)
    s_simple = port_series(r_simple)

    # Exact additivity assertions on every valid day in the mask
    err_main = (s_cw + s_ovn + s_nxt - s_tot)[mask].abs().max()
    err_cw = (s_cw_gap + s_cw_rest - s_cw)[mask].abs().max()
    err_cw3 = (s_cw_gap + s_cw_early + s_cw_late - s_cw)[mask].abs().max()
    assert err_main < 1e-10, f"Legs do not sum to total: max err {err_main}"
    assert err_cw < 1e-10, f"CW sub-legs do not sum to CW: max err {err_cw}"
    assert err_cw3 < 1e-10, f"CW 3-way sub-legs do not sum to CW: max err {err_cw3}"

    tot_mean = float(s_tot[mask].mean())
    simple_mean = float(s_simple[mask].mean())

    leg_specs = [
        ("Total (15:19c d -> 15:19c d+1, log)", s_tot),
        ("(i) Closing window (15:19c -> 15:29c)", s_cw),
        ("  (ia) Bounce gap (15:19c -> 15:20o)", s_cw_gap),
        ("  (ib) Rest of close (15:20o -> 15:29c)", s_cw_rest),
        ("    (ib1) Early close (15:20o -> 15:25o)", s_cw_early),
        ("    (ib2) Final 5m (15:25o -> 15:29c)", s_cw_late),
        ("(ii) Overnight (15:29c d -> 09:15o d+1)", s_ovn),
        ("(iii) Next day (09:15o d+1 -> 15:19c d+1)", s_nxt),
    ]
    rows = []
    for label, ser in leg_specs:
        x = ser[mask].dropna()
        mu, se, t = nw_tstat(x)
        rows.append(dict(
            leg=label,
            days=len(x),
            mean_bps=mu,
            nw_se=se,
            nw_t=t,
            share_pct=100.0 * mu / tot_mean if abs(tot_mean) > 1e-12 else np.nan,
        ))
    return pd.DataFrame(rows), simple_mean


def pooled_corr_with_day_se(x_3d: np.ndarray, y_3d: np.ndarray,
                            mask_3d: np.ndarray) -> tuple[float, float, int]:
    """Pooled Pearson correlation of (x, y) over mask_3d, with day-clustered jackknife/delta SE."""
    xm = x_3d[mask_3d]
    ym = y_3d[mask_3d]
    ok = np.isfinite(xm) & np.isfinite(ym)
    xm, ym = xm[ok], ym[ok]
    n = len(xm)
    if n < 10:
        return np.nan, np.nan, n
    mx, my = xm.mean(), ym.mean()
    dx, dy = xm - mx, ym - my
    vx, vy = np.mean(dx * dx), np.mean(dy * dy)
    if vx <= 0 or vy <= 0:
        return np.nan, np.nan, n
    rho = float(np.mean(dx * dy) / np.sqrt(vx * vy))

    # Day-level influence function for clustered SE across days (handles cross-stock & minute corr)
    D = x_3d.shape[0]
    psi = np.zeros(D)
    counts = np.zeros(D)
    for d in range(D):
        m = mask_3d[d] & np.isfinite(x_3d[d]) & np.isfinite(y_3d[d])
        c = int(m.sum())
        if c == 0:
            continue
        xd = x_3d[d, m] - mx
        yd = y_3d[d, m] - my
        # Influence function of Pearson r: (xd*yd)/sqrt(vx*vy) - 0.5*r*(xd^2/vx + yd^2/vy)
        inf = (xd * yd) / np.sqrt(vx * vy) - 0.5 * rho * (xd * xd / vx + yd * yd / vy)
        psi[d] = inf.sum()
        counts[d] = c
    valid_d = counts > 0
    if valid_d.sum() < 5:
        return rho, np.nan, n
    # Total score sum_d psi[d] / N has variance sum_d psi[d]^2 / N^2 (day-clustered)
    se = float(np.sqrt(np.sum(psi[valid_d] ** 2)) / n)
    return rho, se, n


def compute_bounce_diagnostic(p: panel.Panel, cols: list[int], w_sel: np.ndarray,
                              score_1519: np.ndarray, mask: np.ndarray) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Lag-1 autocorrelation of 1-minute returns at 15:19->15:20 vs other times of day."""
    lc = np.log(p.c[:, :, cols])
    r1_raw = np.diff(lc, axis=1)  # (D, 374, 12); index m-1 is return (m-1 -> m), so 363 = 15:18->15:19, 364 = 15:19->15:20
    r1_xs = r1_raw - np.nanmean(r1_raw, axis=2, keepdims=True)

    idx_days = np.flatnonzero(mask)
    w_b = w_sel[:, cols]
    dw_b = np.abs(np.diff(w_b, axis=0, prepend=0.0))
    sc_b = score_1519[:, cols]

    # Selection masks on day d (shape: (n_days, 12))
    held = np.abs(w_b[idx_days]) > 0
    traded = dw_b[idx_days] > 0
    # Extreme top-3 / bottom-3 by last30 score at 15:19
    ext = np.zeros_like(held)
    for i, d in enumerate(idx_days):
        order = np.argsort(sc_b[d])
        ext[i, order[:3]] = True
        ext[i, order[-3:]] = True

    buckets = [
        ("15:19 -> 15:20 (decision close)", [363]),
        ("15:20 -> 15:21 (skip-bar close)", [364]),
        ("15:21..15:28 -> +1m (late close)", list(range(365, 373))),
        ("15:00..15:17 -> +1m (early close)", list(range(345, 362))),
        ("14:30..14:59 -> +1m (pre-close)", list(range(315, 344))),
        ("10:00..14:30 -> +1m (midday)", list(range(45, 315))),
        ("09:30..10:00 -> +1m (morning)", list(range(15, 45))),
    ]

    rows = []
    for rtype, arr in [("raw", r1_raw), ("xs_demeaned", r1_xs)]:
        sub = arr[idx_days]
        for bname, mids in buckets:
            x = sub[:, mids, :]
            y = sub[:, [m + 1 for m in mids], :]
            all_m = np.ones(x.shape, dtype=bool)
            m_held = np.broadcast_to(held[:, None, :], x.shape)
            m_trd = np.broadcast_to(traded[:, None, :], x.shape)
            m_ext = np.broadcast_to(ext[:, None, :], x.shape)

            r_all, se_all, n_all = pooled_corr_with_day_se(x, y, all_m)
            r_h, se_h, _ = pooled_corr_with_day_se(x, y, m_held)
            r_hr, se_hr, _ = pooled_corr_with_day_se(x, y, ~m_held)
            r_t, se_t, _ = pooled_corr_with_day_se(x, y, m_trd)
            r_tr, se_tr, _ = pooled_corr_with_day_se(x, y, ~m_trd)
            r_e, se_e, _ = pooled_corr_with_day_se(x, y, m_ext)
            r_er, se_er, _ = pooled_corr_with_day_se(x, y, ~m_ext)

            rows.append(dict(
                ret_type=rtype,
                bucket=bname,
                n_obs=n_all,
                all_ac1=r_all, all_se=se_all,
                held_ac1=r_h, held_se=se_h,
                rest_held_ac1=r_hr, rest_held_se=se_hr,
                diff_held_rest=r_h - r_hr,
                traded_ac1=r_t, nontraded_ac1=r_tr,
                ext6_ac1=r_e, mid6_ac1=r_er,
            ))

    # Minute-by-minute profile from 15:15 to 15:29 (across closes 15:15..15:28)
    mrows = []
    sub_raw = r1_raw[idx_days]
    sub_xs = r1_xs[idx_days]
    for slot_close in range(360, 374):
        m = slot_close - 1
        x_r, y_r = sub_raw[:, [m], :], sub_raw[:, [m + 1], :]
        x_x, y_x = sub_xs[:, [m], :], sub_xs[:, [m + 1], :]
        m_all = np.ones(x_r.shape, dtype=bool)
        m_h = np.broadcast_to(held[:, None, :], x_r.shape)
        ra, sea, _ = pooled_corr_with_day_se(x_r, y_r, m_all)
        rh, _, _ = pooled_corr_with_day_se(x_r, y_r, m_h)
        rr, _, _ = pooled_corr_with_day_se(x_r, y_r, ~m_h)
        xa, sexa, _ = pooled_corr_with_day_se(x_x, y_x, m_all)
        xh, _, _ = pooled_corr_with_day_se(x_x, y_x, m_h)
        xr, _, _ = pooled_corr_with_day_se(x_x, y_x, ~m_h)
        mrows.append(dict(
            pivot_close=slot_to_str(slot_close),
            transition=f"{slot_to_str(slot_close)} -> {slot_to_str(slot_close + 1)}",
            raw_all=ra, raw_se=sea, raw_held=rh, raw_rest=rr,
            xs_all=xa, xs_se=sexa, xs_held=xh, xs_rest=xr,
        ))

    return pd.DataFrame(rows), pd.DataFrame(mrows)


def plot_decay(decay_oos: pd.DataFrame, out_path: Path):
    """Plot gross bps/day vs execution minute for both signal times with +-1.96 NW SE bands."""
    fig, axs = plt.subplots(1, 2, figsize=(11.2, 4.7), sharey=True)
    colors = {"15:19": "#1f6fb2", "15:18": "#d95f02"}
    labels = {"15:19": "Signal at 15:19 close (baseline)", "15:18": "Signal at 15:18 close (skip-bar)"}

    slots = list(range(363, 375))
    tick_labels = [slot_to_str(s) for s in slots]

    for ax, (book_key, title) in zip(axs, [("selected_market", "Selected book (market, last30 k=3/5)"),
                                           ("ensemble", "Ensemble (36 multi-day market books)")]):
        sub_b = decay_oos[decay_oos["book"] == book_key]
        cost_ref = float(sub_b[sub_b["signal"] == "15:19"]["cost_bps"].iloc[0])

        for sig in ("15:19", "15:18"):
            col = colors[sig]
            sc = sub_b[(sub_b["signal"] == sig) & (sub_b["price_type"] == "close")].sort_values("exec_slot")
            so = sub_b[(sub_b["signal"] == sig) & (sub_b["price_type"] == "open")].sort_values("exec_slot")

            x_c = sc["exec_slot"].to_numpy(float)
            y_c = sc["gross_bps"].to_numpy(float)
            se_c = sc["gross_se"].to_numpy(float)

            ax.fill_between(x_c, y_c - 1.96 * se_c, y_c + 1.96 * se_c,
                            color=col, alpha=0.14, linewidth=0)
            ax.plot(x_c, y_c, color=col, lw=2.1, marker="o", ms=5.0,
                    label=f"{labels[sig]} — close", zorder=4)

            # Plot open fills slightly to the left of their bar close (open is at HH:MM:00, close at HH:MM:59)
            x_o = so["exec_slot"].to_numpy(float) - 0.30
            y_o = so["gross_bps"].to_numpy(float)
            ax.scatter(x_o, y_o, facecolors="white", edgecolors=col, s=26, linewidths=1.3,
                       marker="D", zorder=5, label=f"{labels[sig]} — open")

        ax.axhline(0.0, color="#666666", lw=0.9, ls=":")
        ax.axhline(cost_ref, color="#333333", lw=1.1, ls="--",
                   label=f"6.5 bps cost ({cost_ref:.2f} bps/d)")
        ax.axvspan(363.5, 364.5, color="#e8eef5", alpha=0.45, zorder=0)
        ax.text(364.0, -5.6, "skipped\n15:19", ha="center", va="bottom",
                fontsize=7.5, color="#556677")

        ax.set_title(title, fontsize=10.5, pad=8)
        ax.set_xlabel("Execution minute (bar close at tick; bar open diamond slightly left)", fontsize=9)
        ax.set_xticks(slots)
        ax.set_xticklabels(tick_labels, rotation=45, ha="right", fontsize=8.5)
        ax.set_xlim(362.5, 374.6)
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(axis="y", color="#e6e6e6", lw=0.8)

    axs[0].set_ylabel("OOS gross return (bps/day, ±1.96 NW SE)", fontsize=9.5)
    axs[0].set_ylim(-6.2, 13.0)

    # Deduplicated legend below both panels
    h, l = axs[0].get_legend_handles_labels()
    # Replace book-specific cost label with generic cost description in shared legend
    l = ["6.5 bps cost break-even (dashed)" if s.startswith("6.5 bps cost") else s for s in l]
    fig.legend(h, l, loc="lower center", ncol=3, frameon=False, fontsize=8.2,
               bbox_to_anchor=(0.5, -0.01))
    fig.suptitle("E18: Minute-by-minute gross P&L decay in the pre-break closing window (OOS, n=512)",
                 fontsize=11.5, y=0.98)
    fig.tight_layout(rect=(0.0, 0.11, 1.0, 0.94))
    fig.savefig(out_path, dpi=180, bbox_inches="tight")
    plt.close(fig)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    p_full = panel.load()
    pre = p_full.days < BREAK
    p = panel.Panel(
        p_full.days[pre], p_full.symbols,
        p_full.o[pre], p_full.h[pre], p_full.l[pre], p_full.c[pre], p_full.v[pre],
        p_full.n_bars[pre],
    )
    cols = [p.sym(s) for s in panel.BANKS]

    # 0. Bar-timestamp convention check
    ts_info = check_timestamp_convention(p)

    # Windows (all strictly pre-break)
    oos_mask = (p.days > DESIGN_END)
    full_mask = (np.arange(len(p.days)) >= CC.CD.START)
    e11_mask = (p.days >= pd.Timestamp("2024-07-02"))  # E11's 511-day pre-break OOS window
    windows = [
        ("OOS (pre-break)", oos_mask),
        ("Full sample (pre-break)", full_mask),
    ]

    # Build books once for signal at 15:19 (offset=11, slot=364) and signal at 15:18 (offset=12, slot=363)
    built = {}
    for off, sig_label in [(11, "15:19"), (12, "15:18")]:
        slots, scores, ws_sel, ws_ens = build_books_at_offset(p, cols, off)
        built[sig_label] = dict(
            offset=off,
            slot=int(slots[0]),
            scores=scores,
            books={
                "selected_market": (ws_sel, [scores["last30"]]),
                "ensemble": (ws_ens, [scores[k] for k in SCORE_NAMES]),
            },
        )

    # Assertion: reproduce E11's 5.78 bps/day gross and 10.07 bps break-even
    ws_sel_1519, sc_sel_1519 = built["15:19"]["books"]["selected_market"]
    e11_chk = evaluate_execution(ws_sel_1519, sc_sel_1519, p.c[:, 364, :], cols, p.days, e11_mask)
    oos_chk = evaluate_execution(ws_sel_1519, sc_sel_1519, p.c[:, 364, :], cols, p.days, oos_mask)
    assert abs(e11_chk["gross_bps"] - 5.78) < 0.02, f"E11 511d gross mismatch: {e11_chk['gross_bps']}"
    assert abs(e11_chk["be_bps"] - 10.07) < 0.05, f"E11 511d BE mismatch: {e11_chk['be_bps']}"
    assert abs(oos_chk["gross_bps"] - 5.78) < 0.10, f"512d OOS gross mismatch: {oos_chk['gross_bps']}"
    assert abs(oos_chk["be_bps"] - 10.07) < 0.15, f"512d OOS BE mismatch: {oos_chk['be_bps']}"

    # 1. Skip-bar test (unified code path with baseline)
    skip_specs = [
        ("baseline: 15:19 sig -> 15:19 close (E11)", "15:19", 364, "close"),
        ("baseline: 15:19 sig -> 15:20 open (mkt fill)", "15:19", 365, "open"),
        ("baseline: 15:19 sig -> 15:20 close", "15:19", 365, "close"),
        ("baseline: 15:19 sig -> 15:29 close (last bar)", "15:19", 374, "close"),
        ("15:18 sig -> 15:18 close (same-bar ref)", "15:18", 363, "close"),
        ("15:18 sig -> 15:19 open (next-bar ref)", "15:18", 364, "open"),
        ("skip-bar (a): 15:18 sig -> 15:20 open", "15:18", 365, "open"),
        ("skip-bar (b): 15:18 sig -> 15:20 close", "15:18", 365, "close"),
        ("15:18 sig -> 15:29 close (last bar)", "15:18", 374, "close"),
    ]
    skip_rows = []
    for wname, wmask in windows:
        for bname in ("selected_market", "ensemble"):
            for label, sig_lbl, eslot, ptype in skip_specs:
                ws, sc_ic = built[sig_lbl]["books"][bname]
                px_mat = p.c[:, eslot, :] if ptype == "close" else p.o[:, eslot, :]
                res = evaluate_execution(ws, sc_ic, px_mat, cols, p.days, wmask)
                skip_rows.append(dict(
                    window=wname, book=bname, variant=label,
                    signal=sig_lbl, exec_time=f"{slot_to_str(eslot)} {ptype}",
                    **res,
                ))
    skip_df = pd.DataFrame(skip_rows)
    skip_df.to_csv(OUT / "skipbar.csv", index=False)

    # 2. Minute-by-minute decay
    decay_rows = []
    for wname, wmask in windows:
        for bname in ("selected_market", "ensemble"):
            for sig_lbl in ("15:19", "15:18"):
                ws, sc_ic = built[sig_lbl]["books"][bname]
                sig_slot = built[sig_lbl]["slot"]
                # Closes from sig_slot .. 374, opens from sig_slot+1 .. 374
                for eslot in range(sig_slot, 375):
                    if eslot > sig_slot:
                        res_o = evaluate_execution(ws, sc_ic, p.o[:, eslot, :], cols, p.days, wmask)
                        decay_rows.append(dict(
                            window=wname, book=bname, signal=sig_lbl,
                            exec_slot=eslot, exec_min=slot_to_str(eslot), price_type="open",
                            exec_time=f"{slot_to_str(eslot)} open", **res_o,
                        ))
                    res_c = evaluate_execution(ws, sc_ic, p.c[:, eslot, :], cols, p.days, wmask)
                    decay_rows.append(dict(
                        window=wname, book=bname, signal=sig_lbl,
                        exec_slot=eslot, exec_min=slot_to_str(eslot), price_type="close",
                        exec_time=f"{slot_to_str(eslot)} close", **res_c,
                    ))
    decay_df = pd.DataFrame(decay_rows)
    decay_df.to_csv(OUT / "decay.csv", index=False)

    # Plot decay.png (OOS headline)
    plot_decay(decay_df[decay_df["window"] == "OOS (pre-break)"], OUT / "decay.png")

    # 3. Additive log-return P&L legs (15:19 signal / 15:19 close execution)
    leg_frames = []
    simple_refs = {}
    for wname, wmask in windows:
        for bname in ("selected_market", "ensemble"):
            ws, _ = built["15:19"]["books"][bname]
            ldf, sm = compute_pnl_legs(p, ws, wmask)
            ldf.insert(0, "book", bname)
            ldf.insert(0, "window", wname)
            leg_frames.append(ldf)
            simple_refs[(wname, bname)] = sm
    legs_df = pd.concat(leg_frames, ignore_index=True)
    legs_df.to_csv(OUT / "pnl_legs.csv", index=False)

    # 4. Bounce diagnostic
    w_sel_1519 = built["15:19"]["books"]["selected_market"][0][0]
    sc_last30_1519 = built["15:19"]["scores"]["last30"]
    bounce_frames, min_frames = [], []
    for wname, wmask in windows:
        bdf, mdf = compute_bounce_diagnostic(p, cols, w_sel_1519, sc_last30_1519, wmask)
        bdf.insert(0, "window", wname)
        mdf.insert(0, "window", wname)
        bounce_frames.append(bdf)
        min_frames.append(mdf)
    bounce_df = pd.concat(bounce_frames, ignore_index=True)
    bounce_min_df = pd.concat(min_frames, ignore_index=True)
    bounce_df.to_csv(OUT / "bounce.csv", index=False)
    bounce_min_df.to_csv(OUT / "bounce_by_minute.csv", index=False)

    # --- Build report.md ---
    def fmt_skip(wname, bname):
        sub = skip_df[(skip_df["window"] == wname) & (skip_df["book"] == bname)][
            ["variant", "days", "gross_bps", "gross_se", "cost_bps", "net_bps",
             "net_t", "net_sr", "be_bps", "ic", "ic_t"]
        ]
        return md(sub, index=False, fmt="{:.2f}")

    def fmt_decay(wname, bname, sig_lbl):
        sub = decay_df[
            (decay_df["window"] == wname) & (decay_df["book"] == bname) & (decay_df["signal"] == sig_lbl)
        ][["exec_time", "gross_bps", "gross_se", "net_bps", "be_bps", "net_sr", "net_t", "ic", "ic_t"]]
        return md(sub, index=False, fmt="{:.2f}")

    def fmt_legs(wname, bname):
        sub = legs_df[(legs_df["window"] == wname) & (legs_df["book"] == bname)][
            ["leg", "days", "mean_bps", "nw_se", "nw_t", "share_pct"]
        ]
        return md(sub, index=False, fmt="{:.2f}")

    def fmt_bounce(wname, rtype):
        sub = bounce_df[(bounce_df["window"] == wname) & (bounce_df["ret_type"] == rtype)][
            ["bucket", "n_obs", "all_ac1", "all_se", "held_ac1", "rest_held_ac1",
             "diff_held_rest", "traded_ac1", "nontraded_ac1", "ext6_ac1", "mid6_ac1"]
        ]
        return md(sub, index=False, fmt="{:.4f}")

    lines = [
        "# E18: Skip-bar test, minute-by-minute decay, P&L legs, and bounce diagnostic",
        "",
        f"Pre-break 375-bar sessions only (`{ts_info['first_day']}` .. `{ts_info['last_day']}`, "
        f"{ts_info['pre_days']} sessions, all `n_bars == 375`). Headline window: OOS "
        f"(`p.days > {DESIGN_END}`, {int(oos_mask.sum())} days, `2024-07-01` .. `2026-07-31`). "
        f"Secondary window: full trading sample from `START = {CC.CD.START}` "
        f"({int(full_mask.sum())} days, `{p.days[CC.CD.START].date()}` .. `2026-07-31`). "
        "Cost: 6.5 bps all-in round trip (3.25 bps per side on every unit traded, no futures carry; "
        "identical to E11).",
        "",
        "## 0. Bar-timestamp convention and E11 baseline check",
        "",
        f"- **Left-labeled (start-of-minute) timestamps confirmed.** Pre-break NSE continuous "
        f"trading runs 09:15:00--15:30:00 (375 minutes). Both raw Kotak candles "
        f"(`{ts_info['raw_pre_file']}`: `{ts_info['raw_pre_min_hm']}` .. `{ts_info['raw_pre_max_hm']}`, "
        f"0 bars at `15:30`) and cleaned 1-minute parquets (`{ts_info['clean_min_hm']}` .. "
        f"`{ts_info['clean_max_hm']}`, {ts_info['clean_n_1530']} bars at `15:30`) carry 375 bars per "
        "pre-break session; post-break 360-bar raw files "
        f"(`{ts_info['raw_post_file']}`) run `{ts_info['raw_post_min_hm']}` .. `{ts_info['raw_post_max_hm']}` "
        "(0 bars at `15:15`). Thus bar `15:19` (slot `364 = n_bars - 11`) covers **15:19:00--15:19:59**, "
        "bar `15:18` (slot `363 = n_bars - 12`) covers **15:18:00--15:18:59**, bar `15:20` (slot `365`) "
        "covers **15:20:00--15:20:59**, and bar `15:29` (slot `374`) covers **15:29:00--15:29:59**.",
        f"- **Close-to-next-open gap:** across pre-break bank bars, `|log(O[t+1]/C[t])|` is 0.00 bps "
        f"median ({ts_info['frac_zero_co_gap']:.1%} exact zeros; mean {ts_info['mean_abs_co_gap_bps']:.2f} bps); "
        f"at `15:19 close -> 15:20 open`, {ts_info['frac_zero_gap_1519_1520']:.1%} are exact zeros "
        f"(mean {ts_info['mean_abs_gap_1519_1520_bps']:.2f} bps).",
        f"- **E11 reproduction check (`selected_market`, 15:19 signal -> 15:19 close):** on E11's "
        f"exact 511-day OOS window (`2024-07-02` .. `2026-07-31`), gross = **{e11_chk['gross_bps']:.2f}** "
        f"bps/day, cost = {e11_chk['cost_bps']:.2f}, net = {e11_chk['net_bps']:.2f}, net SR = "
        f"{e11_chk['net_sr']:.2f}, break-even = **{e11_chk['be_bps']:.2f}** bps (E11 reported 5.78 / "
        f"10.07). On the full 512-day pre-break OOS window (`2024-07-01` .. `2026-07-31`), gross = "
        f"**{oos_chk['gross_bps']:.2f}** bps/day and break-even = **{oos_chk['be_bps']:.2f}** bps.",
        "",
        "## 1. Skip-bar test (OOS headline, then full sample)",
        "",
        "Signal at `15:18` close uses bars through `15:18:59` only (slot `n_bars - 12`). Executing at "
        "`15:20 open` or `15:20 close` skips the entire `15:19` bar.",
        "",
        "### OOS (pre-break, n = 512) — `selected_market`",
        "",
        fmt_skip("OOS (pre-break)", "selected_market"),
        "",
        "### OOS (pre-break, n = 512) — `ensemble`",
        "",
        fmt_skip("OOS (pre-break)", "ensemble"),
        "",
        "### Full sample (pre-break, n = 910) — `selected_market`",
        "",
        fmt_skip("Full sample (pre-break)", "selected_market"),
        "",
        "### Full sample (pre-break, n = 910) — `ensemble`",
        "",
        fmt_skip("Full sample (pre-break)", "ensemble"),
        "",
        "## 2. Minute-by-minute decay (OOS headline)",
        "",
        "IC is the daily cross-sectional Spearman correlation across the 12 banks against the "
        "`exec -> next-day-exec` return (`last30` score for `selected_market`; equal-weight mean of "
        "the 4 component score ICs for `ensemble`). Full-sample decay is written to `decay.csv`. "
        "Figure: `runs/paper/e18/decay.png`.",
        "",
        "### `selected_market`, signal fixed at 15:19 close (OOS, n = 512)",
        "",
        fmt_decay("OOS (pre-break)", "selected_market", "15:19"),
        "",
        "### `selected_market`, signal fixed at 15:18 close (OOS, n = 512)",
        "",
        fmt_decay("OOS (pre-break)", "selected_market", "15:18"),
        "",
        "### `ensemble`, signal fixed at 15:19 close (OOS, n = 512)",
        "",
        fmt_decay("OOS (pre-break)", "ensemble", "15:19"),
        "",
        "### `ensemble`, signal fixed at 15:18 close (OOS, n = 512)",
        "",
        fmt_decay("OOS (pre-break)", "ensemble", "15:18"),
        "",
        "## 3. Additive log-return P&L legs (15:19 signal / 15:19 close execution)",
        "",
        "All legs use log returns so `(i) + (ii) + (iii) == Total` and `(ia) + (ib) == (i)` identically "
        "on every day (asserted `< 1e-10` bps).",
        "",
        f"### OOS (pre-break, n = 512) — `selected_market` (simple-return gross ref: "
        f"{simple_refs[('OOS (pre-break)', 'selected_market')]:.2f} bps/day)",
        "",
        fmt_legs("OOS (pre-break)", "selected_market"),
        "",
        f"### OOS (pre-break, n = 512) — `ensemble` (simple-return gross ref: "
        f"{simple_refs[('OOS (pre-break)', 'ensemble')]:.2f} bps/day)",
        "",
        fmt_legs("OOS (pre-break)", "ensemble"),
        "",
        f"### Full sample (pre-break, n = 910) — `selected_market` (simple-return gross ref: "
        f"{simple_refs[('Full sample (pre-break)', 'selected_market')]:.2f} bps/day)",
        "",
        fmt_legs("Full sample (pre-break)", "selected_market"),
        "",
        f"### Full sample (pre-break, n = 910) — `ensemble` (simple-return gross ref: "
        f"{simple_refs[('Full sample (pre-break)', 'ensemble')]:.2f} bps/day)",
        "",
        fmt_legs("Full sample (pre-break)", "ensemble"),
        "",
        "## 4. Bounce diagnostic: lag-1 autocorrelation of 1-minute returns",
        "",
        "Pooled `corr(r[m], r[m+1])` where `15:19 -> 15:20` correlates `log(C[15:19]/C[15:18])` with "
        "`log(C[15:20]/C[15:19])` (bounce across the `15:19` close). SEs are day-clustered. "
        "`held` = active `selected_market` positions on day d (~6 banks); `traded` = names with "
        "`|dw_d| > 0`; `ext6` = top-3 and bottom-3 by `last30` score at 15:19.",
        "",
        "### OOS (pre-break, n = 512) — raw 1-minute returns",
        "",
        fmt_bounce("OOS (pre-break)", "raw"),
        "",
        "### OOS (pre-break, n = 512) — cross-sectionally demeaned 1-minute returns",
        "",
        fmt_bounce("OOS (pre-break)", "xs_demeaned"),
        "",
        "### Full sample (pre-break, n = 910) — raw 1-minute returns",
        "",
        fmt_bounce("Full sample (pre-break)", "raw"),
        "",
        "### OOS minute-by-minute lag-1 autocorrelation across the closing window (`15:15`..`15:29`)",
        "",
        md(bounce_min_df[bounce_min_df["window"] == "OOS (pre-break)"].drop(columns=["window"]),
           index=False, fmt="{:.4f}"),
    ]

    write_report("e18", lines)
    print(f"Wrote {OUT / 'report.md'}, CSVs, and {OUT / 'decay.png'}")
    print("\n".join(lines[:55]))


if __name__ == "__main__":
    main()
