"""E12: the M4 walk-forward re-run on the 12-bank panel (referee item: M4 was a 2-stock pilot).

Same protocol as notebooks/m4_lightgbm_baseline.ipynb, unchanged except for the universe:
  * 53 causal features + `symbol` categorical, 3-class label on the 15-minute forward return with
    the +/-6.5 bps flat band, purged monthly walk-forward from configs/base.yaml `cv`
    (12m train / 1m val / 1m test, 1-day embargo, last 3 months held out);
  * LightGBM at the M4 *baseline* parameters (no tuning: M4b showed tuning is not significant),
    early-stopped on the validation month;
  * multinomial logistic regression (C=0.1, median-imputed, standardised, symbol dummies);
  * momentum / reversion on ret_15; class-prior log loss;
  * trading rule: sign(score) on the top-|score| fraction chosen on validation, next-open entry,
    15-minute hold, one position per symbol, 6.5 bps round trip.

Inference: NW t on the per-fold IC series, NW t on the per-fold IC *difference* LightGBM - logit
(does the booster rank better than a linear model?), and Diebold-Mariano on per-fold log loss.

    PYTHONPATH=src python scripts/paper/e12_m4_panel.py
"""
import sys
import time
import warnings

import lightgbm as lgb
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss

sys.path[:0] = ["scripts/paper"]
from common import RUNS, md, nw_tstat, write_report  # noqa: E402
from edge_vs_cost.config import CLEAN, DATA, load_config  # noqa: E402
from edge_vs_cost.cv import walk_forward  # noqa: E402

warnings.filterwarnings("ignore", category=DeprecationWarning)
OUT = RUNS / "e12"
OUT.mkdir(parents=True, exist_ok=True)
cfg = load_config()
H = cfg["label"]["horizon_minutes"]
COST = cfg["label"]["round_trip_cost_bps"] / 1e4
STOCKS = ["HDFCBANK", "ICICIBANK", "SBIN", "KOTAKBANK", "AXISBANK", "INDUSINDBK",
          "BANKBARODA", "PNB", "AUBANK", "FEDERALBNK", "CANBK", "IDFCFIRSTB"]
TOP_FRACS = [0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1.0]
BASE_PARAMS = {
    "objective": "multiclass", "num_class": 3,
    "learning_rate": 0.02, "num_leaves": 15, "max_depth": 6, "min_data_in_leaf": 500,
    "feature_fraction": 0.7, "bagging_fraction": 0.7, "bagging_freq": 1, "lambda_l2": 10.0,
    "seed": 42, "verbose": -1, "num_threads": 12,
}

# ---------------------------------------------------------------- data
parts = []
for s in STOCKS:
    d = pd.read_parquet(DATA / "features" / "1min" / f"{s}.parquet")
    b = pd.read_parquet(CLEAN / "1min" / f"{s}.parquet")
    day = b.index.normalize()
    d["trade_ret"] = np.log(b["close"].groupby(day).shift(-H) / b["open"].groupby(day).shift(-1))
    d["symbol"] = s
    parts.append(d)
df = pd.concat(parts).dropna(subset=["label", "trade_ret"]).sort_index(kind="stable")
df["symbol"] = pd.Categorical(df["symbol"], categories=STOCKS)
del parts

