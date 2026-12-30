"""Portfolio endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from app.context import Context

from .trading import Order, Trade, place_trade
from .valuation import Portfolio, Snapshot, get_history, get_portfolio

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])


class TradeRequest(Order):
    request_id: UUID


class TradeResponse(BaseModel):
    trade: Trade
    portfolio: Portfolio


@router.get("")
async def portfolio(ctx: Context) -> Portfolio:
    return get_portfolio(ctx.conn, ctx.cache)


@router.post("/trade")
async def trade(request: TradeRequest, ctx: Context) -> TradeResponse:
    order = Order(ticker=request.ticker, side=request.side, quantity=request.quantity)
    result = await place_trade(ctx, str(request.request_id), order)
    return TradeResponse(trade=result, portfolio=get_portfolio(ctx.conn, ctx.cache))


@router.get("/history")
async def history(ctx: Context) -> list[Snapshot]:
    return get_history(ctx.conn)
