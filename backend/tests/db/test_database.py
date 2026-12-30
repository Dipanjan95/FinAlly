"""Tests for the schema, seed data and transactions."""

from pathlib import Path

import pytest

from app.db import (
    connect,
    database_path,
    initialize,
    iso,
    read_last_prices,
    save_last_prices,
    transaction,
)
from app.db.schema import DEFAULT_TICKERS
from app.market import PriceCache


@pytest.fixture
def conn(tmp_path):
    connection = connect(tmp_path / "new" / "test.db")
    initialize(connection)
    yield connection
    connection.close()


def tickers(conn) -> list[str]:
    return [row["ticker"] for row in conn.execute("SELECT ticker FROM watchlist ORDER BY rowid")]


def test_new_database_is_seeded(conn):
    profile = conn.execute("SELECT * FROM users_profile").fetchall()
    assert [(row["id"], row["cash_balance"]) for row in profile] == [("default", 10000.0)]
    assert tickers(conn) == list(DEFAULT_TICKERS)


def test_existing_data_is_not_reseeded(conn):
    conn.execute("DELETE FROM watchlist")
    conn.execute("UPDATE users_profile SET cash_balance = 5")
    initialize(conn)
    assert tickers(conn) == []
    assert conn.execute("SELECT cash_balance FROM users_profile").fetchone()[0] == 5


def test_missing_table_is_created(conn):
    conn.execute("DROP TABLE chat_messages")
    initialize(conn)
    assert conn.execute("SELECT * FROM chat_messages").fetchall() == []


def test_transaction_rolls_back_everything_on_error(conn):
    with pytest.raises(RuntimeError):
        with transaction(conn):
            conn.execute("DELETE FROM watchlist")
            raise RuntimeError
    assert len(tickers(conn)) == 10
    with transaction(conn):  # The connection is still usable
        conn.execute("DELETE FROM watchlist")
    assert tickers(conn) == []


def test_database_path(monkeypatch):
    monkeypatch.setenv("DB_PATH", "/data/x.db")
    assert database_path() == Path("/data/x.db")
    monkeypatch.setenv("DB_PATH", "")
    assert database_path() == Path(__file__).parents[3] / "db" / "finally.db"


def test_iso_text_sorts_by_time():
    assert iso(1767100800) == "2025-12-30T13:20:00.000000+00:00"
    assert iso(1767100800) < iso(1767100800.5) < iso(1767100801)


def test_last_prices_keep_market_time_and_missing_tickers(conn):
    cache = PriceCache()
    cache.update("AAPL", 190.50, timestamp=1767100800)
    cache.update("V", 280.00, timestamp=1767100800)
    save_last_prices(conn, cache)
    cache.remove("V")
    cache.update("AAPL", 191.00, timestamp=1767100801)
    save_last_prices(conn, cache)
    assert read_last_prices(conn) == {
        "AAPL": (191.00, iso(1767100801)),
        "V": (280.00, iso(1767100800)),
    }
