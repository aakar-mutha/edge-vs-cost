"""Dynamic-exit trade simulation on per-minute model scores, plus a rupee account (M5).

Conventions (same as the M4 backtest unless stated):
  * A signal at bar i (score known at bar i's close) enters at the NEXT bar's open (bar i+1).
  * One open position per symbol. After an exit, the next signal can come from the exit bar on.
  * Everything is flat by the last bar of the session; no overnight positions.
  * Cost is a flat round trip in bps of entry value, whatever the holding time.
  * Signal-based exits are decided on bar j's close and filled at bar j+1's open.
  * Barrier exits use bar highs/lows. If one bar touches both the target and the stop, the stop
    is assumed to have been hit first. A stop that gaps through its level fills at the open.
  * Time exits fill at the close of the bar where the maximum hold is reached.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

MIN = pd.Timedelta(minutes=1)


# ---------------------------------------------------------------- data

@dataclass
class Sym:
    t: pd.DatetimeIndex
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray
    sigma: np.ndarray        # expected 15-minute move: vol_60 * sqrt(15)
    day_end: np.ndarray      # index of the last bar of each bar's session
    score: dict              # model -> array (NaN where there is no score)
    split: np.ndarray        # "val" / "test" / ""


def load_symbols(scores: pd.DataFrame, clean_dir, feat_dir, models: list[str]) -> dict[str, Sym]:
    out = {}
    lo, hi = scores.index.min().normalize(), scores.index.max().normalize() + pd.Timedelta(days=1)
    for s, sc in scores.groupby("symbol"):
        b = pd.read_parquet(f"{clean_dir}/{s}.parquet")
        b = b[(b.index >= lo) & (b.index < hi)]
        f = pd.read_parquet(f"{feat_dir}/{s}.parquet", columns=["vol_60"]).reindex(b.index)
        day = b.index.normalize()
        pos = np.arange(len(b))
        day_end = pd.Series(pos, index=b.index).groupby(day).transform("max").to_numpy()
        sc = sc.reindex(b.index)
        out[s] = Sym(
            t=b.index, o=b["open"].to_numpy(float), h=b["high"].to_numpy(float),
            l=b["low"].to_numpy(float), c=b["close"].to_numpy(float),
            sigma=(f["vol_60"].to_numpy(float) * np.sqrt(15)), day_end=day_end,
            score={m: sc[m].to_numpy(float) for m in models},
            split=sc["split"].fillna("").to_numpy(str))
    return out


# ---------------------------------------------------------------- exit rules
# Each rule returns (exit_bar, exit_price, exit_time) or None to skip the trade.
# `e` = entry bar (i+1), `end` = last bar of the session.

def rule_fixed(h):
    def f(a: Sym, m, i, e, side, entry, cut, end):
        j = i + h                       # held bars i+1 .. i+h  (h bars), exit at close of bar i+h
        if j > end:
            return None
        return j, a.c[j], a.t[j] + MIN
    f.name = f"fixed_{h}"
    return f


def rule_eod():
    def f(a, m, i, e, side, entry, cut, end):
        return end, a.c[end], a.t[end] + MIN
    f.name = "to_close"
    return f


def rule_signal(level_frac: float, max_hold: int):
    """Exit when side*score falls below level_frac*cut (0 = the sign flips)."""
    def f(a, m, i, e, side, entry, cut, end):
        last = min(e + max_hold - 1, end)
        s = side * a.score[m][e:last + 1]
        bad = np.flatnonzero(s < level_frac * cut)           # NaN compares False -> keep holding
        if len(bad):
            j = e + bad[0]
            if j < end:
                return j + 1, a.o[j + 1], a.t[j + 1]
            return end, a.c[end], a.t[end] + MIN
        return last, a.c[last], a.t[last] + MIN
    f.name = f"signal_lvl{level_frac:g}_max{max_hold}"
    return f


def rule_barrier(tp: float, sl: float, max_hold: int):
    """Volatility-scaled profit target / stop, in units of sigma (= vol_60 * sqrt(15))."""
    def f(a, m, i, e, side, entry, cut, end):
        sg = a.sigma[i]
        if not np.isfinite(sg) or sg <= 0:
            return None
        last = min(e + max_hold - 1, end)
        sl_ = slice(e, last + 1)
        if side > 0:
            stop, tgt = entry * (1 - sl * sg), entry * (1 + tp * sg)
            stop_hit, tp_hit = a.l[sl_] <= stop, a.h[sl_] >= tgt
        else:
            stop, tgt = entry * (1 + sl * sg), entry * (1 - tp * sg)
            stop_hit, tp_hit = a.h[sl_] >= stop, a.l[sl_] <= tgt
        hit = stop_hit | tp_hit
        if hit.any():
            k = int(np.argmax(hit))
            j = e + k
            if stop_hit[k]:                                   # stop wins ties
                gap = a.o[j] if (side > 0 and a.o[j] < stop) or (side < 0 and a.o[j] > stop) else stop
                return j, gap, a.t[j] + MIN
            return j, tgt, a.t[j] + MIN
        return last, a.c[last], a.t[last] + MIN
    f.name = f"barrier_tp{tp:g}_sl{sl:g}_max{max_hold}"
    return f


def rule_trail(k: float, max_hold: int):
    """Trailing stop k*sigma behind the best price reached before the current bar."""
    def f(a, m, i, e, side, entry, cut, end):
        sg = a.sigma[i]
        if not np.isfinite(sg) or sg <= 0:
            return None
        last = min(e + max_hold - 1, end)
        hi, lo = a.h[e:last + 1], a.l[e:last + 1]
        if side > 0:
            best = np.maximum.accumulate(np.r_[entry, hi[:-1]])           # best BEFORE each bar
            level = best * (1 - k * sg)
            hit = lo <= level
        else:
            best = np.minimum.accumulate(np.r_[entry, lo[:-1]])
            level = best * (1 + k * sg)
            hit = hi >= level
        if hit.any():
            n = int(np.argmax(hit))
            j = e + n
            op = a.o[j]
            px = min(op, level[n]) if side > 0 else max(op, level[n])    # gap through the stop fills at open
            return j, px, a.t[j] + MIN
        return last, a.c[last], a.t[last] + MIN
    f.name = f"trail_k{k:g}_max{max_hold}"
    return f


def default_rules(day_len: int = 375):
    rules = [rule_fixed(h) for h in (5, 15, 30, 60)] + [rule_eod()]
    rules += [rule_signal(lv, mh) for lv in (0.0, 0.25, 0.5) for mh in (60, day_len)]
    rules += [rule_barrier(tp, sl, mh) for tp in (1, 2, 3) for sl in (1, 2) for mh in (30, 60, day_len)]
    rules += [rule_trail(k, mh) for k in (1, 2) for mh in (60, day_len)]
    return rules


# ---------------------------------------------------------------- engine

def run_rule(syms: dict[str, Sym], model: str, split: str, cut: float, rule, side_mult: float = 1.0,
             gate: dict | None = None) -> pd.DataFrame:
    """All trades for one (model, entry cut, exit rule) over the rows of `split`.
    `gate` (symbol -> bool array) further restricts ENTRIES only; exits still use the raw score."""
    rows = []
    for s, a in syms.items():
        sc = a.score[model]
        elig = (a.split == split) & np.isfinite(sc) & (np.abs(sc) >= cut) & (sc != 0)
        if gate is not None:
            elig &= gate[s]
        free = -1
        for i in np.flatnonzero(elig):
            if i < free:
                continue
            e = i + 1
            end = a.day_end[i]
            if e > end:
                continue
            side = float(np.sign(sc[i])) * side_mult
            entry = a.o[e]
            r = rule(a, model, i, e, side, entry, cut, end)
            if r is None:
                continue
            j, px, t_exit = r
            rows.append((s, a.t[e], t_exit, side, entry, px, abs(sc[i])))
            free = j + 1
    return pd.DataFrame(rows, columns=["symbol", "entry_time", "exit_time", "side", "entry_px", "exit_px", "score_abs"])


def add_returns(tr: pd.DataFrame, cost_bps: float) -> pd.DataFrame:
    tr = tr.copy()
    tr["gross_ret"] = tr["side"] * np.log(tr["exit_px"] / tr["entry_px"])
    tr["net_ret"] = tr["gross_ret"] - cost_bps / 1e4
    tr["hold_min"] = (tr["exit_time"] - tr["entry_time"]).dt.total_seconds() / 60
    return tr


# ---------------------------------------------------------------- rupee account

def account(sig: pd.DataFrame, test_days: pd.DatetimeIndex, capital=100_000.0, k=5, leverage=1.0,
            cost_bps=6.5):
    """Run a trade list through a cash account.

    At most `k` positions at once, each sized equity_at_start_of_day * leverage / k, in whole
    shares. When slots are full a new signal is skipped; at the same minute the stronger signal
    goes first. Returns (trade log, equity per test day).
    """
    sig = sig.sort_values(["entry_time", "score_abs"], ascending=[True, False]).reset_index(drop=True)
    equity, day_equity, cur_day = float(capital), float(capital), None
    open_exits, rows, eq_by_day = [], [], {}
    for r in sig.itertuples():
        d = r.entry_time.normalize()
        if d != cur_day:
            if cur_day is not None:
                eq_by_day[cur_day] = equity
            cur_day, day_equity, open_exits = d, equity, []
        open_exits = [x for x in open_exits if x > r.entry_time]
        if len(open_exits) >= k:
            continue
        qty = int(day_equity * leverage / k // r.entry_px)
        if qty < 1:
            continue
        gross = r.side * qty * (r.exit_px - r.entry_px)
        cost = cost_bps / 1e4 * qty * r.entry_px
        equity += gross - cost
        open_exits.append(r.exit_time)
        rows.append((r.symbol, r.entry_time, r.exit_time, "long" if r.side > 0 else "short", qty,
                     r.entry_px, r.exit_px, qty * r.entry_px, gross, cost, gross - cost, equity))
    if cur_day is not None:
        eq_by_day[cur_day] = equity
    log = pd.DataFrame(rows, columns=["symbol", "entry_time", "exit_time", "side", "qty", "entry_px",
                                      "exit_px", "value", "gross", "cost", "net", "equity"])
    eq = pd.Series(eq_by_day, dtype=float).reindex(test_days).ffill().fillna(capital)
    return log, eq


def account_stats(log: pd.DataFrame, eq: pd.Series, capital=100_000.0) -> dict:
    if len(log) == 0:
        return dict(trades=0, win_rate=np.nan, avg_hold_min=np.nan, gross=0.0, costs=0.0, net=0.0,
                    ret_pct=0.0, final_equity=capital, max_dd=0.0, sharpe=0.0)
    e = eq.to_numpy()
    prev = np.r_[capital, e[:-1]]
    r = e / prev - 1
    dd = np.maximum.accumulate(np.r_[capital, e])[1:] - e
    hold = (log["exit_time"] - log["entry_time"]).dt.total_seconds() / 60
    return dict(trades=len(log), win_rate=(log["net"] > 0).mean(), avg_hold_min=hold.mean(),
                gross=log["gross"].sum(), costs=log["cost"].sum(), net=log["net"].sum(),
                ret_pct=(e[-1] / capital - 1) * 100, final_equity=e[-1], max_dd=dd.max(),
                sharpe=r.mean() / r.std() * np.sqrt(252) if r.std() > 0 else 0.0)
