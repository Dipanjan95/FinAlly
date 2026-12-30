"""Tests for running the assistant's actions, and for safe retries."""

import asyncio
import json

import pytest

from app.chat import llm, service
from app.chat.models import LLMReply
from app.chat.service import get_history, send_message
from app.portfolio import get_portfolio
from app.watchlist import list_watchlist


class FakeLLM:
    """Returns a set reply, and remembers what it was asked."""

    def __init__(self) -> None:
        self.reply = LLMReply(message="Hello")
        self.prompts: list[list[dict]] = []

    async def ask(self, messages: list[dict]) -> LLMReply:
        self.prompts.append(messages)
        await asyncio.sleep(0)  # Let other requests in, as a real call would
        return self.reply

    def will(self, trades=(), watchlist=()) -> None:
        self.reply = LLMReply(
            message="Done",
            trades=[{"ticker": t, "side": s, "quantity": q} for s, q, t in trades],
            watchlist_changes=[{"action": a, "ticker": t} for a, t in watchlist],
        )


@pytest.fixture
def fake_llm(monkeypatch):
    fake = FakeLLM()
    monkeypatch.setattr(llm, "ask", fake.ask)
    return fake


def holdings(ctx) -> dict[str, float]:
    return {p.ticker: p.quantity for p in get_portfolio(ctx.conn, ctx.cache).positions}


def tickers(ctx) -> list[str]:
    return [entry.ticker for entry in list_watchlist(ctx.conn)]


async def test_plain_conversation(ctx, fake_llm):
    reply = await send_message(ctx, "a", "Hi")
    assert reply.model_dump() == {"message": "Hello", "trades": [], "watchlist_changes": []}
    assert [(m.role, m.content) for m in get_history(ctx.conn)] == [
        ("user", "Hi"),
        ("assistant", "Hello"),
    ]
    assert get_history(ctx.conn)[0].actions is None


async def test_watchlist_changes_run_before_trades(ctx, fake_llm):
    fake_llm.will(trades=[("buy", 5, "pypl")], watchlist=[("add", "pypl"), ("remove", "V")])
    reply = await send_message(ctx, "a", "Add PYPL and buy 5")

    assert [(c.ticker, c.status) for c in reply.watchlist_changes] == [("PYPL", "ok"), ("V", "ok")]
    trade = reply.trades[0]
    assert (trade.ticker, trade.status, trade.price, trade.error) == ("PYPL", "ok", 100, None)
    assert holdings(ctx) == {"PYPL": 5}
    assert "PYPL" in tickers(ctx) and "V" not in tickers(ctx)
    assert "V" not in ctx.source.get_tickers()
    assert ctx.conn.execute("SELECT id FROM trades").fetchone()["id"] == "a:0"
    assert get_history(ctx.conn)[1].actions.model_dump() == reply.model_dump(exclude={"message"})


async def test_each_action_succeeds_or_fails_on_its_own(ctx, fake_llm):
    fake_llm.will(
        trades=[
            ("buy", 1000, "AAPL"),
            ("sell", 1, "V"),
            ("buy", 1.00001, "AAPL"),
            ("buy", 1, "not real"),
            ("buy", 2, "AAPL"),
        ],
        watchlist=[("add", "12345")],
    )
    reply = await send_message(ctx, "a", "Do lots")
    assert "not a valid ticker" in reply.watchlist_changes[0].error
    errors = [(t.status, t.price, t.error) for t in reply.trades]
    assert [status for status, _, _ in errors] == ["error"] * 4 + ["ok"]
    expected = ["Not enough cash", "Not enough shares", "4 decimal", "not a valid ticker"]
    for (_, price, error), text in zip(errors, expected, strict=False):
        assert price is None
        assert text in error
    assert holdings(ctx) == {"AAPL": 2}


async def test_new_ticker_without_a_price(ctx, fake_llm):
    ctx.source.instant_prices = False  # As with Massive
    fake_llm.will(trades=[("buy", 5, "PYPL")], watchlist=[("add", "PYPL")])
    reply = await send_message(ctx, "a", "Add PYPL and buy 5")
    assert reply.watchlist_changes[0].status == "ok"
    assert "no price yet" in reply.trades[0].error
    assert "PYPL" in tickers(ctx)


