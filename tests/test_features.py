import numpy as np
import pandas as pd
import pytest

from edge_vs_cost.features.build import build_features, nominal_monthly_expiry

from conftest import make_bars


@pytest.fixture(scope="module")
def long_bars():
    return make_bars(n_days=30)


@pytest.fixture(scope="module")
def full(long_bars):
    return build_features(long_bars)


@pytest.mark.parametrize("cut", [375 * 25, 375 * 25 + 1, 375 * 27 + 14, 375 * 27 + 200, 375 * 30 - 1])
def test_features_unchanged_when_future_bars_are_appended(long_bars, full, cut):
    """The leakage test (plan M3): features up to bar t don't move when bars after t arrive."""
    part = build_features(long_bars.iloc[:cut])
    pd.testing.assert_frame_equal(part, full.iloc[:cut], check_exact=False, rtol=1e-6)


def test_feature_frame_is_aligned_and_has_signal(long_bars, full):
    assert full.index.equals(long_bars.index)
    late = full.iloc[375 * 25:]                     # after the volume warm-up
    assert late.notna().mean().min() > 0.5, late.notna().mean().sort_values().head()


def test_intraday_windows_do_not_reach_into_previous_session(long_bars, full):
    first_bars = full[full["minute_of_day"] == 0]
    assert first_bars[["ret_1", "ret_60", "vol_5", "atr_14"]].isna().all().all()
    assert first_bars["gap"].iloc[1:].notna().all()


def test_session_regime_shortens_minutes_to_close():
    bars = make_bars(start="2026-07-27", n_days=10)
    bars = bars[~((bars.index.date >= pd.Timestamp("2026-08-03").date())
                  & (bars.index.strftime("%H:%M") > "15:14"))]
    f = build_features(bars)
    last = f.groupby(f.index.date)["minutes_to_close"].min()
    assert (last == 0).all()
    assert f.loc["2026-08-03 15:14", "minutes_to_close"] == 0
    assert f.loc["2026-07-31 15:29", "minutes_to_close"] == 0


def test_monthly_expiry_moves_to_tuesday_from_sep_2025():
    days = pd.DatetimeIndex(["2025-08-28", "2025-09-30", "2026-02-24"])
    assert (nominal_monthly_expiry(days).to_numpy() == days.to_numpy()).all()


def test_index_bars_without_volume_get_nan_volume_features():
    bars = make_bars(n_days=3).assign(volume=0.0)
    f = build_features(bars)
    assert f["vol_z_tod"].isna().all() and f["ret_5"].notna().any()
