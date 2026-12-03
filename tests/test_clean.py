import pandas as pd

from edge_vs_cost.data.clean import adjust_corporate_actions, sanity, to_session_grid


def test_full_session_passes_through(bars):
    out, stats = to_session_grid(bars.tz_convert("UTC"))
    assert len(out) == len(bars) == 10 * 375
    assert out["is_filled"].sum() == 0
    assert str(out.index.tz) == "Asia/Kolkata"


def test_missing_minute_is_filled_from_previous_close(bars):
    gap = bars.index[100]
    out, _ = to_session_grid(bars.drop(gap))
    row = out.loc[gap]
    prev_close = bars["close"].iloc[99]
    assert row["is_filled"] == 1 and row["volume"] == 0
    assert row[["open", "high", "low", "close"]].eq(prev_close).all()


def test_sparse_day_is_dropped_and_preopen_removed(bars):
    day2 = bars.index.normalize().unique()[1]
    sparse = bars[bars.index.normalize() == day2].index[::2]          # 50% missing
    preopen = pd.DatetimeIndex([bars.index[0] - pd.Timedelta(minutes=10)])
    noisy = pd.concat([bars.drop(sparse), bars.iloc[:1].set_axis(preopen)]).sort_index()
    out, stats = to_session_grid(noisy)
    assert stats["days_kept"] == 9 and stats["days_dropped_sparse"] == [str(day2.date())]
    assert stats["out_of_session_rows_dropped"] == 1
    assert out.index.strftime("%H:%M").min() == "09:15"


def test_corporate_action_applied_only_when_jump_present(bars):
    ex = bars.index.normalize().unique()[5]
    actions = pd.DataFrame({"symbol": ["X"], "ex_date": [str(ex.date())], "price_factor": [10]})

    unadjusted = bars.copy()
    before = unadjusted.index < ex
    unadjusted.loc[before, ["open", "high", "low", "close"]] *= 10
    unadjusted.loc[before, "volume"] /= 10
    fixed, log = adjust_corporate_actions(unadjusted, "X", actions)
    assert log[0]["applied"]
    pd.testing.assert_frame_equal(fixed, bars, check_exact=False, rtol=1e-9)

    # already-adjusted history must be left alone
    same, log = adjust_corporate_actions(bars, "X", actions)
    assert not log[0]["applied"]
    pd.testing.assert_frame_equal(same, bars)


def test_sanity_flags_bad_ohlc(bars):
    broken = bars.copy()
    broken.iloc[10, broken.columns.get_loc("high")] = broken["low"].iloc[10] - 1
    _, checks = sanity(broken)
    assert checks["bad_ohlc_rows"] == 1


def test_session_regime_drops_auction_minutes_instead_of_padding(bars):
    days = bars.index.normalize().unique()
    change = days[5]
    regimes = [{"from": None, "last_bar": "15:29"}, {"from": str(change.date()), "last_bar": "15:14"}]
    # after the change the feed stops at 15:14, plus a stray index-style 15:29 bar
    late = (bars.index >= change) & (bars.index.strftime("%H:%M") > "15:14") \
        & (bars.index.strftime("%H:%M") != "15:29")
    out, stats = to_session_grid(bars[~late], last_bar=regimes)
    per_day = out.groupby(out.index.normalize()).size()
    assert (per_day[per_day.index < change] == 375).all()
    assert (per_day[per_day.index >= change] == 360).all()
    assert out["is_filled"].sum() == 0 and stats["days_kept"] == 10
    assert stats["out_of_session_rows_dropped"] == 5          # the stray 15:29 bars
