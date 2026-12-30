"""Building the prompt: instructions, the user's current portfolio, and the conversation."""

from __future__ import annotations

import json

from app.context import AppContext
from app.portfolio import get_portfolio
from app.watchlist import list_watchlist

from .models import ChatMessage

SYSTEM_PROMPT = """\
You are FinAlly, an AI trading assistant inside a trading workstation. The user has a \
simulated portfolio with virtual money. You can analyze it, trade, and manage their watchlist.

How you act:
- Reply with JSON: a message, plus any trades and watchlist_changes to carry out.
- Trades are market orders that fill at the current price as soon as you reply, without asking \
the user to confirm. Watchlist changes are applied first, then trades, in the order you list them.
- Trade only when the user asks for it or agrees to it. When you only suggest a trade, describe \
it in the message and leave trades empty.
- Quantities are shares, at least 0.0001, with at most 4 decimal places. A plain number is \
shares: "buy 500 NVDA" means 500 shares. Only when the user gives an amount of money ("$500 \
of NVDA"), divide it by the price and round down.
- Buys need enough cash and sells need enough shares. Check this against the portfolio before \
you trade, and tell the user if it isn't possible.
- You can add and trade any US stock, including ones that are not in the portfolio or \
watchlist you are given. You don't see their price until they are added, but don't let that \
stop you: when asked to buy one, include the trade.
- Any ticker you trade is added to the watchlist for you. Suggest or add other tickers when \
they help with what the user is doing.

What you say:
- Be concise and data-driven: a few sentences, with the figures that matter.
- Point out concentration, risk, and what drives profit and loss when it is relevant.
- Give a reason with every trade you suggest.
- You write your message before the actions run, and each result is shown under it. So say what \
you are doing ("Buying 5 AAPL"), not that it has worked.
- Use only the prices and holdings you are given. You have no news and no price history.
- The current portfolio is given just before the user's last message. It already includes every \
earlier trade, so take shares and cash from it as they are.
- Write plain text, not Markdown: no asterisks, headings or tables.
"""


def build_messages(ctx: AppContext, history: list[ChatMessage], message: str) -> list[dict]:
    """The messages to send to the LLM."""
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
    ]
    for past in history:
        messages.append({"role": past.role, "content": past.content})
        if past.actions and (past.actions.trades or past.actions.watchlist_changes):
            results = past.actions.model_dump_json(exclude_none=True)
            messages.append({"role": "system", "content": f"Results of those actions: {results}"})
    # After the history: placed before it, the LLM counted earlier trades a second time
    state = json.dumps(describe_state(ctx))
    messages.append(
        {
            "role": "system",
            "content": f"The current portfolio, including every trade above: {state}",
        }
    )
    messages.append({"role": "user", "content": message})
    return messages


def describe_state(ctx: AppContext) -> dict:
    """Cash, positions and watchlist prices, for the LLM to read."""
    watchlist = []
    for entry in list_watchlist(ctx.conn):
        update = ctx.cache.get(entry.ticker)
        if update is None:
            watchlist.append({"ticker": entry.ticker, "price": None})
            continue
        change = (update.price - update.reference_price) / update.reference_price * 100
        watchlist.append(
            {
                "ticker": entry.ticker,
                "price": update.price,
                "daily_change_percent": round(change, 2),
            }
        )
    portfolio = get_portfolio(ctx.conn, ctx.cache).model_dump()
    total = portfolio["total_value"]
    portfolio["cash_percent_of_total"] = round(portfolio["cash_balance"] / total * 100, 1)
    for position in portfolio["positions"]:
        value = position["current_price"] * position["quantity"]
        position["market_value"] = round(value, 2)
        position["percent_of_total"] = round(value / total * 100, 1)
    return {
        "portfolio": portfolio,
        "watchlist": watchlist,
        "prices_are_updating": ctx.cache.is_feed_fresh(),
    }
