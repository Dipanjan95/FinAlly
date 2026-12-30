"""What the LLM is asked to return, and what is stored and sent to the frontend."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Status = Literal["pending", "ok", "error"]


class RequestedTrade(BaseModel):
    ticker: str
    side: Literal["buy", "sell"]
    quantity: float = Field(allow_inf_nan=False)


class RequestedWatchlistChange(BaseModel):
    ticker: str
    action: Literal["add", "remove"]


class LLMReply(BaseModel):
    """The structured output schema (PLAN.md §9)."""

    message: str
    trades: list[RequestedTrade] | None = None
    watchlist_changes: list[RequestedWatchlistChange] | None = None


class TradeAction(RequestedTrade):
    status: Status = "pending"
    price: float | None = None
    error: str | None = None


class WatchlistAction(RequestedWatchlistChange):
    status: Status = "pending"
    error: str | None = None


class Actions(BaseModel):
    trades: list[TradeAction] = []
    watchlist_changes: list[WatchlistAction] = []


class ChatReply(Actions):
    message: str


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    actions: Actions | None
    created_at: str
