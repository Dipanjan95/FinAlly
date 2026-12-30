"""Tests for trade rules, using fixed prices of $100."""

import asyncio
import math
from uuid import uuid4

import pytest

from app.errors import ApiError
from app.portfolio import Order, Portfolio, get_portfolio, place_trade
from app.watchlist import list_watchlist, remove_ticker

LEDGER_TABLES = ("users_profile", "positions", "trades", "last_prices", "portfolio_snapshots")


async def trade(ctx, side, ticker, quantity, trade_id=None):
    order = Order(ticker=ticker, side=side, quantity=quantity)
    return await place_trade(ctx, trade_id or str(uuid4()), order)


def portfolio(ctx) -> Portfolio:
    return get_portfolio(ctx.conn, ctx.cache)


def ledger(ctx) -> dict:
    return {t: [tuple(r) for r in ctx.conn.execute(f"SELECT * FROM {t}")] for t in LEDGER_TABLES}


async def assert_rejected(ctx, status, message, side, ticker, quantity):
    """The trade fails and changes nothing in the ledger."""
    before = ledger(ctx)
    with pytest.raises(ApiError, match=message) as error:
        await trade(ctx, side, ticker, quantity)
    assert error.value.status_code == status
    assert ledger(ctx) == before


async def test_buy(ctx):
    result = await trade(ctx, "buy", " aapl ", 10)
    assert (result.ticker, result.side, result.quantity, result.price) == ("AAPL", "buy", 10, 100)

    after = portfolio(ctx)
    assert after.cash_balance == 9000
    assert after.total_value == 10000
    assert [(p.ticker, p.quantity, p.avg_cost) for p in after.positions] == [("AAPL", 10, 100)]


async def test_average_cost_is_weighted_and_unchanged_by_sells(ctx):
    await trade(ctx, "buy", "AAPL", 10)
    ctx.cache.update("AAPL", 130.00)
    await trade(ctx, "buy", "AAPL", 5)
    assert portfolio(ctx).positions[0].avg_cost == pytest.approx(110)
    await trade(ctx, "sell", "AAPL", 3)
    assert portfolio(ctx).positions[0].avg_cost == pytest.approx(110)
    assert portfolio(ctx).positions[0].quantity == 12


async def test_sell_at_a_loss(ctx):
    await trade(ctx, "buy", "AAPL", 10)
    ctx.cache.update("AAPL", 80.00)
    assert portfolio(ctx).unrealized_pnl == -200
    assert portfolio(ctx).positions[0].pnl_percent == -20
    await trade(ctx, "sell", "AAPL", 10)
    assert portfolio(ctx).cash_balance == 9800
    assert portfolio(ctx).positions == []


async def test_selling_everything_built_from_fractions_closes_the_position(ctx):
    for quantity in (0.1, 0.2, 0.3333, 0.0001):
        await trade(ctx, "buy", "AAPL", quantity)
    held = portfolio(ctx).positions[0].quantity
    assert held == 0.6334
    await trade(ctx, "sell", "AAPL", held)
    assert portfolio(ctx).positions == []
    assert portfolio(ctx).cash_balance == 10000


async def test_smallest_buy_costs_at_least_a_cent(ctx):
    await trade(ctx, "buy", "AAPL", 0.0001)
    assert portfolio(ctx).cash_balance == 9999.99
    ctx.cache.update("V", 1.00)
    await assert_rejected(ctx, 422, "less than", "buy", "V", 0.0001)


async def test_value_is_rounded_to_the_nearest_cent(ctx):
    ctx.cache.update("AAPL", 1.15)
    await trade(ctx, "buy", "AAPL", 0.7)  # 0.805, which floats round down to 0.80
    assert portfolio(ctx).cash_balance == 9999.19


@pytest.mark.parametrize(
    ("quantity", "message"),
    [
        (0, "at least"),
        (-1, "at least"),
        (0.00001, "at least"),
        (math.nan, "at least"),
        (1.00001, "4 decimal"),
        (math.inf, "too large"),
        (1e30, "too large"),
    ],
)
async def test_invalid_quantity_is_rejected_before_anything_happens(ctx, quantity, message):
    await assert_rejected(ctx, 422, message, "buy", "PYPL", quantity)
    assert "PYPL" not in ctx.source.get_tickers()


async def test_not_enough_cash(ctx):
    await assert_rejected(ctx, 400, "Not enough cash", "buy", "AAPL", 100.0001)
    await trade(ctx, "buy", "AAPL", 100)  # Exactly all of it
    assert portfolio(ctx).cash_balance == 0


