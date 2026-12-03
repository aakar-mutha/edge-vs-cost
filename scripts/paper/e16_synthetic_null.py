"""E16: deriving the limit-fill permutation null from synthetic 1-minute bars.

E10 (banks) and E13 (IT/AUTO/PHARMA) found that within-day random permutations of the `last30`
score earn a positive gross Sharpe under the frozen `limit5/mkt` entry (0.16 in IT to 0.85 in
PHARMA; 0.75 in banks) and ~0 under market entry. E15 showed that the null equals per-order fill
gain `A` times daily turnover, yet `A` does not correlate cross-sectionally with bar-based spread
proxies (R^2 <= 0.012).

E16 tests whether the SAME execution engine (`Engine`) and E15 replay reproduce the artifact and
its sector ranking on synthetic 1-minute bars calibrated strictly from raw bar moments (per-minute
volatility, cross-sectional correlation, empirical close-to-open jumps, Abdi-Ranaldo/Roll spread,
intraday U-shaped volatility, kurtosis, and opening-gap return regression) -- never from `A` or
the permutation null itself.

Scenarios (incremental ablation):
  (a) rw             Pure driftless Gaussian random walk (exact Brownian bridge OHLC, no jump, no bounce)
  (b) rw_jump        (a) + empirical close-to-open overnight jump (no bounce)
  (c) rw_bounce      (a) + bid-ask bounce (trades at mid +/- s/2, s = Abdi-Ranaldo spread)
  (d) bounce_jump    (b) + (c) together (martingale mid + overnight jump + bid-ask bounce)
  (e1) uvol_fattail  (d) + empirical intraday U-shaped volatility + Student-t fat tails (still martingale mid)
  (e2) gap_reversion (e1) + empirical overnight-gap-to-morning-20m reversion (raw bar moment, non-martingale)

Also includes an analytic check of optional stopping (E[A] = 0 without bounce; E[A] ~= (s/2) * p_touch
under bid-ask bounce) and a discretization check showing why exact Brownian bridge OHLC is required
instead of coarse discrete sub-minute steps (which suffer Siegmund's -0.583 * delta * p_lim overshoot).

    PYTHONPATH=src python scripts/paper/e16_synthetic_null.py [--reps 20] [--shuffles 20]

Zero-vendor-data replication (no `data/` directory needed):

    PYTHONPATH=src python scripts/paper/e16_synthetic_null.py --standalone [--reps 20] [--shuffles 20]

`--standalone` calibrates the generator from the published summary moments in
`runs/paper/e16/calibration.csv`, compares against `runs/paper/e16/real_targets.csv`, and writes to
`runs/paper/e16_standalone/` (or `--out PATH`); it never overwrites `runs/paper/e16/`. The few inputs
the published CSV does not carry are replaced by documented parametric stand-ins (see
`standalone_spec`), which only affect scenarios (b), (e1) and (e2).
"""
import argparse
import subprocess
import sys
import time
import warnings
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from scipy import special, stats as ss

sys.path[:0] = ["scripts/paper", "scripts"]
import classical_common as CC  # noqa: E402
from common import RUNS, md, provenance, sharpe, write_report  # noqa: E402
from e5_sectors import CLEAN_SEC, LATEST_START, MIN_STOCKS, clean_sector  # noqa: E402
from e15_fill_spread import LIMIT_BPS, TTL, replay as e15_replay  # noqa: E402
from edge_vs_cost import panel  # noqa: E402
from edge_vs_cost.classical import signals as sg  # noqa: E402
from edge_vs_cost.classical.evaluate import DESIGN_END  # noqa: E402
from edge_vs_cost.classical.portfolio import rank_book  # noqa: E402
from edge_vs_cost.config import CONFIGS, load_config  # noqa: E402
from edge_vs_cost.engine import Engine  # noqa: E402

OUT = RUNS / "e16"
SECTORS = ["BANKS", "IT", "AUTO", "PHARMA"]
SCENARIOS = [
    ("a_rw", "(a) Pure RW"),
    ("b_jump", "(b) RW + jump"),
    ("c_bounce", "(c) RW + bounce"),
    ("d_bounce_jump", "(d) Bounce + jump"),
    ("e1_uvol_t", "(e1) + U-vol & fat tails"),
    ("e2_gap_rev", "(e2) + Gap reversion"),
]


@dataclass
class SectorSpec:
    name: str
    symbols: list[str]
    days: pd.DatetimeIndex
    n_bars: np.ndarray            # (D,) int32
    slots: np.ndarray             # (D,) int
    tradable: np.ndarray | None   # (D, S) bool, or None for BANKS
    oos_mask: np.ndarray          # (D,) bool: days > DESIGN_END and d >= START
    first_day: pd.Timestamp
    # Calibrated raw bar moments (NEVER from A or the null)
    sig_obs: float                # 1-min close-to-close return sd (decimal)
    s_ar: float                   # median daily Abdi-Ranaldo spread (decimal)
    s_roll: float                 # median daily Roll spread (decimal)
    sig_eff: float                # efficient 1-min mid vol = sqrt(sig_obs^2 - s_ar^2 / 2)
    chol: np.ndarray              # (S, S) Cholesky factor of 1-min cross-sectional corr matrix
    mean_xs_corr: float           # mean off-diagonal 1-min correlation
    u_prof: np.ndarray            # (375,) RMS-normalized intraday volatility profile
    kurt_ex: float                # excess kurtosis of de-seasonalized 1-min returns
    t_df: float                   # calibrated Student-t df (> 4)
    gaps: np.ndarray              # (N_gap, S) empirical close-to-open log gap vectors
    gap_mean_bps: float
    gap_sd_bps: float
    beta_b0: float                # OLS slope of bar-0 (09:15->09:16) return on overnight gap
    rho_b0: float                 # corr(gap, bar-0 return)
    beta_m19: float               # OLS slope of bars 1..19 (09:16->09:35) return on overnight gap
    rho_m19: float                # corr(gap, bars 1..19 return)
    ac1_obs: float                # mean daily 1-min lag-1 autocorrelation
    start: int | None = None      # first traded day index (None -> CC.CD.START, as in the paper)


def load_real_panels() -> dict[str, tuple[panel.Panel, list[str], np.ndarray | None]]:
    """Load the exact 4 real panels used by E10/E13/E15."""
    cfg = load_config()
    sec = yaml.safe_load((CONFIGS / "sectors.yaml").read_text())
    bhav = {k: v.get("bhav_close") for k, v in sec["symbols"].items()}
    out = {}
    pb = panel.load()
    banks = [s for s in panel.BANKS if s in pb.symbols]
    # Keep only the 12 banks in a clean 12-stock panel (indices are never traded)
    bcols = [pb.sym(s) for s in banks]
    pb12 = panel.Panel(pb.days, banks, pb.o[:, :, bcols], pb.h[:, :, bcols],
                       pb.l[:, :, bcols], pb.c[:, :, bcols], pb.v[:, :, bcols], pb.n_bars)
    out["BANKS"] = (pb12, banks, None)
    for name in ("IT", "AUTO", "PHARMA"):
        syms = sec["sectors"][name]
        cl, _ = clean_sector(syms, cfg, bhav)
        ok = cl[(cl.status == "ok") & (pd.to_datetime(cl.first_day) <= LATEST_START)].symbol.tolist()
        assert len(ok) >= MIN_STOCKS, (name, len(ok))
        p = panel.build_panel(ok, CLEAN_SEC, min_symbols=MIN_STOCKS)
        slots = sg.decision_slots(p)
        tr = np.isfinite(p.c[np.arange(len(p.days)), slots])
        out[name] = (p, ok, tr)
    return out


def calibrate_sector(name: str, p: panel.Panel, syms: list[str],
                     tradable: np.ndarray | None) -> SectorSpec:
    """Calibrate all synthetic generator parameters strictly from raw bar moments."""
    D, M, S = p.c.shape
    nb = p.n_bars
    slots = sg.decision_slots(p)
    oos_mask = (p.days > DESIGN_END) & (np.arange(D) >= CC.CD.START)

    slot_v = np.zeros(M)
    slot_n = np.zeros(M)
    r_full_days = []
    ar_vals, roll_vals, ac1_vals = [], [], []
    gaps, b0_list, m19_list = [], [], []

    for d in range(D):
        n = int(nb[d])
        lc = np.log(p.c[d, :n, :])
        lh = np.log(p.h[d, :n, :])
        ll = np.log(p.l[d, :n, :])
        r = np.diff(lc, axis=0)  # (n-1, S)
        v = np.nanmean(r ** 2, axis=1)
        okv = np.isfinite(v)
        slot_v[1:n][okv] += v[okv]
        slot_n[1:n][okv] += 1
        if np.isfinite(r).all():
            r_full_days.append(r)

        eta = 0.5 * (lh + ll)
        for j in range(S):
            if np.isfinite(lc[:, j]).all() and np.isfinite(eta[:, j]).all():
                ar = 4.0 * np.mean((lc[:-1, j] - eta[:-1, j]) * (lc[:-1, j] - eta[1:, j]))
                rj = r[:, j]
                cv = np.cov(rj[1:], rj[:-1])[0, 1]
                ar_vals.append(np.sqrt(max(ar, 0.0)))
                roll_vals.append(2.0 * np.sqrt(max(-cv, 0.0)))
                sd_j = rj.std()
                if sd_j > 0:
                    ac1_vals.append(cv / (sd_j ** 2))

        if d + 1 < D:
            g = np.log(p.o[d + 1, 0, :]) - lc[-1]
            b0 = np.log(p.c[d + 1, 0, :]) - np.log(p.o[d + 1, 0, :])
            m19 = np.log(p.o[d + 1, 20, :]) - np.log(p.c[d + 1, 0, :])
            if np.isfinite(g).all() and np.isfinite(b0).all() and np.isfinite(m19).all():
                gaps.append(g)
                b0_list.append(b0)
                m19_list.append(m19)

    slot_sd = np.sqrt(np.maximum(slot_v / np.maximum(slot_n, 1), 1e-12))
    slot_sd[0] = slot_sd[1]
    sig_obs = float(np.sqrt(np.mean(slot_v[1:] / np.maximum(slot_n[1:], 1))))
    u_prof = slot_sd / np.sqrt(np.mean(slot_sd ** 2))

    # Cross-sectional correlation and excess kurtosis of de-seasonalized 1-min returns
    R = np.vstack(r_full_days)
    corr = np.corrcoef(R.T)
    # Regularize slightly if needed for Cholesky
    eig_min = np.linalg.eigvalsh(corr).min()
    if eig_min < 1e-4:
        corr = 0.99 * corr + 0.01 * np.eye(S)
    chol = np.linalg.cholesky(corr)
    mean_xs_corr = float(corr[~np.eye(S, dtype=bool)].mean())

    # De-seasonalized kurtosis across all full days
    r_deseas = []
    for d in range(D):
        n = int(nb[d])
        lc = np.log(p.c[d, :n, :])
        r = np.diff(lc, axis=0) / np.maximum(u_prof[1:n, None], 1e-6)
        r = r[np.isfinite(r)]
        if r.size:
            r_deseas.append(r)
    r_deseas = np.concatenate(r_deseas)
    # Trim extreme 0.01% data glitches before estimating Student-t kurtosis
    qlo, qhi = np.percentile(r_deseas, [0.01, 99.99])
    r_trim = r_deseas[(r_deseas >= qlo) & (r_deseas <= qhi)]
    kurt_ex = float(ss.kurtosis(r_trim, fisher=True))
    t_df = float(np.clip(4.0 + 6.0 / max(kurt_ex, 0.25), 4.3, 30.0))

    s_ar = float(np.median(ar_vals))
    s_roll = float(np.median(roll_vals))
    sig_eff = float(np.sqrt(max(sig_obs ** 2 - 0.5 * s_ar ** 2, 1e-12)))

    G = np.array(gaps, dtype=np.float64)
    B0 = np.array(b0_list, dtype=np.float64)
    M19 = np.array(m19_list, dtype=np.float64)
    gf, b0f, m19f = G.ravel(), B0.ravel(), M19.ravel()
    var_g = float(np.var(gf))
    beta_b0 = float(np.cov(gf, b0f)[0, 1] / var_g)
    rho_b0 = float(np.corrcoef(gf, b0f)[0, 1])
    beta_m19 = float(np.cov(gf, m19f)[0, 1] / var_g)
    rho_m19 = float(np.corrcoef(gf, m19f)[0, 1])

    return SectorSpec(
        name=name, symbols=syms, days=p.days, n_bars=nb.copy(), slots=slots.copy(),
        tradable=None if tradable is None else tradable.copy(),
        oos_mask=oos_mask, first_day=p.days[CC.CD.START],
        sig_obs=sig_obs, s_ar=s_ar, s_roll=s_roll, sig_eff=sig_eff,
        chol=chol, mean_xs_corr=mean_xs_corr, u_prof=u_prof,
        kurt_ex=kurt_ex, t_df=t_df, gaps=G,
        gap_mean_bps=float(1e4 * gf.mean()), gap_sd_bps=float(1e4 * gf.std()),
        beta_b0=beta_b0, rho_b0=rho_b0, beta_m19=beta_m19, rho_m19=rho_m19,
        ac1_obs=float(np.mean(ac1_vals)),
    )


