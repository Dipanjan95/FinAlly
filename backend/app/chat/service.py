"""Answering chat messages and carrying out what the assistant decides.

The reply is saved with every action pending before any of them runs, and each result is
saved in the same transaction as its effect. So if a request is interrupted, sending it
again carries on where it stopped, and nothing happens twice.
"""

from __future__ import annotations

import sqlite3

from app.context import AppContext
from app.db import iso, transaction
from app.errors import ApiError
from app.portfolio import Order, Trade, place_trade
from app.watchlist.service import delete_ticker, insert_ticker, parse_ticker

from . import llm
from .models import Actions, ChatMessage, ChatReply, LLMReply, TradeAction, WatchlistAction
from .prompt import build_messages

HISTORY_FOR_LLM = 20  # Messages


async def send_message(ctx: AppContext, request_id: str, message: str) -> ChatReply:
    """Answer a message. Repeating a request_id finishes and returns the first answer."""
    reply_id = f"{request_id}:reply"
    async with ctx.chat_lock:
        reply = find_reply(ctx.conn, reply_id)
        if reply is None:
            sent_at = iso()
            history = get_history(ctx.conn)[-HISTORY_FOR_LLM:]
            answer = await llm.ask(build_messages(ctx, history, message))
            reply = save_exchange(ctx.conn, request_id, reply_id, message, sent_at, answer)
        await run_pending(ctx, request_id, reply_id, reply)
        return reply


def get_history(conn: sqlite3.Connection) -> list[ChatMessage]:
    """The whole conversation, oldest first."""
    rows = conn.execute(
        "SELECT role, content, actions, created_at FROM chat_messages ORDER BY rowid"
    )
    return [
        ChatMessage(
            role=row["role"],
            content=row["content"],
            actions=Actions.model_validate_json(row["actions"]) if row["actions"] else None,
            created_at=row["created_at"],
        )
        for row in rows
    ]


def find_reply(conn: sqlite3.Connection, reply_id: str) -> ChatReply | None:
    row = conn.execute(
        "SELECT content, actions FROM chat_messages WHERE id = ?", (reply_id,)
    ).fetchone()
    if row is None:
        return None
    actions = Actions.model_validate_json(row["actions"])
    return ChatReply(message=row["content"], **dict(actions))


def save_exchange(
    conn: sqlite3.Connection,
    request_id: str,
    reply_id: str,
    message: str,
    sent_at: str,
    answer: LLMReply,
) -> ChatReply:
    """Save the user's message and the reply, with every action still pending."""
    reply = ChatReply(
        message=answer.message,
        trades=[TradeAction(**trade.model_dump()) for trade in answer.trades or []],
        watchlist_changes=[
            WatchlistAction(**change.model_dump()) for change in answer.watchlist_changes or []
        ],
    )
    insert = (
        "INSERT INTO chat_messages (id, role, content, actions, created_at) VALUES (?, ?, ?, ?, ?)"
    )
    with transaction(conn):
        conn.execute(insert, (request_id, "user", message, None, sent_at))
        conn.execute(insert, (reply_id, "assistant", reply.message, actions_json(reply), iso()))
    return reply


def actions_json(reply: ChatReply) -> str:
    return reply.model_dump_json(exclude={"message"})


async def run_pending(ctx: AppContext, request_id: str, reply_id: str, reply: ChatReply) -> None:
    """Run the actions that haven't run yet: watchlist changes first, then trades."""

    def save() -> None:
        ctx.conn.execute(
            "UPDATE chat_messages SET actions = ? WHERE id = ?", (actions_json(reply), reply_id)
        )

    for change in reply.watchlist_changes:
        if change.status != "pending":
            continue
        try:
            change.ticker = parse_ticker(change.ticker)
        except ApiError as e:
            change.status, change.error = "error", e.message
            save()
            continue
        change.status = "ok"
        with transaction(ctx.conn):
            if change.action == "add":
                insert_ticker(ctx.conn, change.ticker)
            else:
                delete_ticker(ctx.conn, change.ticker)
            save()
        await ctx.refresh_tracking()

    for index, action in enumerate(reply.trades):
        if action.status != "pending":
            continue

        def on_filled(trade: Trade, action: TradeAction = action) -> None:
            action.status, action.ticker, action.price = "ok", trade.ticker, trade.price
            save()

        order = Order(ticker=action.ticker, side=action.side, quantity=action.quantity)
        try:
            await place_trade(ctx, f"{request_id}:{index}", order, on_filled)
        except ApiError as e:
            action.status, action.error = "error", e.message
            save()
