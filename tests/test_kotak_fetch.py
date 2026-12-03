"""Kotak client + fetcher against a fake HTTP transport (no network, no credentials)."""

from datetime import date, timedelta

import pandas as pd
import pytest

from edge_vs_cost.data import fetch, kotak
from edge_vs_cost.data.kotak import CandleClient, KotakError, parse_candles


class FakeKotak:
    """Stands in for the HTTP call: (neosymbol, interval, start, end) -> (status, headers, body)."""

    def __init__(self, first_day=date(2026, 3, 1), rate_limit_first=0):
        self.first_day = first_day
        self.rate_limit_left = rate_limit_first
        self.calls = []

    def __call__(self, neosymbol, interval, start, end):
        self.calls.append((start, end))
        if self.rate_limit_left:
            self.rate_limit_left -= 1
            return 429, {"Retry-After": "1"}, None
        candles = []
        d = max(start, self.first_day)
        while d <= end:
            if d.weekday() < 5:
                candles.append([f"{d}T09:15:00+0530", 10, 11, 9, 10.5, 1000])
            d += timedelta(days=1)
        return 200, {}, {"status": "SUCCESS", "data": {"candles": candles}}


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(kotak.time, "sleep", lambda s: None)


def test_parse_candles_converts_ist_to_utc():
    df = parse_candles({"data": {"candles": [["2026-08-20T09:15:00+0530", 1, 2, 0.5, 1.5, 10, 0]]}})
    assert df.index[0] == pd.Timestamp("2026-08-20 03:45", tz="UTC")
    assert list(df.columns) == ["open", "high", "low", "close", "volume", "oi"]
    # live responses omit oi
    df = parse_candles({"data": {"candles": [["2026-08-20T09:15:00+0530", 1, 2, 0.5, 1.5, 10]]}})
    assert list(df.columns) == ["open", "high", "low", "close", "volume"]


def test_parse_candles_rejects_error_body():
    with pytest.raises(KotakError):
        parse_candles({"Error": "Invalid session"})


def test_non_retryable_error_raises():
    cc = CandleClient(lambda *a: (422, {}, {"fault": {"message": "Invalid neosymbol"}}), min_interval=0)
    with pytest.raises(KotakError, match="422"):
        cc.raw("nse_cm|26000", "1min", date(2026, 8, 3), date(2026, 8, 7))


def test_backs_off_on_429_then_succeeds():
    cc = CandleClient(FakeKotak(rate_limit_first=2), min_interval=0)
    df = cc.candles("nse_cm|1", "1min", date(2026, 8, 3), date(2026, 8, 7))
    assert len(df) == 5 and cc.rate_limit_hits == 2


def test_half_month_windows_are_contiguous_and_short():
    wins = list(fetch.half_month_windows(date(2026, 10, 5), max_years=1))
    assert wins[0] == (date(2026, 10, 1), date(2026, 10, 15))
    for (s1, e1), (s2, e2) in zip(wins, wins[1:]):
        assert e2 + timedelta(days=1) == s1
    assert all((e - s).days < 30 for s, e in wins)


def test_fetch_stops_at_start_of_history_and_resumes(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "RAW", tmp_path)
    neo = FakeKotak(first_day=date(2026, 3, 1))
    cc = CandleClient(neo, min_interval=0)
    fetch.fetch_symbol(cc, "X", "nse_cm|1", "1min", max_years=5, stop_after_empty=2)
    files = sorted((tmp_path / "kotak" / "X").glob("*.parquet"))
    assert files[0].name.startswith("2026-03-01")
    first_run_calls = len(neo.calls)

    # second run only re-fetches the window containing today
    fetch.fetch_symbol(cc, "X", "nse_cm|1", "1min", max_years=5, stop_after_empty=2)
    assert len(neo.calls) - first_run_calls == 1
