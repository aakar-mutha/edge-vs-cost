"""M5: LightGBM baseline on a fixed split -- train through 2026-04-30, test 2026-05-01 onwards.

Two universes under the same split, so the effect of more data is isolated:
  small : BAJFINANCE + IDFCFIRSTB  (the M4 universe)
  banks : those two + the 11 other Bank Nifty constituents (13 stocks, pooled, `symbol` categorical)

Protocol (same as M4 where it applies):
  * features / labels from data/features/1min; label = 3-class 15-min forward return, flat band = cost
  * validation = last 2 months of the training period; 1-day embargo, labels purged across the boundary
  * early stopping + the top-|score| fraction are chosen on validation only
  * final model refit on all rows up to 2026-04-30 with the chosen number of rounds
  * test months are scored once. NOTE: the test window includes the M4 holdout (2026-07-06 on).
"""
import json
import sys
import time
import warnings

import lightgbm as lgb
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score, log_loss, roc_auc_score

from edge_vs_cost.config import CLEAN, DATA, load_config

warnings.filterwarnings("ignore")
cfg = load_config()
H = cfg["label"]["horizon_minutes"]
COST = cfg["label"]["round_trip_cost_bps"] / 1e4
TRAIN_END = pd.Timestamp("2026-04-30")
VAL_START = pd.Timestamp("2026-03-01")
EMBARGO_DAYS = 1
OUT = DATA / "results" / "m5"
OUT.mkdir(parents=True, exist_ok=True)

SMALL = ["BAJFINANCE", "IDFCFIRSTB"]
BANKS = SMALL + ["HDFCBANK", "ICICIBANK", "SBIN", "KOTAKBANK", "AXISBANK", "INDUSINDBK",
                 "BANKBARODA", "PNB", "AUBANK", "FEDERALBNK", "CANBK"]
TARGETS = ["fwd_ret", "label", "label_end", "trade_ret", "entry_px", "exit_px"]
TOP_FRACS = [0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1.0]
PARAMS = {
    "objective": "multiclass", "num_class": 3,
    "learning_rate": 0.02, "num_leaves": 15, "max_depth": 6, "min_data_in_leaf": 500,
    "feature_fraction": 0.7, "bagging_fraction": 0.7, "bagging_freq": 1, "lambda_l2": 10.0,
    "seed": 42, "verbose": -1, "num_threads": 12,
}


def load(symbols: list[str]) -> pd.DataFrame:
    parts = []
    for s in symbols:
        d = pd.read_parquet(DATA / "features" / "1min" / f"{s}.parquet")
        b = pd.read_parquet(CLEAN / "1min" / f"{s}.parquet")
        day = b.index.normalize()
        d["trade_ret"] = np.log(b["close"].groupby(day).shift(-H) / b["open"].groupby(day).shift(-1))
        d["entry_px"] = b["open"].groupby(day).shift(-1)          # next bar's open
        d["exit_px"] = b["close"].groupby(day).shift(-H)          # close of bar t+H
        d["symbol"] = s
        parts.append(d)
    df = pd.concat(parts).dropna(subset=["label", "trade_ret"]).sort_index(kind="stable")
    df["symbol"] = pd.Categorical(df["symbol"], categories=symbols)
    return df