TARGETS = ["fwd_ret", "label", "label_end", "trade_ret"]
FEATURES = [c for c in df.columns if c not in TARGETS]
NUM = [c for c in FEATURES if c != "symbol"]
X = df[FEATURES]
y = (df["label"] + 1).astype(int).to_numpy()
FWD = df["fwd_ret"].to_numpy()
day_idx = df.index.tz_localize(None).normalize()
SYM = df["symbol"].cat.codes.to_numpy()
MINUTE = (df.index.as_unit("s").asi8 // 60).astype(np.int64)
TRADE_RET = df["trade_ret"].to_numpy()
folds = walk_forward(df.index, df["label_end"], **cfg["cv"])
print(f"{len(df):,} rows, {len(FEATURES)} features, {len(folds)} folds: "
      f"{folds[0].test_start.date()} .. {folds[-1].test_end.date()}", flush=True)


# ---------------------------------------------------------------- trading rule (as M4)
def trades(score, rows, cut):
    cand = np.flatnonzero((np.abs(score) >= cut) & (score != 0))
    if len(cand) == 0:
        return pd.DataFrame({"day": [], "net": [], "gross": []})
    r = rows[cand]
    order = np.lexsort((MINUTE[r], SYM[r]))
    cand, r = cand[order], r[order]
    keep = np.zeros(len(r), dtype=bool)
    sym, minute = SYM[r], MINUTE[r]
    free_at, last_sym = -1, -1
    for i in range(len(r)):
        if sym[i] != last_sym:
            last_sym, free_at = sym[i], -1
        if minute[i] >= free_at:
            keep[i] = True
            free_at = minute[i] + H
    cand, r = cand[keep], r[keep]
    gross = np.sign(score[cand]) * TRADE_RET[r]
    return pd.DataFrame({"day": day_idx[r], "net": gross - COST, "gross": gross})


def pick_cut(sv, rows):
    best, best_cut = 0.0, np.inf
    a = np.abs(sv)
    for q in TOP_FRACS:
        cut = np.quantile(a, 1 - q) if q < 1 else 0.0
        t = trades(sv, rows, cut)
        if len(t) >= 50 and t["net"].mean() > best:
            best, best_cut = t["net"].mean(), cut
    return best_cut


def gross_at(st, rows, q):
    """Gross bps/trade on test at a fixed top-|score| fraction q (no validation gate)."""
    a = np.abs(st)
    t = trades(st, rows, np.quantile(a, 1 - q))
    return t["gross"].mean() * 1e4 if len(t) else np.nan, len(t)


def stats(sv, st, f):
    cut = pick_cut(sv, f.val)
    t = trades(st, f.test, cut)
    test_days = np.unique(day_idx[f.test])
    daily = t.groupby("day")["net"].sum().reindex(test_days, fill_value=0)
    g1, n1 = gross_at(st, f.test, 0.01)
    g5, n5 = gross_at(st, f.test, 0.05)
    return {
        "ic": spearmanr(st, FWD[f.test]).statistic if np.std(st) > 0 else np.nan,
        "trades": len(t),
        "gross_bps_per_trade": t["gross"].mean() * 1e4 if len(t) else np.nan,
        "net_bps_per_trade": t["net"].mean() * 1e4 if len(t) else np.nan,
        "net_bps_per_day": daily.mean() * 1e4,
        "gross_top1_bps": g1, "n_top1": n1, "gross_top5_bps": g5, "n_top5": n5,
    }, daily


def logreg(f):
    Xtr = X.iloc[f.train][NUM]
    med = Xtr.median()
    mu, sd = Xtr.fillna(med).mean(), Xtr.fillna(med).std().replace(0, 1)

    def prep(rows):
        Z = ((X.iloc[rows][NUM].fillna(med) - mu) / sd).clip(-10, 10)
        sym = X.iloc[rows]["symbol"]
        for s in STOCKS[1:]:
            Z["is_" + s] = (sym == s).astype(float)
        return Z.to_numpy(np.float64)

    m = LogisticRegression(C=0.1, max_iter=300).fit(prep(f.train), y[f.train])
    return m.predict_proba(prep(f.val)), m.predict_proba(prep(f.test))


# ---------------------------------------------------------------- walk-forward
rows, daily = [], {}
r15 = np.nan_to_num(X["ret_15"].to_numpy())
t_all = time.time()
for k, f in enumerate(folds):
    t0 = time.time()
    tr = lgb.Dataset(X.iloc[f.train], y[f.train])
    va = lgb.Dataset(X.iloc[f.val], y[f.val], reference=tr)
    m = lgb.train(BASE_PARAMS, tr, 5000, valid_sets=[va],
                  callbacks=[lgb.early_stopping(200, verbose=False)])
    pv = m.predict(X.iloc[f.val], num_iteration=m.best_iteration)
    pt = m.predict(X.iloc[f.test], num_iteration=m.best_iteration)
    lv, lt = logreg(f)
    prior = np.bincount(y[f.train], minlength=3) / len(f.train)
    yt = y[f.test]
    scores = {
        "lightgbm": (pv[:, 2] - pv[:, 0], pt[:, 2] - pt[:, 0], pt),
        "logreg": (lv[:, 2] - lv[:, 0], lt[:, 2] - lt[:, 0], lt),
        "reversion": (-r15[f.val], -r15[f.test], None),
        "momentum": (r15[f.val], r15[f.test], None),
    }
    for name, (sv, st, proba) in scores.items():
        s, d = stats(sv, st, f)
        if proba is not None:
            s["logloss"] = log_loss(yt, proba, labels=[0, 1, 2])
        rows.append({"model": name, "fold": k, "test_start": f.test_start} | s)
        daily.setdefault(name, []).append(d)
    rows.append({"model": "prior", "fold": k, "test_start": f.test_start,
                 "logloss": log_loss(yt, np.tile(prior, (len(yt), 1)), labels=[0, 1, 2])})
    print(f"fold {k:2d} {f.test_start.date()} iters={m.best_iteration:4d} "
          f"{time.time() - t0:6.1f}s", flush=True)
    pd.DataFrame(rows).to_parquet(OUT / "folds.parquet")

res = pd.DataFrame(rows)
res.to_parquet(OUT / "folds.parquet")
pd.to_pickle(daily, OUT / "daily.pkl")
print(f"walk-forward done in {(time.time() - t_all) / 60:.1f} min", flush=True)

# ---------------------------------------------------------------- report
ic = res.pivot_table(index="fold", columns="model", values="ic")
ll = res.pivot_table(index="fold", columns="model", values="logloss")
summ = []
for mname in ["lightgbm", "logreg", "reversion", "momentum"]:
    x = ic[mname].to_numpy()
    mu, se, t = nw_tstat(x)
    sub = res[res.model == mname]
    summ.append(dict(
        model=mname, mean_ic=mu, nw_t=t, ic_ir=x.mean() / x.std(ddof=1),
        months_ic_pos=float((x > 0).mean()),
        logloss=ll[mname].mean() if mname in ll else np.nan,
        months_beat_prior=float((ll[mname] < ll["prior"]).mean()) if mname in ll else np.nan,
        months_traded=int((sub["trades"] > 0).sum()),
        trades=int(sub["trades"].sum()),
        gross_bps_tr=np.average(sub["gross_bps_per_trade"].fillna(0), weights=sub["trades"])
        if sub["trades"].sum() else np.nan,
        gross_top1=np.nanmean(sub["gross_top1_bps"]), gross_top5=np.nanmean(sub["gross_top5_bps"]),
        net_bps_day=pd.concat(daily[mname]).mean() * 1e4,
    ))
summ = pd.DataFrame(summ)

tests = []
for a, b, what in [("lightgbm", "logreg", "ic"), ("lightgbm", "logreg", "logloss"),
                   ("lightgbm", "prior", "logloss"), ("logreg", "prior", "logloss")]:
    tab = ic if what == "ic" else ll
    dlt = (tab[a] - tab[b]).to_numpy()
    mu, se, t = nw_tstat(dlt)
    from scipy import stats as ss
    tests.append(dict(pair=f"{a} - {b}", metric=what, folds=len(dlt), mean_diff=mu, nw_t=t,
                      p=2 * ss.t.sf(abs(t), len(dlt) - 1)))
tests = pd.DataFrame(tests)

yr = res[res.model.isin(["lightgbm", "logreg"])].assign(
    year=lambda d: pd.to_datetime(d.test_start).dt.year).pivot_table(
    index="year", columns="model", values="ic")

lines = [
    "# E12: M4 walk-forward on the 12-bank panel",
    "",
    f"Universe: {', '.join(STOCKS)}. {len(df):,} labelled rows, {len(FEATURES)} features, "
    f"{len(folds)} test months ({folds[0].test_start.date()} .. {folds[-1].test_end.date()}). "
    "LightGBM at M4 baseline parameters (untuned), logistic regression C=0.1. 6.5 bps round trip.",
    "",
    "## Forecast skill and trading",
    md(summ, index=False, fmt="{:.4f}"),
    "",
    "`gross_top1` / `gross_top5`: mean test gross bps/trade at a fixed top-1% / top-5% |score| "
    "(no validation gate). `months_traded`, `trades`, `gross_bps_tr`, `net_bps_day` use the M4 "
    "validation-selected rule (flat when no fraction is net-positive on validation).",
    "",
    "## Paired tests (per-fold, Newey-West)",
    md(tests, index=False, fmt="{:.5f}"),
    "",
    "## Mean test IC by year",
    md(yr, fmt="{:.4f}"),
]
print("\n".join(lines))
write_report("e12", lines)
