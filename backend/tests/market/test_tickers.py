"""Tests for ticker validation and tracked ticker syncing."""

import pytest

from app.market.cache import PriceCache
from app.market.simulator import SimulatorDataSource
from app.market.tickers import normalize_ticker, sync_tracked_tickers


@pytest.mark.parametrize(
    ("raw", "expected"), [("AAPL", "AAPL"), ("  pypl ", "PYPL"), ("v", "V"), ("brk.b", "BRK.B")]
)
def test_valid_tickers(raw, expected):
    assert normalize_ticker(raw) == expected


@pytest.mark.parametrize("raw", ["", "  ", "TOOLONG", "AAPL,TSLA", "A B", "BRK.", "123", "AAPL\nV"])
def test_invalid_tickers(raw):
    with pytest.raises(ValueError):
        normalize_ticker(raw)


async def test_sync_adds_and_removes():
    cache = PriceCache()
    source = SimulatorDataSource(price_cache=cache, update_interval=60.0)
    await source.start(["AAPL", "GOOGL"])

    await sync_tracked_tickers(source, {"AAPL", "PYPL"}, last_prices={"PYPL": 61.50})

    assert set(source.get_tickers()) == {"AAPL", "PYPL"}
    assert cache.get_price("PYPL") == 61.50
    assert "GOOGL" not in cache
    await source.stop()
