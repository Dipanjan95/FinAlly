"""Buying and selling. Manual and chat trades both go through place_trade()."""

from __future__ import annotations

import math
import sqlite3
from collections.abc import Callable
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from pydantic import BaseModel

from app.context import AppContext
from app.db import iso, transaction
from app.errors import ApiError
from app.market import PriceCache
from app.watchlist.service import add_ticker, parse_ticker

from .valuation import get_cash, record_snapshot

MIN_QUANTITY = 0.0001
MAX_QUANTITY = 1_000_000_000  # Far more than anyone can afford; keeps the cent maths exact
QUANTITY_DECIMALS = 4


class Order(BaseModel):
    ticker: str
    side: Literal["buy", "sell"]
    quantity: float


class Trade(Order):
    price: float
    executed_at: str


async def place_trade(
    ctx: AppContext,
    trade_id: str,
    order: Order,
    on_filled: Callable[[Trade], None] | None = None,
) -> Trade:
    """Fill an order at the current price. Repeating a trade_id never trades twice.

    Raises ApiError if the order can't be filled, which changes no cash, position or
    trade history. The ticker still joins the watchlist if the order itself was valid.

    on_filled runs in the same transaction as a new trade, so whatever it writes is
    saved if and only if the trade is.
    """
    order = order.model_copy(update={"ticker": parse_ticker(order.ticker)})
    check_quantity(order.quantity)

    earlier = find_trade(ctx.conn, trade_id)
    if earlier:
        if Order(**earlier.model_dump(include=set(Order.model_fields))) != order:
            raise ApiError(409, "This request ID was already used for a different trade.")
        return earlier

    # Saved on its own, so it stays even if the trade fails. It also means a ticker
    # is always on the watchlist after a trade, so selling out never untracks it.
    await add_ticker(ctx, order.ticker)

    with transaction(ctx.conn):
        trade = execute_trade(ctx.conn, ctx.cache, trade_id, order)
        if on_filled:
            on_filled(trade)
    return trade


def check_quantity(quantity: float) -> None:
    if math.isnan(quantity) or quantity < MIN_QUANTITY:
        raise ApiError(422, "Quantity must be at least 0.0001.")
    if quantity > MAX_QUANTITY:
        raise ApiError(422, "Quantity is too large.")
    if round(quantity, QUANTITY_DECIMALS) != quantity:
        raise ApiError(422, "Quantity can have at most 4 decimal places.")


def find_trade(conn: sqlite3.Connection, trade_id: str) -> Trade | None:
    row = conn.execute(
        "SELECT ticker, side, quantity, price, executed_at FROM trades WHERE id = ?", (trade_id,)
    ).fetchone()
    return Trade(**row) if row else None


def fill_price(cache: PriceCache, ticker: str) -> float:
    """The price a trade fills at now.

    Checks the feed first: if it has never worked, waiting for a price won't help.
    """
    if not cache.is_feed_fresh():
        raise ApiError(409, "Prices have stopped updating, so trades can't be filled right now.")
    price = cache.get_price(ticker)
    if price is None:
        raise ApiError(
            409,
            f"{ticker} is on your watchlist but has no price yet. Try again in a few seconds.",
        )
    return price


def trade_value(quantity: float, price: float) -> float:
    """quantity * price to the nearest cent, worked out exactly."""
    exact = Decimal(str(quantity)) * Decimal(str(price))
    return float(exact.quantize(Decimal("0.01"), ROUND_HALF_UP))


def execute_trade(
    conn: sqlite3.Connection, cache: PriceCache, trade_id: str, order: Order
) -> Trade:
    """Check and record a valid order. Call inside a transaction."""
    ticker, quantity = order.ticker, order.quantity
    price = fill_price(cache, ticker)
    value = trade_value(quantity, price)
    if value < 0.01:
        raise ApiError(422, "This trade is worth less than $0.01.")

    cash = get_cash(conn)
    row = conn.execute(
        "SELECT quantity, avg_cost FROM positions WHERE ticker = ?", (ticker,)
    ).fetchone()
    held, avg_cost = row if row else (0.0, 0.0)

    if order.side == "buy":
        if value > cash:
            raise ApiError(
                400,
                f"Not enough cash: {quantity:g} {ticker} costs ${value:,.2f}, "
                f"and you have ${cash:,.2f}.",
            )
        cash = round(cash - value, 2)
        remaining = round(held + quantity, QUANTITY_DECIMALS)
        avg_cost = (held * avg_cost + quantity * price) / (held + quantity)
    else:
        if quantity > held:
            raise ApiError(
                400,
                f"Not enough shares: you have {held:g} {ticker} and tried to sell {quantity:g}.",
            )
        cash = round(cash + value, 2)
        remaining = round(held - quantity, QUANTITY_DECIMALS)

    now = iso()
    conn.execute("UPDATE users_profile SET cash_balance = ?", (cash,))
    if remaining == 0:
        conn.execute("DELETE FROM positions WHERE ticker = ?", (ticker,))
    else:
        conn.execute(
            "INSERT OR REPLACE INTO positions (ticker, quantity, avg_cost, updated_at) "
            "VALUES (?, ?, ?, ?)",
            (ticker, remaining, avg_cost, now),
        )
    conn.execute(
        "INSERT INTO trades (id, ticker, side, quantity, price, executed_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (trade_id, ticker, order.side, quantity, price, now),
    )
    record_snapshot(conn, cache)
    return Trade(**order.model_dump(), price=price, executed_at=now)
