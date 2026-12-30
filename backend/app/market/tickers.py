"""Ticker validation, and keeping the data source in step with the database."""

from __future__ import annotations

import re
from collections.abc import Mapping

from .interface import MarketDataSource

# 1-5 letters with an optional share class or unit suffix: AAPL, V, BRK.B, ABC.WS
TICKER_PATTERN = re.compile(r"[A-Z]{1,5}(\.[A-Z]{1,2})?")


def normalize_ticker(raw: str) -> str:
    """Trim, uppercase and check a ticker. Raises ValueError if it is not valid."""
    ticker = raw.strip().upper()
    if not TICKER_PATTERN.fullmatch(ticker):
        raise ValueError(f"'{raw}' is not a valid ticker symbol.")
    return ticker


async def sync_tracked_tickers(
    source: MarketDataSource, wanted: set[str], last_prices: Mapping[str, float]
) -> None:
    """Make the source track exactly `wanted`: watchlist plus open positions.

    Safe to call repeatedly. Call it after every commit that changes either table.
    """
    tracked = set(source.get_tickers())
    for ticker in sorted(wanted - tracked):
        await source.add_ticker(ticker, last_prices.get(ticker))
    for ticker in sorted(tracked - wanted):
        await source.remove_ticker(ticker)