async def test_not_enough_shares(ctx):
    await assert_rejected(ctx, 400, "Not enough shares", "sell", "AAPL", 1)
    await trade(ctx, "buy", "AAPL", 1)
    await assert_rejected(ctx, 400, "Not enough shares", "sell", "AAPL", 1.0001)


async def test_overlapping_buys_cannot_spend_the_same_cash(ctx):
    results = await asyncio.gather(
        trade(ctx, "buy", "AAPL", 60), trade(ctx, "buy", "V", 60), return_exceptions=True
    )
    assert [type(r).__name__ for r in results] == ["Trade", "ApiError"]
    assert portfolio(ctx).cash_balance == 4000


async def test_failed_write_rolls_back_the_whole_trade(ctx, monkeypatch):
    def fail(conn, cache):
        raise RuntimeError("disk full")

    before = ledger(ctx)
    monkeypatch.setattr("app.portfolio.trading.record_snapshot", fail)
    with pytest.raises(RuntimeError):
        await trade(ctx, "buy", "AAPL", 1)
    assert ledger(ctx) == before


class TestRetries:
    async def test_same_id_trades_once(self, ctx):
        first = await trade(ctx, "buy", "AAPL", 10, trade_id="one")
        ctx.cache.update("AAPL", 150.00)
        await remove_ticker(ctx, "AAPL")
        before = ledger(ctx)

        assert await trade(ctx, "buy", "aapl", 10, trade_id="one") == first
        assert ledger(ctx) == before
        assert "AAPL" not in [e.ticker for e in list_watchlist(ctx.conn)]

    @pytest.mark.parametrize("other", [("sell", "AAPL", 10), ("buy", "V", 10), ("buy", "AAPL", 9)])
    async def test_same_id_for_a_different_trade_is_rejected(self, ctx, other):
        await trade(ctx, "buy", "AAPL", 10, trade_id="one")
        with pytest.raises(ApiError) as error:
            await trade(ctx, *other, trade_id="one")
        assert error.value.status_code == 409

    async def test_failed_trade_can_be_retried_with_the_same_id(self, ctx):
        with pytest.raises(ApiError):
            await trade(ctx, "sell", "AAPL", 1, trade_id="one")
        await trade(ctx, "buy", "AAPL", 1)
        await trade(ctx, "sell", "AAPL", 1, trade_id="one")
        assert portfolio(ctx).positions == []


class TestPrices:
    async def test_new_ticker_joins_the_watchlist_and_fills(self, ctx):
        await trade(ctx, "buy", "PYPL", 1)
        assert list_watchlist(ctx.conn)[-1].ticker == "PYPL"

    async def test_new_ticker_without_a_price_fails_until_one_arrives(self, ctx):
        ctx.source.instant_prices = False
        await assert_rejected(
            ctx, 409, "PYPL is on your watchlist but has no price", "buy", "PYPL", 1
        )
        assert list_watchlist(ctx.conn)[-1].ticker == "PYPL"

        ctx.cache.update("PYPL", 60.00)
        await trade(ctx, "buy", "PYPL", 1)
        assert portfolio(ctx).cash_balance == 9940

    async def test_stale_feed_blocks_trades_but_keeps_values(self, ctx, monkeypatch):
        await trade(ctx, "buy", "AAPL", 10)
        before = portfolio(ctx)
        real_time = ctx.cache._last_success
        monkeypatch.setattr("app.market.cache.time.time", lambda: real_time + 61)

        await assert_rejected(ctx, 409, "stopped updating", "buy", "AAPL", 1)
        assert portfolio(ctx) == before

    async def test_old_price_from_a_healthy_feed_fills(self, ctx):
        ctx.cache.update("AAPL", 95.00, timestamp=1767100800)
        assert (await trade(ctx, "buy", "AAPL", 1)).price == 95
        assert portfolio(ctx).positions[0].price_as_of == "2025-12-30T13:20:00.000000+00:00"

    async def test_held_ticker_without_a_quote_uses_its_saved_price(self, ctx):
        ctx.cache.update("AAPL", 95.00, timestamp=1767100800)
        await trade(ctx, "buy", "AAPL", 10)
        ctx.cache.remove("AAPL")  # As after a restart with no quote yet

        position = portfolio(ctx).positions[0]
        assert position.current_price == 95
        assert position.price_as_of == "2025-12-30T13:20:00.000000+00:00"
        assert portfolio(ctx).total_value == 10000
