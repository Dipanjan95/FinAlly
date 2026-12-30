# FinAlly Backend

FastAPI backend for the FinAlly AI Trading Workstation.

## Structure

- `app/` - Application code
  - `main.py` - FastAPI app, startup and shutdown
  - `context.py` - Database, price cache and price source for request handlers
  - `errors.py` - Errors shown to the user
  - `db/` - SQLite schema, seed data and transactions
  - `watchlist/` - Watchlist API
  - `portfolio/` - Portfolio, trading and history API
  - `chat/` - AI chat API, prompt and LLM call
  - `market/` - Market data subsystem
    - `models.py` - PriceUpdate dataclass
    - `cache.py` - Thread-safe price cache
    - `interface.py` - MarketDataSource abstract interface
    - `simulator.py` - GBM-based market simulator
    - `massive_client.py` - Massive/Polygon.io API client
    - `factory.py` - Data source factory
    - `tickers.py` - Ticker validation and tracked ticker syncing
    - `stream.py` - SSE streaming endpoint
    - `seed_prices.py` - Default ticker prices and parameters

- `tests/` - Unit and integration tests
  - One directory per part of `app/`

## Running

```bash
uv run uvicorn app.main:app --port 8080 --timeout-graceful-shutdown 3
```

## Running Tests

```bash
# Install dependencies
uv sync --dev

# Run all tests
uv run pytest

# Run with coverage
uv run pytest --cov=app --cov-report=html

# Run specific test file
uv run pytest tests/market/test_simulator.py

# Run with verbose output
uv run pytest -v
```

## Environment Variables

- `DB_PATH` - Optional. SQLite file location, `db/finally.db` in the project root by default.
- `OPENROUTER_API_KEY` - Needed for AI chat only.
- `LLM_MOCK` - Optional. `true` gives fixed chat replies without calling the LLM.
- `MASSIVE_API_KEY` - Optional. If set, use real market data from Massive API. If not set, use the built-in simulator.

## Development

```bash
# Install dependencies
uv sync --dev

# Run linter
uv run ruff check .

# Format code
uv run ruff format .
```
