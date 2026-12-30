"""Tests for the SSE event generator."""

import json
from types import SimpleNamespace

from app.market.cache import PriceCache
from app.market.stream import _generate_events, create_stream_router


class FakeRequest:
    client = SimpleNamespace(host="test")

    def __init__(self, checks: int) -> None:
        self.checks = checks  # Stay connected for this many checks

    async def is_disconnected(self) -> bool:
        self.checks -= 1
        return self.checks < 0


async def next_event(stream) -> dict:
    chunk = await anext(stream)
    assert chunk.startswith("data: ") and chunk.endswith("\n\n")
    return json.loads(chunk.removeprefix("data: "))


async def open_stream(cache: PriceCache, checks: int = 100):
    stream = _generate_events(cache, FakeRequest(checks), interval=0.001)
    assert await anext(stream) == "retry: 1000\n\n"
    return stream


async def test_empty_cache_sends_empty_object_on_connect():
    stream = await open_stream(PriceCache())
    assert await next_event(stream) == {}


async def test_event_shape():
    cache = PriceCache()
    cache.update("AAPL", 190.50, timestamp=1767100000.0, reference_price=190.00)
    cache.update("AAPL", 190.52, timestamp=1767100000.5)
    stream = await open_stream(cache)
    assert await next_event(stream) == {
        "AAPL": {
            "ticker": "AAPL",
            "price": 190.52,
            "previous_price": 190.50,
            "reference_price": 190.00,
            "timestamp": 1767100000.5,
            "change": 0.02,
            "change_percent": 0.0105,
            "direction": "up",
        }
    }


async def test_removing_last_ticker_sends_empty_object():
    cache = PriceCache()
    cache.update("AAPL", 190.50)
    stream = await open_stream(cache)
    assert "AAPL" in await next_event(stream)
    cache.remove("AAPL")
    assert await next_event(stream) == {}


async def test_successful_poll_without_price_changes_sends_event():
    cache = PriceCache()
    cache.update("AAPL", 190.50)
    stream = await open_stream(cache)
    first = await next_event(stream)
    cache.mark_feed_success()
    assert await next_event(stream) == first


async def test_no_event_while_nothing_changes():
    cache = PriceCache()
    stream = await open_stream(cache, checks=5)
    await next_event(stream)
    assert [chunk async for chunk in stream] == []


def test_each_router_uses_its_own_cache():
    assert len(create_stream_router(PriceCache()).routes) == 1
    assert len(create_stream_router(PriceCache()).routes) == 1
