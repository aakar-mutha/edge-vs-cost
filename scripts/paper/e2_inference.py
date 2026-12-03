"""E2: the statistical inference pass over every search the project ran.

  1. Classical grid (156 configs, runs/classical): daily net pnl re-simulated here.
       * White's Reality Check and Hansen's SPA (consistent, studentised) on the OOS days,
         benchmark = flat (0), stationary bootstrap (mean block 10 days, 2000 draws);
       * PBO by CSCV (Bailey et al. 2017), 16 blocks over all trading days;
       * deflated Sharpe of the selected config and the ensemble.
  2. M5 triple-barrier grid (4 models x 3 q x 33 exits = 396 cells): daily net bps per cell on the
     test window (sum of per-trade net returns, equal unit per trade) rebuilt from the saved scores.
     The hindsight cell was *chosen* on these days, so RC / SPA here ask whether the best of 396
     cells beats zero after the search; PBO splits the test days.
  3. Deflated Sharpe with the full trial count across M4, M5 and the classical study.
  4. IC inference: Newey-West t on the M4 per-fold IC series (Fama-MacBeth style: one IC per
     month-long test fold) and on the daily 15:19 last30 IC.
  5. Diebold-Mariano LightGBM vs logistic on per-fold test log loss (NW variance).

    PYTHONPATH=src python scripts/paper/e2_inference.py [--boot 2000]
"""
import argparse
import itertools
import sys
from math import comb

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from scipy import stats as ss

sys.path[:0] = ["scripts/paper", "scripts"]
import classical_common as CC  # noqa: E402
import classical_daily as CD  # noqa: E402
from common import RUNS, md, nw_tstat, stationary_bootstrap_idx, write_report  # noqa: E402
from edge_vs_cost import panel, sim  # noqa: E402
from edge_vs_cost.classical import signals as sg  # noqa: E402
from edge_vs_cost.classical.evaluate import DESIGN_END  # noqa: E402
from edge_vs_cost.config import CLEAN, DATA  # noqa: E402
from edge_vs_cost.engine import ALLIN65, Engine  # noqa: E402

OUT = RUNS / "e2"
M5 = DATA / "results" / "m5"
M4 = DATA / "results" / "m4"
BLOCK = 10


# ---------------------------------------------------------------- tests

def rc_spa(d: np.ndarray, n_boot: int, rng) -> dict:
    """White RC and Hansen SPA_c p-values for H0: no column of d (T, K) has positive mean."""
    T, K = d.shape
    mu = d.mean(0)
    idx = stationary_bootstrap_idx(T, n_boot, BLOCK, rng)
    mb = np.empty((n_boot, K))
    for i in range(0, n_boot, 100):
        mb[i:i + 100] = d[idx[i:i + 100]].mean(1)
    omega = np.sqrt(T) * mb.std(0)
    omega[omega == 0] = np.inf
    rt = np.sqrt(T)
    # White: non-studentised, least favourable (fully recentred)
    v_rc = rt * mu.max()
    rc_b = (rt * (mb - mu)).max(1)
    # Hansen SPA_c: studentised, recentred only for columns that are not clearly bad
    t_k = rt * mu / omega
    v_spa = max(0.0, t_k.max())
    keep = t_k >= -np.sqrt(2 * np.log(np.log(T)))
    mu_c = np.where(keep, mu, 0.0)
    spa_b = np.maximum(0.0, (rt * (mb - mu_c) / omega).max(1))
    best = int(np.argmax(t_k))
    return dict(K=K, T=T, best_col=best, best_mean=mu[best], best_t=t_k[best],
                rc_p=float((rc_b >= v_rc).mean()), spa_p=float((spa_b >= v_spa).mean()))


