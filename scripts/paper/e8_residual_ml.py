"""E8: ML with a residual-return target and a separate volatility model, on the M5 split.

Same rows, features, split, embargo and purge as M5 (scripts/m5_split_baseline.py, 13 banks):
train <= 2026-02-28 for early stopping, val 2026-03 .. 04, refit through 2026-04-30, test from
2026-05-04. Horizon H = 15 minutes (entry at the next open, exit at close t+H).

  residual target  e = r_stock - beta_s * r_NIFTYBANK over the same window, beta_s from the
                   training rows (OLS per stock); LightGBM regression (L2, target winsorised
                   at the 0.1/99.9% training quantiles);
  volatility model |r_stock| with LightGBM regression on the same features.

Evaluation on test (choices on val only):
  * IC: Spearman(pred, e) pooled, and the per-minute cross-sectional IC (NW t);
  * vol model: Spearman and R^2 of predicted vs realised |r|;
  * trading, top-q |pred| per the val cut, q in {0.5, 1, 2, 5}%:
      unhedged - trade the stock alone, payoff r_stock, cost 6.5 bps;
      hedged   - stock vs beta x NIFTYBANK future, payoff e, cost 6.5 x (1 + beta) bps
                 (every fill costs 6.5 bps all-in);
      vol-gated - hedged, and only where the predicted |move| is in the top half (val cut);
  * the M5 classification LightGBM on the same trades rule, for comparison.

    PYTHONPATH=src python scripts/paper/e8_residual_ml.py
"""
import sys

import lightgbm as lgb
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

sys.path[:0] = ["scripts", "scripts/paper"]
import m5_split_baseline as M  # noqa: E402
from common import RUNS, md, nw_tstat, write_report  # noqa: E402
from edge_vs_cost.config import CLEAN, DATA  # noqa: E402

OUT = RUNS / "e8"
COST = 6.5e-4
QS = (0.005, 0.01, 0.02, 0.05)
P = {"objective": "regression", "learning_rate": 0.02, "num_leaves": 15, "max_depth": 6,
     "min_data_in_leaf": 500, "feature_fraction": 0.7, "bagging_fraction": 0.7, "bagging_freq": 1,
     "lambda_l2": 10.0, "seed": 42, "verbose": -1, "num_threads": 8}
SUB = 3


def index_ret(index):
    b = pd.read_parquet(CLEAN / "1min" / "NIFTYBANK.parquet")
    day = b.index.normalize()
    r = np.log(b["close"].groupby(day).shift(-M.H) / b["open"].groupby(day).shift(-1))
    return r.reindex(index).to_numpy()


def fit(X, y, tr, va, full):
    tr, full = tr[::SUB], full[::SUB]
    m = lgb.train(P, lgb.Dataset(X.iloc[tr], y[tr]), 4000,
                  valid_sets=[lgb.Dataset(X.iloc[va], y[va])],
                  callbacks=[lgb.early_stopping(150, verbose=False)])
    m2 = lgb.train(P, lgb.Dataset(X.iloc[full], y[full]), max(int(m.best_iteration * 1.1), 50))
    return m.predict(X.iloc[va], num_iteration=m.best_iteration), m2, m.best_iteration


