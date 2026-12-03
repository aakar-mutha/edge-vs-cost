import numpy as np
import pandas as pd
import pytest

from edge_vs_cost.data.clean import session_grid


def make_bars(start="2024-01-01", n_days=10, seed=0, price=100.0) -> pd.DataFrame:
    """Random-walk 1-minute bars on the full 375-bar NSE grid (tz Asia/Kolkata)."""
    days = pd.bdate_range(start, periods=n_days)
    idx = session_grid(days, "09:15", "15:29")
    rng = np.random.default_rng(seed)
    close = price * np.exp(np.cumsum(rng.normal(0, 5e-4, len(idx))))
    open_ = np.r_[price, close[:-1]]
    spread = np.abs(rng.normal(0, 3e-4, len(idx))) * close
    return pd.DataFrame({
        "open": open_,
        "high": np.maximum(open_, close) + spread,
        "low": np.minimum(open_, close) - spread,
        "close": close,
        "volume": rng.integers(100, 10_000, len(idx)).astype(float),
        "oi": 0.0,
    }, index=pd.DatetimeIndex(idx, name="timestamp"))


@pytest.fixture
def bars():
    return make_bars()