def generate_synthetic_panel(spec: SectorSpec, scenario: str,
                             rng: np.random.Generator) -> panel.Panel:
    """Generate a synthetic (D, 375, S) Panel matching the real calendar, n_bars, and tradable mask."""
    D = len(spec.days)
    M = panel.SLOTS
    S = len(spec.symbols)
    nb = spec.n_bars

    use_jump = scenario in ("b_jump", "d_bounce_jump", "e1_uvol_t", "e2_gap_rev")
    use_bounce = scenario in ("c_bounce", "d_bounce_jump", "e1_uvol_t", "e2_gap_rev")
    use_uvol_t = scenario in ("e1_uvol_t", "e2_gap_rev")
    use_gap_rev = scenario == "e2_gap_rev"

    base_sig = spec.sig_eff if use_bounce else spec.sig_obs
    half_s = 0.5 * spec.s_ar if use_bounce else 0.0

    # Per-slot volatility scale (D, M)
    if use_uvol_t:
        slot_sig = base_sig * spec.u_prof[None, :]  # (1, M)
    else:
        slot_sig = np.full((1, M), base_sig, dtype=np.float64)

    # Correlated standard normal draws: (D, M, S)
    z = rng.standard_normal((D, M, S)) @ spec.chol.T

    # Scale mixture for Student-t fat tails (unit variance: w = (df-2)/chi2(df))
    if use_uvol_t:
        df = spec.t_df
        chi2 = rng.chisquare(df, size=(D, M, 1))
        w_scale = np.minimum((df - 2.0) / chi2, 100.0)  # (D, M, 1), E[w_scale] ~= 1, guard extreme spikes
        bar_sig = slot_sig[:, :, None] * np.sqrt(w_scale)  # (D, M, 1)
    else:
        bar_sig = np.broadcast_to(slot_sig[:, :, None], (D, M, 1))

    inc = z * bar_sig                                # (D, M, S) zero-mean efficient mid increments

    # Empirical overnight close-to-open jumps (day-vectors preserve cross-sectional covariance)
    gap_mat = np.zeros((D, S), dtype=np.float64)
    if use_jump:
        idx = rng.integers(0, len(spec.gaps), size=D - 1)
        gap_mat[1:] = spec.gaps[idx]

    # Opening-gap reversion in (e2): bar 0 and bars 1..19
    if use_gap_rev:
        # Preserve bar variance: scale residual innovation by sqrt(1 - rho^2)
        sc0 = np.sqrt(max(1.0 - spec.rho_b0 ** 2, 0.05))
        sc19 = np.sqrt(max(1.0 - spec.rho_m19 ** 2, 0.05))
        inc[1:, 0, :] = spec.beta_b0 * gap_mat[1:] + sc0 * inc[1:, 0, :]
        inc[1:, 1:20, :] = (spec.beta_m19 / 19.0) * gap_mat[1:, None, :] + sc19 * inc[1:, 1:20, :]
        # Effective bridge vol for the Brownian bridge on those bars
        bridge_sig = np.broadcast_to(bar_sig, (D, M, 1)).copy()
        bridge_sig[1:, 0, :] *= sc0
        bridge_sig[1:, 1:20, :] *= sc19
    else:
        bridge_sig = bar_sig

    # Mask out inactive bars beyond n_bars[d] before cumulative sum so day boundaries align cleanly
    slot_grid = np.arange(M)[None, :]
    active = slot_grid < nb[:, None]                 # (D, M)
    inc_masked = np.where(active[:, :, None], inc, 0.0)

    # Build continuous log efficient mid path across active bars + overnight jumps at bar 0
    # day_ret[d] = sum of active increments on day d
    day_ret = inc_masked.sum(axis=1)                 # (D, S)
    # Start-of-day log mid open for day d:
    # mo[0, 0] = log(1000.0); mo[d, 0] = mc[d-1, nb[d-1]-1] + gap_mat[d]
    start_open = np.empty((D, S), dtype=np.float64)
    start_open[0] = np.log(1000.0)
    if D > 1:
        start_open[1:] = start_open[0] + np.cumsum(day_ret[:-1] + gap_mat[1:], axis=0)

    intra_cum = np.cumsum(inc_masked, axis=1)        # (D, M, S)
    mc = start_open[:, None, :] + intra_cum          # bar close efficient mid
    mo = mc - inc_masked                             # bar open efficient mid

    # Exact continuous-time Brownian bridge high & low given (mo, mc) and conditional bar vol
    u1 = rng.uniform(1e-12, 1.0, size=(D, M, S))
    u2 = rng.uniform(1e-12, 1.0, size=(D, M, S))
    var_bar = bridge_sig ** 2                        # (D, M, 1)
    dr2 = inc_masked ** 2
    mh = 0.5 * (mo + mc + np.sqrt(dr2 - 2.0 * var_bar * np.log(u1)))
    ml = 0.5 * (mo + mc - np.sqrt(dr2 - 2.0 * var_bar * np.log(u2)))

    # Add bid-ask bounce on printed trade prices if enabled
    if use_bounce:
        qo = np.where(rng.random((D, M, S)) < 0.5, -1.0, 1.0)
        qc = np.where(rng.random((D, M, S)) < 0.5, -1.0, 1.0)
        lo = mo + half_s * qo
        lc = mc + half_s * qc
        lh = mh + half_s
        ll = ml - half_s
    else:
        lo, lh, ll, lc = mo, mh, ml, mc

    o = np.exp(lo)
    h = np.exp(lh)
    l = np.exp(ll)
    c = np.exp(lc)

    # Apply exact calendar mask (n_bars) and day-varying tradable mask
    valid = active[:, :, None]
    if spec.tradable is not None:
        valid = valid & spec.tradable[:, None, :]
    o = np.where(valid, o, np.nan)
    h = np.where(valid, h, np.nan)
    l = np.where(valid, l, np.nan)
    c = np.where(valid, c, np.nan)

    v = np.zeros_like(c)
    return panel.Panel(spec.days, spec.symbols, o, h, l, c, v, nb.copy())


def replay_panel_vec(p: panel.Panel, spec: SectorSpec) -> dict[str, float]:
    """Vectorized exact E15 limit5/mkt replay over OOS days.

    Returns mean A_bps, fill_rate, breakdown of fill types (p_d0_touch, p_gap_open, p_d1_touch,
    p_open_other, p_exp), and empirical synthetic AR / Roll spread estimates on OOS days.
    """
    D, _, S = p.c.shape
    days = np.flatnonzero(spec.oos_mask)
    days = days[days + 1 < D]                        # need day d+1 for the 30-bar TTL window
    slots = spec.slots[days]                         # (N_d,)
    N_d = len(days)

    # Build (N_d, TTL+1, S) windows: 10 bars on day d (slot+1 .. slot+10) + 21 bars on day d+1 (0..20)
    # Verify n_bars[d] - (slot + 1) == 10 always (DECISION_OFFSET = 11)
    d0_offs = slots[:, None] + np.arange(1, 11)[None, :]  # (N_d, 10)
    d1_offs = np.arange(0, TTL + 1 - 10)[None, :]         # (1, 21)
    d_idx0 = days[:, None]
    d_idx1 = (days + 1)[:, None]

    ow = np.concatenate([p.o[d_idx0, d0_offs, :], p.o[d_idx1, d1_offs, :]], axis=1)  # (N_d, 31, S)
    hw = np.concatenate([p.h[d_idx0, d0_offs, :], p.h[d_idx1, d1_offs, :]], axis=1)
    lw = np.concatenate([p.l[d_idx0, d0_offs, :], p.l[d_idx1, d1_offs, :]], axis=1)
    c0 = p.c[days, slots, :]                                                          # (N_d, S)

    ok = np.isfinite(c0) & np.isfinite(ow).all(axis=1)
    if spec.tradable is not None:
        ok = ok & spec.tradable[days, :]

    mkt = ow[:, 0, :]
    lb = c0 * (1.0 - LIMIT_BPS * 1e-4)
    ls = c0 * (1.0 + LIMIT_BPS * 1e-4)

    ii, jj = np.indices((N_d, S))

    # Buy side
    hit_bo = ow[:, :TTL, :] <= lb[:, None, :]
    hit_bl = lw[:, :TTL, :] < lb[:, None, :]
    hit_b = hit_bo | hit_bl
    any_b = hit_b.any(axis=1)
    kb = np.argmax(hit_b, axis=1)
    is_bo = any_b & hit_bo[ii, kb, jj]
    fb = np.where(any_b, np.where(is_bo, ow[ii, kb, jj], lb), ow[:, TTL, :])

    # Sell side
    hit_so = ow[:, :TTL, :] >= ls[:, None, :]
    hit_sh = hw[:, :TTL, :] > ls[:, None, :]
    hit_s = hit_so | hit_sh
    any_s = hit_s.any(axis=1)
    ks = np.argmax(hit_s, axis=1)
    is_so = any_s & hit_so[ii, ks, jj]
    fs = np.where(any_s, np.where(is_so, ow[ii, ks, jj], ls), ow[:, TTL, :])

    with np.errstate(invalid="ignore", divide="ignore"):
        A = 0.5 * 1e4 * (np.log(mkt / fb) + np.log(fs / mkt))

    A_ok = A[ok]
    # Exact E15 fill_rate check (also track touch vs open vs gap-open vs expiry)
    fr_b = (any_b)[ok].mean()
    fr_s = (any_s)[ok].mean()
    p_touch = 0.5 * ((any_b & ~is_bo)[ok].mean() + (any_s & ~is_so)[ok].mean())
    p_gap_open = 0.5 * ((is_bo & (kb == 10))[ok].mean() + (is_so & (ks == 10))[ok].mean())
    p_open_intra = 0.5 * ((is_bo & (kb != 10))[ok].mean() + (is_so & (ks != 10))[ok].mean())
    p_exp = 1.0 - 0.5 * (fr_b + fr_s)

    # Synthetic spread proxy check on OOS days (vectorized over stocks)
    ar_list, roll_list = [], []
    for d in days[::5]:  # every 5th OOS day (~110 days x 12 stocks = 1,300 stock-days) is plenty fast
        n = int(p.n_bars[d])
        lc = np.log(p.c[d, :n, :])
        lh = np.log(p.h[d, :n, :])
        ll = np.log(p.l[d, :n, :])
        eta = 0.5 * (lh + ll)
        valid_s = np.isfinite(lc).all(axis=0) & np.isfinite(eta).all(axis=0)
        if not valid_s.any():
            continue
        lc, eta = lc[:, valid_s], eta[:, valid_s]
        ar = 4.0 * np.mean((lc[:-1] - eta[:-1]) * (lc[:-1] - eta[1:]), axis=0)
        r = np.diff(lc, axis=0)
        r0 = r[1:] - r[1:].mean(axis=0, keepdims=True)
        r1 = r[:-1] - r[:-1].mean(axis=0, keepdims=True)
        cv = np.mean(r0 * r1, axis=0)
        ar_list.append(1e4 * np.sqrt(np.maximum(ar, 0.0)))
        roll_list.append(1e4 * 2.0 * np.sqrt(np.maximum(-cv, 0.0)))

    return dict(
        A_bps=float(A_ok.mean()),
        fill_rate=float(0.5 * (fr_b + fr_s)),
        p_touch=float(p_touch),
        p_gap_open=float(p_gap_open),
        p_open_intra=float(p_open_intra),
        p_exp=float(p_exp),
        meas_ar=float(np.median(np.concatenate(ar_list))) if ar_list else np.nan,
        meas_roll=float(np.median(np.concatenate(roll_list))) if roll_list else np.nan,
    )