def xs_ic(pred, y, minute):
    df = pd.DataFrame({"p": pred, "y": y, "m": minute}).dropna()
    g = df.groupby("m")
    df = df[g.p.transform("size") >= 8]
    ic = df.groupby("m").apply(lambda d: d.p.rank().corr(d.y.rank()), include_groups=False)
    return nw_tstat(ic.to_numpy(), lags=15)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    df = M.load(M.BANKS)
    run = M.Run("banks", M.BANKS, df)
    r_s = run.trade_ret
    r_i = index_ret(run.df.index)
    ok = np.isfinite(r_s) & np.isfinite(r_i)
    tr_all = run.train_full[ok[run.train_full]]
    beta = {}
    for k in range(len(M.BANKS)):
        m = tr_all[run.sym[tr_all] == k]
        x, y = r_i[m], r_s[m]
        beta[k] = float((x * y).sum() / (x * x).sum())
    b = np.array([beta[k] for k in run.sym])
    e = r_s - b * r_i
    X = run.X
    tr, va, full, te = (a[ok[a]] for a in (run.train_es, run.val, run.train_full, run.test))
    lo, hi = np.nanquantile(e[tr], [0.001, 0.999])
    y_res = np.clip(e, lo, hi)
    y_vol = np.abs(r_s)

    pv_r, m_r, it_r = fit(X, y_res, tr, va, full)
    pv_v, m_v, it_v = fit(X, y_vol, tr, va, full)
    pt_r, pt_v = m_r.predict(X.iloc[te]), m_v.predict(X.iloc[te])
    print(f"fitted: residual {it_r} rounds, vol {it_v} rounds", flush=True)

    # M5 classification score on the same rows (saved by M5)
    m5 = pd.read_parquet(DATA / "results" / "m5" / "banks_scores.parquet")
    key = pd.MultiIndex.from_arrays([run.df.index, run.df["symbol"].astype(str)])
    m5 = m5.set_index("symbol", append=True)["lightgbm"]
    m5 = m5[~m5.index.duplicated()].reindex(key).to_numpy()

    stats = []
    mu, _, t = xs_ic(pt_r, e[te], run.minute[te])
    stats.append(dict(model="residual LGB", target="e (resid)", ic_pooled=spearmanr(pt_r, e[te])[0],
                      ic_xs=mu, ic_xs_t=t, best_iter=it_r))
    mu, _, t = xs_ic(m5[te], e[te], run.minute[te])
    fin = np.isfinite(m5[te])
    stats.append(dict(model="M5 classification LGB", target="e (resid)",
                      ic_pooled=spearmanr(m5[te][fin], e[te][fin])[0], ic_xs=mu, ic_xs_t=t))
    stats.append(dict(model="M5 classification LGB", target="r (raw)",
                      ic_pooled=spearmanr(m5[te][fin], r_s[te][fin])[0]))
    stats.append(dict(model="residual LGB", target="r (raw)", ic_pooled=spearmanr(pt_r, r_s[te])[0]))
    rv = y_vol[te]
    stats.append(dict(model="vol LGB", target="|r|", ic_pooled=spearmanr(pt_v, rv)[0],
                      r2=1 - ((rv - pt_v) ** 2).sum() / ((rv - rv.mean()) ** 2).sum(), best_iter=it_v))

    # trading: reuse M5's one-position-per-symbol rule, then re-price the payoff per variant
    vol_cut = np.median(pv_v)
    rows = []
    for name, sv, st in [("residual LGB", pv_r, pt_r), ("M5 classification LGB", m5[va], m5[te])]:
        for q in QS:
            cut = np.nanquantile(np.abs(sv), 1 - q)
            for var in ["unhedged", "hedged", "vol-gated hedged"]:
                s = np.where(np.isfinite(st), st, 0.0)
                if var == "vol-gated hedged":
                    s = np.where(pt_v >= vol_cut, s, 0.0)
                t = run.trades(s, te, cut)
                if not len(t):
                    continue
                rr = t["row"].to_numpy()
                side = t["side"].to_numpy()
                if var == "unhedged":
                    g, c = side * r_s[rr], np.full(len(rr), COST)
                else:
                    g, c = side * e[rr], COST * (1 + np.abs(b[rr]))
                d = pd.Series(g - c).groupby(t["day"].to_numpy()).sum()
                rows.append(dict(model=name, q=q, variant=var, trades=len(t),
                                 gross_bps=1e4 * g.mean(), cost_bps=1e4 * c.mean(),
                                 net_bps=1e4 * (g - c).mean(), edge_over_cost=g.mean() / c.mean(),
                                 day_t=nw_tstat(d.to_numpy(), lags=2)[2]))
    tab = pd.DataFrame(rows)
    tab.to_csv(OUT / "trading.csv", index=False)
    st = pd.DataFrame(stats)
    st.to_csv(OUT / "ic.csv", index=False)
    lines = ["# E8: residual-return target and a separate volatility model (M5 split)", "",
             f"13 banks, H = {M.H} min; test {run.test_days[0].date()} .. {run.test_days[-1].date()}. "
             f"Betas to NIFTYBANK (train OLS): "
             + ", ".join(f"{M.BANKS[k]} {v:.2f}" for k, v in beta.items()) + ".", "",
             "## Predictive accuracy on test", "", md(st, index=False, fmt="{:.4f}"), "",
             "## Trading on test (cut from val |score|; one position per stock at a time)", "",
             "Cost: 6.5 bps per fill, so the hedged trade pays 6.5 x (1 + beta). edge_over_cost = "
             "gross / cost; day_t = NW t of daily summed net.", "",
             md(tab, index=False, fmt="{:.3f}"), ""]
    write_report("e8", lines)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
