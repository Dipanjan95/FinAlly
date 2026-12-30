"""Connecting to SQLite, creating the schema, and running transactions.

The app uses one connection, from the event loop thread only. Nothing may `await`
inside a transaction, so requests can never see or change each other's half-done work.
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from .schema import DEFAULT_TICKERS, SCHEMA

PROJECT_ROOT = Path(__file__).resolve().parents[3]


def database_path() -> Path:
    """DB_PATH if set, otherwise db/finally.db in the project root."""
    return Path(os.environ.get("DB_PATH") or PROJECT_ROOT / "db" / "finally.db")


def connect(path: Path) -> sqlite3.Connection:
    """Open the database, creating its directory if needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # isolation_level=None: transactions start and end only where transaction() says
    conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[None]:
    """Commit everything in the block together, or none of it if it raises."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def iso(timestamp: float | None = None) -> str:
    """Unix seconds, or now, as a UTC ISO timestamp.

    Always the same width, so that comparing the text compares the times.
    """
    moment = datetime.now(UTC) if timestamp is None else datetime.fromtimestamp(timestamp, UTC)
    return moment.isoformat(timespec="microseconds")


def initialize(conn: sqlite3.Connection) -> None:
    """Create any missing tables, and add the default data to a new database.

    The user profile marks a database as seeded, so a watchlist that the user has
    emptied stays empty.
    """
    with transaction(conn):
        for statement in SCHEMA:
            conn.execute(statement)
        if conn.execute("SELECT 1 FROM users_profile").fetchone():
            return
        now = iso()
        conn.execute("INSERT INTO users_profile (created_at) VALUES (?)", (now,))
        conn.executemany(
            "INSERT OR IGNORE INTO watchlist (ticker, added_at) VALUES (?, ?)",
            [(ticker, now) for ticker in DEFAULT_TICKERS],
        )
