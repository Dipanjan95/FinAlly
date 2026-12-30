"""What the portfolio is worth now, and its value over time."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import time
import uuid

from pydantic import BaseModel

from app.context import AppContext
from app.db import iso, read_last_prices, save_last_prices, transaction
from app.market import PriceCache

logger = logging.getLogger(__name__)

SNAPSHOT_INTERVAL = 30.0  # Seconds
HISTORY_SECONDS = 24 * 60 * 60


class Position(BaseModel):
    ticker: str
    quantity: float
    avg_cost: float
    current_price: float
    unrealized_pnl: float
    pnl_percent: float
    price_as_of: str


class Portfolio(BaseModel):
    cash_balance: float
    total_value: float
    unrealized_pnl: float
    positions: list[Position]


class Snapshot(BaseModel):
    recorded_at: str
    total_value: float


def get_cash(conn: sqlite3.Connection) -> float:
    return conn.execute("SELECT cash_balance FROM users_profile").fetchone()["cash_balance"]


def get_portfolio(conn: sqlite3.Connection, cache: PriceCache) -> Portfolio:
    """Value every position at its live price, or its last saved one if it has none.

    A held ticker always has a saved price, because every trade saves one.
    """
    last_prices = read_last_prices(conn)
    cash = get_cash(conn)
    positions = []
    total_value, total_pnl = cash, 0.0

    for row in conn.execute("SELECT ticker, quantity, avg_cost FROM positions ORDER BY ticker"):
        ticker, quantity, avg_cost = row
        live = cache.get(ticker)
        price, as_of = (live.price, iso(live.timestamp)) if live else last_prices[ticker]
        pnl = (price - avg_cost) * quantity
        total_value += price * quantity
        total_pnl += pnl
        positions.append(
            Position(
                ticker=ticker,
                quantity=quantity,
                avg_cost=avg_cost,
                current_price=price,
                unrealized_pnl=round(pnl, 2),
                pnl_percent=round((price - avg_cost) / avg_cost * 100, 4),
                price_as_of=as_of,
            )
        )

    return Portfolio(
        cash_balance=cash,
        total_value=round(total_value, 2),
        unrealized_pnl=round(total_pnl, 2),
        positions=positions,
    )


def record_snapshot(conn: sqlite3.Connection, cache: PriceCache) -> None:
    """Save live prices and the portfolio's value. Call inside a transaction."""
    save_last_prices(conn, cache)
    conn.execute(
        "INSERT INTO portfolio_snapshots (id, total_value, recorded_at) VALUES (?, ?, ?)",
        (str(uuid.uuid4()), get_portfolio(conn, cache).total_value, iso()),
    )


async def record_snapshots(ctx: AppContext, interval: float = SNAPSHOT_INTERVAL) -> None:
    """Background task: record a snapshot now, then every `interval` seconds."""
    while True:
        try:
            with transaction(ctx.conn):
                record_snapshot(ctx.conn, ctx.cache)
        except Exception:
            logger.exception("Portfolio snapshot failed")
        await asyncio.sleep(interval)


def get_history(conn: sqlite3.Connection) -> list[Snapshot]:
    """Snapshots from the last 24 hours, oldest first."""
    rows = conn.execute(
        """
        SELECT recorded_at, total_value FROM portfolio_snapshots
        WHERE recorded_at >= ? ORDER BY recorded_at
        """,
        (iso(time.time() - HISTORY_SECONDS),),
    )
    return [Snapshot(**row) for row in rows]
