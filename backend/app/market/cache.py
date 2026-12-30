"""Thread-safe in-memory price cache."""

from __future__ import annotations

import time
from threading import Lock

from .models import PriceUpdate

MAX_FEED_AGE = 60.0  # Seconds since the last feed success before trades are refused


class PriceCache:
    """Thread-safe in-memory cache of the latest price for each ticker.

    Writers: SimulatorDataSource or MassiveDataSource (one at a time).
    Readers: SSE streaming endpoint, portfolio valuation, trade execution.
    """

    def __init__(self) -> None:
        self._prices: dict[str, PriceUpdate] = {}
        self._lock = Lock()
        self._version: int = 0  # Bumped on every change that SSE clients should see
        self._last_success: float | None = None  # Unix seconds

    def update(
        self,
        ticker: str,
        price: float,
        timestamp: float | None = None,
        reference_price: float | None = None,
    ) -> PriceUpdate:
        """Record a new price for a ticker. Returns the created PriceUpdate.

        If reference_price is omitted, the ticker keeps the one it has. A ticker's
        first price becomes its reference price if none was ever given.
        """
        with self._lock:
            prev = self._prices.get(ticker)
            if reference_price is None:
                reference_price = prev.reference_price if prev else price

            update = PriceUpdate(
                ticker=ticker,
                price=round(price, 2),
                previous_price=prev.price if prev else round(price, 2),
                reference_price=round(reference_price, 2),
                timestamp=time.time() if timestamp is None else timestamp,
            )
            self._prices[ticker] = update
            self._version += 1
            return update

    def get(self, ticker: str) -> PriceUpdate | None:
        """Get the latest price for a single ticker, or None if unknown."""
        with self._lock:
            return self._prices.get(ticker)

    def get_all(self) -> dict[str, PriceUpdate]:
        """Snapshot of all current prices. Returns a shallow copy."""
        with self._lock:
            return dict(self._prices)

    def get_price(self, ticker: str) -> float | None:
        """Convenience: get just the price float, or None."""
        update = self.get(ticker)
        return update.price if update else None

    def remove(self, ticker: str) -> None:
        """Remove a ticker, and tell SSE clients if it had a price."""
        with self._lock:
            if self._prices.pop(ticker, None) is not None:
                self._version += 1

    def mark_feed_success(self) -> None:
        """Record a simulator step or successful poll, even if no price changed."""
        with self._lock:
            self._last_success = time.time()
            self._version += 1

    def is_feed_fresh(self, max_age: float = MAX_FEED_AGE) -> bool:
        """True if the feed succeeded within the last max_age seconds.

        This is about the feed, not the age of any price: 15-minute delayed data
        from a healthy feed is fresh.
        """
        with self._lock:
            return self._last_success is not None and time.time() - self._last_success <= max_age

    @property
    def version(self) -> int:
        """Current version counter. Useful for SSE change detection."""
        return self._version

    def __len__(self) -> int:
        with self._lock:
            return len(self._prices)

    def __contains__(self, ticker: str) -> bool:
        with self._lock:
            return ticker in self._prices
