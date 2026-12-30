"""Tests for snapshots and history."""

import asyncio
import time

from app.db import iso, transaction
from app.portfolio import record_snapshot, record_snapshots
from app.portfolio.valuation import get_history


async def test_history_is_last_24_hours_oldest_first(ctx):
    now = time.time()
    ages = {"new": 60, "old": 24 * 3600 + 60, "middle": 3600}
    for i, (name, age) in enumerate(ages.items()):
        ctx.conn.execute(
            "INSERT INTO portfolio_snapshots VALUES (?, ?, ?)", (name, i, iso(now - age))
        )
    assert [s.total_value for s in get_history(ctx.conn)] == [2, 0]


async def test_recorder_runs_at_once_and_survives_errors(ctx, monkeypatch):
    calls = 0

    def flaky(conn, cache):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("boom")
        record_snapshot(conn, cache)

    monkeypatch.setattr("app.portfolio.valuation.record_snapshot", flaky)
    task = asyncio.create_task(record_snapshots(ctx, interval=0.01))
    await asyncio.sleep(0.1)
    task.cancel()
    assert calls > 2
    assert {s.total_value for s in get_history(ctx.conn)} == {10000}


async def test_snapshot_saves_live_prices(ctx):
    ctx.cache.update("AAPL", 123.45)
    with transaction(ctx.conn):
        record_snapshot(ctx.conn, ctx.cache)
    row = ctx.conn.execute("SELECT price FROM last_prices WHERE ticker = 'AAPL'").fetchone()
    assert row["price"] == 123.45
