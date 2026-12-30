"""Pytest configuration and fixtures."""

from collections.abc import Mapping
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.context import AppContext
from app.db import connect, initialize
from app.main import create_app
from app.market import MarketDataSource, PriceCache


@pytest.fixture
def event_loop_policy():
    """Use the default event loop policy for all async tests."""
    import asyncio

    return asyncio.DefaultEventLoopPolicy()


@pytest.fixture(autouse=True)
def no_real_llm(monkeypatch):
    """Make sure that no test can call the real LLM with the developer's key."""
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("LLM_MOCK", raising=False)


class FakeSource(MarketDataSource):
    """A source whose prices only change when a test changes them.

    New tickers get a price straight away, like the simulator, unless
    instant_prices is False, which is how Massive behaves.
    """

    def __init__(self, cache: PriceCache, instant_prices: bool = True) -> None:
        self.cache = cache
        self.instant_prices = instant_prices
        self.tickers: list[str] = []

    async def start(
        self, tickers: list[str], start_prices: Mapping[str, float] | None = None
    ) -> None:
        for ticker in tickers:
            await self.add_ticker(ticker, (start_prices or {}).get(ticker))
        self.cache.mark_feed_success()

    async def stop(self) -> None:
        pass

    async def add_ticker(self, ticker: str, start_price: float | None = None) -> None:
        self.tickers.append(ticker)
        if self.instant_prices:
            self.cache.update(ticker, start_price or 100.0)

    async def remove_ticker(self, ticker: str) -> None:
        self.tickers.remove(ticker)
        self.cache.remove(ticker)

    def get_tickers(self) -> list[str]:
        return list(self.tickers)


@pytest.fixture
async def ctx(tmp_path):
    """A new database with the default watchlist, every ticker priced at $100."""
    conn = connect(tmp_path / "test.db")
    initialize(conn)
    cache = PriceCache()
    context = AppContext(conn=conn, cache=cache, source=FakeSource(cache))
    await context.refresh_tracking()
    cache.mark_feed_success()
    yield context
    conn.close()


@pytest.fixture
def app_env(monkeypatch, tmp_path):
    """Keep tests away from the developer's database, .env file and API keys."""
    monkeypatch.setenv("DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv("MASSIVE_API_KEY", "")
    monkeypatch.setattr("app.main.load_dotenv", lambda path: None)


@pytest.fixture
def client(app_env, monkeypatch):
    """The whole app with fixed prices of $100."""
    monkeypatch.setattr("app.main.create_market_data_source", FakeSource)
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture
def buy(client):
    """Buy through the API and return the response body."""

    def _buy(ticker: str, quantity: float) -> dict:
        order = {"ticker": ticker, "side": "buy", "quantity": quantity}
        response = client.post("/api/portfolio/trade", json={"request_id": str(uuid4()), **order})
        assert response.status_code == 200, response.text
        return response.json()

    return _buy
