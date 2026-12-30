# Backend — Developer Guide

## Project Setup

```bash
cd backend
uv sync --extra dev   # Install all dependencies including test/lint tools
```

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
