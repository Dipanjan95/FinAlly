"""Tests for calling the LLM and handling its failures."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import litellm
import pytest

from app.chat import llm
from app.chat.models import LLMReply

MESSAGES = [{"role": "user", "content": "Hello"}]


@pytest.fixture
def completion(monkeypatch):
    """litellm.acompletion, replaced by a mock that returns whatever text a test sets."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    mock = AsyncMock()
    monkeypatch.setattr(litellm, "acompletion", mock)

    def respond_with(text):
        message = SimpleNamespace(content=text)
        mock.return_value = SimpleNamespace(choices=[SimpleNamespace(message=message)])

    mock.respond_with = respond_with
    return mock


async def test_request(completion):
    completion.respond_with('{"message": "Hi"}')
    assert await llm.ask(MESSAGES) == LLMReply(message="Hi")
    kwargs = completion.await_args.kwargs
    assert kwargs["model"] == "openrouter/openai/gpt-oss-120b"
    assert kwargs["messages"] == MESSAGES
    assert kwargs["response_format"] is LLMReply
    assert kwargs["max_tokens"] <= 4000
    assert kwargs["extra_body"] == {"provider": {"order": ["cerebras"]}}


@pytest.mark.parametrize(
    ("text", "trades", "changes"),
    [
        ('{"message": "m"}', 0, 0),
        ('{"message": "m", "trades": null, "watchlist_changes": null}', 0, 0),
        ('{"message": "m", "trades": [], "watchlist_changes": []}', 0, 0),
        ('{"message": "m", "trades": [{"ticker": "V", "side": "sell", "quantity": 1.5}]}', 1, 0),
        ('{"message": "m", "watchlist_changes": [{"ticker": "V", "action": "remove"}]}', 0, 1),
    ],
)
async def test_valid_replies(completion, text, trades, changes):
    completion.respond_with(text)
    reply = await llm.ask(MESSAGES)
    assert reply.message == "m"
    assert (len(reply.trades or []), len(reply.watchlist_changes or [])) == (trades, changes)


@pytest.mark.parametrize(
    "text",
    [
        None,
        "",
        "Sure, buying 5 AAPL!",
        '{"message": "m", "trades": [',
        '{"trades": [{"ticker": "V", "side": "buy", "quantity": 1}]}',
        '{"message": "m", "trades": [{"ticker": "V", "side": "short", "quantity": 1}]}',
        '{"message": "m", "trades": [{"ticker": "V", "side": "buy", "quantity": NaN}]}',
    ],
)
async def test_malformed_replies_do_nothing(completion, text):
    completion.respond_with(text)
    reply = await llm.ask(MESSAGES)
    assert "couldn't be understood" in reply.message
    assert not reply.trades


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (litellm.Timeout("t", "m", "p"), "too long"),
        (litellm.RateLimitError("r", "p", "m"), "busy"),
        (litellm.AuthenticationError("a", "p", "m"), "didn't accept the API key"),
        (litellm.APIError(402, "c", "p", "m"), "enough credit"),
        (litellm.APIError(500, "c", "p", "m"), "couldn't be reached"),
        (litellm.APIConnectionError("c", "p", "m"), "couldn't be reached"),
        (RuntimeError("anything else"), "couldn't be reached"),
    ],
)
async def test_failures_are_explained(completion, error, message):
    completion.side_effect = error
    reply = await llm.ask(MESSAGES)
    assert message in reply.message
    assert not reply.trades and not reply.watchlist_changes


async def test_slow_call_is_stopped(completion, monkeypatch):
    monkeypatch.setattr(llm, "TIMEOUT", 0.01)

    async def slow(**kwargs):
        await asyncio.sleep(10)

    completion.side_effect = slow
    assert "too long" in (await llm.ask(MESSAGES)).message


@pytest.mark.parametrize("key", [None, "", "  "])
async def test_missing_key(completion, monkeypatch, key):
    if key is None:
        monkeypatch.delenv("OPENROUTER_API_KEY")
    else:
        monkeypatch.setenv("OPENROUTER_API_KEY", key)
    assert "needs an OpenRouter API key" in (await llm.ask(MESSAGES)).message
    completion.assert_not_awaited()


@pytest.mark.parametrize(
    ("text", "trades", "changes"),
    [
        ("Please BUY something", [("AAPL", "buy", 1)], []),
        ("Add a ticker", [], [("PYPL", "add")]),
        ("add it and buy it", [("AAPL", "buy", 1)], []),
        ("Hello", [], []),
    ],
)
async def test_mock_mode(completion, monkeypatch, text, trades, changes):
    monkeypatch.setenv("LLM_MOCK", "true")
    reply = await llm.ask([{"role": "user", "content": text}])
    assert [(t.ticker, t.side, t.quantity) for t in reply.trades or []] == trades
    assert [(c.ticker, c.action) for c in reply.watchlist_changes or []] == changes
    completion.assert_not_awaited()
