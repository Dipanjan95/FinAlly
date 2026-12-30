"""Watchlist operations, shared by the API and chat."""

from __future__ import annotations

import sqlite3

from pydantic import BaseModel

from app.context import AppContext
from app.db import iso
from app.errors import ApiError
from app.market import normalize_ticker


class WatchlistEntry(BaseModel):
    ticker: str
    added_at: str


def parse_ticker(raw: str) -> str:
    """normalize_ticker, with an error the user can see."""
    try:
        return normalize_ticker(raw)
    except ValueError as e:
        raise ApiError(422, str(e)) from e


def list_watchlist(conn: sqlite3.Connection) -> list[WatchlistEntry]:
    """All entries, oldest first."""
    rows = conn.execute("SELECT ticker, added_at FROM watchlist ORDER BY added_at, rowid")
    return [WatchlistEntry(**row) for row in rows]


def insert_ticker(conn: sqlite3.Connection, ticker: str) -> None:
    """Add a valid ticker if it isn't there. Refresh tracking after committing."""
    conn.execute(
        "INSERT OR IGNORE INTO watchlist (ticker, added_at) VALUES (?, ?)", (ticker, iso())
    )


def delete_ticker(conn: sqlite3.Connection, ticker: str) -> None:
    """Remove a ticker if it is there. Refresh tracking after committing."""
    conn.execute("DELETE FROM watchlist WHERE ticker = ?", (ticker,))


async def add_ticker(ctx: AppContext, raw_ticker: str) -> WatchlistEntry:
    """Add a ticker and start tracking it. Returns the existing entry if there is one."""
    ticker = parse_ticker(raw_ticker)
    insert_ticker(ctx.conn, ticker)
    await ctx.refresh_tracking()
    row = ctx.conn.execute(
        "SELECT ticker, added_at FROM watchlist WHERE ticker = ?", (ticker,)
    ).fetchone()
    return WatchlistEntry(**row)


async def remove_ticker(ctx: AppContext, raw_ticker: str) -> None:
    """Remove a ticker if present. It stays tracked while there is a position in it."""
    ticker = parse_ticker(raw_ticker)
    delete_ticker(ctx.conn, ticker)
    await ctx.refresh_tracking()
