"""Abstract interface for market data sources."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping


class MarketDataSource(ABC):
    """Contract for market data providers.

    Implementations push price updates into a shared PriceCache on their own
    schedule. Downstream code never calls the data source directly for prices —
    it reads from the cache.

    Tickers must already be normalized (see normalize_ticker). Call every method
    from the event loop thread.

    Lifecycle:
        source = create_market_data_source(cache)
        await source.start(["AAPL", "GOOGL", ...], start_prices={"AAPL": 191.20})
        # ... app runs ...
        await source.add_ticker("TSLA", start_price=248.10)
        await source.remove_ticker("GOOGL")
        # ... app shutting down ...
        await source.stop()
    """

    @abstractmethod
    async def start(
        self, tickers: list[str], start_prices: Mapping[str, float] | None = None
    ) -> None:
        """Begin producing price updates for the given tickers.

        start_prices holds last saved prices. Only the simulator uses them, to
        resume where it left off. A source of real prices ignores them.

        Starts a background task that periodically writes to the PriceCache.
        Must be called exactly once. Calling start() twice is undefined behavior.
        """

    @abstractmethod
    async def stop(self) -> None:
        """Stop the background task and release resources.

        Safe to call multiple times. After stop(), the source will not write
        to the cache again.
        """

    @abstractmethod
    async def add_ticker(self, ticker: str, start_price: float | None = None) -> None:
        """Add a ticker to the active set. No-op if already present.

        start_price has the same meaning as start_prices in start().
        The next update cycle will include this ticker.
        """

    @abstractmethod
    async def remove_ticker(self, ticker: str) -> None:
        """Remove a ticker from the active set. No-op if not present.

        Also removes the ticker from the PriceCache.
        """

    @abstractmethod
    def get_tickers(self) -> list[str]:
        """Return the current list of actively tracked tickers."""
