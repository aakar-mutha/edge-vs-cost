"""E3: the M5 hindsight triple-barrier cell, frozen, walked forward over the earlier years.

The cell (model tb2_60, entry q = 5%, exit target 3 sigma / stop 2 sigma / max hold to the close) was picked on the
M5 test window 2026-05-05 .. 2026-10-07. Every month before 2026-05 is therefore out of sample
for that *choice*. Here nothing is chosen: the label, model params, q and exit are fixed, and the
model is retrained M4-style.

Protocol per fold (cv.walk_forward: 12 m train | 1 m val | 1 m test, monthly roll, 1-day embargo):
  * train on the train months (rows subsampled 1-in-3, as in M5), early stopping on val;
  * refit on train + val with 1.1x the best rounds (as in M5) and score the test month;
  * entry cut = 95th percentile of |score| of the early-stopped model on the val month.
Data is cut at 2026-04-30, so no row of the M5 test window is used, not even for training.

Also reported, as context only: q = 1% / 2%, tp3/sl2/max60, tp2/sl2/max375 and fixed_60.
Re-run only the trading stage from saved scores with --from-scores.

    PYTHONPATH=src python scripts/paper/e3_tb_walkforward.py
Writes runs/paper/e3/{folds.csv, trades.parquet, grid.csv, report.md}.
"""
import argparse
import sys
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

sys.path[:0] = ["scripts", "scripts/paper"]
import m5_split_baseline as M                       # noqa: E402
from common import md, write_report                 # noqa: E402
from edge_vs_cost.labels import barrier_labels         # noqa: E402
from edge_vs_cost import sim                           # noqa: E402
from edge_vs_cost.config import CLEAN, DATA            # noqa: E402
from edge_vs_cost.cv import walk_forward               # noqa: E402

OUT = Path("runs/paper/e3")
END = pd.Timestamp("2026-04-30 23:59", tz="Asia/Kolkata")
K, T, SUB, COST = 2, 60, 3, 6.5
QS = (0.01, 0.02, 0.05)
FROZEN = ("q0.05", "barrier_tp3_sl2_max375")
RULES = [sim.rule_barrier(3, 2, 375), sim.rule_barrier(3, 2, 60), sim.rule_barrier(2, 2, 375),
         sim.rule_fixed(60)]
P = {"objective": "multiclass", "num_class": 3, "learning_rate": 0.03, "num_leaves": 15,
     "max_depth": 6, "min_data_in_leaf": 500, "feature_fraction": 0.7, "bagging_fraction": 0.7,
     "bagging_freq": 1, "lambda_l2": 10.0, "seed": 42, "verbose": -1, "num_threads": 10}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-scores", action="store_true")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.from_scores:
        return trade(pd.read_csv(OUT / "folds.csv"), pd.read_parquet(OUT / "test_scores.parquet"))
    df = M.load(M.BANKS)
    df = df[df.index <= END]
    lab = np.full(len(df), np.nan)
    for s in M.BANKS:
        b = pd.read_parquet(CLEAN / "1min" / f"{s}.parquet")
        b = b[b.index <= END]
        v60 = pd.read_parquet(DATA / "features" / "1min" / f"{s}.parquet", columns=["vol_60"])[
            "vol_60"].reindex(b.index).to_numpy()
        m = (df["symbol"] == s).to_numpy()
        lab[m] = pd.Series(barrier_labels(b, v60, K, T), index=b.index).reindex(df.index[m]).to_numpy()
    feats = [c for c in df.columns if c not in M.TARGETS]
    X = df[feats]
    ok = np.isfinite(lab)
    y = np.where(ok, lab, 0).astype(int) + 1
    # barrier labels never cross the close; the vertical barrier is <= T + 1 bars after t
    label_end = df.index + pd.Timedelta(minutes=T + 1)
    folds = walk_forward(df.index, label_end, holdout_months=0)
    print(f"{len(df):,} rows, {len(folds)} folds, test {folds[0].test_start.date()} .. "
          f"{folds[-1].test_end.date()}", flush=True)

    sym = df["symbol"].astype(str).to_numpy()
    test_scores, frows = [], []
    for i, f in enumerate(folds):
        t0 = time.time()
        tr = f.train[ok[f.train]][::SUB]
        va = f.val[ok[f.val]]
        val_rows = np.r_[f.train, f.val]
        tr_full = val_rows[ok[val_rows]][::SUB]
        m1 = lgb.train(P, lgb.Dataset(X.iloc[tr], y[tr]), 3000,
                       valid_sets=[lgb.Dataset(X.iloc[va], y[va])],
                       callbacks=[lgb.early_stopping(100, verbose=False)])
        best = m1.best_iteration
        m2 = lgb.train(P, lgb.Dataset(X.iloc[tr_full], y[tr_full]), max(int(best * 1.1), 50))
        pv = m1.predict(X.iloc[f.val], num_iteration=best)
        pt = m2.predict(X.iloc[f.test])
        sv, st = pv[:, 2] - pv[:, 0], pt[:, 2] - pt[:, 0]
        cuts = {q: np.quantile(np.abs(sv), 1 - q) for q in QS}
        kt = ok[f.test]
        frows.append(dict(fold=i, test_start=f.test_start.date(), test_end=f.test_end.date(),
                          best_iter=best, ic_val=spearmanr(sv[ok[f.val]], lab[f.val][ok[f.val]])[0],
                          ic_test=spearmanr(st[kt], lab[f.test][kt])[0],
                          **{f"cut_q{q}": c for q, c in cuts.items()}))
        # scale each q-column by its own fold cut so one global cut of 1.0 applies to every fold
        sc = pd.DataFrame({"symbol": sym[f.test], "split": "test",
                           **{f"q{q}": st / cuts[q] for q in QS}}, index=df.index[f.test])
        test_scores.append(sc)
        print(f"fold {i:2d} {f.test_start.date()}: iter {best:4d}  IC val {frows[-1]['ic_val']:.4f} "
              f"test {frows[-1]['ic_test']:.4f}  ({time.time() - t0:.0f}s)", flush=True)
    folds_df = pd.DataFrame(frows)
    folds_df.to_csv(OUT / "folds.csv", index=False)
    scores = pd.concat(test_scores).sort_index(kind="stable")
    scores.to_parquet(OUT / "test_scores.parquet")
    trade(folds_df, scores)


