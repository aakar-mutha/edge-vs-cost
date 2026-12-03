import numpy as np
import pandas as pd

from edge_vs_cost import sim


def make(o, h, l, c, score, sigma=0.01, split="test"):
    n = len(o)
    t = pd.date_range("2026-06-01 09:15", periods=n, freq="min", tz="Asia/Kolkata")
    return sim.Sym(t=t, o=np.array(o, float), h=np.array(h, float), l=np.array(l, float), c=np.array(c, float),
                   sigma=np.full(n, sigma), day_end=np.full(n, n - 1),
                   score={"m": np.array(score, float)}, split=np.array([split] * n))


def flat_bars(n, px=100.0):
    return [px] * n, [px] * n, [px] * n, [px] * n


def test_fixed_matches_close_h_bars_later():
    o, h, l, c = flat_bars(30)
    c = [100 + k for k in range(30)]
    o = [100 + k for k in range(30)]
    h = l = c
    sc = [0.0] * 30; sc[2] = 0.5
    a = make(o, h, l, c, sc)
    tr = sim.run_rule({"X": a}, "m", "test", 0.1, sim.rule_fixed(5))
    assert len(tr) == 1
    r = tr.iloc[0]
    assert r.entry_px == 103 and r.exit_px == 107           # enter open[3], exit close[2+5]
    assert r.exit_time == a.t[7] + sim.MIN


def test_fixed_skips_when_horizon_crosses_close():
    o, h, l, c = flat_bars(10)
    sc = [0.0] * 10; sc[7] = 0.5
    assert len(sim.run_rule({"X": make(o, h, l, c, sc)}, "m", "test", 0.1, sim.rule_fixed(5))) == 0


def test_barrier_stop_wins_tie_and_target_fills_at_level():
    n = 20
    o = [100.0] * n; c = [100.0] * n; h = [100.0] * n; l = [100.0] * n
    sc = [0.0] * n; sc[1] = 0.5
    # bar 5 spikes both ways: with tp=1 sl=1 sigma=0.01 -> target 101, stop 99
    h[5], l[5] = 101.5, 98.5
    tr = sim.run_rule({"X": make(o, h, l, c, sc)}, "m", "test", 0.1, sim.rule_barrier(1, 1, 60))
    assert tr.iloc[0].exit_px == 99.0                              # long, stop first
    h[5], l[5] = 101.5, 99.5
    tr = sim.run_rule({"X": make(o, h, l, c, sc)}, "m", "test", 0.1, sim.rule_barrier(1, 1, 60))
    assert abs(tr.iloc[0].exit_px - 101.0) < 1e-9


def test_barrier_short_mirrors():
    n = 20
    o = [100.0] * n; c = [100.0] * n; h = [100.0] * n; l = [100.0] * n
    sc = [0.0] * n; sc[1] = -0.5
    l[4] = 98.9                                                    # target for a short is 99
    tr = sim.run_rule({"X": make(o, h, l, c, sc)}, "m", "test", 0.1, sim.rule_barrier(1, 1, 60))
    assert abs(tr.iloc[0].exit_px - 99.0) < 1e-9 and tr.iloc[0].side == -1
    r = sim.add_returns(tr, 0.0)
    assert r.gross_ret.iloc[0] > 0


def test_signal_exit_fills_next_open_after_flip():
    n = 20
    o = list(range(100, 100 + n)); c = list(o); h = c; l = c
    sc = [0.0] * n; sc[1] = 0.5
    for j in range(2, 8): sc[j] = 0.4
    sc[8] = -0.1                                                   # flips at bar 8 -> exit at open of bar 9
    tr = sim.run_rule({"X": make(o, h, l, c, sc)}, "m", "test", 0.3, sim.rule_signal(0.0, 60))
    assert tr.iloc[0].exit_px == 109 and tr.iloc[0].exit_time == make(o, h, l, c, sc).t[9]


def test_trail_locks_in_gain():
    n = 30
    o = [100.0] * n; c = list(o); h = list(o); l = list(o)
    sc = [0.0] * n; sc[1] = 0.5
    for j in range(3, 8): h[j] = 100 + (j - 2); c[j] = h[j]; o[j] = h[j]; l[j] = h[j]
    # price climbs to 105 at bar 7, then drops to 103 at bar 9; trail 1 sigma = 1% ~ 1.05
    for j in range(8, n): o[j] = h[j] = c[j] = 103.0; l[j] = 103.0
    tr = sim.run_rule({"X": make(o, h, l, c, sc)}, "m", "test", 0.1, sim.rule_trail(1, 60))
    assert 103.0 <= tr.iloc[0].exit_px <= 104.0


def test_one_position_per_symbol_and_account_slots():
    n = 40
    o, h, l, c = flat_bars(n)
    sc = [0.5] * n
    tr = sim.run_rule({"X": make(o, h, l, c, sc)}, "m", "test", 0.1, sim.rule_fixed(10))
    assert (tr.entry_time.diff().dropna() >= pd.Timedelta(minutes=10)).all()   # no overlap
    # account: 2 symbols, k=1 -> only one position at a time
    sig = pd.DataFrame({"symbol": ["A", "B"], "entry_time": [tr.entry_time[0]] * 2,
                        "exit_time": [tr.entry_time[0] + pd.Timedelta(minutes=10)] * 2,
                        "side": [1, 1], "entry_px": [100.0, 100.0], "exit_px": [101.0, 101.0], "score_abs": [0.2, 0.9]})
    days = pd.DatetimeIndex([tr.entry_time[0].normalize()])
    log, eq = sim.account(sig, days, capital=100_000, k=1, leverage=1.0, cost_bps=0)
    assert len(log) == 1 and log.symbol[0] == "B" and log.qty[0] == 1000       # stronger signal wins
    assert abs(eq.iloc[-1] - 101_000) < 1e-6
