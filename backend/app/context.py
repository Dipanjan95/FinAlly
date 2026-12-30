"""What every request handler needs: the database, live prices and the price source."""

from __future__ import annotations

import asyncio
import sqlite3
from dataclasses import dataclass, field
from typing import Annotated

from fastapi import Depends, Request

from app.db import read_last_prices
from app.market import MarketDataSource, PriceCache, sync_tracked_tickers


@dataclass(frozen=True)
class AppContext:
    conn: sqlite3.Connection
    cache: PriceCache
    source: MarketDataSource
    # Chat messages are answered one at a time
    chat_lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def refresh_tracking(self) -> None:
        """Track the tickers the database says to. Call after changing the watchlist."""
        await sync_tracked_tickers(
            self.source, tracked_tickers(self.conn), starting_prices(self.conn)
        )


def tracked_tickers(conn: sqlite3.Connection) -> set[str]:
    """Tickers on the watchlist or held in a position."""
    rows = conn.execute("SELECT ticker FROM watchlist UNION SELECT ticker FROM positions")
    return {row["ticker"] for row in rows}


def starting_prices(conn: sqlite3.Connection) -> dict[str, float]:
    """Saved prices, for the simulator to resume from."""
    return {ticker: price for ticker, (price, _) in read_last_prices(conn).items()}


def get_context(request: Request) -> AppContext:
    return request.app.state.context


Context = Annotated[AppContext, Depends(get_context)]
