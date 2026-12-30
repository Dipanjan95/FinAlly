"""Watchlist endpoints."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from app.context import Context

from . import service
from .service import WatchlistEntry

router = APIRouter(prefix="/api/watchlist", tags=["watchlist"])


class AddTickerRequest(BaseModel):
    ticker: str


@router.get("")
async def get_watchlist(ctx: Context) -> list[WatchlistEntry]:
    return service.list_watchlist(ctx.conn)


@router.post("")
async def add_ticker(request: AddTickerRequest, ctx: Context) -> WatchlistEntry:
    return await service.add_ticker(ctx, request.ticker)


@router.delete("/{ticker}", status_code=204)
async def remove_ticker(ticker: str, ctx: Context) -> None:
    await service.remove_ticker(ctx, ticker)
