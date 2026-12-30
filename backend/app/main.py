"""The FastAPI application.

Run with:  uv run uvicorn app.main:app --port 8080 --timeout-graceful-shutdown 3
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app import chat, portfolio, watchlist
from app.context import AppContext, starting_prices, tracked_tickers
from app.db import connect, database_path, initialize
from app.db.database import PROJECT_ROOT
from app.errors import ApiError
from app.market import PriceCache, create_market_data_source, create_stream_router

STATIC_DIR = Path(__file__).resolve().parents[1] / "static"  # The built frontend


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    load_dotenv(PROJECT_ROOT / ".env")  # Optional file; real environment variables win

    # The database comes first: the price source needs its tickers and saved prices
    conn = connect(database_path())
    initialize(conn)
    cache = app.state.price_cache
    source = create_market_data_source(cache)
    await source.start(sorted(tracked_tickers(conn)), starting_prices(conn))

    context = AppContext(conn=conn, cache=cache, source=source)
    app.state.context = context
    recorder = asyncio.create_task(portfolio.record_snapshots(context), name="snapshots")
    yield
    recorder.cancel()
    with suppress(asyncio.CancelledError):
        await recorder
    await source.stop()
    conn.close()


async def handle_api_error(_: Request, error: ApiError) -> JSONResponse:
    return JSONResponse({"detail": error.message}, status_code=error.status_code)


async def handle_invalid_request(_: Request, error: RequestValidationError) -> JSONResponse:
    """Turn FastAPI's list of problems into one readable sentence."""
    problems = [f"{e['loc'][-1]}: {e['msg']}" for e in error.errors()]
    return JSONResponse({"detail": "; ".join(problems)}, status_code=422)


def create_app() -> FastAPI:
    app = FastAPI(title="FinAlly", lifespan=lifespan)
    app.state.price_cache = PriceCache()
    app.add_exception_handler(ApiError, handle_api_error)
    app.add_exception_handler(RequestValidationError, handle_invalid_request)

    app.include_router(create_stream_router(app.state.price_cache))
    app.include_router(portfolio.router)
    app.include_router(watchlist.router)
    app.include_router(chat.router)

    @app.get("/api/health", tags=["system"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    if STATIC_DIR.is_dir():
        app.mount("/", StaticFiles(directory=STATIC_DIR, html=True))  # Last: it matches everything
    return app


app = create_app()
