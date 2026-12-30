"""The last_prices table: what to use when a ticker has no live price."""

from __future__ import annotations

import sqlite3

from app.market import PriceCache

from .database import iso


def read_last_prices(conn: sqlite3.Connection) -> dict[str, tuple[float, str]]:
    """Saved prices as {ticker: (price, ISO time of that price)}."""
    rows = conn.execute("SELECT ticker, price, updated_at FROM last_prices")
    return {row["ticker"]: (row["price"], row["updated_at"]) for row in rows}


def save_last_prices(conn: sqlite3.Connection, cache: PriceCache) -> None:
    """Save every live price. Tickers without one keep the row they have."""
    conn.executemany(
        """
        INSERT INTO last_prices (ticker, price, updated_at) VALUES (?, ?, ?)
        ON CONFLICT (ticker) DO UPDATE SET price = excluded.price, updated_at = excluded.updated_at
        """,
        [(u.ticker, u.price, iso(u.timestamp)) for u in cache.get_all().values()],
    )
