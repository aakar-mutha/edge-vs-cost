"""Turn a daily score into an order schedule for the engine.

`rank_book`: long/short with rank hysteresis. A name enters when it ranks in the top (bottom)
`k_in`, and stays while it ranks within `k_out` >= k_in. A wider band means fewer trades and
longer, signal-driven holding periods: a position is closed when its signal fades, not after
a fixed time.

With `overnight_exit_slot` every position is closed at that bar of the next session, so the
book holds only from the decision bar to the next morning.
"""
import numpy as np
import pandas as pd


def rank_book(score: np.ndarray, cols, slots: np.ndarray, k_in: int, k_out: int,
              gross: float = 1.0, order_kw: dict | None = None,
              overnight_exit_slot: int | None = None, start: int = 0,
              sides: str = "both", tradable: np.ndarray | None = None) -> pd.DataFrame:
    D, S = score.shape
    order_kw = order_kw or {}
    cols = np.asarray(list(cols))
    longs, shorts = set(), set()
    cur = np.zeros(S)
    rows = []
    w = gross / ((2 if sides == "both" else 1) * k_in)
    for d in range(start, D):
        x = score[d, cols]
        tr = np.ones(len(cols), dtype=bool) if tradable is None else np.asarray(tradable[d, cols], bool)
        tr_map = {int(s): bool(t) for s, t in zip(cols, tr)}
        ok = (~np.isnan(x)) & tr
        if not ok.any():
            continue
        top = cols[ok][np.argsort(-x[ok])]           # best first
        bot = top[::-1]
        rank_top = {int(s): r for r, s in enumerate(top)}
        rank_bot = {int(s): r for r, s in enumerate(bot)}
        if overnight_exit_slot is not None:
            longs = {s for s in longs if not tr_map.get(s, True)}
            shorts = {s for s in shorts if not tr_map.get(s, True)}
        if sides in ("both", "long"):
            # untradable held names stay carried until their next tradable session (engine cannot
            # fill orders on NaN bars, so emitting a close would leave a zombie position)
            longs = {s for s in longs if (not tr_map.get(s, True)) or rank_top.get(s, 1e9) < k_out}
            for s in top:
                if len(longs) >= k_in:
                    break
                longs.add(int(s))
        if sides in ("both", "short"):
            shorts = {s for s in shorts if ((not tr_map.get(s, True)) or rank_bot.get(s, 1e9) < k_out)
                      and s not in longs}
            for s in bot:
                if len(shorts) >= k_in:
                    break
                if int(s) not in longs:
                    shorts.add(int(s))
        tgt = np.zeros(S)
        tgt[list(longs)] = w
        tgt[list(shorts)] = -w
        for s in cols:
            if not tr_map[int(s)]:
                tgt[s] = cur[s]
                continue
            if tgt[s] != cur[s]:
                rows.append(dict(day=d, slot=int(slots[d]), sym=int(s), target=tgt[s], **order_kw))
        cur = tgt
        if overnight_exit_slot is not None and d + 1 < D:
            for s in np.flatnonzero(cur):
                if tradable is None or tradable[d + 1, s]:
                    rows.append(dict(day=d + 1, slot=overnight_exit_slot, sym=int(s), target=0.0))
                    cur[s] = 0.0
    return pd.DataFrame(rows)
