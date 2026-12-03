"""Daily cross-sectional signals for the bank universe, measured at a fixed intraday decision bar.

Every value for day d uses only bars up to and including the decision bar of day d
(`DECISION_OFFSET` bars before the session's last bar, i.e. 15:19 on a 375-bar day, 15:04 on a
360-bar day). Trades driven by these signals act from the next bar on.

Signals are returned as (D, S) arrays. Higher = more attractive to be long.
The signs are fixed from the literature, not fitted:
  * short-term reversal (Lehmann 1990; Jegadeesh 1990): recent losers outperform,
    strongest at the end of the session (late-day pressure reverts overnight);
  * overnight clientele persistence (Lou, Polk & Skouras 2019): stocks with high past
    overnight returns keep earning high overnight returns.
"""
import numpy as np
import pandas as pd

from edge_vs_cost.panel import Panel

DECISION_OFFSET = 11          # decision bar = n_bars - 11; fills from n_bars - 10


def decision_slots(p: Panel) -> np.ndarray:
    return (p.n_bars - DECISION_OFFSET).astype(int)


def _roll_mean(x, w, minp=None):
    return pd.DataFrame(x).rolling(w, min_periods=minp or w).mean().to_numpy()


def _roll_sum(x, w):
    return pd.DataFrame(x).rolling(w).sum().to_numpy()


def raw_signals(p: Panel) -> dict[str, np.ndarray]:
    D, M, S = p.c.shape
    t = decision_slots(p)
    lc, lo = np.log(p.c), np.log(p.o)
    rows = np.arange(D)
    dec = lc[rows, t]                                  # log price at the decision bar
    close = lc[rows, p.n_bars - 1]                     # session close (known only next day)
    o1 = lo[:, 1, :]                                   # 09:16 open
    prev_close = np.vstack([np.full(S, np.nan), close[:-1]])
    on = o1 - prev_close                               # overnight incl. first minute
    intra = close - o1
    dd = np.vstack([np.full(S, np.nan), np.diff(dec, axis=0)])   # decision-to-decision
    # today's overnight is known; today's intraday is not complete -> lag intraday by one day
    intra_l = np.vstack([np.full(S, np.nan), intra[:-1]])
    last30 = dec - lc[rows, t - 30]
    hi20 = pd.DataFrame(np.exp(dec)).rolling(20).max().to_numpy()
    return {
        "r_last30": last30,
        "r_today": dec - o1,
        "r1d": dd,
        "r5d": _roll_sum(dd, 5),
        "dist_hi20": dec - np.log(hi20),
        "ovn60": _roll_mean(on, 60),
        "intra20": _roll_mean(intra_l, 20),
        "vol20": pd.DataFrame(dd).rolling(20).std().to_numpy(),
    }


# sign of each signal in the composite (+1 = high value -> long)
PRIOR_SIGNS = {
    "r_last30": -1, "r_today": -1, "r1d": -1, "r5d": -1, "dist_hi20": -1,
    "ovn60": +1, "intra20": -1,
}


def xs_z(x: np.ndarray, cols) -> np.ndarray:
    """Cross-sectional z-score within `cols`; other columns NaN."""
    out = np.full_like(x, np.nan)
    sub = x[:, cols]
    mu = np.nanmean(sub, axis=1, keepdims=True)
    sd = np.nanstd(sub, axis=1, keepdims=True)
    with np.errstate(invalid="ignore", divide="ignore"):
        out[:, cols] = (sub - mu) / sd
    return out


def composite(sig: dict, cols, weights: dict | None = None) -> np.ndarray:
    """Weighted sum of cross-sectional z-scores (default: equal weights with prior signs).

    Symbols missing on a day (all signals NaN, or `r_last30` NaN when present) stay NaN so
    day-varying panels never assign them a zero score.
    """
    weights = weights or PRIOR_SIGNS
    acc = None
    any_ok = None
    for k, w in weights.items():
        zk = xs_z(sig[k], cols)
        ok = np.isfinite(zk)
        any_ok = ok if any_ok is None else (any_ok | ok)
        z = np.nan_to_num(np.clip(zk, -3, 3)) * w
        acc = z if acc is None else acc + z
    out = np.full_like(acc, np.nan)
    mask = any_ok
    if "r_last30" in sig:
        mask = mask & np.isfinite(sig["r_last30"])
    sub = np.where(mask[:, cols], acc[:, cols], np.nan)
    out[:, cols] = sub
    return out


def forward_residual(p: Panel, cols, horizon: str = "next_day") -> np.ndarray:
    """Target for IC estimation: return from the fill bar of day d, residual to the cols mean."""
    D, M, S = p.c.shape
    t = decision_slots(p) + 1
    lo = np.log(p.o)
    fill = lo[np.arange(D), t]
    if horizon == "next_day":
        y = np.vstack([fill[1:], np.full(S, np.nan)]) - fill
    elif horizon == "overnight":
        y = np.vstack([lo[1:, 1, :], np.full(S, np.nan)]) - fill
    else:
        raise ValueError(horizon)
    return y - np.nanmean(y[:, cols], axis=1, keepdims=True)


def walk_forward_weights(sig: dict, y: np.ndarray, cols, refit_every: int = 21,
                         min_days: int = 250, shrink: float = 0.5) -> list[tuple[int, dict]]:
    """IC-weighted composite, refit every `refit_every` days on all earlier days only.

    Weight_k = (1 - shrink) * mean_IC_k / sd_IC_k  +  shrink * prior_sign_k * avg|IR|
    (shrinks toward the fixed-sign prior so a noisy month cannot flip a signal).
    The label for day d needs day d+1, so fitting at day f uses days < f - 1.
    """
    names = list(PRIOR_SIGNS)
    D = y.shape[0]
    ics = np.full((D, len(names)), np.nan)
    zs = {k: xs_z(sig[k], cols) for k in names}
    for d in range(D):
        yy = y[d, cols]
        for j, k in enumerate(names):
            x = zs[k][d, cols]
            ok = np.isfinite(yy) & np.isfinite(x)
            if ok.sum() < 5:
                continue
            ics[d, j] = np.corrcoef(pd.Series(x[ok]).rank().to_numpy(),
                                    pd.Series(yy[ok]).rank().to_numpy())[0, 1]
    out = []
    for f in range(min_days, D, refit_every):
        hist = ics[: f - 1]
        mu, sd = np.nanmean(hist, 0), np.nanstd(hist, 0)
        ir = np.where(sd > 0, mu / sd, 0.0)
        prior = np.array([PRIOR_SIGNS[k] for k in names]) * np.nanmean(np.abs(ir))
        w = (1 - shrink) * ir + shrink * prior
        out.append((f, dict(zip(names, w))))
    return out


def composite_walk_forward(sig: dict, y: np.ndarray, cols, **kw) -> np.ndarray:
    sched = walk_forward_weights(sig, y, cols, **kw)
    D = y.shape[0]
    out = np.full_like(y, np.nan)
    for i, (f, w) in enumerate(sched):
        end = sched[i + 1][0] if i + 1 < len(sched) else D
        out[f:end] = composite({k: v[f:end] for k, v in sig.items()}, cols, w)
    return out
