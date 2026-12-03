"""Direct REST client for Kotak Neo historical candles (plan §3.1, docs/kotak/kotak_api.md).

Historical data needs only the access token from the NEO app (Invest -> Trade API), sent as a
plain `Authorization` header. It is read from `.env` (KOTAK_CONSUMER_KEY) and never logged.
We call the endpoint directly instead of through the SDK: the SDK writes the key into its logs
and wraps its own retry/rate limiter around ours.

Scrip master and Quotes live under the per-session `baseUrl` returned by the TOTP + MPIN login,
so instrument tokens are pinned in configs/base.yaml instead.
"""

import os
import random
import time
from datetime import date

import pandas as pd
import requests
from dotenv import load_dotenv

from edge_vs_cost.config import ROOT

HISTORICAL_URL = "https://mis.kotaksecurities.com/market-data/1.0/historical/details"
CANDLE_COLUMNS = ["timestamp", "open", "high", "low", "close", "volume", "oi"]


class KotakError(RuntimeError):
    pass


class RateLimited(KotakError):
    pass


def access_token() -> str:
    load_dotenv(ROOT / ".env")
    key = os.environ.get("KOTAK_CONSUMER_KEY", "").strip().strip('"')
    if not key:
        raise KotakError("KOTAK_CONSUMER_KEY is not set in .env")
    return key


def http_get_candles(session: requests.Session, token: str, neosymbol: str, interval: str,
                     start: date, end: date, timeout: float = 30):
    """One GET. Returns (status_code, headers, body-or-None)."""
    r = session.get(
        HISTORICAL_URL,
        headers={"Authorization": token},
        params={"neosymbol": neosymbol, "interval": interval,
                "fromdate": start.isoformat(), "todate": end.isoformat()},
        timeout=timeout,
    )
    try:
        body = r.json()
    except ValueError:
        body = None
    return r.status_code, r.headers, body


class CandleClient:
    """Rate-limited, retrying historical-candle fetcher.

    `transport(neosymbol, interval, start, end) -> (status, headers, body)` is injectable for tests.
    """

    def __init__(self, transport=None, min_interval: float = 2.5, max_retries: int = 6):
        if transport is None:
            session, token = requests.Session(), access_token()
            transport = lambda *a: http_get_candles(session, token, *a)  # noqa: E731
        self.transport = transport
        self.min_interval = min_interval
        self.max_retries = max_retries
        self._last_call = 0.0
        self.calls = 0
        self.rate_limit_hits = 0
        self.last_headers = {}

    def _wait_turn(self):
        gap = time.monotonic() - self._last_call
        if gap < self.min_interval:
            time.sleep(self.min_interval - gap)
        self._last_call = time.monotonic()

    def raw(self, neosymbol: str, interval: str, start: date, end: date) -> dict:
        for attempt in range(self.max_retries + 1):
            self._wait_turn()
            self.calls += 1
            try:
                status, headers, body = self.transport(neosymbol, interval, start, end)
            except requests.RequestException as e:
                status, headers, body = None, {}, {"error": f"{type(e).__name__}"}
            self.last_headers = {k: v for k, v in dict(headers).items()
                                 if "rate" in k.lower() or k.lower() == "retry-after"}

            if status == 429:
                self.rate_limit_hits += 1
                retry_after = headers.get("Retry-After") if headers else None
                wait = float(retry_after) if retry_after else min(120, 5 * 2 ** attempt)
                wait *= 1 + random.random() * 0.2
                print(f"  429 rate limited; waiting {wait:.0f}s (attempt {attempt + 1})", flush=True)
                time.sleep(wait)
                continue
            if status is None or status >= 500 or status == 424:  # 424 = transient dependency error
                wait = min(60, 5 * 2 ** attempt)
                print(f"  HTTP {status}; retrying in {wait}s", flush=True)
                time.sleep(wait)
                continue
            if status != 200:
                raise KotakError(f"HTTP {status}: {str(body)[:300]}")
            return body
        raise RateLimited(f"gave up after {self.max_retries} retries")

    def candles(self, neosymbol: str, interval: str, start: date, end: date) -> pd.DataFrame:
        return parse_candles(self.raw(neosymbol, interval, start, end))


def parse_candles(body: dict) -> pd.DataFrame:
    """`{"data": {"candles": [[ts, o, h, l, c, v(, oi)], ...]}}` -> typed DataFrame (UTC index)."""
    if not isinstance(body, dict):
        raise KotakError(f"unexpected response type {type(body).__name__}")
    data = body.get("data")
    if not isinstance(data, dict) or "candles" not in data:
        raise KotakError(f"no candles in response: {str(body)[:300]}")
    rows = data["candles"] or []
    if not rows:
        return pd.DataFrame(columns=CANDLE_COLUMNS[1:6],
                            index=pd.DatetimeIndex([], tz="UTC", name="timestamp"))
    df = pd.DataFrame(rows, columns=CANDLE_COLUMNS[: len(rows[0])])
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    for c in df.columns.drop("timestamp"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df.set_index("timestamp").sort_index()