class Run:
    def __init__(self, name: str, symbols: list[str], df_all: pd.DataFrame):
        self.name, self.symbols = name, symbols
        self.df = df_all[df_all["symbol"].isin(symbols)].copy()
        self.df["symbol"] = pd.Categorical(self.df["symbol"].astype(str), categories=symbols)
        df = self.df
        self.features = [c for c in df.columns if c not in TARGETS]
        self.X = df[self.features]
        self.y = (df["label"] + 1).astype(int).to_numpy()
        self.day = df.index.tz_localize(None).normalize()
        self.sym = df["symbol"].cat.codes.to_numpy()
        self.minute = (df.index.as_unit("s").asi8 // 60).astype(np.int64)
        self.trade_ret = df["trade_ret"].to_numpy()
        self.entry_px = df["entry_px"].to_numpy()
        self.exit_px = df["exit_px"].to_numpy()
        self.fwd = df["fwd_ret"].to_numpy()

        days = pd.DatetimeIndex(self.day.unique()).sort_values()
        val_days = days[(days >= VAL_START) & (days <= TRAIN_END)][EMBARGO_DAYS:]
        test_days = days[days > TRAIN_END][EMBARGO_DAYS:]
        label_end = pd.DatetimeIndex(df["label_end"].to_numpy())
        first_val = df.index[np.isin(self.day, val_days)].min()
        first_test = df.index[np.isin(self.day, test_days)].min()
        in_early = (self.day < VAL_START) & ~(label_end >= first_val)       # train for early stopping
        in_full = (self.day <= TRAIN_END) & ~(label_end >= first_test)       # refit on train + val
        self.train_es = np.flatnonzero(in_early)
        self.train_full = np.flatnonzero(in_full)
        self.val = np.flatnonzero(np.isin(self.day, val_days))
        self.test = np.flatnonzero(np.isin(self.day, test_days))
        self.test_days = test_days
        print(f"[{name}] {len(df):,} rows | train {len(self.train_es):,} (+val {len(self.val):,} = "
              f"{len(self.train_full):,} refit) | test {len(self.test):,} rows "
              f"{test_days[0].date()}..{test_days[-1].date()} ({len(test_days)} days)", flush=True)

    def trades(self, score: np.ndarray, rows: np.ndarray, cut: float) -> pd.DataFrame:
        """sign(score) where |score| >= cut, entered at the next open, held H min, one position
        per symbol at a time. net = gross - round-trip cost."""
        cand = np.flatnonzero((np.abs(score) >= cut) & (score != 0))
        if len(cand) == 0:
            return pd.DataFrame({"day": [], "sym": [], "net": [], "gross": [], "row": []})
        r = rows[cand]
        order = np.lexsort((self.minute[r], self.sym[r]))
        cand, r = cand[order], r[order]
        keep = np.zeros(len(r), dtype=bool)
        sym, minute = self.sym[r], self.minute[r]
        free_at, last = -1, -1
        for i in range(len(r)):
            if sym[i] != last:
                last, free_at = sym[i], -1
            if minute[i] >= free_at:
                keep[i] = True
                free_at = minute[i] + H
        cand, r = cand[keep], r[keep]
        gross = np.sign(score[cand]) * self.trade_ret[r]
        return pd.DataFrame({"day": self.day[r], "sym": self.sym[r], "net": gross - COST, "gross": gross,
                             "row": r, "side": np.sign(score[cand])})

    def pick_cut(self, val_score: np.ndarray) -> float:
        best, best_cut = 0.0, np.inf
        a = np.abs(val_score)
        for q in TOP_FRACS:
            cut = np.quantile(a, 1 - q) if q < 1 else 0.0
            t = self.trades(val_score, self.val, cut)
            if len(t) >= 50 and t["net"].mean() > best:
                best, best_cut = t["net"].mean(), cut
        return best_cut

    def evaluate(self, name, val_score, test_score, proba=None) -> dict:
        cut = self.pick_cut(val_score)
        t = self.trades(test_score, self.test, cut)
        daily = t.groupby("day")["net"].sum().reindex(self.test_days, fill_value=0)
        # descriptive (NOT used for selection): gross/net per trade at each top fraction on test
        a = np.abs(test_score)
        sweep = []
        for q in TOP_FRACS:
            c = np.quantile(a, 1 - q) if q < 1 else 0.0
            tt = self.trades(test_score, self.test, c)
            sweep.append({"model": name, "top_frac": q, "trades": len(tt),
                          "gross_bps": tt["gross"].mean() * 1e4 if len(tt) else np.nan,
                          "net_bps": tt["net"].mean() * 1e4 if len(tt) else np.nan})
        out = {
            "model": name, "universe": self.name,
            "ic": spearmanr(test_score, self.fwd[self.test]).statistic if np.std(test_score) > 0 else np.nan,
            "cut_finite": bool(np.isfinite(cut)), "trades": len(t),
            "trades_per_day": len(t) / len(self.test_days),
            "gross_bps_per_trade": t["gross"].mean() * 1e4 if len(t) else 0.0,
            "net_bps_per_trade": t["net"].mean() * 1e4 if len(t) else 0.0,
            "hit_rate": (t["net"] > 0).mean() if len(t) else np.nan,
            "total_net_bps": daily.sum() * 1e4,
            "net_bps_per_day": daily.mean() * 1e4,
            "sharpe": daily.mean() / daily.std() * np.sqrt(252) if daily.std() > 0 else 0.0,
            "max_dd_bps": (daily.cumsum().cummax() - daily.cumsum()).max() * 1e4,
        }
        if proba is not None:
            yt = self.y[self.test]
            out |= {"logloss": log_loss(yt, proba, labels=[0, 1, 2]),
                    "macro_f1": f1_score(yt, proba.argmax(1), average="macro"),
                    "auc_ovr": roc_auc_score(yt, proba, multi_class="ovr")}
        return out, daily, pd.DataFrame(sweep)

    def logreg(self, tr_rows):
        num = [c for c in self.features if c != "symbol"]
        Xtr = self.X.iloc[tr_rows][num]
        med = Xtr.median()
        filled = Xtr.fillna(med)
        mu, sd = filled.mean(), filled.std().replace(0, 1)

        def prep(rows):
            Z = ((self.X.iloc[rows][num].fillna(med) - mu) / sd).clip(-10, 10)
            for s in self.symbols[1:]:
                Z["is_" + s] = (self.X.iloc[rows]["symbol"] == s).astype(float).to_numpy()
            return Z.to_numpy(np.float64)
        lr = LogisticRegression(C=0.1, max_iter=300).fit(prep(tr_rows), self.y[tr_rows])
        return lr.predict_proba(prep(self.val)), lr.predict_proba(prep(self.test))

    def go(self):
        results, dailies, sweeps, extras = [], {}, [], {}
        t0 = time.time()
        # 1. LightGBM: early stop on validation, then refit
        tr = lgb.Dataset(self.X.iloc[self.train_es], self.y[self.train_es])
        va = lgb.Dataset(self.X.iloc[self.val], self.y[self.val], reference=tr)
        m = lgb.train(PARAMS, tr, 5000, valid_sets=[va],
                      callbacks=[lgb.early_stopping(200, verbose=False)])
        best = m.best_iteration
        pv = m.predict(self.X.iloc[self.val], num_iteration=best)
        print(f"[{self.name}] lgb early-stop best_iter={best} ({time.time() - t0:.0f}s)", flush=True)
        n_final = max(int(best * 1.1), 50)
        m2 = lgb.train(PARAMS, lgb.Dataset(self.X.iloc[self.train_full], self.y[self.train_full]), n_final)
        pt = m2.predict(self.X.iloc[self.test])
        extras["best_iter"], extras["final_rounds"] = int(best), n_final
        gain = pd.Series(m2.feature_importance("gain"), index=self.features)
        extras["importance"] = (gain / gain.sum()).sort_values(ascending=False).head(15).round(4).to_dict()
        # prior-only log loss
        prior = np.bincount(self.y[self.train_full], minlength=3) / len(self.train_full)
        extras["prior_logloss"] = float(log_loss(self.y[self.test], np.tile(prior, (len(self.test), 1)), labels=[0, 1, 2]))
        scores = {"lightgbm": (pv[:, 2] - pv[:, 0], pt[:, 2] - pt[:, 0], pt)}
        # 2. logistic regression
        lv, lt = self.logreg(self.train_es)
        scores["logreg"] = (lv[:, 2] - lv[:, 0], lt[:, 2] - lt[:, 0], lt)
        # 3. rule baselines
        r15 = np.nan_to_num(self.X["ret_15"].to_numpy())
        scores["momentum"] = (r15[self.val], r15[self.test], None)
        scores["reversion"] = (-r15[self.val], -r15[self.test], None)

        # per-minute scores for validation and test rows, for exit-rule experiments (notebook)
        rows_all = np.concatenate([self.val, self.test])
        exp = pd.DataFrame({
            "symbol": self.df["symbol"].iloc[rows_all].astype(str).to_numpy(),
            "split": np.r_[np.zeros(len(self.val), dtype="U3") + "val", np.zeros(len(self.test), dtype="U4") + "test"],
        }, index=self.df.index[rows_all])
        for name, (sv, st, _) in scores.items():
            exp[name] = np.r_[sv, st].astype("float32")
        self.score_export = exp

        for name, (sv, st, proba) in scores.items():
            o, d, sw = self.evaluate(name, sv, st, proba)
            results.append(o); dailies[name] = d; sweeps.append(sw)
        dailies["flat"] = pd.Series(0.0, index=self.test_days)
        results.append({"model": "flat", "universe": self.name, "trades": 0, "net_bps_per_day": 0.0,
                        "total_net_bps": 0.0, "sharpe": 0.0, "max_dd_bps": 0.0})

        # per-stock and per-month IC / score diagnostics for LightGBM on test
        st = scores["lightgbm"][1]
        tdf = pd.DataFrame({"symbol": self.df["symbol"].iloc[self.test].astype(str).to_numpy(),
                            "month": self.df.index[self.test].tz_localize(None).to_period("M").astype(str),
                            "score": st, "fwd": self.fwd[self.test]})
        extras["ic_by_symbol"] = {s: float(spearmanr(g.score, g.fwd).statistic) for s, g in tdf.groupby("symbol")}
        extras["ic_by_month"] = {s: float(spearmanr(g.score, g.fwd).statistic) for s, g in tdf.groupby("month")}
        # model trained on `banks`, scored only on the original two stocks
        if self.name == "banks":
            mask = tdf["symbol"].isin(SMALL).to_numpy()
            extras["ic_small_two_stocks"] = float(spearmanr(st[mask], self.fwd[self.test][mask]).statistic)
        print(f"[{self.name}] done in {(time.time() - t0) / 60:.1f} min", flush=True)
        return pd.DataFrame(results), dailies, pd.concat(sweeps), extras


if __name__ == "__main__":
    which = sys.argv[1:] or ["small", "banks"]
    df_all = load(BANKS)
    for name in which:
        run = Run(name, SMALL if name == "small" else BANKS, df_all)
        res, daily, sweep, extras = run.go()
        res.to_csv(OUT / f"{name}_summary.csv", index=False)
        run.score_export.to_parquet(OUT / f"{name}_scores.parquet")
        sweep.to_csv(OUT / f"{name}_sweep.csv", index=False)
        pd.to_pickle(daily, OUT / f"{name}_daily.pkl")
        (OUT / f"{name}_extras.json").write_text(json.dumps(extras, indent=2))
        pd.set_option("display.width", 200, "display.max_columns", 30)
        print(res.round(3).to_string(), flush=True)
