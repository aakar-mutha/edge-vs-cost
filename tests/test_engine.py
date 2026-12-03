"""Fill semantics of the C++ engine on a tiny synthetic panel (needs `make -C cpp`)."""
import numpy as np
import pandas as pd
import pytest

from edge_vs_cost.engine import DLL, Costs, Engine
from edge_vs_cost.panel import Panel

pytestmark = pytest.mark.skipif(not DLL.exists(), reason="engine not built (make -C cpp)")

FREE = Costs(0, 0, 0)


def make_panel(o, h, l, c, days=None):
    o, h, l, c = (np.asarray(x, float)[..., None] for x in (o, h, l, c))
    D, M = o.shape[:2]
    days = pd.DatetimeIndex(days or pd.bdate_range("2026-01-05", periods=D))
    return Panel(days, ["X"], o, h, l, c, np.ones_like(c), np.full(D, M, np.int32))


def flat(D=2, M=5, px=100.0):
    a = np.full((D, M), px)
    return make_panel(a, a + 0.5, a - 0.5, a)


def orders(*rows):
    return pd.DataFrame(rows)


def test_market_fills_next_open_and_marks_to_close():
    p = flat()
    p.o[0, 2, 0] = 101.0
    p.c[1, 4, 0] = 102.0
    r = Engine(p).run(orders(dict(day=0, slot=1, sym=0, target=1.0)), FREE)
    gross = r.daily.gross.sum()
    assert gross == pytest.approx((102 / 101 - 1) * 1e4)
    assert r.counts["n_fills"] == 1


def test_costs_buy_side_and_slippage():
    p = flat()
    c = Costs(buy_bps=1.0, sell_bps=3.0, slip_bps=0.5)
    r = Engine(p).run(orders(dict(day=0, slot=0, sym=0, target=1.0),
                             dict(day=0, slot=2, sym=0, target=0.0)), c)
    assert r.daily.cost.sum() == pytest.approx(1.5 + 3.5)


def test_limit_needs_trade_through():
    p = flat()                      # lows are 99.5
    lim_touch = dict(day=0, slot=0, sym=0, target=1.0, type=1, limit_bps=50.0, ttl=3)   # 99.5
    r = Engine(p).run(orders(lim_touch), FREE)
    assert r.counts["n_limit_fills"] == 0 and r.counts["n_limit_expired"] == 1
    p.l[0, 2, 0] = 99.4
    r = Engine(p).run(orders(lim_touch), FREE)
    assert r.counts["n_limit_fills"] == 1
    # bought at 99.5, marked at 100 at the end -> +50.25 bps on 1/99.5 units
    assert r.daily.gross.sum() == pytest.approx((100 / 99.5 - 1) * 1e4)


def test_limit_expiry_converts_to_market():
    p = flat()
    o = dict(day=0, slot=0, sym=0, target=1.0, type=1, limit_bps=50.0, ttl=2, on_expiry=1)
    r = Engine(p).run(orders(o), Costs(0, 0, slip_bps=2.0))
    assert r.counts["n_limit_expired"] == 1 and r.counts["n_fills"] == 1
    assert r.daily.cost.sum() == pytest.approx(2.0)


def test_stop_gap_fills_at_open_and_stop_beats_target():
    p = flat()
    p.o[1, 0, 0] = 98.0; p.l[1, 0, 0] = 97.0; p.c[1, 0, 0] = 98.0
    o = dict(day=0, slot=0, sym=0, target=1.0, stop_bps=100.0, take_bps=100.0)
    r = Engine(p).run(orders(o), FREE)
    assert r.counts["n_stops"] == 1
    assert r.daily.gross.sum() == pytest.approx((98 / 100 - 1) * 1e4)
    # same bar touches both levels -> stop
    p = flat()
    p.h[0, 3, 0] = 102.0; p.l[0, 3, 0] = 98.0
    r = Engine(p).run(orders(o), FREE)
    assert r.counts["n_stops"] == 1 and r.counts["n_takes"] == 0
    assert r.daily.gross.sum() == pytest.approx(-100.0)


def test_take_profit_fills_at_level():
    p = flat()
    p.h[0, 3, 0] = 101.5
    o = dict(day=0, slot=0, sym=0, target=-1.0, take_bps=40.0)    # short: needs low <= 99.6
    p.l[0, 3, 0] = 99.5
    r = Engine(p).run(orders(o), FREE)
    assert r.counts["n_takes"] == 1
    assert r.daily.gross.sum() == pytest.approx(40.0)