def verify_replay_exact(real_panels: dict, specs: dict[str, SectorSpec]) -> None:
    """Assert that vectorized replay matches E15's scalar replay to machine precision."""
    for name in ("BANKS", "IT"):
        p, syms, tr = real_panels[name]
        spec = specs[name]
        vec = replay_panel_vec(p, spec)
        days = np.flatnonzero(spec.oos_mask)
        a_scalar = []
        for s in range(len(syms)):
            for d in days:
                if tr is not None and not tr[d, s]:
                    continue
                res = e15_replay(p, s, int(d), int(spec.slots[d]))
                if res is None:
                    continue
                mkt, eb, es = res
                a_scalar.append(0.5 * 1e4 * (np.log(mkt / eb) + np.log(es / mkt)))
        diff = abs(vec["A_bps"] - float(np.mean(a_scalar)))
        assert diff < 1e-10, f"Replay mismatch on {name}: vec={vec['A_bps']}, scalar={np.mean(a_scalar)}"


def build_random_books(spec: SectorSpec, n_shuffles: int,
                       rng: np.random.Generator) -> tuple[list[pd.DataFrame], list[pd.DataFrame]]:
    """Build `n_shuffles` within-day random-permutation rank books (limit5/mkt and market).

    Since `rank_book` uses only cross-sectional ranks among tradable stocks, permuting
    `0..S-1` within each day across tradable stocks is identically distributed to permuting
    any tie-free score such as `last30` (as in E10/E13).
    """
    D, S = len(spec.days), len(spec.symbols)
    start = CC.CD.START if spec.start is None else spec.start
    cols = list(range(S))
    lim_books, mkt_books = [], []
    for _ in range(n_shuffles):
        sc = np.full((D, S), np.nan)
        for d in range(start, D):
            if spec.tradable is None:
                sc[d] = rng.permutation(S).astype(float)
            else:
                ok = np.flatnonzero(spec.tradable[d])
                if len(ok) > 0:
                    sc[d, ok] = rng.permutation(len(ok)).astype(float)
        lim_books.append(rank_book(sc, cols, spec.slots, 3, 5, order_kw=CC.CD.LIMIT,
                                   start=start, tradable=spec.tradable))
        mkt_books.append(rank_book(sc, cols, spec.slots, 3, 5, order_kw={},
                                   start=start, tradable=spec.tradable))
    return lim_books, mkt_books


def eval_books(p: panel.Panel, spec: SectorSpec,
               lim_books: list[pd.DataFrame], mkt_books: list[pd.DataFrame]) -> dict[str, float]:
    """Run all random books through the C++ Engine (gross) and summarize OOS & design stats."""
    eng = Engine(p)
    n = len(lim_books)
    rr = eng.run_many(lim_books + mkt_books, CC.GROSS)
    lim_rr, mkt_rr = rr[:n], rr[n:]

    def agg(res_list):
        bps_oos, sr_oos, sd_oos, sr_des, bps_all = [], [], [], [], []
        for r in res_list:
            pnl = r.daily["pnl"]
            pnl = pnl[pnl.index >= spec.first_day]
            d_ser = pnl[pnl.index <= DESIGN_END]
            o_ser = pnl[pnl.index > DESIGN_END]
            bps_oos.append(o_ser.mean())
            sr_oos.append(sharpe(o_ser))
            sd_oos.append(o_ser.std(ddof=1))
            sr_des.append(sharpe(d_ser))
            bps_all.append(pnl.mean())
        return (float(np.mean(bps_oos)), float(np.mean(sr_oos)), float(np.mean(sd_oos)),
                float(np.mean(sr_des)), float(np.mean(bps_all)))

    lb, lsr, lsd, ldes, lall = agg(lim_rr)
    mb, msr, msd, mdes, mall = agg(mkt_rr)
    return dict(
        lim_bps_day=lb, lim_sr_oos=lsr, lim_pnl_sd=lsd, lim_sr_design=ldes, lim_bps_all=lall,
        mkt_bps_day=mb, mkt_sr_oos=msr, mkt_pnl_sd=msd, mkt_sr_design=mdes, mkt_bps_all=mall,
        excess_bps_day=lb - mb,
    )


def analytic_bounce_A(s_bps: float, lim_bps: float, sigma_eff_bps: float, ttl: int = TTL) -> tuple[float, float]:
    """Exact continuous-time martingale + bid-ask bounce formula (no overnight jump).

    Efficient mid m_t is a Brownian motion with per-minute vol sigma_eff_bps.
    Trades print at m_t +/- s/2. At the decision bar close, q_0 in {-1, +1} w.p. 1/2 each:
      - q_0 = -1 (prob 1/2): buy limit is at m_0 - s/2 - lim, touched when mid hits m_0 - lim
        (barrier b_- = lim). Hit probability p_- = erfc(lim / (sigma_eff * sqrt(2 * ttl))).
        On touch, fill price = m_tau - s/2 -> gain +s/2.
      - q_0 = +1 (prob 1/2): buy limit is at m_0 + s/2 - lim.
        * If s <= lim: touched when mid hits m_0 - (lim - s) (barrier b_+ = lim - s).
          Hit probability p_+ = erfc((lim - s) / (sigma_eff * sqrt(2 * ttl))). Gain +s/2 on hit.
        * If s > lim: limit is ALREADY above the current bid m_0 - s/2 at t=0^+!
          If next bar opens at bid (q_o = -1, prob 1/2): fills at o_0 = m_0 - s/2 -> gain +s/2.
          If next bar opens at ask (q_o = +1, prob 1/2): fills at L_b = m_0 + s/2 - lim -> gain lim - s/2.
    By optional stopping on m_t and symmetry between buy and sell, E[A] equals the expected
    half-spread capture above.
    """
    denom = sigma_eff_bps * np.sqrt(2.0 * ttl)
    p_minus = float(special.erfc(lim_bps / denom))
    if s_bps <= lim_bps:
        p_plus = float(special.erfc((lim_bps - s_bps) / denom))
        p_fill = 0.5 * (p_minus + p_plus)
        ea = 0.5 * s_bps * p_fill
    else:
        p_fill = 0.5 * (p_minus + 1.0)
        ea = 0.5 * (0.5 * s_bps * p_minus) + 0.25 * (0.5 * s_bps) + 0.25 * (lim_bps - 0.5 * s_bps)
    return ea, p_fill