class TestRetries:
    async def test_same_id_returns_the_first_reply(self, ctx, fake_llm):
        fake_llm.will(trades=[("buy", 1, "AAPL"), ("sell", 99, "V")])
        first = await send_message(ctx, "a", "Buy")
        fake_llm.will(trades=[("buy", 7, "AAPL")])
        assert await send_message(ctx, "a", "Buy") == first
        assert holdings(ctx) == {"AAPL": 1}
        assert len(fake_llm.prompts) == 1
        assert len(get_history(ctx.conn)) == 2

    @pytest.mark.parametrize("fails_after_commit", [True, False])
    async def test_interrupted_request_carries_on(
        self, ctx, fake_llm, monkeypatch, fails_after_commit
    ):
        """Stop just before or just after the second trade is saved, then send it again."""
        fake_llm.will(
            trades=[("buy", 1, "AAPL"), ("buy", 2, "V"), ("buy", 3, "JPM")],
            watchlist=[("add", "PYPL")],
        )
        real = service.place_trade

        async def interrupted(ctx, trade_id, order, on_filled):
            if trade_id == "a:1":
                if fails_after_commit:
                    await real(ctx, trade_id, order, on_filled)
                raise asyncio.CancelledError
            return await real(ctx, trade_id, order, on_filled)

        monkeypatch.setattr(service, "place_trade", interrupted)
        with pytest.raises(asyncio.CancelledError):
            await send_message(ctx, "a", "Buy three")

        saved = get_history(ctx.conn)[1].actions
        second = "ok" if fails_after_commit else "pending"
        assert [t.status for t in saved.trades] == ["ok", second, "pending"]
        assert saved.watchlist_changes[0].status == "ok"

        monkeypatch.setattr(service, "place_trade", real)
        reply = await send_message(ctx, "a", "Buy three")
        assert [t.status for t in reply.trades] == ["ok", "ok", "ok"]
        assert holdings(ctx) == {"AAPL": 1, "V": 2, "JPM": 3}
        assert len(fake_llm.prompts) == 1

    async def test_trade_and_its_result_are_saved_together(self, ctx, fake_llm, monkeypatch):
        fake_llm.will(trades=[("buy", 1, "AAPL")])
        real = service.actions_json
        calls = 0

        def fails_when_saving_the_result(reply):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise RuntimeError("disk full")
            return real(reply)

        monkeypatch.setattr(service, "actions_json", fails_when_saving_the_result)
        with pytest.raises(RuntimeError):
            await send_message(ctx, "a", "Buy")
        assert holdings(ctx) == {}  # Rolled back, not bought and forgotten

        await send_message(ctx, "a", "Buy")
        assert holdings(ctx) == {"AAPL": 1}

    async def test_simultaneous_requests_with_one_id_act_once(self, ctx, fake_llm):
        fake_llm.will(trades=[("buy", 1, "AAPL")])
        replies = await asyncio.gather(*(send_message(ctx, "a", "Buy") for _ in range(5)))
        assert all(reply == replies[0] for reply in replies)
        assert holdings(ctx) == {"AAPL": 1}
        assert len(fake_llm.prompts) == 1


class TestPrompt:
    async def test_has_the_current_portfolio_and_prices(self, ctx, fake_llm):
        fake_llm.will(trades=[("buy", 20, "AAPL")])
        await send_message(ctx, "a", "Buy Apple")
        ctx.cache.update("AAPL", 110.00)
        ctx.cache.remove("V")
        await send_message(ctx, "b", "How am I doing?")

        prompt = fake_llm.prompts[1]
        assert "You are FinAlly" in prompt[0]["content"]
        # Right before the question, so that earlier trades aren't counted twice
        state = json.loads(prompt[-2]["content"].partition(": ")[2])
        assert state["portfolio"]["cash_balance"] == 8000
        assert state["portfolio"]["cash_percent_of_total"] == 78.4
        assert state["portfolio"]["positions"][0]["quantity"] == 20
        assert state["portfolio"]["positions"][0]["percent_of_total"] == 21.6
        prices = {w.pop("ticker"): w for w in state["watchlist"]}
        assert prices["AAPL"] == {"price": 110, "daily_change_percent": 10}
        assert prices["V"] == {"price": None}
        assert prompt[-1] == {"role": "user", "content": "How am I doing?"}

    async def test_has_the_results_of_earlier_actions(self, ctx, fake_llm):
        fake_llm.will(trades=[("sell", 1, "V")])
        await send_message(ctx, "a", "Sell V")
        await send_message(ctx, "b", "Did it work?")
        roles = [m["role"] for m in fake_llm.prompts[1]]
        assert roles == ["system", "user", "assistant", "system", "system", "user"]
        assert "Not enough shares" in fake_llm.prompts[1][3]["content"]

    async def test_has_only_the_last_20_messages(self, ctx, fake_llm):
        for i in range(12):
            await send_message(ctx, str(i), f"Message {i}")
        contents = [m["content"] for m in fake_llm.prompts[-1] if m["role"] == "user"]
        assert contents == [f"Message {i}" for i in range(1, 12)]
