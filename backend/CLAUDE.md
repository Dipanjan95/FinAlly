# Backend — Developer Guide

## Project Setup

```bash
cd backend
uv sync --extra dev   # Install all dependencies including test/lint tools
```

## Running the App

```bash
uv run uvicorn app.main:app --port 8080 --timeout-graceful-shutdown 3
```

Use one worker only. API docs are at `/docs`. The database is `db/finally.db` in the project root unless `DB_PATH` is set. If `backend/static/` exists when the app starts, it is served as the frontend.

## App Structure

| Module | Contents |
|---|---|
| `app/main.py` | `create_app()`, startup and shutdown, error handlers |
| `app/context.py` | `AppContext` (`conn`, `cache`, `source`). Routes take a `ctx: Context` parameter |
| `app/errors.py` | `ApiError(status_code, message)`, returned to the client as `{detail: message}` |
| `app/db/` | Schema, seed data, `connect()`, `transaction()`, `iso()`, `last_prices` |
| `app/watchlist/` | `add_ticker()`, `remove_ticker()`, `list_watchlist()` and routes |
| `app/portfolio/` | `place_trade()`, `get_portfolio()`, snapshots, history and routes |
| `app/chat/` | `send_message()` and routes, the prompt, and the LLM call |
| `app/market/` | Prices (below) |

### Rules

- **Routes are `async def`** and run on the event loop. The database connection and price source are not thread-safe.
- **Never `await` inside `with transaction(conn)`.** That is what stops overlapping trades from spending the same cash.
- **Trades go through `place_trade(ctx, trade_id, order)`**, from the API and from chat. It applies every rule in `PLAN.md` §8, and repeating a `trade_id` never trades twice. To save something in the same transaction as the trade, pass `on_filled`.
- **Call `ctx.refresh_tracking()`** after changing the watchlist or positions outside these functions.
- **Write times with `iso()`**, so that they sort correctly as text.

## Chat

`send_message()` saves the LLM's reply with every action `pending`, then runs the watchlist changes, then the trades. Each result is saved in the same transaction as its effect, so sending the same `request_id` again carries on from where it stopped.

- `LLM_MOCK=true` gives fixed replies without an API key. Tests never call the real LLM: a fixture removes the key.
- Every LLM failure becomes a normal reply with no actions (`app/chat/llm.py`).
- **If you change the prompt, try it with the real model.** The current portfolio must come after the conversation history. Placed before it, the model counted earlier trades twice.

## Tests

In tests, use the `ctx` fixture for services and `client` for the API (`tests/conftest.py`). Both use a temporary database and fixed prices of $100.

## Market Data API

The market data subsystem lives in `app/market/`. Use these imports:

```python
from app.market import PriceCache, PriceUpdate, MarketDataSource, create_market_data_source
from app.market import create_stream_router, normalize_ticker, sync_tracked_tickers
```

The full design, including how the rest of the app should use this package, is in `planning/MARKET_DATA_DESIGN.md`.

### Core Types

- **`PriceUpdate`** — Immutable dataclass: `ticker`, `price`, `previous_price`, `reference_price` (baseline for daily change %), `timestamp`, plus properties `change`, `change_percent`, `direction` ("up"/"down"/"flat", all compared with the previous update), and `to_dict()` for JSON serialization.

- **`PriceCache`** — Thread-safe in-memory store. Key methods:
  - `update(ticker, price, timestamp=None, reference_price=None) -> PriceUpdate`
  - `get(ticker) -> PriceUpdate | None`
  - `get_price(ticker) -> float | None`
  - `get_all() -> dict[str, PriceUpdate]`
  - `remove(ticker)`
  - `mark_feed_success()` — called by the sources after each step or successful poll
  - `is_feed_fresh(max_age=60.0) -> bool` — check this before filling a trade
  - `version` property — monotonic counter, increments on every update, feed success and removal (for SSE change detection)

- **`MarketDataSource`** — Abstract interface implemented by `SimulatorDataSource` and `MassiveDataSource`. Lifecycle: `start(tickers, start_prices=None)` -> `add_ticker(ticker, start_price=None)` / `remove_ticker(ticker)` -> `stop()`. Only the simulator uses starting prices. Call every method from the event loop thread.

- **`create_market_data_source(cache)`** — Factory. Returns `MassiveDataSource` if `MASSIVE_API_KEY` is set, otherwise `SimulatorDataSource`.

- **`normalize_ticker(raw)`** — Trims, uppercases and checks a ticker, or raises `ValueError`. Use it at the API boundary for manual and AI requests.

- **`sync_tracked_tickers(source, wanted, last_prices)`** — Makes the source track exactly `wanted` (watchlist plus open positions). Call it after every commit that changes either table.

### SSE Streaming

```python
from app.market import create_stream_router

router = create_stream_router(price_cache)  # Returns FastAPI APIRouter
# Endpoint: GET /api/stream/prices (text/event-stream)
```

Each event is a full snapshot, and `{}` is valid. Run uvicorn with `--timeout-graceful-shutdown 3`, or it will not stop while a browser tab holds the stream open.

### Seed Data

Default tickers: AAPL, GOOGL, MSFT, AMZN, TSLA, NVDA, META, JPM, V, NFLX. Seed prices and per-ticker volatility/drift params are in `app/market/seed_prices.py`.

## Running Tests

```bash
uv run --extra dev pytest -v              # All tests
uv run --extra dev pytest --cov=app       # With coverage
uv run --extra dev ruff check app/ tests/ # Lint
```

## Demo

```bash
uv run market_data_demo.py   # Live terminal dashboard with simulated prices
```
