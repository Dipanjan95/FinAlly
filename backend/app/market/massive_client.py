"""Massive (Polygon.io) API client for real market data."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping

from massive import RESTClient
from massive.exceptions import BadResponse
from massive.rest.models import SnapshotMarketType, TickerSnapshot
from urllib3.exceptions import HTTPError

from .cache import PriceCache
from .interface import MarketDataSource

logger = logging.getLogger(__name__)

NANOS_PER_SECOND = 1_000_000_000
MILLIS_PER_SECOND = 1_000


def create_client(api_key: str) -> RESTClient:
    """Create a Massive client whose requests really do time out.

    retries=0 because the poll loop is the retry.
    """
    client = RESTClient(api_key=api_key, connect_timeout=5.0, read_timeout=10.0, retries=0)
    # massive 2.2.0 builds client.timeout but never passes it to urllib3, so a
    # stalled connection would hang the poller forever.
    client.client.connection_pool_kw["timeout"] = client.timeout
    return client


def _is_price(value: float | None) -> bool:
    """True for a price that is still above zero once rounded to cents."""
    return value is not None and round(value, 2) > 0


def extract_quote(snap: TickerSnapshot) -> tuple[float, float] | None:
    """Return (price, Unix seconds) from the best source in a snapshot, or None.

    Order: last trade, latest minute bar, day bar. Each has its own time unit.
    """
    sources = []
    if snap.last_trade:  # Developer plan and higher
        sources.append((snap.last_trade.price, snap.last_trade.sip_timestamp, NANOS_PER_SECOND))
    if snap.min:
        sources.append((snap.min.close, snap.min.timestamp, MILLIS_PER_SECOND))
    if snap.day:  # The day bar has no timestamp of its own
        sources.append((snap.day.close, snap.updated, NANOS_PER_SECOND))

    for price, timestamp, units_per_second in sources:
        if _is_price(price) and timestamp:
            return price, timestamp / units_per_second
    return None


def extract_reference_price(snap: TickerSnapshot) -> float | None:
    """Return the previous close, or None if the snapshot does not have one."""
    if snap.prev_day and _is_price(snap.prev_day.close):
        return snap.prev_day.close
    return None


class MassiveDataSource(MarketDataSource):
    """MarketDataSource backed by the Massive (Polygon.io) REST API.

    Polls GET /v2/snapshot/locale/us/markets/stocks/tickers for all tracked
    tickers in a single API call, then writes results to the PriceCache.

    Needs a Stocks Starter plan or higher: the free plan has no snapshots.
    """

    def __init__(
        self,
        api_key: str,
        price_cache: PriceCache,
        poll_interval: float = 15.0,
    ) -> None:
        self._api_key = api_key
        self._cache = price_cache
        self._interval = poll_interval
        self._tickers: list[str] = []
        self._task: asyncio.Task | None = None
        self._client: RESTClient | None = None

    async def start(
        self, tickers: list[str], start_prices: Mapping[str, float] | None = None
    ) -> None:
        # start_prices is ignored: saved prices must never look like live quotes.
        self._client = create_client(self._api_key)
        self._tickers = list(tickers)

        # Do an immediate first poll so the cache has data right away
        await self._poll_once()

        self._task = asyncio.create_task(self._poll_loop(), name="massive-poller")
        logger.info(
            "Massive poller started: %d tickers, %.1fs interval",
            len(tickers),
            self._interval,
        )

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        self._client = None
        logger.info("Massive poller stopped")

    async def add_ticker(self, ticker: str, start_price: float | None = None) -> None:
        # start_price is ignored, as in start()
        if ticker not in self._tickers:
            self._tickers.append(ticker)
            logger.info("Massive: added ticker %s (will appear on next poll)", ticker)

    async def remove_ticker(self, ticker: str) -> None:
        self._tickers = [t for t in self._tickers if t != ticker]
        self._cache.remove(ticker)
        logger.info("Massive: removed ticker %s", ticker)

    def get_tickers(self) -> list[str]:
        return list(self._tickers)

    # --- Internal ---

    async def _poll_loop(self) -> None:
        """Poll on interval. First poll already happened in start()."""
        while True:
            await asyncio.sleep(self._interval)
            await self._poll_once()

    async def _poll_once(self) -> None:
        """Execute one poll cycle: fetch snapshots, update cache.

        Never raises. A failed poll leaves the cache untouched, so the feed goes
        stale after MAX_FEED_AGE seconds of failures.
        """
        if self._client is None:
            return
        if not self._tickers:
            # An empty ticker list would ask Massive for the whole market
            self._cache.mark_feed_success()
            return

        try:
            # The Massive RESTClient is synchronous — run in a thread to
            # avoid blocking the event loop.
            snapshots = await asyncio.to_thread(self._fetch_snapshots, list(self._tickers))
            self._store(snapshots)
        except (BadResponse, HTTPError) as e:
            # Bad key, plan without snapshots, rate limit, timeout, network error
            logger.error("Massive poll failed: %s", e)
        except Exception:
            logger.exception("Massive poll failed unexpectedly")

    def _fetch_snapshots(self, tickers: list[str]) -> list[TickerSnapshot]:
        """Synchronous call to the Massive REST API. Runs in a thread."""
        return self._client.get_snapshot_all(
            # .value matters: the client puts this straight into the URL, and the
            # enum member itself would become "SnapshotMarketType.STOCKS"
            market_type=SnapshotMarketType.STOCKS.value,
            tickers=tickers,
        )

    def _store(self, snapshots: list[TickerSnapshot]) -> None:
        """Write one successful poll to the cache."""
        updated = 0
        for snap in snapshots:
            if snap.ticker not in self._tickers:
                continue  # Removed while the request was in flight
            quote = extract_quote(snap)
            if quote is None:
                continue  # Keeps its last cached price
            price, timestamp = quote
            self._cache.update(
                ticker=snap.ticker,
                price=price,
                timestamp=timestamp,
                reference_price=extract_reference_price(snap),
            )
            updated += 1
        self._cache.mark_feed_success()
        logger.debug("Massive poll: updated %d/%d tickers", updated, len(self._tickers))
