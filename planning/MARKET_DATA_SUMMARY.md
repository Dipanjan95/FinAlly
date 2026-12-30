# Market Data Backend — Summary

**Status:** Complete and tested, including the changes in `PLAN.md` §6. Not yet run against the live Massive API, which needs a paid key.

The full design is in `planning/MARKET_DATA_DESIGN.md`.

## What Was Built

A complete market data subsystem in `backend/app/market/` (10 modules) providing live price simulation and real market data via a unified interface.

### Architecture

```
MarketDataSource (ABC)
├── SimulatorDataSource  →  GBM simulator (default, no API key needed)
└── MassiveDataSource    →  Polygon.io REST poller (when MASSIVE_API_KEY set)
        │
        ▼
   PriceCache (thread-safe, in-memory)
        │
        ├──→ SSE stream endpoint (/api/stream/prices)
        ├──→ Portfolio valuation
        └──→ Trade execution
```

### Modules

| File | Purpose |
|------|---------|
| `models.py` | `PriceUpdate` — immutable frozen dataclass (ticker, price, previous_price, reference_price, timestamp, change, direction) |
| `interface.py` | `MarketDataSource` — abstract base class defining `start/stop/add_ticker/remove_ticker/get_tickers` |
| `cache.py` | `PriceCache` — thread-safe price store with version counter for SSE change detection and the time the feed last succeeded |
| `seed_prices.py` | Realistic seed prices, per-ticker GBM params (drift/volatility), correlation groups |
| `simulator.py` | `GBMSimulator` (Geometric Brownian Motion with Cholesky-correlated moves) + `SimulatorDataSource` |
| `massive_client.py` | `MassiveDataSource` — REST polling client for Polygon.io via the `massive` package |
| `tickers.py` | `normalize_ticker()` for the API boundary, and `sync_tracked_tickers()` to track the watchlist plus open positions |
| `factory.py` | `create_market_data_source()` — selects simulator or Massive based on `MASSIVE_API_KEY` env var |
| `stream.py` | `create_stream_router()` — FastAPI SSE endpoint factory using version-based change detection |

### Key Design Decisions

- **Strategy pattern** — both data sources implement the same ABC; downstream code is source-agnostic
- **PriceCache as single point of truth** — producers write, consumers read; no direct coupling
- **GBM with correlated moves** — Cholesky decomposition of sector-based correlation matrix; tech stocks correlate at 0.6, finance at 0.5, cross-sector at 0.3
- **Random shock events** — 0.01% chance per tick per ticker (about one every 8 minutes across 10 tickers) of a 2-5% rise or the fall that reverses one, for visual drama
- **SSE over WebSockets** — simpler, one-way push, universal browser support

## Test Suite

**115 tests, all passing.** 8 test modules in `backend/tests/market/`. Overall coverage: 98%.

| Module | Tests | Coverage |
|--------|-------|----------|
| test_models.py | 11 | models.py: 100% |
| test_cache.py | 18 | cache.py: 100% |
| test_simulator.py | 23 | simulator.py: 99% |
| test_simulator_source.py | 13 | (integration tests) |
| test_factory.py | 7 | factory.py: 100% |
| test_massive.py | 24 | massive_client.py: 96%, including the real client against a local server |
| test_stream.py | 6 | stream.py: 97% |
| test_tickers.py | 13 | tickers.py: 100% |

## First Code Review

A review of the first version identified 7 issues. All were resolved:

1. **pyproject.toml build config** — added `[tool.hatch.build.targets.wheel] packages = ["app"]`
2. **Lazy imports removed** — `massive` is a core dependency; imports moved to top level
3. **SSE return type fixed** — `_generate_events` annotated as `AsyncGenerator[str, None]`
4. **Public `get_tickers()`** — added to `GBMSimulator` to avoid private attribute access
5. **Correlation constants cleaned up** — removed unused `DEFAULT_CORR`, consolidated into `CROSS_GROUP_CORR`
6. **Unused test imports removed** — `pytest`, `math`, `asyncio` cleaned from 4 test files
7. **Massive test mocks fixed** — `source._client` set in tests, patches target correct names

## Demo

A Rich terminal demo is available at `backend/market_data_demo.py`:

```bash
cd backend
uv run market_data_demo.py
```

Displays a live-updating dashboard with all 10 tickers, sparklines, color-coded direction arrows, and an event log for notable price moves. Runs 60 seconds or until Ctrl+C.

## Usage for Downstream Code

```python
from app.market import PriceCache, create_market_data_source, sync_tracked_tickers

# Startup
cache = PriceCache()
source = create_market_data_source(cache)  # Reads MASSIVE_API_KEY
await source.start(["AAPL", "GOOGL", "MSFT", ...], start_prices={"AAPL": 191.20})

# Read prices
update = cache.get("AAPL")          # PriceUpdate or None
price = cache.get_price("AAPL")     # float or None
all_prices = cache.get_all()        # dict[str, PriceUpdate]

can_trade = cache.is_feed_fresh()   # False after 60 seconds without a feed success

# After any watchlist or position change
await sync_tracked_tickers(source, wanted={"AAPL", "TSLA"}, last_prices={"TSLA": 248.10})

# Shutdown
await source.stop()
```