def pbo_cscv(M: np.ndarray, S: int = 16) -> dict:
    """Probability of backtest overfitting via combinatorially symmetric CV on Sharpe."""
    T, N = M.shape
    blocks = np.array_split(np.arange(T), S)
    s1 = np.array([M[b].sum(0) for b in blocks])
    s2 = np.array([(M[b] ** 2).sum(0) for b in blocks])
    n = np.array([len(b) for b in blocks])

    def sr(sel):
        k = n[sel].sum()
        m = s1[sel].sum(0) / k
        v = s2[sel].sum(0) / k - m ** 2
        return m / np.sqrt(np.where(v > 0, v, np.nan))
    lam, deg = [], []
    for c in itertools.combinations(range(S), S // 2):
        ins = np.zeros(S, bool)
        ins[list(c)] = True
        a, b = sr(ins), sr(~ins)
        a = np.nan_to_num(a, nan=-np.inf)
        best = int(np.argmax(a))
        w = (ss.rankdata(np.nan_to_num(b, nan=-np.inf))[best]) / (N + 1)
        lam.append(np.log(w / (1 - w)))
        deg.append(b[best])
    lam = np.array(lam)
    return dict(pbo=float((lam <= 0).mean()), n_splits=comb(S, S // 2),
                median_logit=float(np.median(lam)),
                oos_sr_of_is_best_median=float(np.nanmedian(deg)) * np.sqrt(250))


def deflated_sharpe(x: np.ndarray, n_trials: int, sr_var: float) -> dict:
    """Bailey & Lopez de Prado (2014). sr_var: variance of per-period Sharpe across trials."""
    x = np.asarray(x, float)
    T = len(x)
    sr = x.mean() / x.std(ddof=1)
    g3, g4 = ss.skew(x), ss.kurtosis(x, fisher=False)
    em = 0.5772156649
    sr0 = np.sqrt(sr_var) * ((1 - em) * ss.norm.ppf(1 - 1 / n_trials)
                             + em * ss.norm.ppf(1 - 1 / (n_trials * np.e)))
    z = (sr - sr0) * np.sqrt(T - 1) / np.sqrt(1 - g3 * sr + (g4 - 1) / 4 * sr ** 2)
    return dict(T=T, sr_ann=sr * np.sqrt(250), sr0_ann=sr0 * np.sqrt(250), n_trials=n_trials,
                dsr=float(ss.norm.cdf(z)), psr0=float(ss.norm.cdf(
                    sr * np.sqrt(T - 1) / np.sqrt(1 - g3 * sr + (g4 - 1) / 4 * sr ** 2))))


# ---------------------------------------------------------------- data

def classical_daily():
    p = panel.load()
    cols = [p.sym(s) for s in panel.BANKS]
    books, meta = CD.grid(CD.build_scores(p, cols), cols, sg.decision_slots(p))
    eng = Engine(p)
    first = p.days[CD.START]
    rr = eng.run_many(books, ALLIN65)
    M = pd.concat([r.pnl for r in rr], axis=1)
    M = M[M.index >= first]
    M.columns = range(len(meta))
    both = CC.run_both(p, cols, first)
    ic = CC.last30_ic(p, cols)
    return M, pd.DataFrame(meta), both, ic[ic.index >= first]


def m5_cell(syms, model, q, cut, rule, days):
    tr = sim.add_returns(sim.run_rule(syms, model, "test", cut, rule), 6.5)
    d = tr.groupby(tr.entry_time.dt.tz_localize(None).dt.normalize()).net_ret.sum() * 1e4
    return (model, q, rule.name), d.reindex(days, fill_value=0.0)


def m5_daily():
    sc = pd.read_parquet(M5 / "banks_tb_scores.parquet")
    models = ["tb1_30", "tb1_60", "tb2_30", "tb2_60"]
    syms = sim.load_symbols(sc, CLEAN / "1min", DATA / "features" / "1min", models)
    days = pd.DatetimeIndex(sorted(sc[sc.split == "test"].index.tz_localize(None).normalize()
                                   .unique()))
    cuts = {(m, q): sc[sc.split == "val"][m].abs().quantile(1 - q)
            for m in models for q in (0.01, 0.02, 0.05)}
    jobs = [(m, q, cuts[(m, q)], r) for m in models for q in (0.01, 0.02, 0.05)
            for r in sim.default_rules(375)]
    res = Parallel(n_jobs=10)(delayed(m5_cell)(syms, *j, days) for j in jobs)
    M = pd.concat([d for _, d in res], axis=1)
    M.columns = pd.MultiIndex.from_tuples([k for k, _ in res], names=["model", "q", "rule"])
    return M


def trial_count() -> pd.DataFrame:
    import sqlite3
    with sqlite3.connect(M4 / "optuna.db") as c:
        n_opt = c.execute("select count(*) from trials").fetchone()[0]
    rows = [("classical grid (runs/classical)", 156),
            ("M4 baseline models", 5), ("M4 Optuna trials", n_opt),
            ("M5 score-sweep, banks + small", len(pd.read_csv(M5 / "banks_sweep.csv"))
             + len(pd.read_csv(M5 / "small_sweep.csv"))),
            ("M5 triple-barrier cells (test)", 396),
            ("M5 move-gate cells (test)", len(pd.read_csv(M5 / "banks_movegate_grid.csv")) // 2),
            ("M5 short-horizon cells", len(pd.read_csv(M5 / "banks_short_grid.csv")))]
    t = pd.DataFrame(rows, columns=["search", "trials"])
    return pd.concat([t, pd.DataFrame([("total", t.trials.sum())], columns=t.columns)])


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--boot", type=int, default=2000)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(11)
    lines = ["# E2: inference pass", ""]

    # 1. classical
    M, meta, both, ic = classical_daily()
    M.to_parquet(OUT / "classical_daily_net.parquet")
    oos = M[M.index > DESIGN_END]
    rows = []
    for name, dd in [("classical 156, OOS net", oos.to_numpy()),
                     ("classical 156, design net", M[M.index <= DESIGN_END].to_numpy())]:
        rows.append(dict(test=name, **rc_spa(dd, args.boot, rng)))
    print("classical RC/SPA done", flush=True)
    pbo_c = pbo_cscv(M.to_numpy())
    sr_var_c = (M.mean() / M.std()).var()

    # 2. M5
    M5d = (pd.read_parquet(OUT / "m5_tb_daily_net.parquet") if (OUT / "m5_tb_daily_net.parquet").exists()
           else m5_daily())
    M5d.to_parquet(OUT / "m5_tb_daily_net.parquet")
    r5 = rc_spa(M5d.to_numpy(), args.boot, rng)
    r5["best_col"] = " / ".join(map(str, M5d.columns[r5["best_col"]]))
    rows.append(dict(test="M5 triple-barrier 396, test net", **r5))
    fz = M5d[("tb2_60", 0.05, "barrier_tp3_sl2_max375")]
    rows.append(dict(test="M5 hindsight cell alone (as if not searched)", K=1, T=len(fz),
                     best_mean=fz.mean(), best_t=nw_tstat(fz)[2]))
    pbo_5 = pbo_cscv(M5d.to_numpy(), S=10)
    # cells that trade on most days only: sparse cells have degenerate daily Sharpes
    dense = (M5d != 0).mean() >= 0.8
    sr_var_5 = (M5d.loc[:, dense].mean() / M5d.loc[:, dense].std()).var()
    print("M5 done", flush=True)
    lines += ["## 1. Reality Check / SPA (benchmark: flat)", "",
              f"Stationary bootstrap, mean block {BLOCK} days, {args.boot} draws. best_t is the "
              "studentised mean of the best column; best_mean in bps/day.", "",
              md(pd.DataFrame(rows), index=False, fmt="{:.3f}"), "",
              "## 2. Probability of backtest overfitting (CSCV)", "",
              md(pd.DataFrame([dict(grid="classical 156, all trading days, 16 blocks", **pbo_c),
                               dict(grid="M5 396 cells, test days, 10 blocks", **pbo_5)]),
                 index=False, fmt="{:.3f}"), ""]

    # 3. deflated Sharpe
    tc = trial_count()
    n_all = int(tc.trials.iloc[-1])
    sel_idx = int(meta.index[(meta.score == "last30") & (meta.k_in == 3) & (meta.k_out == 5)
                             & (meta.entry == "limit") & (~meta.stop) & (meta["mode"] == "multi")][0])
    drows = []
    for lab, x in [("selected, OOS net", oos[sel_idx]),
                   ("ensemble, OOS net", both[("ensemble", "net")][lambda s: s.index > DESIGN_END]),
                   ("selected, full net", M[sel_idx])]:
        for n_tr, var, vlab in [(156, sr_var_c, "classical"), (n_all, sr_var_c, "classical")]:
            drows.append(dict(series=lab, trials=n_tr, sr_var_from=vlab,
                              **deflated_sharpe(x.to_numpy(), n_tr, var)))
    for n_tr in (396, n_all):
        # the M5 cross-cell Sharpe variance is dominated by cells that lose the cost every day
        # (sr0 > 10 annualised), so the classical grid's variance is used: a lenient haircut
        drows.append(dict(series="M5 hindsight cell, test daily net", trials=n_tr,
                          sr_var_from=f"classical (M5 own: {np.sqrt(sr_var_5 * 250):.1f} ann. sd)",
                          **deflated_sharpe(fz.to_numpy(), n_tr, sr_var_c)))
    lines += ["## 3. Deflated Sharpe", "", "Trial count:", "", md(tc, index=False), "",
              "sr0 = expected maximum Sharpe of N unskilled trials given the cross-trial Sharpe "
              "variance; DSR = P(true SR > 0 | the search). PSR(0) ignores the search.", "",
              md(pd.DataFrame(drows), index=False, fmt="{:.3f}"), ""]

    # 4-5. IC and DM
    f = pd.read_parquet(M4 / "baseline_folds.parquet")
    t = pd.read_parquet(M4 / "tuned_folds.parquet")
    f = pd.concat([f, t])
    irows = []
    for m in ["lightgbm", "lightgbm_tuned", "logreg", "momentum", "reversion"]:
        x = f[f.model == m].sort_values("fold")
        mu, se, tt = nw_tstat(x.ic, lags=2)
        irows.append(dict(series=f"M4 {m} per-fold IC", n=len(x), mean=mu, se=se, t=tt,
                          ir=mu / x.ic.std(), share_pos=(x.ic > 0).mean()))
    mu, se, tt = nw_tstat(ic.dropna())
    irows.append(dict(series="classical last30 daily IC (15:19)", n=int(ic.notna().sum()), mean=mu,
                      se=se, t=tt, ir=mu / ic.std(), share_pos=(ic > 0).mean()))
    o = ic[ic.index > DESIGN_END].dropna()
    mu, se, tt = nw_tstat(o)
    irows.append(dict(series="classical last30 daily IC, OOS", n=len(o), mean=mu, se=se, t=tt,
                      ir=mu / o.std(), share_pos=(o > 0).mean()))
    ll = f.pivot_table(index="fold", columns="model", values="logloss")
    dmrows = []
    for a, b in [("lightgbm", "logreg"), ("lightgbm_tuned", "logreg"), ("lightgbm_tuned", "lightgbm")]:
        dl = (ll[a] - ll[b]).dropna()
        mu, se, tt = nw_tstat(dl, lags=2)
        dmrows.append(dict(pair=f"{a} - {b}", folds=len(dl), mean_logloss_diff=mu, se=se, dm_t=tt,
                           p_two_sided=2 * ss.t.sf(abs(tt), len(dl) - 1),
                           folds_a_better=(dl < 0).mean()))
    lines += ["## 4. IC inference (Newey-West)", "",
              md(pd.DataFrame(irows), index=False, fmt="{:.4f}"), "",
              "## 5. Diebold-Mariano on per-fold test log loss (negative = first model better)", "",
              md(pd.DataFrame(dmrows), index=False, fmt="{:.5f}"), ""]
    write_report("e2", lines)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