def trade(folds_df, scores):
    models = [f"q{q}" for q in QS]
    syms = sim.load_symbols(scores, CLEAN / "1min", DATA / "features" / "1min", models)
    trades, grid = [], []
    for mname in models:
        for r in RULES:
            tr = sim.add_returns(sim.run_rule(syms, mname, "test", 1.0, r), COST)
            tr["model"], tr["rule"] = mname, r.name
            trades.append(tr)
            grid.append(dict(q=mname, rule=r.name, n=len(tr), gross=1e4 * tr.gross_ret.mean(),
                             net=1e4 * tr.net_ret.mean(), hold=tr.hold_min.mean()))
    trades = pd.concat(trades, ignore_index=True)
    trades.to_parquet(OUT / "trades.parquet")
    grid = pd.DataFrame(grid)
    grid.to_csv(OUT / "grid.csv", index=False)
    report(folds_df, trades, grid)


def report(folds_df, trades, grid):
    fz = trades[(trades.model == FROZEN[0]) & (trades.rule == FROZEN[1])].copy()
    fz["month"] = fz.entry_time.dt.tz_localize(None).dt.to_period("M")
    fz["year"] = fz.entry_time.dt.year
    by_m = fz.groupby("month").agg(n=("net_ret", "size"), gross=("gross_ret", "mean"),
                                   net=("net_ret", "mean"))
    by_y = fz.groupby("year").agg(n=("net_ret", "size"), gross=("gross_ret", "mean"),
                                  net=("net_ret", "mean"))
    # day-clustered t-stat of net bps per trade (trades within a day are correlated)
    dsum = fz.groupby(fz.entry_time.dt.normalize()).net_ret.agg(["sum", "size"])
    mu = fz.net_ret.mean()
    resid = dsum["sum"] - mu * dsum["size"]
    se = np.sqrt((resid ** 2).sum()) / len(fz)
    lines = [
        "# E3: frozen triple-barrier cell, walk-forward 2022-11 .. 2026-04",
        "",
        f"Frozen cell: tb{K}_{T}, {FROZEN[0]}, {FROZEN[1]}, cost {COST} bps. "
        f"{len(folds_df)} folds; mean test IC {folds_df.ic_test.mean():.4f} "
        f"(IR {folds_df.ic_test.mean() / folds_df.ic_test.std():.2f}).",
        "",
        f"**Frozen cell: {len(fz)} trades, gross {1e4 * fz.gross_ret.mean():.2f} bps, net "
        f"{1e4 * mu:.2f} bps/trade (day-clustered t = {mu / se:.2f}); "
        f"months with positive net: {(by_m.net > 0).sum()}/{len(by_m)}.** "
        f"Break-even cost = {1e4 * fz.gross_ret.mean():.2f} bps.",
        "",
        "## By year (frozen cell)",
        "",
        md(by_y.assign(gross=1e4 * by_y.gross, net=1e4 * by_y.net), fmt="{:.2f}"),
        "",
        "## Context grid (all test months pooled; not used for any choice)",
        "",
        md(grid, index=False, fmt='{:.2f}'),
        "",
        "## By month (frozen cell)",
        "",
        md(by_m.assign(gross=1e4 * by_m.gross, net=1e4 * by_m.net), fmt="{:.2f}"),
        "",
        "## Folds",
        "",
        md(folds_df, index=False, fmt='{:.4f}'),
    ]
    write_report("e3", lines)
    print("\n".join(lines[:8]))


if __name__ == "__main__":
    main()
