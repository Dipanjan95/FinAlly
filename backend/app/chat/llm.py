"""Calling the LLM: gpt-oss-120b on Cerebras, through LiteLLM and OpenRouter."""

from __future__ import annotations

import asyncio
import logging
import os

from pydantic import ValidationError

from .models import LLMReply, RequestedTrade, RequestedWatchlistChange

# Otherwise importing litellm downloads its price list, which delays startup
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

import litellm  # noqa: E402

logger = logging.getLogger(__name__)

MODEL = "openrouter/openai/gpt-oss-120b"
EXTRA_BODY = {"provider": {"order": ["cerebras"]}}
TIMEOUT = 30.0  # Seconds
# Plenty for a short reply. Without a limit, OpenRouter reserves the cost of the longest
# possible one, and refuses the request if the account has too little credit for that.
MAX_TOKENS = 2000


async def ask(messages: list[dict]) -> LLMReply:
    """The LLM's reply, or a friendly explanation with no actions if there isn't one."""
    if os.environ.get("LLM_MOCK", "").strip().lower() == "true":
        return mock_reply(messages[-1]["content"])
    if not os.environ.get("OPENROUTER_API_KEY", "").strip():
        return LLMReply(
            message="Chat needs an OpenRouter API key. Add OPENROUTER_API_KEY to your .env file "
            "and restart the app. Everything else works without it."
        )
    try:
        # This limits the whole call, including any retries inside litellm
        async with asyncio.timeout(TIMEOUT):
            response = await litellm.acompletion(
                model=MODEL,
                messages=messages,
                response_format=LLMReply,
                reasoning_effort="low",
                max_tokens=MAX_TOKENS,
                extra_body=EXTRA_BODY,
            )
        return LLMReply.model_validate_json(response.choices[0].message.content or "")
    except (TimeoutError, litellm.Timeout):
        problem = "The AI took too long to reply."
    except litellm.RateLimitError:
        problem = "The AI service is busy right now."
    except litellm.AuthenticationError:
        problem = (
            "OpenRouter didn't accept the API key. Check OPENROUTER_API_KEY in your .env file."
        )
    except litellm.APIError as e:
        logger.error("LLM call failed: %s", e)
        if e.status_code == 402:
            problem = "Your OpenRouter account doesn't have enough credit."
        else:
            problem = "The AI service couldn't be reached."
    except ValidationError as e:
        logger.warning("The LLM's reply did not match the schema: %s", e)
        problem = "The AI's reply couldn't be understood."
    except Exception:
        logger.exception("LLM call failed")
        problem = "The AI service couldn't be reached."
    return LLMReply(message=f"{problem} Nothing was traded or changed, so you can try again.")


def mock_reply(message: str) -> LLMReply:
    """Fixed replies for tests and for development without an API key."""
    text = message.lower()
    if "buy" in text:
        return LLMReply(
            message="Buying 1 share of AAPL.",
            trades=[RequestedTrade(ticker="AAPL", side="buy", quantity=1)],
        )
    if "add" in text:
        return LLMReply(
            message="Adding PYPL to your watchlist.",
            watchlist_changes=[RequestedWatchlistChange(ticker="PYPL", action="add")],
        )
    return LLMReply(message="This is a mock reply. Try a message with 'buy' or 'add' in it.")