def run_analytic_and_discretization_check(rng: np.random.Generator) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compare the analytic bounce formula and discrete-step overshoot against simulation."""
    D, M, S = 2000, 375, 12
    sigma_m = 7.5e-4
    slot = M - 11
    nb = np.full(D, M, dtype=np.int32)
    dummy_days = pd.date_range("2020-01-01", periods=D, freq="B")

    def quick_replay(o, h, l, c):
        ow = np.concatenate([o[:-1, slot + 1:, :], o[1:, :21, :]], axis=1)
        hw = np.concatenate([h[:-1, slot + 1:, :], h[1:, :21, :]], axis=1)
        lw = np.concatenate([l[:-1, slot + 1:, :], l[1:, :21, :]], axis=1)
        c0 = c[:-1, slot, :]
        mkt = ow[:, 0, :]
        lb = c0 * (1.0 - LIMIT_BPS * 1e-4)
        ls = c0 * (1.0 + LIMIT_BPS * 1e-4)
        ii, jj = np.indices((D - 1, S))
        hit_bo = ow[:, :TTL, :] <= lb[:, None, :]
        hit_bl = lw[:, :TTL, :] < lb[:, None, :]
        hit_b = hit_bo | hit_bl
        any_b = hit_b.any(axis=1)
        kb = np.argmax(hit_b, axis=1)
        fb = np.where(any_b, np.where(hit_bo[ii, kb, jj], ow[ii, kb, jj], lb), ow[:, TTL, :])
        hit_so = ow[:, :TTL, :] >= ls[:, None, :]
        hit_sh = hw[:, :TTL, :] > ls[:, None, :]
        hit_s = hit_so | hit_sh
        any_s = hit_s.any(axis=1)
        ks = np.argmax(hit_s, axis=1)
        fs = np.where(any_s, np.where(hit_so[ii, ks, jj], ow[ii, ks, jj], ls), ow[:, TTL, :])
        A = 0.5 * 1e4 * (np.log(mkt / fb) + np.log(fs / mkt))
        return float(A.mean()), float(A.std(ddof=1) / np.sqrt(A.size)), float(0.5 * (any_b.mean() + any_s.mean()))

    # 1. Spread sweep under continuous Brownian bridge mid + bid-ask bounce
    r = rng.normal(0.0, sigma_m, size=(D, M, S))
    mc = np.cumsum(r.reshape(-1, S), axis=0).reshape(D, M, S)
    mo = np.empty_like(mc)
    mo.reshape(-1, S)[0] = 0.0
    mo.reshape(-1, S)[1:] = mc.reshape(-1, S)[:-1]
    u1 = rng.uniform(1e-12, 1.0, size=(D, M, S))
    u2 = rng.uniform(1e-12, 1.0, size=(D, M, S))
    dr2 = (mc - mo) ** 2
    mh = 0.5 * (mo + mc + np.sqrt(dr2 - 2.0 * (sigma_m ** 2) * np.log(u1)))
    ml = 0.5 * (mo + mc - np.sqrt(dr2 - 2.0 * (sigma_m ** 2) * np.log(u2)))

    sweep_rows = []
    for s_bps in (0.0, 2.0, 3.0, 4.0, 6.0):
        half = 0.5 * s_bps * 1e-4
        if s_bps > 0:
            qo = np.where(rng.random((D, M, S)) < 0.5, -1.0, 1.0)
            qc = np.where(rng.random((D, M, S)) < 0.5, -1.0, 1.0)
            lo, lc = mo + half * qo, mc + half * qc
            lh, ll = mh + half, ml - half
        else:
            lo, lh, ll, lc = mo, mh, ml, mc
        a_sim, a_se, fr_sim = quick_replay(np.exp(lo), np.exp(lh), np.exp(ll), np.exp(lc))
        ea_th, fr_th = analytic_bounce_A(s_bps, LIMIT_BPS, sigma_m * 1e4, TTL)
        sweep_rows.append(dict(
            spread_s_bps=s_bps, limit_bps=LIMIT_BPS, sigma_eff_bps=sigma_m * 1e4,
            analytic_fill=fr_th, sim_fill=fr_sim,
            analytic_A_bps=ea_th, sim_A_bps=a_sim, sim_A_se=a_se,
            diff_bps=a_sim - ea_th,
        ))

    # 2. Discretization check on pure RW (s=0): N_sub = 12, 60 vs exact BB (N_sub = inf)
    disc_rows = []
    D_sub = 800
    for nsub in (12, 60):
        dt_sd = sigma_m / np.sqrt(nsub)
        inc = rng.normal(0.0, dt_sd, size=(D_sub, M, nsub, S))
        lp = np.cumsum(inc.reshape(-1, S), axis=0).reshape(D_sub, M, nsub, S)
        lp0 = np.empty((D_sub, M, 1, S))
        lp0.reshape(-1, S)[0] = 0.0
        lp0.reshape(-1, S)[1:] = lp[:, :, -1, :].reshape(-1, S)[:-1]
        allp = np.concatenate([lp0, lp], axis=2)
        o_s, c_s = np.exp(lp0[:, :, 0, :]), np.exp(lp[:, :, -1, :])
        h_s, l_s = np.exp(allp.max(axis=2)), np.exp(allp.min(axis=2))
        # Quick replay on D_sub
        ow = np.concatenate([o_s[:-1, slot + 1:, :], o_s[1:, :21, :]], axis=1)
        hw = np.concatenate([h_s[:-1, slot + 1:, :], h_s[1:, :21, :]], axis=1)
        lw = np.concatenate([l_s[:-1, slot + 1:, :], l_s[1:, :21, :]], axis=1)
        c0 = c_s[:-1, slot, :]
        mkt = ow[:, 0, :]
        lb, ls = c0 * (1.0 - LIMIT_BPS * 1e-4), c0 * (1.0 + LIMIT_BPS * 1e-4)
        ii, jj = np.indices((D_sub - 1, S))
        hit_bo = ow[:, :TTL, :] <= lb[:, None, :]
        hit_bl = lw[:, :TTL, :] < lb[:, None, :]
        hit_b = hit_bo | hit_bl; any_b = hit_b.any(axis=1); kb = np.argmax(hit_b, axis=1)
        fb = np.where(any_b, np.where(hit_bo[ii, kb, jj], ow[ii, kb, jj], lb), ow[:, TTL, :])
        hit_so = ow[:, :TTL, :] >= ls[:, None, :]
        hit_sh = hw[:, :TTL, :] > ls[:, None, :]
        hit_s = hit_so | hit_sh; any_s = hit_s.any(axis=1); ks = np.argmax(hit_s, axis=1)
        fs = np.where(any_s, np.where(hit_so[ii, ks, jj], ow[ii, ks, jj], ls), ow[:, TTL, :])
        A = 0.5 * 1e4 * (np.log(mkt / fb) + np.log(fs / mkt))
        fr = float(0.5 * (any_b.mean() + any_s.mean()))
        siegmund = -0.5826 * (dt_sd * 1e4) * fr
        disc_rows.append(dict(
            method=f"Discrete sub-steps (N={nsub})", step_sd_bps=dt_sd * 1e4,
            siegmund_pred_bps=siegmund, sim_A_bps=float(A.mean()),
            sim_A_se=float(A.std(ddof=1) / np.sqrt(A.size)), fill_rate=fr,
        ))
    bb_row = sweep_rows[0]
    disc_rows.append(dict(
        method="Exact Brownian bridge (N=inf)", step_sd_bps=0.0,
        siegmund_pred_bps=0.0, sim_A_bps=bb_row["sim_A_bps"],
        sim_A_se=bb_row["sim_A_se"], fill_rate=bb_row["sim_fill"],
    ))
    return pd.DataFrame(sweep_rows), pd.DataFrame(disc_rows)


def load_real_targets(real_panels: dict, specs: dict[str, SectorSpec]) -> pd.DataFrame:
    """Measured real-data E10/E13/E15 benchmark per sector (OOS)."""
    e15 = pd.read_csv(RUNS / "e15" / "sectors.csv").set_index("sector")
    e10 = pd.read_csv(RUNS / "e10" / "shuffle_runs.csv")
    e13 = pd.read_csv(RUNS / "e13" / "shuffle_runs.csv")

    rows = []
    for name in SECTORS:
        p, _, _ = real_panels[name]
        spec = specs[name]
        rep = replay_panel_vec(p, spec)
        if name == "BANKS":
            lim = e10[e10["entry"] == "limit5/mkt (frozen)"]
            mk = e10[e10["entry"] == "market"]
            lim_bps, mkt_bps = float(lim["bps_day"].mean()), float(mk["bps_day"].mean())
            lim_sr, mkt_sr = float(lim["sr_oos"].mean()), float(mk["sr_oos"].mean())
            lim_sr_des = float(lim["sr_design"].mean())
        else:
            d = e13[e13["sector"] == name]
            lim = d[d["entry"] == "limit5/mkt (frozen)"]
            mk = d[d["entry"] == "market"]
            lim_bps, mkt_bps = float(lim["bps_day_oos"].mean()), float(mk["bps_day_oos"].mean())
            lim_sr, mkt_sr = float(lim["sr_oos"].mean()), float(mk["sr_oos"].mean())
            lim_sr_des = float(lim["sr_design"].mean())
        rows.append(dict(
            sector=name,
            real_A_bps=float(e15.loc[name, "A_bps"]),
            real_fill_rate=rep["fill_rate"],
            real_p_touch=rep["p_touch"],
            real_p_gap_open=rep["p_gap_open"],
            real_p_exp=rep["p_exp"],
            real_ar_oos=float(e15.loc[name, "ar"]),
            real_roll_oos=float(e15.loc[name, "roll"]),
            real_lim_bps_day=lim_bps,
            real_mkt_bps_day=mkt_bps,
            real_excess_bps_day=lim_bps - mkt_bps,
            real_lim_sr_oos=lim_sr,
            real_mkt_sr_oos=mkt_sr,
            real_lim_sr_design=lim_sr_des,
        ))
    return pd.DataFrame(rows).set_index("sector")


# --------------------------------------------------------------------------------------------
# --standalone: zero-vendor-data replication from the published summary moments
# --------------------------------------------------------------------------------------------
PUBLISHED = RUNS / "e16"
STANDALONE_OUT = RUNS / "e16_standalone"
CAL_COLS = ["sector", "days", "oos_days", "days_360", "stocks", "sig_obs_bps", "sig_eff_bps",
            "s_ar_bps", "s_roll_bps", "xs_corr", "kurt_ex", "t_df", "gap_mean_bps", "gap_sd_bps",
            "ac1_obs", "beta_b0", "beta_m19"]

# Parametric stand-ins for the three calibration inputs that `calibration.csv` does not publish.
# They are fixed a priori (never fitted to A or the null) and only enter scenarios (b), (e1), (e2):
#  * intraday volatility profile: RMS-normalized U shape, sd(t) ~ 1 + U_OPEN*exp(-t/U_OPEN_TAU)
#    + U_CLOSE*exp(-(M-1-t)/U_CLOSE_TAU)  (scenarios e1/e2; a-d use a flat profile anyway)
#  * overnight gap vectors: equicorrelated Gaussian with the published gap_mean_bps / gap_sd_bps
#    and cross-sectional correlation GAP_XS_CORR (scenarios b, d, e1, e2)
#  * gap-reversion correlations rho_b0 / rho_m19: implied from the published OLS slopes,
#    rho = beta * sd(gap) / sd(window return)  (scenario e2 only)
U_OPEN, U_OPEN_TAU, U_CLOSE, U_CLOSE_TAU = 1.5, 12.0, 0.4, 15.0
GAP_XS_CORR = 0.5
GAP_POOL_SEED = 16_016


def parametric_u_profile(M: int = 375) -> np.ndarray:
    t = np.arange(M, dtype=np.float64)
    sd = 1.0 + U_OPEN * np.exp(-t / U_OPEN_TAU) + U_CLOSE * np.exp(-(M - 1 - t) / U_CLOSE_TAU)
    return sd / np.sqrt(np.mean(sd ** 2))


def standalone_calendar(n_days: int, oos_days: int, days_360: int,
                        n_pre: int | None = None) -> tuple[pd.DatetimeIndex, np.ndarray]:
    """Business-day calendar with exactly `oos_days` sessions after DESIGN_END and the last
    `days_360` sessions on the shortened 360-bar grid, matching the published panel shape.
    `n_pre` overrides the number of pre-OOS sessions (default: the published `days - oos_days`)."""
    n_post = oos_days
    n_pre = n_days - n_post if n_pre is None else n_pre
    assert n_pre >= 1, (n_days, oos_days)
    end = pd.Timestamp(DESIGN_END)
    pre = pd.bdate_range(end=end, periods=n_pre)
    post = pd.bdate_range(start=end + pd.Timedelta(days=1), periods=n_post)
    days = pre.append(post)
    nb = np.full(len(days), panel.SLOTS, dtype=np.int32)
    if days_360 > 0:
        nb[-days_360:] = 360
    return days, nb


def standalone_spec(row: pd.Series, calendar: str = "full") -> SectorSpec:
    """Build a SectorSpec from one row of the published `calibration.csv` (no `data/` access).

    calendar="full": the published session count (START warm-up + design + OOS sessions).
    calendar="oos":  one placeholder pre-OOS session + the published OOS sessions; random books
                     start on the first OOS day (all reported metrics are OOS-only, so this only
                     drops untraded warm-up and design-period sessions to save time)."""
    name = str(row["sector"])
    S = int(row["stocks"])
    if calendar == "full":
        start, n_pre = CC.CD.START, None
    elif calendar == "oos":
        start, n_pre = 1, 1
    else:
        raise ValueError(calendar)
    days, nb = standalone_calendar(int(row["days"]), int(row["oos_days"]), int(row["days_360"]), n_pre)
    D = len(days)
    slots = (nb - sg.DECISION_OFFSET).astype(int)
    oos_mask = (days > DESIGN_END) & (np.arange(D) >= start)

    rho = float(row["xs_corr"])
    corr = (1.0 - rho) * np.eye(S) + rho * np.ones((S, S))
    chol = np.linalg.cholesky(corr)

    u_prof = parametric_u_profile(panel.SLOTS)
    sig_obs, sig_eff = row["sig_obs_bps"] * 1e-4, row["sig_eff_bps"] * 1e-4
    gap_mean, gap_sd = row["gap_mean_bps"] * 1e-4, row["gap_sd_bps"] * 1e-4

    # Deterministic per-sector pool of overnight gap vectors (sector-specific seed offset)
    g_rng = np.random.default_rng([GAP_POOL_SEED, sum(map(ord, name))])
    gcorr = (1.0 - GAP_XS_CORR) * np.eye(S) + GAP_XS_CORR * np.ones((S, S))
    gaps = gap_mean + gap_sd * (g_rng.standard_normal((D - 1, S)) @ np.linalg.cholesky(gcorr).T)

    # Implied correlations for the e2 gap-reversion channel (e2 uses sig_eff * u_prof bar vol)
    sd_b0 = sig_eff * u_prof[0]
    sd_m19 = sig_eff * np.sqrt(np.sum(u_prof[1:20] ** 2))
    rho_b0 = float(np.clip(row["beta_b0"] * gap_sd / sd_b0, -0.95, 0.95))
    rho_m19 = float(np.clip(row["beta_m19"] * gap_sd / sd_m19, -0.95, 0.95))

    return SectorSpec(
        name=name, symbols=[f"{name}_{j:02d}" for j in range(S)], days=days, n_bars=nb,
        slots=slots, tradable=None, oos_mask=oos_mask, first_day=days[start],
        sig_obs=float(sig_obs), s_ar=float(row["s_ar_bps"] * 1e-4),
        s_roll=float(row["s_roll_bps"] * 1e-4), sig_eff=float(sig_eff),
        chol=chol, mean_xs_corr=rho, u_prof=u_prof,
        kurt_ex=float(row["kurt_ex"]), t_df=float(row["t_df"]), gaps=gaps,
        gap_mean_bps=float(row["gap_mean_bps"]), gap_sd_bps=float(row["gap_sd_bps"]),
        beta_b0=float(row["beta_b0"]), rho_b0=rho_b0,
        beta_m19=float(row["beta_m19"]), rho_m19=rho_m19, ac1_obs=float(row["ac1_obs"]),
        start=start,
    )


# Compressed intraday grid (standalone default). The limit5/mkt replay and the Engine only ever
# touch: the 11 closing bars (decision bar + 10 bars of day d), bars 0..20 of day d+1 (TTL window),
# bar 21 (market fill on expiry), and the daily closes. The compressed grid keeps those bars at
# full 1-minute resolution (with exact Brownian-bridge highs/lows, bounce, U-vol, fat tails and gap
# reversion as in `generate_synthetic_panel`) and replaces the untouched midday minutes
# (slots 22 .. n_bars-12) with ONE efficient-mid increment of the same total variance, placed
# between the close of bar 21 and the open of the decision bar. No order is live during that block.
MORNING_KEEP = 22
COMPRESSED_BARS = MORNING_KEEP + sg.DECISION_OFFSET   # 33 bars/day; decision slot = 22


def compress_spec(spec: SectorSpec) -> SectorSpec:
    D = len(spec.days)
    return replace(spec, n_bars=np.full(D, COMPRESSED_BARS, dtype=np.int32),
                   slots=np.full(D, COMPRESSED_BARS - sg.DECISION_OFFSET, dtype=int))


def generate_compressed_panel(spec: SectorSpec, scenario: str, rng: np.random.Generator) -> panel.Panel:
    """Compressed-grid analogue of `generate_synthetic_panel` (spec = full-grid standalone spec)."""
    D, S, Mc = len(spec.days), len(spec.symbols), COMPRESSED_BARS
    nb = spec.n_bars.astype(int)
    use_jump = scenario in ("b_jump", "d_bounce_jump", "e1_uvol_t", "e2_gap_rev")
    use_bounce = scenario in ("c_bounce", "d_bounce_jump", "e1_uvol_t", "e2_gap_rev")
    use_uvol_t = scenario in ("e1_uvol_t", "e2_gap_rev")
    use_gap_rev = scenario == "e2_gap_rev"
    base_sig = spec.sig_eff if use_bounce else spec.sig_obs
    half_s = 0.5 * spec.s_ar if use_bounce else 0.0

    # Real 1-minute slot of each compressed bar, and the variance of the dropped midday block
    real_slot = np.empty((D, Mc), dtype=int)
    real_slot[:, :MORNING_KEEP] = np.arange(MORNING_KEEP)
    real_slot[:, MORNING_KEEP:] = nb[:, None] - sg.DECISION_OFFSET + np.arange(sg.DECISION_OFFSET)
    u2 = spec.u_prof ** 2 if use_uvol_t else np.ones_like(spec.u_prof)
    cu2 = np.concatenate([[0.0], np.cumsum(u2)])
    mid_var = cu2[nb - sg.DECISION_OFFSET] - cu2[MORNING_KEEP]          # slots 22 .. n-12
    slot_sig = base_sig * np.sqrt(u2[real_slot])                          # (D, Mc)

    z = rng.standard_normal((D, Mc, S)) @ spec.chol.T
    if use_uvol_t:
        df = spec.t_df
        w_scale = np.minimum((df - 2.0) / rng.chisquare(df, size=(D, Mc, 1)), 100.0)
        bar_sig = slot_sig[:, :, None] * np.sqrt(w_scale)
    else:
        bar_sig = slot_sig[:, :, None]
    inc = z * bar_sig
    # Sum of ~330 unit-variance t increments is Gaussian to excellent approximation
    mid_inc = (rng.standard_normal((D, S)) @ spec.chol.T) * (base_sig * np.sqrt(mid_var))[:, None]

    gap_mat = np.zeros((D, S))
    if use_jump:
        gap_mat[1:] = spec.gaps[rng.integers(0, len(spec.gaps), size=D - 1)]
    if use_gap_rev:
        sc0 = np.sqrt(max(1.0 - spec.rho_b0 ** 2, 0.05))
        sc19 = np.sqrt(max(1.0 - spec.rho_m19 ** 2, 0.05))
        inc[1:, 0, :] = spec.beta_b0 * gap_mat[1:] + sc0 * inc[1:, 0, :]
        inc[1:, 1:20, :] = (spec.beta_m19 / 19.0) * gap_mat[1:, None, :] + sc19 * inc[1:, 1:20, :]
        bridge_sig = np.broadcast_to(bar_sig, (D, Mc, 1)).copy()
        bridge_sig[1:, 0, :] *= sc0
        bridge_sig[1:, 1:20, :] *= sc19
    else:
        bridge_sig = bar_sig

    day_ret = inc.sum(axis=1) + mid_inc
    start_open = np.empty((D, S))
    start_open[0] = np.log(1000.0)
    if D > 1:
        start_open[1:] = start_open[0] + np.cumsum(day_ret[:-1] + gap_mat[1:], axis=0)
    intra = np.cumsum(inc, axis=1)
    intra[:, MORNING_KEEP:, :] += mid_inc[:, None, :]
    mc = start_open[:, None, :] + intra
    mo = mc - inc

    var_bar = np.broadcast_to(bridge_sig ** 2, (D, Mc, 1))
    dr2 = inc ** 2
    mh = 0.5 * (mo + mc + np.sqrt(dr2 - 2.0 * var_bar * np.log(rng.uniform(1e-12, 1.0, size=(D, Mc, S)))))
    ml = 0.5 * (mo + mc - np.sqrt(dr2 - 2.0 * var_bar * np.log(rng.uniform(1e-12, 1.0, size=(D, Mc, S)))))
    if use_bounce:
        qo = np.where(rng.random((D, Mc, S)) < 0.5, -1.0, 1.0)
        qc = np.where(rng.random((D, Mc, S)) < 0.5, -1.0, 1.0)
        lo, lc, lh, ll = mo + half_s * qo, mc + half_s * qc, mh + half_s, ml - half_s
    else:
        lo, lh, ll, lc = mo, mh, ml, mc
    c = np.exp(lc)
    return panel.Panel(spec.days, spec.symbols, np.exp(lo), np.exp(lh), np.exp(ll), c,
                       np.zeros_like(c), np.full(D, Mc, dtype=np.int32))


def _engine_available() -> bool:
    from edge_vs_cost.engine import DLL
    return DLL.exists()


def _standalone_provenance() -> str:
    """Like common.provenance(), but quiet (no git stderr) and explicit for a zero-commit repo."""
    try:
        r = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
        if r.returncode != 0:
            return "commit unknown (no git commit yet)"
        dirty = subprocess.run(["git", "diff", "--quiet", "HEAD"], capture_output=True).returncode != 0
        return f"commit {r.stdout.strip()}{' + uncommitted changes' if dirty else ''}"
    except Exception:  # noqa: BLE001
        return "commit unknown"


def run_standalone(args) -> int:
    """Zero-vendor-data E16 run. Returns a process exit code."""
    # The OOS calendar has no design-period sessions, so design-split stats are NaN by
    # construction; silence numpy's empty-slice chatter (and a pandas/numpy deprecation).
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    warnings.filterwarnings("ignore", category=DeprecationWarning)
    t_start = time.time()
    out = Path(args.out) if args.out else STANDALONE_OUT
    if out.resolve() == PUBLISHED.resolve():
        print(f"Refusing to write --standalone output into the published {PUBLISHED}/; "
              f"choose another --out.", file=sys.stderr)
        return 2
    cal_path, tgt_path = PUBLISHED / "calibration.csv", PUBLISHED / "real_targets.csv"
    for f in (cal_path, tgt_path):
        if not f.exists():
            print(f"Missing published input {f}", file=sys.stderr)
            return 2
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(args.seed)

    cal = pd.read_csv(cal_path)
    missing = [c for c in CAL_COLS if c not in cal.columns]
    assert not missing, f"calibration.csv lacks {missing}"
    real_targets = pd.read_csv(tgt_path).set_index("sector")
    sectors = [s.strip().upper() for s in args.sectors.split(",")] if args.sectors else SECTORS
    keys = [k for k, _ in SCENARIOS]
    sc_keys = [s.strip() for s in args.scenarios.split(",")] if args.scenarios else keys
    bad = [k for k in sc_keys if k not in keys] + [s for s in sectors if s not in set(cal.sector)]
    if bad:
        print(f"Unknown scenario/sector {bad}; scenarios: {keys}", file=sys.stderr)
        return 2
    scenarios = [(k, lbl) for k, lbl in SCENARIOS if k in sc_keys]

    print("E16 --standalone: zero vendor data. Calibrating from published summary moments in "
          f"{cal_path.as_posix()} (targets: {tgt_path.as_posix()}).", flush=True)
    print("  Direct from calibration.csv: calendar (days, oos_days, days_360), stocks, sig_obs, "
          "sig_eff, s_ar, s_roll, xs_corr (equicorrelation), t_df, gap_mean/sd, beta_b0/m19.", flush=True)
    print(f"  Parametric stand-ins (not in calibration.csv): U-shaped vol profile "
          f"(open x{U_OPEN}/tau {U_OPEN_TAU}, close x{U_CLOSE}/tau {U_CLOSE_TAU}); Gaussian gaps "
          f"with xs-corr {GAP_XS_CORR}; rho_b0/rho_m19 implied from beta; all stocks tradable "
          f"every day.", flush=True)
    specs = {s: standalone_spec(cal[cal.sector == s].iloc[0], args.calendar) for s in sectors}
    compressed = args.grid == "compressed"
    run_specs = {s: compress_spec(sp) if compressed else sp for s, sp in specs.items()}
    gen = generate_compressed_panel if compressed else generate_synthetic_panel
    print(f"  Grid: {args.grid} ({COMPRESSED_BARS if compressed else panel.SLOTS} bars/day); calendar: "
          f"{args.calendar} ({len(next(iter(specs.values())).days)} sessions for {sectors[0]}).", flush=True)

    use_engine = _engine_available() and not args.no_engine
    if not use_engine:
        print("  C++ engine (evcengine) not available -> skipping Engine Sharpe/bps metrics; "
              "fill-gain A replay still runs.", flush=True)
    books_by_sec = {s: build_random_books(run_specs[s], args.shuffles, rng) for s in sectors} if use_engine else {}

    rep_rows = []
    for name in sectors:
        spec, rspec = specs[name], run_specs[name]
        for sc_key, sc_label in scenarios:
            t_sc = time.time()
            for rep in range(args.reps):
                p_syn = gen(spec, sc_key, rng)
                row = dict(sector=name, scenario=sc_key, label=sc_label, rep=rep,
                           **replay_panel_vec(p_syn, rspec))
                if compressed:   # bar-based spread diagnostics need the full intraday grid
                    row["meas_ar"] = row["meas_roll"] = np.nan
                if use_engine:
                    row.update(eval_books(p_syn, rspec, *books_by_sec[name]))
                rep_rows.append(row)
                del p_syn
            sub = [r for r in rep_rows if r["sector"] == name and r["scenario"] == sc_key]
            a = np.array([r["A_bps"] for r in sub])
            a_se = a.std(ddof=1) / np.sqrt(len(a)) if len(a) > 1 else 0.0
            extra = (f" | lim_SR={np.mean([r['lim_sr_oos'] for r in sub]):+.3f}, "
                     f"mkt_SR={np.mean([r['mkt_sr_oos'] for r in sub]):+.3f}" if use_engine else "")
            print(f"  {name:6s} | {sc_label:24s} | A={a.mean():+.3f}+/-{a_se:.3f} bp{extra} "
                  f"({time.time() - t_sc:.1f}s)", flush=True)

    rep_df = pd.DataFrame(rep_rows)
    rep_df.to_csv(out / "replications.csv", index=False)

    metrics = ["A_bps", "fill_rate", "p_touch", "p_gap_open", "p_exp"]
    if not compressed:
        metrics += ["meas_ar", "meas_roll"]
    if use_engine:
        metrics += ["lim_bps_day", "lim_sr_oos", "mkt_bps_day", "mkt_sr_oos", "excess_bps_day", "lim_pnl_sd"]
    sum_rows = []
    for sc_key, sc_label in scenarios:
        for name in sectors:
            g = rep_df[(rep_df.sector == name) & (rep_df.scenario == sc_key)]
            row = dict(scenario=sc_key, label=sc_label, sector=name, reps=len(g))
            for m in metrics:
                row[m] = float(g[m].mean())
                row[f"{m}_se"] = float(g[m].std(ddof=1) / np.sqrt(len(g))) if len(g) > 1 else 0.0
            rt = real_targets.loc[name]
            row.update(real_A_bps=float(rt.real_A_bps), real_excess_bps_day=float(rt.real_excess_bps_day),
                       real_lim_sr_oos=float(rt.real_lim_sr_oos))
            sum_rows.append(row)
    sum_df = pd.DataFrame(sum_rows)
    sum_df.to_csv(out / "summary.csv", index=False)

    # Analytic optional-stopping / bounce formula per sector (cheap, no simulation)
    an_rows = []
    for name in sectors:
        sp = specs[name]
        ea, pf = analytic_bounce_A(sp.s_ar * 1e4, LIMIT_BPS, sp.sig_eff * 1e4, TTL)
        r = dict(sector=name, s_ar_bps=sp.s_ar * 1e4, sig_eff_bps=sp.sig_eff * 1e4,
                 analytic_fill=pf, analytic_c_A_bps=ea, real_A_bps=float(real_targets.loc[name, "real_A_bps"]))
        for sc_key, _ in scenarios:
            r[f"sim_{sc_key}"] = float(sum_df[(sum_df.sector == name) & (sum_df.scenario == sc_key)].A_bps.iloc[0])
        an_rows.append(r)
    an_df = pd.DataFrame(an_rows)
    an_df.to_csv(out / "analytic_sectors.csv", index=False)

    # Scenario-level level ratios vs the published real targets (and vs the published E16 summary)
    pub_rank = pd.read_csv(PUBLISHED / "ranking.csv").set_index("scenario") if (PUBLISHED / "ranking.csv").exists() else None
    real_mean_A = float(real_targets.loc[sectors, "real_A_bps"].mean())
    real_mean_ex = float(real_targets.loc[sectors, "real_excess_bps_day"].mean())
    rank_rows = []
    for sc_key, sc_label in scenarios:
        sub = sum_df[sum_df.scenario == sc_key].set_index("sector")
        r = dict(scenario=sc_label, key=sc_key, mean_A_bps=float(sub.A_bps.mean()),
                 real_mean_A_bps=real_mean_A, level_ratio_A=float(sub.A_bps.mean() / real_mean_A))
        if use_engine:
            r.update(mean_excess_bps_day=float(sub.excess_bps_day.mean()),
                     level_ratio_excess=float(sub.excess_bps_day.mean() / real_mean_ex),
                     mean_lim_sr_oos=float(sub.lim_sr_oos.mean()), mean_mkt_sr_oos=float(sub.mkt_sr_oos.mean()))
        if len(sectors) == len(SECTORS):
            r["pred_A_order"] = " < ".join(sub.sort_values("A_bps").index)
            r["spearman_A"] = float(ss.spearmanr(sub.loc[SECTORS, "A_bps"],
                                                 real_targets.loc[SECTORS, "real_A_bps"]).statistic)
        if pub_rank is not None and sc_label in pub_rank.index and len(sectors) == len(SECTORS):
            r["published_level_ratio_A"] = float(pub_rank.loc[sc_label, "level_ratio_A"])
        rank_rows.append(r)
    rank_df = pd.DataFrame(rank_rows)
    rank_df.to_csv(out / "ranking.csv", index=False)

    used = pd.DataFrame([dict(sector=s, sig_obs_bps=sp.sig_obs * 1e4, sig_eff_bps=sp.sig_eff * 1e4,
                              s_ar_bps=sp.s_ar * 1e4, xs_corr=sp.mean_xs_corr, t_df=sp.t_df,
                              gap_mean_bps=sp.gap_mean_bps, gap_sd_bps=sp.gap_sd_bps,
                              rho_b0_implied=sp.rho_b0, rho_m19_implied=sp.rho_m19,
                              days=len(sp.days), oos_days=int(sp.oos_mask.sum()),
                              days_360=int((sp.n_bars == 360).sum()))
                         for s, sp in specs.items()])
    used.to_csv(out / "calibration_used.csv", index=False)

    elapsed = time.time() - t_start
    show = rank_df[[c for c in ["scenario", "mean_A_bps", "real_mean_A_bps", "level_ratio_A",
                                "published_level_ratio_A", "mean_excess_bps_day", "level_ratio_excess",
                                "spearman_A", "pred_A_order"] if c in rank_df]]
    lines = [
        "# E16 (standalone): synthetic-bar null from published summary moments", "",
        f"Zero vendor data: calibrated from `{cal_path.as_posix()}`, compared with "
        f"`{tgt_path.as_posix()}`. Sectors {', '.join(sectors)}; grid `{args.grid}`, calendar "
        f"`{args.calendar}`; {args.reps} replications x "
        f"{args.shuffles} within-day permutations (seed {args.seed}); C++ engine "
        f"{'used' if use_engine else 'NOT available (A replay only)'}; runtime {elapsed:.1f}s.", "",
        "Parametric stand-ins for inputs not published in `calibration.csv` (they affect only "
        "scenarios (b), (d), (e1), (e2)): U-shaped intraday vol profile "
        f"(open x{U_OPEN}, tau {U_OPEN_TAU} min; close x{U_CLOSE}, tau {U_CLOSE_TAU} min); "
        f"equicorrelated Gaussian overnight gaps (xs-corr {GAP_XS_CORR}) with the published mean/sd; "
        "gap-reversion correlations implied from the published OLS slopes; every stock tradable on "
        "every day; business-day calendar with the published day counts.", "",
        "## Calibration used", "", md(used, index=False, fmt="{:.3f}"), "",
        "## Scenario summary vs real targets", "", md(show, index=False, fmt="{:.3f}"), "",
        "## Per sector", "", md(sum_df[["label", "sector", "reps"] + [m for m in metrics]
                                       + ["real_A_bps"]], index=False, fmt="{:.3f}"), "",
        "## Analytic bounce formula vs simulation", "", md(an_df, index=False, fmt="{:.3f}"), "",
        f"_Generated by scripts/paper/e16_synthetic_null.py --standalone, {_standalone_provenance()}._",
    ]
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print("\nScenario summary (4-sector means vs published real targets):")
    print(show.to_string(index=False))
    if "c_bounce" in sc_keys:
        lr = float(rank_df.loc[rank_df.key == "c_bounce", "level_ratio_A"].iloc[0])
        print(f"\nBid-ask bounce (c) reproduces {100 * lr:.0f}% of the real mean fill gain A "
              f"(paper: ~77%).")
    if "a_rw" in sc_keys:
        a0 = float(rank_df.loc[rank_df.key == "a_rw", "mean_A_bps"].iloc[0])
        print(f"Driftless RW (a) mean fill gain A = {a0:+.3f} bps (paper: ~0).")
    print(f"\nDone in {elapsed:.1f}s. Wrote {(out / 'report.md').as_posix()}")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=20, help="Independent synthetic panel replications per sector x scenario")
    ap.add_argument("--shuffles", type=int, default=20, help="Within-day score permutations per replication")
    ap.add_argument("--seed", type=int, default=16)
    ap.add_argument("--standalone", action="store_true",
                    help="Zero-vendor-data mode: calibrate from runs/paper/e16/calibration.csv (no data/)")
    ap.add_argument("--out", default=None,
                    help="Output directory for --standalone (default runs/paper/e16_standalone)")
    ap.add_argument("--sectors", default=None, help="--standalone only: comma list (default all 4)")
    ap.add_argument("--scenarios", default=None,
                    help="--standalone only: comma list of scenario keys, e.g. a_rw,c_bounce (default all 6)")
    ap.add_argument("--no-engine", action="store_true",
                    help="--standalone only: skip the C++ Engine Sharpe metrics (A replay only)")
    ap.add_argument("--grid", choices=["compressed", "full"], default="compressed",
                    help="--standalone only: compressed 33-bar grid (exact for every bar the replay/"
                         "Engine uses; default) or the full 375-bar grid (slow; adds spread diagnostics)")
    ap.add_argument("--calendar", choices=["full", "oos"], default="full",
                    help="--standalone only: published session count (default) or OOS sessions only")
    args = ap.parse_args()

    if args.standalone:
        sys.exit(run_standalone(args))
    if (args.out or args.sectors or args.scenarios or args.no_engine
            or args.grid != "compressed" or args.calendar != "full"):
        ap.error("--out/--sectors/--scenarios/--no-engine/--grid/--calendar apply only with --standalone")

    t_start = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(args.seed)

    print("Loading real panels and calibrating raw bar moments...", flush=True)
    real_panels = load_real_panels()
    specs = {name: calibrate_sector(name, *real_panels[name]) for name in SECTORS}
    verify_replay_exact(real_panels, specs)
    print("Verified vectorized replay == scalar E15 replay (< 1e-10).", flush=True)

    real_targets = load_real_targets(real_panels, specs)
    real_targets.to_csv(OUT / "real_targets.csv")

    cal_rows = []
    for name in SECTORS:
        sp = specs[name]
        cal_rows.append(dict(
            sector=name, days=len(sp.days), oos_days=int(sp.oos_mask.sum()),
            days_360=int((sp.n_bars == 360).sum()), stocks=len(sp.symbols),
            sig_obs_bps=sp.sig_obs * 1e4, sig_eff_bps=sp.sig_eff * 1e4,
            s_ar_bps=sp.s_ar * 1e4, s_roll_bps=sp.s_roll * 1e4,
            xs_corr=sp.mean_xs_corr, kurt_ex=sp.kurt_ex, t_df=sp.t_df,
            gap_mean_bps=sp.gap_mean_bps, gap_sd_bps=sp.gap_sd_bps,
            ac1_obs=sp.ac1_obs, beta_b0=sp.beta_b0, beta_m19=sp.beta_m19,
            beta_m20_sum=sp.beta_b0 + sp.beta_m19,
        ))
    cal_df = pd.DataFrame(cal_rows)
    cal_df.to_csv(OUT / "calibration.csv", index=False)
    print("Calibration done:\n", cal_df.to_string(index=False), flush=True)

    # Pre-build random-permutation order books once per sector (exact rank_book from portfolio.py)
    t_bk = time.time()
    books_by_sec = {}
    for name in SECTORS:
        books_by_sec[name] = build_random_books(specs[name], args.shuffles, rng)
    print(f"Built {args.shuffles} random limit+market book pairs x 4 sectors in {time.time() - t_bk:.1f}s", flush=True)

    # Analytic sweep and discretization check
    t_an = time.time()
    sweep_df, disc_df = run_analytic_and_discretization_check(rng)
    sweep_df.to_csv(OUT / "analytic_sweep.csv", index=False)
    disc_df.to_csv(OUT / "discretization_check.csv", index=False)
    print(f"Analytic & discretization checks done in {time.time() - t_an:.1f}s", flush=True)

    # Main Monte Carlo simulation: 4 sectors x 6 scenarios x N_REPS independent synthetic panels
    rep_rows = []
    for name in SECTORS:
        spec = specs[name]
        lim_bks, mkt_bks = books_by_sec[name]
        for sc_key, sc_label in SCENARIOS:
            t_sc = time.time()
            for rep in range(args.reps):
                p_syn = generate_synthetic_panel(spec, sc_key, rng)
                rep_m = replay_panel_vec(p_syn, spec)
                eng_m = eval_books(p_syn, spec, lim_bks, mkt_bks)
                rep_rows.append(dict(
                    sector=name, scenario=sc_key, label=sc_label, rep=rep,
                    **rep_m, **eng_m,
                ))
            sub = [r for r in rep_rows if r["sector"] == name and r["scenario"] == sc_key]
            a_m = np.mean([r["A_bps"] for r in sub])
            a_se = np.std([r["A_bps"] for r in sub], ddof=1) / np.sqrt(len(sub)) if len(sub) > 1 else 0.0
            lsr_m = np.mean([r["lim_sr_oos"] for r in sub])
            msr_m = np.mean([r["mkt_sr_oos"] for r in sub])
            print(f"  {name:6s} | {sc_label:24s} | A={a_m:+.3f}+/-{a_se:.3f} bp | "
                  f"lim_SR={lsr_m:+.3f}, mkt_SR={msr_m:+.3f} ({time.time() - t_sc:.1f}s)", flush=True)

    rep_df = pd.DataFrame(rep_rows)
    rep_df.to_csv(OUT / "replications.csv", index=False)

    # Summary table (mean and SE across independent replications)
    metrics = ["A_bps", "fill_rate", "p_touch", "p_gap_open", "p_exp",
               "lim_bps_day", "lim_sr_oos", "mkt_bps_day", "mkt_sr_oos",
               "excess_bps_day", "lim_pnl_sd", "meas_ar", "meas_roll"]
    sum_rows = []
    for sc_key, sc_label in SCENARIOS:
        for name in SECTORS:
            g = rep_df[(rep_df["sector"] == name) & (rep_df["scenario"] == sc_key)]
            row = dict(scenario=sc_key, label=sc_label, sector=name, reps=len(g))
            for m in metrics:
                row[m] = float(g[m].mean())
                row[f"{m}_se"] = float(g[m].std(ddof=1) / np.sqrt(len(g))) if len(g) > 1 else 0.0
            # Attach real targets for side-by-side comparison
            rt = real_targets.loc[name]
            row["real_A_bps"] = float(rt["real_A_bps"])
            row["real_excess_bps_day"] = float(rt["real_excess_bps_day"])
            row["real_lim_sr_oos"] = float(rt["real_lim_sr_oos"])
            sum_rows.append(row)
    sum_df = pd.DataFrame(sum_rows)
    sum_df.to_csv(OUT / "summary.csv", index=False)

    # Per-sector analytic vs simulation comparison for (a), (b), (c), (d)
    an_sec_rows = []
    for name in SECTORS:
        sp = specs[name]
        s_ar_bps = sp.s_ar * 1e4
        s_roll_bps = sp.s_roll * 1e4
        ea_c_ar, pf_c_ar = analytic_bounce_A(s_ar_bps, LIMIT_BPS, sp.sig_eff * 1e4, TTL)
        ea_c_roll, _ = analytic_bounce_A(s_roll_bps, LIMIT_BPS, sp.sig_eff * 1e4, TTL)
        rc = sum_df[(sum_df["sector"] == name) & (sum_df["scenario"] == "c_bounce")].iloc[0]
        rd = sum_df[(sum_df["sector"] == name) & (sum_df["scenario"] == "d_bounce_jump")].iloc[0]
        ra = sum_df[(sum_df["sector"] == name) & (sum_df["scenario"] == "a_rw")].iloc[0]
        rb = sum_df[(sum_df["sector"] == name) & (sum_df["scenario"] == "b_jump")].iloc[0]
        an_sec_rows.append(dict(
            sector=name,
            s_ar_bps=s_ar_bps, s_roll_bps=s_roll_bps,
            sim_a_rw=ra["A_bps"], sim_b_jump=rb["A_bps"],
            analytic_c_ar=ea_c_ar, sim_c_bounce=rc["A_bps"], sim_c_se=rc["A_bps_se"],
            analytic_d_ar=0.5 * s_ar_bps * rd["p_touch"],
            sim_d_bj=rd["A_bps"], sim_d_se=rd["A_bps_se"],
            analytic_d_roll=0.5 * s_roll_bps * rd["p_touch"],
            real_A_bps=float(real_targets.loc[name, "real_A_bps"]),
        ))
    an_sec_df = pd.DataFrame(an_sec_rows)
    an_sec_df.to_csv(OUT / "analytic_sectors.csv", index=False)

    # Sector ranking comparison across scenarios
    real_order = real_targets.sort_values("real_A_bps").index.tolist()  # IT < BANKS < AUTO < PHARMA
    rank_rows = []
    for sc_key, sc_label in SCENARIOS:
        sub = sum_df[sum_df["scenario"] == sc_key].set_index("sector")
        pred_A_order = sub.sort_values("A_bps").index.tolist()
        pred_sr_order = sub.sort_values("lim_sr_oos").index.tolist()
        rho_A = float(ss.spearmanr(sub.loc[SECTORS, "A_bps"], real_targets.loc[SECTORS, "real_A_bps"]).statistic)
        rho_ex = float(ss.spearmanr(sub.loc[SECTORS, "excess_bps_day"], real_targets.loc[SECTORS, "real_excess_bps_day"]).statistic)
        rho_sr = float(ss.spearmanr(sub.loc[SECTORS, "lim_sr_oos"], real_targets.loc[SECTORS, "real_lim_sr_oos"]).statistic)
        mean_A_ratio = float(sub["A_bps"].mean() / real_targets["real_A_bps"].mean())
        mean_ex_ratio = float(sub["excess_bps_day"].mean() / real_targets["real_excess_bps_day"].mean())
        rank_rows.append(dict(
            scenario=sc_label,
            pred_A_order=" < ".join(pred_A_order),
            pred_SR_order=" < ".join(pred_sr_order),
            spearman_A=rho_A,
            spearman_excess=rho_ex,
            spearman_SR=rho_sr,
            mean_A_bps=float(sub["A_bps"].mean()),
            real_mean_A_bps=float(real_targets["real_A_bps"].mean()),
            level_ratio_A=mean_A_ratio,
            level_ratio_excess=mean_ex_ratio,
        ))
    rank_df = pd.DataFrame(rank_rows)
    rank_df.to_csv(OUT / "ranking.csv", index=False)

    # Format concise display tables for report.md
    def pm(m, se, fmt="{:+.2f}"):
        return f"{fmt.format(m)} +/- {se:.2f}"

    disp_rows = []
    for sc_key, sc_label in SCENARIOS:
        for name in SECTORS:
            r = sum_df[(sum_df["scenario"] == sc_key) & (sum_df["sector"] == name)].iloc[0]
            disp_rows.append({
                "Scenario": sc_label,
                "Sector": name,
                "A (bps)": pm(r["A_bps"], r["A_bps_se"]),
                "Fill": f"{r['fill_rate']:.3f}",
                "Touch/Gap": f"{r['p_touch']:.2f}/{r['p_gap_open']:.2f}",
                "Lim bps/d": pm(r["lim_bps_day"], r["lim_bps_day_se"]),
                "Lim SR": pm(r["lim_sr_oos"], r["lim_sr_oos_se"]),
                "Mkt bps/d": pm(r["mkt_bps_day"], r["mkt_bps_day_se"]),
                "Mkt SR": pm(r["mkt_sr_oos"], r["mkt_sr_oos_se"]),
                "Excess bps/d": pm(r["excess_bps_day"], r["excess_bps_day_se"]),
            })
    # Append real measured reference rows
    for name in SECTORS:
        rt = real_targets.loc[name]
        disp_rows.append({
            "Scenario": "REAL (E10/E13/E15)",
            "Sector": name,
            "A (bps)": f"{rt['real_A_bps']:+.2f}",
            "Fill": f"{rt['real_fill_rate']:.3f}",
            "Touch/Gap": f"{rt['real_p_touch']:.2f}/{rt['real_p_gap_open']:.2f}",
            "Lim bps/d": f"{rt['real_lim_bps_day']:+.2f}",
            "Lim SR": f"{rt['real_lim_sr_oos']:+.2f}",
            "Mkt bps/d": f"{rt['real_mkt_bps_day']:+.2f}",
            "Mkt SR": f"{rt['real_mkt_sr_oos']:+.2f}",
            "Excess bps/d": f"{rt['real_excess_bps_day']:+.2f}",
        })
    disp_df = pd.DataFrame(disp_rows)

    # Compact scenario-averaged summary across the 4 sectors
    sc_avg = (sum_df.groupby(["scenario", "label"], sort=False)
              .agg(A_bps=("A_bps", "mean"), lim_bps_day=("lim_bps_day", "mean"),
                   lim_sr_oos=("lim_sr_oos", "mean"), mkt_bps_day=("mkt_bps_day", "mean"),
                   mkt_sr_oos=("mkt_sr_oos", "mean"), excess_bps_day=("excess_bps_day", "mean"))
              .reset_index().drop(columns="scenario"))
    sc_avg.loc[len(sc_avg)] = [
        "REAL (4-sector mean)",
        real_targets["real_A_bps"].mean(),
        real_targets["real_lim_bps_day"].mean(),
        real_targets["real_lim_sr_oos"].mean(),
        real_targets["real_mkt_bps_day"].mean(),
        real_targets["real_mkt_sr_oos"].mean(),
        real_targets["real_excess_bps_day"].mean(),
    ]

    elapsed = time.time() - t_start
    lines = [
        "# E16: Synthetic-bar derivation of the limit-fill permutation null", "",
        f"Same C++ `Engine`, frozen `k_in=3/k_out=5` rank book, `limit5/mkt` (`LIMIT_BPS={LIMIT_BPS}`, "
        f"`TTL={TTL}`) vs `market` entry, and exact E15 replay run on synthetic 1-minute bars matching "
        f"each sector's real calendar, `n_bars` (including post-2026-08-03 360-bar days), stock count "
        f"(12), and day-varying `tradable` mask. {args.reps} independent panel replications x "
        f"{args.shuffles} within-day permutations per sector x scenario (seed {args.seed}, runtime "
        f"{elapsed:.1f}s). All standard errors are across the {args.reps} independent replications.", "",
        "## 1. Raw-bar calibration (no fitting to A or the null)", "",
        "All parameters are estimated solely from raw 1-minute bar moments of each sector's real panel: "
        "`sig_obs` = 1-min close-to-close return sd; `s_ar`, `s_roll` = median daily Abdi-Ranaldo and "
        "Roll spread estimates; `sig_eff = sqrt(sig_obs^2 - s_ar^2/2)`; `xs_corr` = mean off-diagonal "
        "1-min correlation; `t_df` = Student-t degrees of freedom matched to de-seasonalized excess "
        "kurtosis; `gap_mean/sd` = empirical close-to-open log gap; `beta_b0`, `beta_m19` = OLS slopes "
        "of morning bar 0 (09:15-09:16) and bars 1-19 (09:16-09:35) returns on the overnight gap.", "",
        md(cal_df, index=False, fmt="{:.3f}"), "",
        "## 2. Main results: synthetic scenarios vs real data (OOS)", "",
        "Note: BANKS real `Lim bps/d` (2.73) and `Mkt bps/d` (0.24) are E10 full-sample figures as "
        "reported in E15; all other real and synthetic columns are OOS (`> 2024-06-30`).", "",
        md(disp_df, index=False), "",
        "### Four-sector averages by scenario", "",
        md(sc_avg, index=False, fmt="{:.3f}"), "",
        "## 3. Sector ranking: predicted vs measured", "",
        f"Measured real-data ordering of A: `{' < '.join(real_order)}` "
        f"(IT {real_targets.loc['IT', 'real_A_bps']:.2f}, "
        f"BANKS {real_targets.loc['BANKS', 'real_A_bps']:.2f}, "
        f"AUTO {real_targets.loc['AUTO', 'real_A_bps']:.2f}, "
        f"PHARMA {real_targets.loc['PHARMA', 'real_A_bps']:.2f}).", "",
        md(rank_df, index=False, fmt="{:.3f}"), "",
        "## 4. Analytic check: optional stopping and bid-ask bounce", "",
        "Under a continuous martingale mid `m_t` with no bounce (`s = 0`), optional stopping gives "
        "`E[m_{tau_b}] = E[m_{tau_s}] = m_0`, so `E[A] = 0.5 * E[E_sell - E_buy] = 0` identically. "
        "This remains exact even with an independent overnight jump `J` at bar 10 (even when "
        "`E[J] != 0`), because open-gap fills execute at the actual post-gap price `m_10` and "
        "pre-gap symmetry gives `P(tau_b >= 10) = P(tau_s >= 10)`.", "",
        "Under bid-ask bounce `p_t = m_t +/- (s/2) q_t` (`q_t` i.i.d. +/-1), for `s <= LIMIT_BPS` "
        "every intraday bar-touch fill occurs when `m_t` hits `L_b + s/2` (buy) or `L_s - s/2` (sell), "
        "capturing `+s/2` relative to the efficient mid. Overnight gap-through fills at bar 10 open "
        "capture ~0 (bounce sign at the open is nearly independent of a ~85 bps jump), and expiries at "
        "bar 30 open capture 0. Thus:", "",
        "- Without overnight jump: `E[A] = (s/2) * p_fill`, with "
        "`p_fill = 0.5 * [erfc((LIMIT_BPS - s)/(sig_eff*sqrt(2*TTL))) + erfc(LIMIT_BPS/(sig_eff*sqrt(2*TTL)))]` "
        "(for `s > LIMIT_BPS`, the `q_0 = +1` half splits evenly between open-bid fills earning `s/2` and "
        "immediate bar-0 limit fills earning `LIMIT_BPS - s/2`).",
        "- With overnight jump: `E[A] ~= (s/2) * p_touch = (s/2) * (p_fill - p_gap_open)`.", "",
        "### Analytic vs simulation across spread levels (continuous RW, sig_eff = 7.5 bps, TTL = 30)", "",
        md(sweep_df, index=False, fmt="{:.3f}"), "",
        "### Analytic vs simulation by sector (scenarios a-d vs real A)", "",
        md(an_sec_df, index=False, fmt="{:.3f}"), "",
        "### Discretization check: why exact Brownian bridge OHLC is required (s = 0, sig = 7.5 bps)", "",
        "A discrete sub-minute walk with step size `delta = sig / sqrt(N_sub)` overshoots the limit "
        "barrier by Siegmund's constant `~0.5826 * delta` on bar-touch fills; filling at `lim` instead "
        "of the overshot price biases `A` negatively by `-0.5826 * delta * p_fill` even under a pure "
        "martingale. Exact Brownian bridge OHLC (`N_sub -> inf`) removes this discretization artifact.", "",
        md(disc_df, index=False, fmt="{:.3f}"), "",
        "## 5. Synthesis: what drives the null, and what the synthetic model misses", "",
        f"- **Martingale benchmarks ((a) pure RW and (b) RW + jump):** Mean A across sectors is "
        f"{sc_avg.loc[sc_avg['label'] == '(a) Pure RW', 'A_bps'].iloc[0]:+.3f} bps in (a) and "
        f"{sc_avg.loc[sc_avg['label'] == '(b) RW + jump', 'A_bps'].iloc[0]:+.3f} bps in (b), with "
        f"excess limit-minus-market null "
        f"{sc_avg.loc[sc_avg['label'] == '(a) Pure RW', 'excess_bps_day'].iloc[0]:+.3f} and "
        f"{sc_avg.loc[sc_avg['label'] == '(b) RW + jump', 'excess_bps_day'].iloc[0]:+.3f} bps/day. "
        f"The overnight gap-through-at-next-open mechanism alone does NOT generate a positive null, "
        f"consistent with optional stopping.",
        f"- **Bid-ask bounce ((c) and (d)):** Adding bid-ask bounce calibrated to each sector's "
        f"Abdi-Ranaldo spread immediately creates a positive fill gain (4-sector mean A = "
        f"{sc_avg.loc[sc_avg['label'] == '(c) RW + bounce', 'A_bps'].iloc[0]:+.2f} bps in (c) and "
        f"{sc_avg.loc[sc_avg['label'] == '(d) Bounce + jump', 'A_bps'].iloc[0]:+.2f} bps in (d) "
        f"vs {real_targets['real_A_bps'].mean():.2f} bps real; excess null = "
        f"{sc_avg.loc[sc_avg['label'] == '(d) Bounce + jump', 'excess_bps_day'].iloc[0]:+.2f} bps/day "
        f"vs {real_targets['real_excess_bps_day'].mean():.2f} bps/day real, ~"
        f"{100 * sc_avg.loc[sc_avg['label'] == '(d) Bounce + jump', 'A_bps'].iloc[0] / real_targets['real_A_bps'].mean():.0f}% "
        f"of the real average level). Adding the overnight jump slightly *reduces* A relative to "
        f"bounce alone because open gap-through fills do not capture the half-spread.",
        f"- **Martingale extensions ((e1) U-vol + fat tails):** Preserves the martingale mid, leaving "
        f"mean A at {sc_avg.loc[sc_avg['label'] == '(e1) + U-vol & fat tails', 'A_bps'].iloc[0]:+.2f} bps. "
        f"Crucially, none of the martingale-mid bounce models (c)/(d)/(e1) reproduce the real sector "
        f"ranking (`IT < BANKS < AUTO < PHARMA`): because IT has a larger Abdi-Ranaldo spread than "
        f"BANKS ({specs['IT'].s_ar * 1e4:.2f} vs {specs['BANKS'].s_ar * 1e4:.2f} bps), bounce-only "
        f"models predict IT > BANKS (and ~2x IT's measured A of 0.64 bps), while under-predicting "
        f"BANKS (1.97), AUTO (2.17), and PHARMA (2.59).",
        f"- **Non-martingale microstructure ((e2) opening-gap reversion):** Adding the raw-bar OLS "
        f"overnight-gap-to-morning-20m reversion slopes (`beta_b0 + beta_m19`: IT "
        f"{specs['IT'].beta_b0 + specs['IT'].beta_m19:+.3f}, BANKS "
        f"{specs['BANKS'].beta_b0 + specs['BANKS'].beta_m19:+.3f}, AUTO "
        f"{specs['AUTO'].beta_b0 + specs['AUTO'].beta_m19:+.3f}, PHARMA "
        f"{specs['PHARMA'].beta_b0 + specs['PHARMA'].beta_m19:+.3f}) lifts 4-sector mean A to "
        f"{sc_avg.loc[sc_avg['label'] == '(e2) + Gap reversion', 'A_bps'].iloc[0]:+.2f} bps "
        f"(Spearman rank corr with real A = "
        f"{rank_df.loc[rank_df['scenario'] == '(e2) + Gap reversion', 'spearman_A'].iloc[0]:+.2f}, "
        f"predicted order `{rank_df.loc[rank_df['scenario'] == '(e2) + Gap reversion', 'pred_A_order'].iloc[0]}`). "
        f"Because synthetic intraday minutes are uncorrelated, more orders fill on day d (p_gap_open "
        f"~0.03 vs real ~0.06), attenuating the gap-reversion channel relative to real bars.", "",
    ]
    write_report("e16", lines)
    print(f"\nDone in {elapsed:.1f}s. Wrote {OUT / 'report.md'}")


if __name__ == "__main__":
    main()