def test_max_hold_exits_at_open():
    p = flat(M=6)
    p.o[0, 4, 0] = 103.0
    o = dict(day=0, slot=0, sym=0, target=1.0, max_hold=3)        # entry bar 1, exit bar 4
    r = Engine(p).run(orders(o), FREE)
    assert r.daily.gross.sum() == pytest.approx(300.0)
    assert r.daily.gross_expo.iloc[0] == 0


def test_intraday_only_flattens_and_carry_overnight():
    p = flat(D=3)
    o = orders(dict(day=0, slot=0, sym=0, target=1.0))
    r = Engine(p).run(o, Costs(0, 0, 0, intraday_only=True))
    assert r.daily.gross_expo.iloc[0] == 0 and r.counts["n_fills"] == 2
    r = Engine(p).run(o, Costs(0, 0, 0, carry_bps_day=2.0))
    # Mon->Tue->Wed: two overnight holds of one calendar day each
    assert r.daily.carry.sum() == pytest.approx(-4.0)
    r = Engine(p).run(orders(dict(day=0, slot=0, sym=0, target=-1.0)), Costs(0, 0, 0, carry_bps_day=2.0))
    assert r.daily.carry.sum() == pytest.approx(4.0)


def test_weekend_carry_counts_calendar_days():
    p = flat(D=2)
    p.days = pd.DatetimeIndex(["2026-01-09", "2026-01-12"])      # Fri -> Mon
    r = Engine(p).run(orders(dict(day=0, slot=0, sym=0, target=1.0)), Costs(0, 0, 0, carry_bps_day=1.0))
    assert r.daily.carry.sum() == pytest.approx(-3.0)


def test_run_many_matches_run():
    rng = np.random.default_rng(0)
    D, M = 20, 30
    c = 100 * np.exp(np.cumsum(rng.normal(0, 1e-3, (D, M)), axis=1))
    p = make_panel(c, c * 1.001, c * 0.999, c)
    eng = Engine(p)
    books = []
    for k in range(6):
        rows = [dict(day=d, slot=int(rng.integers(0, M - 1)), sym=0,
                     target=float(rng.choice([-1, 0, 1])), stop_bps=20.0 * k) for d in range(D)]
        books.append(pd.DataFrame(rows))
    many = eng.run_many(books, Costs(1, 2, 1, 1.0), threads=3)
    for b, m in zip(books, many):
        one = eng.run(b, Costs(1, 2, 1, 1.0))
        np.testing.assert_allclose(one.daily.to_numpy(), m.daily.to_numpy())
        assert one.counts == m.counts


def test_rank_book_carries_untradable_held_symbol_without_zombie():
    """On a day-varying panel, a held symbol that is NaN on day d must not be dropped into a
    zombie position; it carries across day d and closes cleanly on day d+1."""
    from edge_vs_cost.classical.portfolio import rank_book

    D, M, S = 4, 5, 4
    o = np.full((D, M, S), 100.0)
    # symbol 0 rises from 100 on day 0 -> 105 on day 2 (missing on day 1)
    o[2:, :, 0] = 105.0
    p = Panel(pd.date_range("2026-01-05", periods=D, freq="B"),
              [f"S{i}" for i in range(S)], o.copy(), o.copy(), o.copy(), o.copy(),
              np.ones((D, M, S)), np.full(D, M, np.int32))
    # symbol 0 absent on day 1
    for a in (p.o, p.h, p.l, p.c):
        a[1, :, 0] = np.nan
    slots = np.full(D, 2, dtype=int)
    # day 0: S0 top, S3 bottom; day 1: S0 NaN; day 2: S1 top, S2 bottom (S0 drops out); day 3: flat
    score = np.array([
        [+3.0, +1.0, -1.0, -3.0],
        [np.nan, +2.0, -1.0, -3.0],
        [+0.1, +3.0, -3.0, -0.1],
        [+0.1, +3.0, -3.0, -0.1],
    ])
    tradable = np.isfinite(p.c[np.arange(D), slots])
    book = rank_book(score, list(range(S)), slots, k_in=1, k_out=1, tradable=tradable)
    # No order emitted for symbol 0 on its missing day 1; exit emitted on day 2
    assert not ((book.day == 1) & (book.sym == 0)).any()
    assert ((book.day == 2) & (book.sym == 0) & (book.target == 0.0)).any()
    r = Engine(p).run(book, FREE)
    # Gross exposure stays <= 1.0 every day (no double allocation) and PnL reflects +5% * 0.5w = +250 bps
    assert (r.daily.gross_expo <= 1.05).all()
    assert r.daily.gross.sum() == pytest.approx(250.0, abs=1e-6)
