# Market Data Backend: Detailed Design

How to build the market data backend described in `PLAN.md` §6: one interface, two sources (simulator and Massive API), a shared price cache, and the SSE stream.

**Status.** Implemented in `backend/app/market/` (build step 2 in `PLAN.md` §13). §7 is implemented in `backend/app/main.py`, `context.py`, `db/` and `portfolio/`. This document replaces `planning/archive/MARKET_DATA_DESIGN.md`. "Changed", "new" and "current code" below compare with the version before this design. If this document and `PLAN.md` disagree, `PLAN.md` wins.

**How far the code here has been checked.** Every file in §§3-6 is shown complete. All 115 tests pass at 98% coverage, the real `massive` 2.2.0 client was run against a local HTTP server, and the stream was read through a real uvicorn process. Nothing has been run against the live Massive API, because that needs a paid key. The code in §7 is the original outline. The implementation differs in names and small details, so read it there.

## Contents

1. [What changes and why](#1-what-changes-and-why)
2. [Architecture](#2-architecture)
3. [Unified API](#3-unified-api)
4. [Simulator](#4-simulator)
5. [Massive API](#5-massive-api)
6. [SSE streaming](#6-sse-streaming)
7. [Using market data from the rest of the app](#7-using-market-data-from-the-rest-of-the-app)
8. [Behavior when things go wrong](#8-behavior-when-things-go-wrong)
9. [Tests](#9-tests)
10. [Settings and build order](#10-settings-and-build-order)
11. [Open question](#11-open-question)

---

## 1. What changes and why

### Already listed in PLAN.md §6

| Change | Where |
|---|---|
| Accept starting prices in `start()` and `add_ticker()` | `interface.py`, `simulator.py`, `massive_client.py` |
| Add `reference_price` | `models.py`, `cache.py`, and so the SSE payload |
| Record when the feed last succeeded; bump the version on every successful update and on removal | `cache.py`, both sources |
| Send `{}` when nothing is tracked | `stream.py` |
| Read the last trade from `sip_timestamp` (nanoseconds) | `massive_client.py` |
| Fall back to the minute bar, then the day bar | `massive_client.py` |
| Build Massive test data with `TickerSnapshot.from_dict()` | `test_massive.py` |

### Found while writing this design

These are not in `PLAN.md`. The first two stop real market data from working even after the timestamp fix.

| Problem | Evidence | Fix |
|---|---|---|
| **The Massive request goes to the wrong URL.** `SnapshotMarketType` is a plain `Enum`, and the client puts it straight into an f-string | The current code, run against a local server, requested `/v2/snapshot/locale/global/markets/SnapshotMarketType.STOCKS/tickers` | Pass `SnapshotMarketType.STOCKS.value` |
| **The Massive client never times out.** It builds a `Timeout` but does not pass it to urllib3 | With a 1 second timeout and a server that never answers, the call was still blocked after 5 seconds. With the fix it failed after 1 second | Set the timeout on the connection pool |
| A ticker removed while a poll is in flight comes back when the response arrives, and is then never removed | The response is written without checking what is still tracked | Skip tickers that are no longer tracked |
| Random events pull simulated prices down on a long-running app. A price could reach $0.00, and a saved 0 would stick after a restart | A 5% rise then a 5% fall ends 0.25% lower. At the original rate of about 170 events per ticker per day, the median price fell to about 0.45x after a week and 0.04x after 30 days | Make falls the exact reverse of rises, and add a floor of $0.01 |
| `create_stream_router()` adds its route to one shared module-level router, so a second app or test also serves the first one's cache | `stream.py` | Create the router inside the function |
| The server does not stop while a browser tab is open | uvicorn was still running 12 seconds after `SIGTERM`, and the shutdown code never ran. With a limit of 3 seconds it exited cleanly | `--timeout-graceful-shutdown 3` (§7) |

---

## 2. Architecture

```
 SimulatorDataSource ──┐                       ┌──► SSE stream      GET /api/stream/prices
   step every 0.5s     │                       │
                       ├──► PriceCache ────────┼──► Trade fills     price + is_feed_fresh()
 MassiveDataSource ────┘    latest prices,     │
   poll every 15s           feed health,       └──► Valuation       price, else last_prices
                            version
        ▲
        │ start / add_ticker / remove_ticker / stop
        │
 sync_tracked_tickers()  ◄── watchlist + open positions + last_prices (SQLite)
```

- Exactly one source runs, chosen at startup by `MASSIVE_API_KEY`.
- Sources write to the cache. Everything else reads from the cache and does not know which source is running.
- The market package never touches the database. Callers pass in the tickers and saved prices.

### Files

| File in `backend/app/market/` | Contents | Status |
|---|---|---|
| `models.py` | `PriceUpdate` | Changed |
| `cache.py` | `PriceCache` | Changed |
| `interface.py` | `MarketDataSource` | Changed |
| `tickers.py` | `normalize_ticker`, `sync_tracked_tickers` | **New** |
| `factory.py` | `create_market_data_source` | Unchanged |
| `seed_prices.py` | Seed prices, volatility, correlations | Unchanged |
| `simulator.py` | `GBMSimulator`, `SimulatorDataSource` | Changed |
| `massive_client.py` | `MassiveDataSource` and its parsing functions | Changed |
| `stream.py` | SSE endpoint | Changed |
| `__init__.py` | Public exports | Changed |

---

## 3. Unified API

### 3.1 `models.py`

`PriceUpdate` is the only type that leaves the market data layer. `reference_price` is required, so no code path can forget it.

```python
"""Data models for market data."""

from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class PriceUpdate:
    """Immutable snapshot of a single ticker's price at a point in time."""

    ticker: str
    price: float
    previous_price: float
    reference_price: float  # Baseline for daily change %
    timestamp: float = field(default_factory=time.time)  # Unix seconds

    @property
    def change(self) -> float:
        """Absolute price change from previous update."""
        return round(self.price - self.previous_price, 4)

    @property
    def change_percent(self) -> float:
        """Percentage change from previous update."""
        if self.previous_price == 0:
            return 0.0
        return round((self.price - self.previous_price) / self.previous_price * 100, 4)

    @property
    def direction(self) -> str:
        """'up', 'down', or 'flat'."""
        if self.price > self.previous_price:
            return "up"
        elif self.price < self.previous_price:
            return "down"
        return "flat"

    def to_dict(self) -> dict:
        """Serialize for JSON / SSE transmission."""
        return {
            "ticker": self.ticker,
            "price": self.price,
            "previous_price": self.previous_price,
            "reference_price": self.reference_price,
            "timestamp": self.timestamp,
            "change": self.change,
            "change_percent": self.change_percent,
            "direction": self.direction,
        }
```

`change`, `change_percent` and `direction` compare with the **previous update**. Daily change % is `(price - reference_price) / reference_price * 100`, calculated by whoever needs it.

### 3.2 `cache.py`

```python
"""Thread-safe in-memory price cache."""

from __future__ import annotations

import time
from threading import Lock

from .models import PriceUpdate

MAX_FEED_AGE = 60.0  # Seconds since the last feed success before trades are refused


class PriceCache:
    """Thread-safe in-memory cache of the latest price for each ticker.

    Writers: SimulatorDataSource or MassiveDataSource (one at a time).
    Readers: SSE streaming endpoint, portfolio valuation, trade execution.
    """

    def __init__(self) -> None:
        self._prices: dict[str, PriceUpdate] = {}
        self._lock = Lock()
        self._version: int = 0  # Bumped on every change that SSE clients should see
        self._last_success: float | None = None  # Unix seconds

    def update(
        self,
        ticker: str,
        price: float,
        timestamp: float | None = None,
        reference_price: float | None = None,
    ) -> PriceUpdate:
        """Record a new price for a ticker. Returns the created PriceUpdate.

        If reference_price is omitted, the ticker keeps the one it has. A ticker's
        first price becomes its reference price if none was ever given.
        """
        with self._lock:
            prev = self._prices.get(ticker)
            if reference_price is None:
                reference_price = prev.reference_price if prev else price

            update = PriceUpdate(
                ticker=ticker,
                price=round(price, 2),
                previous_price=prev.price if prev else round(price, 2),
                reference_price=round(reference_price, 2),
                timestamp=time.time() if timestamp is None else timestamp,
            )
            self._prices[ticker] = update
            self._version += 1
            return update

    def get(self, ticker: str) -> PriceUpdate | None:
        """Get the latest price for a single ticker, or None if unknown."""
        with self._lock:
            return self._prices.get(ticker)

    def get_all(self) -> dict[str, PriceUpdate]:
        """Snapshot of all current prices. Returns a shallow copy."""
        with self._lock:
            return dict(self._prices)

    def get_price(self, ticker: str) -> float | None:
        """Convenience: get just the price float, or None."""
        update = self.get(ticker)
        return update.price if update else None

    def remove(self, ticker: str) -> None:
        """Remove a ticker, and tell SSE clients if it had a price."""
        with self._lock:
            if self._prices.pop(ticker, None) is not None:
                self._version += 1

    def mark_feed_success(self) -> None:
        """Record a simulator step or successful poll, even if no price changed."""
        with self._lock:
            self._last_success = time.time()
            self._version += 1

    def is_feed_fresh(self, max_age: float = MAX_FEED_AGE) -> bool:
        """True if the feed succeeded within the last max_age seconds.

        This is about the feed, not the age of any price: 15-minute delayed data
        from a healthy feed is fresh.
        """
        with self._lock:
            return self._last_success is not None and time.time() - self._last_success <= max_age

    @property
    def version(self) -> int:
        """Current version counter. Useful for SSE change detection."""
        return self._version

    def __len__(self) -> int:
        with self._lock:
            return len(self._prices)

    def __contains__(self, ticker: str) -> bool:
        with self._lock:
            return ticker in self._prices
```

**Three separate ideas of time.** Mixing these up is the easiest mistake to make here:

| | Meaning | Used for |
|---|---|---|
| `PriceUpdate.timestamp` | When the market produced the price. Can be 15 minutes or a weekend old | Chart points, `price_as_of` |
| `is_feed_fresh()` | Whether our feed is working | Whether trades can fill |
| `version` | Whether SSE clients need a new event | SSE only |

**Reference price.** The simulator never passes one, so a ticker's first price in the session becomes its baseline and stays. Massive passes the previous close on each poll. If a snapshot has no previous close, the ticker keeps the one it has.

**Consistent events.** Sources write a whole step or poll without an `await` in between, and the SSE generator runs on the same event loop, so an event never contains half of an update.

### 3.3 `interface.py`

```python
"""Abstract interface for market data sources."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping


class MarketDataSource(ABC):
    """Contract for market data providers.

    Implementations push price updates into a shared PriceCache on their own
    schedule. Downstream code never calls the data source directly for prices —
    it reads from the cache.

    Tickers must already be normalized (see normalize_ticker). Call every method
    from the event loop thread.

    Lifecycle:
        source = create_market_data_source(cache)
        await source.start(["AAPL", "GOOGL", ...], start_prices={"AAPL": 191.20})
        # ... app runs ...
        await source.add_ticker("TSLA", start_price=248.10)
        await source.remove_ticker("GOOGL")
        # ... app shutting down ...
        await source.stop()
    """

    @abstractmethod
    async def start(
        self, tickers: list[str], start_prices: Mapping[str, float] | None = None
    ) -> None:
        """Begin producing price updates for the given tickers.

        start_prices holds last saved prices. Only the simulator uses them, to
        resume where it left off. A source of real prices ignores them.

        Starts a background task that periodically writes to the PriceCache.
        Must be called exactly once. Calling start() twice is undefined behavior.
        """

    @abstractmethod
    async def stop(self) -> None:
        """Stop the background task and release resources.

        Safe to call multiple times. After stop(), the source will not write
        to the cache again.
        """

    @abstractmethod
    async def add_ticker(self, ticker: str, start_price: float | None = None) -> None:
        """Add a ticker to the active set. No-op if already present.

        start_price has the same meaning as start_prices in start().
        The next update cycle will include this ticker.
        """

    @abstractmethod
    async def remove_ticker(self, ticker: str) -> None:
        """Remove a ticker from the active set. No-op if not present.

        Also removes the ticker from the PriceCache.
        """

    @abstractmethod
    def get_tickers(self) -> list[str]:
        """Return the current list of actively tracked tickers."""
```

### 3.4 `tickers.py`

`normalize_ticker` runs at the API boundary for manual and AI requests, so sources can assume clean input. The pattern also blocks commas, which would otherwise turn one Massive ticker into several.

`sync_tracked_tickers` applies the tracking rule from `PLAN.md` §6 in one place. Callers say what should be tracked, not what to add or remove, so the "still held" and "still on the watchlist" cases need no special handling.

```python
"""Ticker validation, and keeping the data source in step with the database."""

from __future__ import annotations

import re
from collections.abc import Mapping

from .interface import MarketDataSource

# 1-5 letters with an optional share class or unit suffix: AAPL, V, BRK.B, ABC.WS
TICKER_PATTERN = re.compile(r"[A-Z]{1,5}(\.[A-Z]{1,2})?")


def normalize_ticker(raw: str) -> str:
    """Trim, uppercase and check a ticker. Raises ValueError if it is not valid."""
    ticker = raw.strip().upper()
    if not TICKER_PATTERN.fullmatch(ticker):
        raise ValueError(f"'{raw}' is not a valid ticker symbol.")
    return ticker


async def sync_tracked_tickers(
    source: MarketDataSource, wanted: set[str], last_prices: Mapping[str, float]
) -> None:
    """Make the source track exactly `wanted`: watchlist plus open positions.

    Safe to call repeatedly. Call it after every commit that changes either table.
    """
    tracked = set(source.get_tickers())
    for ticker in sorted(wanted - tracked):
        await source.add_ticker(ticker, last_prices.get(ticker))
    for ticker in sorted(tracked - wanted):
        await source.remove_ticker(ticker)
```

### 3.5 `factory.py` (unchanged)

```python
"""Factory for creating market data sources."""

from __future__ import annotations

import logging
import os

from .cache import PriceCache
from .interface import MarketDataSource
from .massive_client import MassiveDataSource
from .simulator import SimulatorDataSource

logger = logging.getLogger(__name__)


def create_market_data_source(price_cache: PriceCache) -> MarketDataSource:
    """Create the appropriate market data source based on environment variables.

    - MASSIVE_API_KEY set and non-empty → MassiveDataSource (real market data)
    - Otherwise → SimulatorDataSource (GBM simulation)

    Returns an unstarted source. Caller must await source.start(tickers).
    """
    api_key = os.environ.get("MASSIVE_API_KEY", "").strip()

    if api_key:
        logger.info("Market data source: Massive API (real data)")
        return MassiveDataSource(api_key=api_key, price_cache=price_cache)
    else:
        logger.info("Market data source: GBM Simulator")
        return SimulatorDataSource(price_cache=price_cache)
```

### 3.6 `__init__.py`

```python
"""Market data subsystem for FinAlly.

Public API:
    PriceUpdate         - Immutable price snapshot dataclass
    PriceCache          - Thread-safe in-memory price store
    MarketDataSource    - Abstract interface for data providers
    create_market_data_source - Factory that selects simulator or Massive
    create_stream_router - FastAPI router factory for SSE endpoint
    normalize_ticker    - Validates tickers at the API boundary
    sync_tracked_tickers - Makes a source track the watchlist plus open positions
"""

from .cache import PriceCache
from .factory import create_market_data_source
from .interface import MarketDataSource
from .models import PriceUpdate
from .stream import create_stream_router
from .tickers import normalize_ticker, sync_tracked_tickers

__all__ = [
    "PriceUpdate",
    "PriceCache",
    "MarketDataSource",
    "create_market_data_source",
    "create_stream_router",
    "normalize_ticker",
    "sync_tracked_tickers",
]
```

---

## 4. Simulator

### 4.1 The model

Prices follow geometric Brownian motion:

```
S(t+dt) = S(t) * exp((mu - sigma²/2) * dt + sigma * sqrt(dt) * Z)
```

- `dt` is 0.5 seconds as a fraction of a trading year: `0.5 / (252 * 6.5 * 3600)`, about 8.5e-8.
- `Z` is a standard normal draw, correlated between tickers. If `C` is the correlation matrix and `L = cholesky(C)`, then `L @ z` turns independent draws `z` into correlated ones.
- One step moves AAPL ($190, sigma 0.22) by about 1 cent, so some steps leave the rounded price unchanged. This is why an event is sent after every step, not only after a price change.
- Each ticker also has a 0.01% chance per step of a sudden move: a 2-5% rise, or the fall that exactly reverses one (1.96-4.76%). With 10 tickers that is about one every 8 minutes. Equal and opposite moves cancel out, so events don't pull the median price up or down, though each price still wanders. The chance is this low because the app can run for days and prices carry over restarts: at 0.1%, 1 in 10 prices ended a week below 0.12x or above 7.7x its start. For a livelier short demo, pass a higher `event_probability`, as `market_data_demo.py` does.

A ticker starts from, in order: its saved price in `last_prices`, its seed price, or a random price from $50 to $300.

### 4.2 `seed_prices.py` (unchanged)

```python
"""Seed prices and per-ticker parameters for the market simulator."""

# Realistic starting prices for the default watchlist (as of project creation)
SEED_PRICES: dict[str, float] = {
    "AAPL": 190.00,
    "GOOGL": 175.00,
    "MSFT": 420.00,
    "AMZN": 185.00,
    "TSLA": 250.00,
    "NVDA": 800.00,
    "META": 500.00,
    "JPM": 195.00,
    "V": 280.00,
    "NFLX": 600.00,
}

# Per-ticker GBM parameters
# sigma: annualized volatility (higher = more price movement)
# mu: annualized drift / expected return
TICKER_PARAMS: dict[str, dict[str, float]] = {
    "AAPL": {"sigma": 0.22, "mu": 0.05},
    "GOOGL": {"sigma": 0.25, "mu": 0.05},
    "MSFT": {"sigma": 0.20, "mu": 0.05},
    "AMZN": {"sigma": 0.28, "mu": 0.05},
    "TSLA": {"sigma": 0.50, "mu": 0.03},  # High volatility
    "NVDA": {"sigma": 0.40, "mu": 0.08},  # High volatility, strong drift
    "META": {"sigma": 0.30, "mu": 0.05},
    "JPM": {"sigma": 0.18, "mu": 0.04},  # Low volatility (bank)
    "V": {"sigma": 0.17, "mu": 0.04},  # Low volatility (payments)
    "NFLX": {"sigma": 0.35, "mu": 0.05},
}

# Default parameters for tickers not in the list above (dynamically added)
DEFAULT_PARAMS: dict[str, float] = {"sigma": 0.25, "mu": 0.05}

# Correlation groups for the simulator's Cholesky decomposition
# Tickers in the same group have higher intra-group correlation
CORRELATION_GROUPS: dict[str, set[str]] = {
    "tech": {"AAPL", "GOOGL", "MSFT", "AMZN", "META", "NVDA", "NFLX"},
    "finance": {"JPM", "V"},
}

# Correlation coefficients
INTRA_TECH_CORR = 0.6  # Tech stocks move together
INTRA_FINANCE_CORR = 0.5  # Finance stocks move together
CROSS_GROUP_CORR = 0.3  # Between sectors / unknown tickers
TSLA_CORR = 0.3  # TSLA does its own thing
```

### 4.3 `simulator.py`

`GBMSimulator` is plain synchronous maths with no knowledge of the cache, so it can be tested without an event loop. `SimulatorDataSource` runs it and writes to the cache.

```python
"""GBM-based market simulator."""

from __future__ import annotations

import asyncio
import logging
import math
import random
from collections.abc import Mapping

import numpy as np

from .cache import PriceCache
from .interface import MarketDataSource
from .seed_prices import (
    CORRELATION_GROUPS,
    CROSS_GROUP_CORR,
    DEFAULT_PARAMS,
    INTRA_FINANCE_CORR,
    INTRA_TECH_CORR,
    SEED_PRICES,
    TICKER_PARAMS,
    TSLA_CORR,
)

logger = logging.getLogger(__name__)

MIN_PRICE = 0.01  # Prices wander over weeks of running; never let one reach zero


class GBMSimulator:
    """Geometric Brownian Motion simulator for correlated stock prices.

    Math:
        S(t+dt) = S(t) * exp((mu - sigma^2/2) * dt + sigma * sqrt(dt) * Z)

    Where:
        S(t)   = current price
        mu     = annualized drift (expected return)
        sigma  = annualized volatility
        dt     = time step as fraction of a trading year
        Z      = correlated standard normal random variable

    The tiny dt (~8.5e-8 for 500ms ticks over 252 trading days * 6.5h/day)
    produces sub-cent moves per tick that accumulate naturally over time.
    """

    # 500ms expressed as a fraction of a trading year
    # 252 trading days * 6.5 hours/day * 3600 seconds/hour = 5,896,800 seconds
    TRADING_SECONDS_PER_YEAR = 252 * 6.5 * 3600  # 5,896,800
    DEFAULT_DT = 0.5 / TRADING_SECONDS_PER_YEAR  # ~8.48e-8

    def __init__(
        self,
        tickers: list[str],
        dt: float = DEFAULT_DT,
        event_probability: float = 0.0001,
        start_prices: Mapping[str, float] | None = None,
    ) -> None:
        self._dt = dt
        self._event_prob = event_probability

        # Per-ticker state
        self._tickers: list[str] = []
        self._prices: dict[str, float] = {}
        self._params: dict[str, dict[str, float]] = {}

        # Cholesky decomposition of the correlation matrix (for correlated moves)
        self._cholesky: np.ndarray | None = None

        # Initialize all starting tickers
        start_prices = start_prices or {}
        for ticker in tickers:
            self._add_ticker_internal(ticker, start_prices.get(ticker))
        self._rebuild_cholesky()

    # --- Public API ---

    def step(self) -> dict[str, float]:
        """Advance all tickers by one time step. Returns {ticker: new_price}.

        This is the hot path — called every 500ms. Keep it fast.
        """
        n = len(self._tickers)
        if n == 0:
            return {}

        # Generate n independent standard normal draws
        z_independent = np.random.standard_normal(n)

        # Apply Cholesky to get correlated draws
        if self._cholesky is not None:
            z_correlated = self._cholesky @ z_independent
        else:
            z_correlated = z_independent

        result: dict[str, float] = {}
        for i, ticker in enumerate(self._tickers):
            params = self._params[ticker]
            mu = params["mu"]
            sigma = params["sigma"]

            # GBM: S(t+dt) = S(t) * exp((mu - 0.5*sigma^2)*dt + sigma*sqrt(dt)*Z)
            drift = (mu - 0.5 * sigma**2) * self._dt
            diffusion = sigma * math.sqrt(self._dt) * z_correlated[i]
            self._prices[ticker] *= math.exp(drift + diffusion)

            # Random event: 0.01% chance per tick per ticker
            # With 10 tickers at 2 ticks/sec, expect an event ~every 8 minutes
            if random.random() < self._event_prob:
                shock_magnitude = random.uniform(0.02, 0.05)
                shock_sign = random.choice([-1, 1])
                # A fall is the exact reverse of a rise (/1.05, not *0.95), so that
                # events don't pull prices down over time
                shock = (1 + shock_magnitude) ** shock_sign
                self._prices[ticker] *= shock
                logger.debug("Random event on %s: %+.1f%%", ticker, (shock - 1) * 100)

            self._prices[ticker] = max(self._prices[ticker], MIN_PRICE)
            result[ticker] = round(self._prices[ticker], 2)

        return result

    def add_ticker(self, ticker: str, start_price: float | None = None) -> None:
        """Add a ticker to the simulation. Rebuilds the correlation matrix."""
        if ticker in self._prices:
            return
        self._add_ticker_internal(ticker, start_price)
        self._rebuild_cholesky()

    def remove_ticker(self, ticker: str) -> None:
        """Remove a ticker from the simulation. Rebuilds the correlation matrix."""
        if ticker not in self._prices:
            return
        self._tickers.remove(ticker)
        del self._prices[ticker]
        del self._params[ticker]
        self._rebuild_cholesky()

    def get_price(self, ticker: str) -> float | None:
        """Current price for a ticker, or None if not tracked."""
        return self._prices.get(ticker)

    def get_tickers(self) -> list[str]:
        """Return the list of currently tracked tickers."""
        return list(self._tickers)

    # --- Internals ---

    def _add_ticker_internal(self, ticker: str, start_price: float | None) -> None:
        """Add a ticker without rebuilding Cholesky (for batch initialization).

        Starts from start_price if given, else the seed price, else a random price.
        """
        if ticker in self._prices:
            return
        if start_price is None:
            start_price = SEED_PRICES.get(ticker, random.uniform(50.0, 300.0))
        self._tickers.append(ticker)
        self._prices[ticker] = start_price
        self._params[ticker] = TICKER_PARAMS.get(ticker, dict(DEFAULT_PARAMS))

    def _rebuild_cholesky(self) -> None:
        """Rebuild the Cholesky decomposition of the ticker correlation matrix.

        Called whenever tickers are added or removed. O(n^2) but n < 50.
        """
        n = len(self._tickers)
        if n <= 1:
            self._cholesky = None
            return

        # Build the correlation matrix
        corr = np.eye(n)
        for i in range(n):
            for j in range(i + 1, n):
                rho = self._pairwise_correlation(self._tickers[i], self._tickers[j])
                corr[i, j] = rho
                corr[j, i] = rho

        self._cholesky = np.linalg.cholesky(corr)

    @staticmethod
    def _pairwise_correlation(t1: str, t2: str) -> float:
        """Determine correlation between two tickers based on sector grouping.

        Correlation structure:
          - Same tech sector:   0.6
          - Same finance sector: 0.5
          - TSLA with anything: 0.3 (it does its own thing)
          - Cross-sector:       0.3
          - Unknown tickers:    0.3
        """
        tech = CORRELATION_GROUPS["tech"]
        finance = CORRELATION_GROUPS["finance"]

        # TSLA is in tech set but behaves independently
        if t1 == "TSLA" or t2 == "TSLA":
            return TSLA_CORR

        if t1 in tech and t2 in tech:
            return INTRA_TECH_CORR
        if t1 in finance and t2 in finance:
            return INTRA_FINANCE_CORR

        return CROSS_GROUP_CORR


class SimulatorDataSource(MarketDataSource):
    """MarketDataSource backed by the GBM simulator.

    Runs a background asyncio task that calls GBMSimulator.step() every
    `update_interval` seconds and writes results to the PriceCache.
    """

    def __init__(
        self,
        price_cache: PriceCache,
        update_interval: float = 0.5,
        event_probability: float = 0.0001,
    ) -> None:
        self._cache = price_cache
        self._interval = update_interval
        self._event_prob = event_probability
        self._sim: GBMSimulator | None = None
        self._task: asyncio.Task | None = None

    async def start(
        self, tickers: list[str], start_prices: Mapping[str, float] | None = None
    ) -> None:
        self._sim = GBMSimulator(
            tickers=tickers,
            event_probability=self._event_prob,
            start_prices=start_prices,
        )
        # Seed the cache with initial prices so SSE has data immediately. The
        # first price also becomes the reference price for daily change %.
        for ticker in self._sim.get_tickers():
            self._cache.update(ticker=ticker, price=self._sim.get_price(ticker))
        self._cache.mark_feed_success()
        self._task = asyncio.create_task(self._run_loop(), name="simulator-loop")
        logger.info("Simulator started with %d tickers", len(tickers))

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        logger.info("Simulator stopped")

    async def add_ticker(self, ticker: str, start_price: float | None = None) -> None:
        if self._sim is None or ticker in self._sim.get_tickers():
            return
        self._sim.add_ticker(ticker, start_price)
        # Seed cache immediately so the ticker has a price right away
        self._cache.update(ticker=ticker, price=self._sim.get_price(ticker))
        logger.info("Simulator: added ticker %s", ticker)

    async def remove_ticker(self, ticker: str) -> None:
        if self._sim:
            self._sim.remove_ticker(ticker)
        self._cache.remove(ticker)
        logger.info("Simulator: removed ticker %s", ticker)

    def get_tickers(self) -> list[str]:
        return self._sim.get_tickers() if self._sim else []

    async def _run_loop(self) -> None:
        """Core loop: step the simulation, write to cache, sleep."""
        while True:
            try:
                if self._sim:
                    prices = self._sim.step()
                    for ticker, price in prices.items():
                        self._cache.update(ticker=ticker, price=price)
                    self._cache.mark_feed_success()
            except Exception:
                logger.exception("Simulator step failed")
            await asyncio.sleep(self._interval)
```

A step that raises is logged and does not call `mark_feed_success()`. One bad step is harmless, but if every step fails, trades stop after 60 seconds, as they do with a failing Massive feed.

---

## 5. Massive API

### 5.1 The request

One call returns every tracked ticker:

```
GET https://api.massive.com/v2/snapshot/locale/us/markets/stocks/tickers?tickers=AAPL,BRK.B
Authorization: Bearer <MASSIVE_API_KEY>
```

- Needs Stocks Starter or higher. Stocks Basic (free) does not include this endpoint.
- Starter and Developer data is 15 minutes delayed. Advanced is real-time.
- `tickers` is case-sensitive. **An empty value returns the whole market**, so the poller makes no request when nothing is tracked.
- `lastTrade` is only present if the plan includes trades.
- Massive clears snapshots every day and refills them as exchanges report. The [endpoint docs](https://massive.com/docs/rest/stocks/snapshots/full-market-snapshot) give 9:00 PM ET since 2026-12-06; the client's docstring still says midnight. The code does not depend on the time.

### 5.2 The response

One entry of the `tickers` array, with values made up for this example. The API uses short keys, and the client's `TickerSnapshot.from_dict()` renames them:

```json
{
  "ticker": "AAPL",
  "lastTrade": {"p": 190.50, "t": 1767100800000000000, "s": 100, "x": 4},
  "min":       {"c": 190.40, "t": 1767100740000, "o": 190.35, "h": 190.45, "l": 190.30, "v": 5200},
  "day":       {"c": 190.30, "o": 189.10, "h": 191.00, "l": 188.70, "v": 41000000},
  "prevDay":   {"c": 188.00, "o": 187.20, "h": 188.90, "l": 186.80, "v": 52000000},
  "updated":   1767100801000000000
}
```

| Use | JSON | Python | Unit | Result |
|---|---|---|---|---|
| 1st choice of price | `lastTrade.p` | `last_trade.price` | | 190.50 |
| its time | `lastTrade.t` | `last_trade.sip_timestamp` | nanoseconds | 13:20:00 UTC |
| 2nd choice of price | `min.c` | `min.close` | | 190.40 |
| its time | `min.t` | `min.timestamp` | milliseconds | 13:19:00 UTC |
| 3rd choice of price | `day.c` | `day.close` | | 190.30 |
| its time | `updated` | `updated` | nanoseconds | 13:20:01 UTC |
| Reference price | `prevDay.c` | `prev_day.close` | | 188.00 |

The docs do not state the time units. They come from the size of the numbers in Massive's own sample response, and match `PLAN.md` §6. Check them on the first run with a real key (§10).

### 5.3 `massive_client.py`

```python
"""Massive (Polygon.io) API client for real market data."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping

from massive import RESTClient
from massive.exceptions import BadResponse
from massive.rest.models import SnapshotMarketType, TickerSnapshot
from urllib3.exceptions import HTTPError

from .cache import PriceCache
from .interface import MarketDataSource

logger = logging.getLogger(__name__)

NANOS_PER_SECOND = 1_000_000_000
MILLIS_PER_SECOND = 1_000


def create_client(api_key: str) -> RESTClient:
    """Create a Massive client whose requests really do time out.

    retries=0 because the poll loop is the retry.
    """
    client = RESTClient(api_key=api_key, connect_timeout=5.0, read_timeout=10.0, retries=0)
    # massive 2.2.0 builds client.timeout but never passes it to urllib3, so a
    # stalled connection would hang the poller forever.
    client.client.connection_pool_kw["timeout"] = client.timeout
    return client


def _is_price(value: float | None) -> bool:
    """True for a price that is still above zero once rounded to cents."""
    return value is not None and round(value, 2) > 0


def extract_quote(snap: TickerSnapshot) -> tuple[float, float] | None:
    """Return (price, Unix seconds) from the best source in a snapshot, or None.

    Order: last trade, latest minute bar, day bar. Each has its own time unit.
    """
    sources = []
    if snap.last_trade:  # Developer plan and higher
        sources.append((snap.last_trade.price, snap.last_trade.sip_timestamp, NANOS_PER_SECOND))
    if snap.min:
        sources.append((snap.min.close, snap.min.timestamp, MILLIS_PER_SECOND))
    if snap.day:  # The day bar has no timestamp of its own
        sources.append((snap.day.close, snap.updated, NANOS_PER_SECOND))

    for price, timestamp, units_per_second in sources:
        if _is_price(price) and timestamp:
            return price, timestamp / units_per_second
    return None


def extract_reference_price(snap: TickerSnapshot) -> float | None:
    """Return the previous close, or None if the snapshot does not have one."""
    if snap.prev_day and _is_price(snap.prev_day.close):
        return snap.prev_day.close
    return None


class MassiveDataSource(MarketDataSource):
    """MarketDataSource backed by the Massive (Polygon.io) REST API.

    Polls GET /v2/snapshot/locale/us/markets/stocks/tickers for all tracked
    tickers in a single API call, then writes results to the PriceCache.

    Needs a Stocks Starter plan or higher: the free plan has no snapshots.
    """

    def __init__(
        self,
        api_key: str,
        price_cache: PriceCache,
        poll_interval: float = 15.0,
    ) -> None:
        self._api_key = api_key
        self._cache = price_cache
        self._interval = poll_interval
        self._tickers: list[str] = []
        self._task: asyncio.Task | None = None
        self._client: RESTClient | None = None

    async def start(
        self, tickers: list[str], start_prices: Mapping[str, float] | None = None
    ) -> None:
        # start_prices is ignored: saved prices must never look like live quotes.
        self._client = create_client(self._api_key)
        self._tickers = list(tickers)

        # Do an immediate first poll so the cache has data right away
        await self._poll_once()

        self._task = asyncio.create_task(self._poll_loop(), name="massive-poller")
        logger.info(
            "Massive poller started: %d tickers, %.1fs interval",
            len(tickers),
            self._interval,
        )

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        self._client = None
        logger.info("Massive poller stopped")

    async def add_ticker(self, ticker: str, start_price: float | None = None) -> None:
        # start_price is ignored, as in start()
        if ticker not in self._tickers:
            self._tickers.append(ticker)
            logger.info("Massive: added ticker %s (will appear on next poll)", ticker)

    async def remove_ticker(self, ticker: str) -> None:
        self._tickers = [t for t in self._tickers if t != ticker]
        self._cache.remove(ticker)
        logger.info("Massive: removed ticker %s", ticker)

    def get_tickers(self) -> list[str]:
        return list(self._tickers)

    # --- Internal ---

    async def _poll_loop(self) -> None:
        """Poll on interval. First poll already happened in start()."""
        while True:
            await asyncio.sleep(self._interval)
            await self._poll_once()

    async def _poll_once(self) -> None:
        """Execute one poll cycle: fetch snapshots, update cache.

        Never raises. A failed poll leaves the cache untouched, so the feed goes
        stale after MAX_FEED_AGE seconds of failures.
        """
        if self._client is None:
            return
        if not self._tickers:
            # An empty ticker list would ask Massive for the whole market
            self._cache.mark_feed_success()
            return

        try:
            # The Massive RESTClient is synchronous — run in a thread to
            # avoid blocking the event loop.
            snapshots = await asyncio.to_thread(self._fetch_snapshots, list(self._tickers))
            self._store(snapshots)
        except (BadResponse, HTTPError) as e:
            # Bad key, plan without snapshots, rate limit, timeout, network error
            logger.error("Massive poll failed: %s", e)
        except Exception:
            logger.exception("Massive poll failed unexpectedly")

    def _fetch_snapshots(self, tickers: list[str]) -> list[TickerSnapshot]:
        """Synchronous call to the Massive REST API. Runs in a thread."""
        return self._client.get_snapshot_all(
            # .value matters: the client puts this straight into the URL, and the
            # enum member itself would become "SnapshotMarketType.STOCKS"
            market_type=SnapshotMarketType.STOCKS.value,
            tickers=tickers,
        )

    def _store(self, snapshots: list[TickerSnapshot]) -> None:
        """Write one successful poll to the cache."""
        updated = 0
        for snap in snapshots:
            if snap.ticker not in self._tickers:
                continue  # Removed while the request was in flight
            quote = extract_quote(snap)
            if quote is None:
                continue  # Keeps its last cached price
            price, timestamp = quote
            self._cache.update(
                ticker=snap.ticker,
                price=price,
                timestamp=timestamp,
                reference_price=extract_reference_price(snap),
            )
            updated += 1
        self._cache.mark_feed_success()
        logger.debug("Massive poll: updated %d/%d tickers", updated, len(self._tickers))
```

### 5.4 Design notes

- **A source needs both a price and a timestamp.** If one has a price but no time, the next is tried. Inventing "now" would put a wrong point on the chart.
- **No `try/except` around each ticker.** The old code caught `AttributeError` for every ticker, which reduced a wrong field name to a warning. Missing data is now checked for explicitly, and an unexpected error fails the whole poll with a traceback.
- **`retries=0`.** By default the client retries a 429 up to three more times within about a second, which makes rate limiting worse. The next poll is the retry, and a couple can fail before the feed goes stale.
- **`start()` waits for the first poll**, so prices are ready when the page opens. If Massive does not respond, startup is delayed by 15 seconds at most, not blocked.
- **The thread gets a copy of the ticker list**, so adding or removing a ticker mid-request is safe.
- **Known limit.** The client returns an empty list for a 200 response it can't parse, which looks the same as a valid response with no tickers. It counts as a successful poll and prices keep their last values.

---

## 6. SSE streaming

### 6.1 `stream.py`

```python
"""SSE streaming endpoint for live price updates."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncGenerator

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from .cache import PriceCache

logger = logging.getLogger(__name__)


def create_stream_router(price_cache: PriceCache) -> APIRouter:
    """Create the SSE streaming router with a reference to the price cache.

    This factory pattern lets us inject the PriceCache without globals.
    """
    router = APIRouter(prefix="/api/stream", tags=["streaming"])

    @router.get("/prices")
    async def stream_prices(request: Request) -> StreamingResponse:
        """SSE endpoint for live price updates.

        Checks for changes every ~500ms. Each event is a full snapshot that
        replaces the one before it, and {} is a valid event. The client connects
        with EventSource and receives events in the format:

            data: {"AAPL": {"ticker": "AAPL", "price": 190.50, ...}, ...}

        Includes a retry directive so the browser auto-reconnects on
        disconnection (EventSource built-in behavior).
        """
        return StreamingResponse(
            _generate_events(price_cache, request),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",  # Disable nginx buffering if proxied
            },
        )

    return router


async def _generate_events(
    price_cache: PriceCache,
    request: Request,
    interval: float = 0.5,
) -> AsyncGenerator[str, None]:
    """Async generator that yields SSE-formatted price events.

    Sends all prices on connect, then whenever the cache version has changed,
    checking every `interval` seconds. Stops when the client disconnects
    (detected via request.is_disconnected()).
    """
    # Tell the client to retry after 1 second if the connection drops
    yield "retry: 1000\n\n"

    last_version = -1
    client_ip = request.client.host if request.client else "unknown"
    logger.info("SSE client connected: %s", client_ip)

    try:
        while True:
            # Check for client disconnect
            if await request.is_disconnected():
                logger.info("SSE client disconnected: %s", client_ip)
                break

            current_version = price_cache.version
            if current_version != last_version:
                last_version = current_version
                prices = price_cache.get_all()
                data = {ticker: update.to_dict() for ticker, update in prices.items()}
                yield f"data: {json.dumps(data)}\n\n"

            await asyncio.sleep(interval)
    except asyncio.CancelledError:
        logger.info("SSE stream cancelled for: %s", client_ip)
```

### 6.2 What the client receives

```
retry: 1000

data: {"AAPL": {"ticker": "AAPL", "price": 190.52, "previous_price": 190.50, "reference_price": 190.00, "timestamp": 1767100000.0, "change": 0.02, "change_percent": 0.0105, "direction": "up"}}

data: {}
```

| Situation | Event? |
|---|---|
| Client connects | Yes, always, even if it is `{}` |
| Simulator step or successful poll | Yes, even if no price changed |
| Ticker with a price is removed | Yes |
| Massive poll fails | **No.** The silence is what triggers the frontend's "prices are out of date" warning after 60 seconds |

### 6.3 Reading it in the frontend

```typescript
const source = new EventSource("/api/stream/prices");

source.onmessage = (event) => {
  const prices: Record<string, PriceUpdate> = JSON.parse(event.data);
  // Replace the old prices, don't merge: a missing ticker has no live price.
  setPrices(prices);
};

const dailyChangePercent = (p: PriceUpdate) =>
  ((p.price - p.reference_price) / p.reference_price) * 100;
```

---

## 7. Using market data from the rest of the app

### 7.1 Startup and shutdown (outline)

```python
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app import db
from app.market import PriceCache, create_market_data_source, create_stream_router

load_dotenv(Path(__file__).resolve().parents[2] / ".env")  # Optional file; real env vars win


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    db.init()  # First: the source needs the tickers and saved prices
    source = create_market_data_source(app.state.price_cache)
    app.state.market_source = source
    await source.start(sorted(db.tracked_tickers()), start_prices=db.last_prices())
    yield
    await source.stop()


def create_app() -> FastAPI:
    app = FastAPI(title="FinAlly", lifespan=lifespan)
    app.state.price_cache = PriceCache()
    app.include_router(create_stream_router(app.state.price_cache))
    # ... other /api routers ...
    app.mount("/", StaticFiles(directory="static", html=True))  # Last: it matches everything
    return app


app = create_app()
```

- Add every `/api` router **before** the static mount. The archived design added the stream router inside `lifespan`, where the mount would catch its requests first.
- Add `python-dotenv` to `pyproject.toml`. It is only installed today because uvicorn happens to need it.
- Start uvicorn with a shutdown limit, in the Dockerfile and for local runs:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8080 --timeout-graceful-shutdown 3
```

- Run **one** uvicorn worker. Each worker would have its own simulator and cache.

### 7.2 Keeping tracked tickers up to date (outline)

```python
async def refresh_tracking(source: MarketDataSource) -> None:
    await sync_tracked_tickers(source, db.tracked_tickers(), db.last_prices())
```

`db.tracked_tickers()` is `SELECT ticker FROM watchlist UNION SELECT ticker FROM positions`. Call `refresh_tracking` after every commit that changes either table:

| Event | Effect |
|---|---|
| Add to watchlist | Starts tracking, from the saved price if there is one |
| Remove from watchlist, not held | Stops tracking |
| Remove from watchlist, still held | Nothing |
| Sell everything | Nothing. Every trade adds its ticker to the watchlist first (`PLAN.md` §8) |
| Trade a ticker not on the watchlist | Commit the watchlist row, call it, **then** look up the price |

Call it from `async def` routes. FastAPI runs plain `def` routes in other threads, and the sources are not thread-safe. Don't `await` anything between reading the database and calling `sync_tracked_tickers`, or another request could change the tables in between.

### 7.3 Prices for trades, valuation and saving

These belong to the portfolio code, because they use database rows.

```python
from collections.abc import Mapping
from datetime import UTC, datetime

from app.market import PriceCache


class PriceUnavailableError(Exception):
    """No usable price for a trade. Routes return it as a 409."""


def iso(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, UTC).isoformat()


def fill_price(cache: PriceCache, ticker: str) -> float:
    """The price a trade fills at now. Used by manual and chat trades."""
    if not cache.is_feed_fresh():
        raise PriceUnavailableError("Prices have stopped updating, so trades can't be filled.")
    price = cache.get_price(ticker)
    if price is None:
        raise PriceUnavailableError(
            f"{ticker} is on your watchlist but has no price yet. Try again in a few seconds."
        )
    return price


def valuation_price(
    cache: PriceCache, last_prices: Mapping[str, tuple[float, str]], ticker: str
) -> tuple[float, str]:
    """(current_price, price_as_of) for a held ticker, even if the feed is failing."""
    update = cache.get(ticker)
    if update:
        return update.price, iso(update.timestamp)
    return last_prices[ticker]  # Always there: every trade saves one


def last_price_rows(cache: PriceCache) -> list[tuple[str, float, str]]:
    """Rows to upsert into last_prices with every portfolio snapshot."""
    return [(t, u.price, iso(u.timestamp)) for t, u in cache.get_all().items()]
```

- `fill_price` checks the feed first. With a bad API key no ticker ever gets a price, and "try again in a few seconds" would be wrong advice.
- `last_prices.updated_at` must be the price's **own** timestamp, as `last_price_rows` does, not the time of saving. Otherwise `price_as_of` would claim an old price is current.
- Only upsert tickers that are in the cache. The others keep the row they have.

---

## 8. Behavior when things go wrong

| Situation | Prices shown | Trades | Portfolio value |
|---|---|---|---|
| Massive key is wrong, or the plan has no snapshots | None. The error is logged on every poll, and the frontend shows its 20-second error | 409 | From `last_prices` |
| Massive fails after working | Last ones, with a warning after 60 seconds | Fill for 60 seconds, then 409 | Last cached prices |
| Massive recovers | Update on the next poll | Work again | Live |
| Snapshots cleared overnight, or a weekend | Last ones, no warning because polls succeed | Fill at the last price | Last cached prices |
| Restart while snapshots are cleared | None until data returns | 409 "no price yet" | From `last_prices` |
| Ticker added with Massive | Appears within one poll | 409 "no price yet" until then | Not held yet |
| Ticker that does not exist | Simulator: a made-up price. Massive: never appears | Simulator: fill. Massive: 409 | Not applicable |
| Nothing tracked | `{}` | A trade adds its ticker first, then follows the rows above | Cash only |
| Server restart, simulator | Resume from `last_prices`, daily change back to 0% | Work at once | No jump |
| Ticker removed, then added again | Resumes from the price last saved, up to 30 seconds old | Work at once | Not applicable |

---

## 9. Tests

### 9.1 Changes to existing files

| File in `backend/tests/market/` | Change |
|---|---|
| `test_models.py` | Pass `reference_price` everywhere and check it in `to_dict()` |
| `test_cache.py` | Add: the reference price defaults to the first price, can be set, and is kept; removal bumps the version; the feed is fresh at 60 seconds and stale at 61; an old price from a healthy feed is still fresh |
| `test_simulator.py` | Add: starting prices beat seed prices; the price floor; a rise and an equal fall cancel out; all 10 default tickers can be correlated |
| `test_simulator_source.py` | Add: resumes from saved prices; fresh straight after `start()`; a failing step does not count as success |
| `test_massive.py` | Rewrite without `MagicMock` snapshots (below). The two tests for uppercasing and trimming move to `test_tickers.py` |
| `test_factory.py` | None |
| `test_stream.py`, `test_tickers.py` | New |

### 9.2 Massive: API-shaped data

`from_dict()` means a wrong field name fails the test, where `MagicMock` would accept it.

```python
# 2025-12-30 13:20:00 UTC in each unit the API uses
SECONDS = 1767100800
MILLIS = SECONDS * 1_000
NANOS = SECONDS * 1_000_000_000

EMPTY_BAR = {"c": 0, "h": 0, "l": 0, "o": 0, "v": 0, "vw": 0}


def snapshot_json(ticker="AAPL", trade=190.50, minute=190.40, day=190.30, prev=188.00) -> dict:
    """One entry of the API's `tickers` array. Pass None to leave a section out."""
    data = {"ticker": ticker, "todaysChange": 0, "todaysChangePerc": 0, "updated": NANOS + 10**9}
    if trade is not None:
        data["lastTrade"] = {"c": [14], "i": "1", "p": trade, "s": 100, "t": NANOS, "x": 4}
    if minute is not None:
        data["min"] = {**EMPTY_BAR, "av": 1000, "c": minute, "t": MILLIS - 60_000, "n": 5}
    if day is not None:
        data["day"] = {**EMPTY_BAR, "c": day}
    if prev is not None:
        data["prevDay"] = {**EMPTY_BAR, "c": prev}
    return data


def snapshot(**kwargs) -> TickerSnapshot:
    return TickerSnapshot.from_dict(snapshot_json(**kwargs))
```

Then check each price source against a known UTC time:

```python
class TestExtractQuote:
    """Which price is used, and its conversion to a known UTC time."""

    def test_last_trade_is_nanoseconds(self):
        assert extract_quote(snapshot()) == (190.50, SECONDS)

    def test_minute_bar_is_milliseconds(self):
        assert extract_quote(snapshot(trade=None)) == (190.40, SECONDS - 60)

    def test_day_bar_uses_updated_in_nanoseconds(self):
        assert extract_quote(snapshot(trade=None, minute=None)) == (190.30, SECONDS + 1)

    @pytest.mark.parametrize("empty", [0, 0.004, None])
    def test_no_usable_price(self, empty):
        assert extract_quote(snapshot(trade=empty, minute=empty, day=empty)) is None

    def test_zero_trade_falls_through_to_minute_bar(self):
        assert extract_quote(snapshot(trade=0)) == (190.40, SECONDS - 60)

    def test_reference_price_is_previous_close(self):
        assert extract_reference_price(snapshot()) == 188.00
        assert extract_reference_price(snapshot(prev=0)) is None
        assert extract_reference_price(snapshot(prev=None)) is None
```

Also cover, with `_fetch_snapshots` patched: a cleared or missing ticker keeps its price, an unchanged poll still bumps the version, a failed poll changes nothing, a ticker removed during a poll stays removed, and an empty list makes no request.

### 9.3 Massive: the real client

Patching `_fetch_snapshots` skips the code that had the wrong URL. These tests send real requests to a local server. `make_source` returns an unstarted source with `_client = create_client("test-key")` and its `_tickers` set.

```python
class TestRealClient:
    """The real client against a local server, so a wrong URL or field name fails."""

    @pytest.fixture
    def api(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                self.server.requests.append(self.path)
                body = json.dumps({"status": "OK", "tickers": [snapshot_json()]}).encode()
                self.send_response(self.server.status)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        server.requests, server.status = [], 200
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield server
        server.shutdown()
        server.server_close()

    async def test_request_and_response(self, api):
        source, cache = make_source("AAPL", "BRK.B")
        source._client.BASE = f"http://127.0.0.1:{api.server_port}"
        await source._poll_once()

        url = urlparse(api.requests[0])
        assert url.path == "/v2/snapshot/locale/us/markets/stocks/tickers"
        assert parse_qs(url.query)["tickers"] == ["AAPL,BRK.B"]
        assert cache.get("AAPL").price == 190.50
        assert cache.get("AAPL").timestamp == SECONDS

    @pytest.mark.parametrize("status", [401, 403, 429, 500])
    async def test_http_error_is_a_failed_poll(self, api, status):
        api.status = status
        source, cache = make_source("AAPL")
        source._client.BASE = f"http://127.0.0.1:{api.server_port}"
        await source._poll_once()

        assert len(api.requests) == 1  # No hidden retries
        assert not cache.is_feed_fresh()

    def test_timeouts_reach_the_connection_pool(self):
        pool = create_client("test-key").client.connection_from_url("https://api.massive.com")
        assert pool.timeout.connect_timeout == 5.0
        assert pool.timeout.read_timeout == 10.0
```

### 9.4 SSE

`httpx`'s ASGI transport waits for a response to finish, and this one never does, so test the generator directly:

```python
class FakeRequest:
    client = SimpleNamespace(host="test")

    def __init__(self, checks: int) -> None:
        self.checks = checks  # Stay connected for this many checks

    async def is_disconnected(self) -> bool:
        self.checks -= 1
        return self.checks < 0


async def next_event(stream) -> dict:
    chunk = await anext(stream)
    assert chunk.startswith("data: ") and chunk.endswith("\n\n")
    return json.loads(chunk.removeprefix("data: "))


async def open_stream(cache: PriceCache, checks: int = 100):
    stream = _generate_events(cache, FakeRequest(checks), interval=0.001)
    assert await anext(stream) == "retry: 1000\n\n"
    return stream


async def test_empty_cache_sends_empty_object_on_connect():
    stream = await open_stream(PriceCache())
    assert await next_event(stream) == {}


async def test_event_shape():
    cache = PriceCache()
    cache.update("AAPL", 190.50, timestamp=1767100000.0, reference_price=190.00)
    cache.update("AAPL", 190.52, timestamp=1767100000.5)
    stream = await open_stream(cache)
    assert await next_event(stream) == {
        "AAPL": {
            "ticker": "AAPL",
            "price": 190.52,
            "previous_price": 190.50,
            "reference_price": 190.00,
            "timestamp": 1767100000.5,
            "change": 0.02,
            "change_percent": 0.0105,
            "direction": "up",
        }
    }


async def test_removing_last_ticker_sends_empty_object():
    cache = PriceCache()
    cache.update("AAPL", 190.50)
    stream = await open_stream(cache)
    assert "AAPL" in await next_event(stream)
    cache.remove("AAPL")
    assert await next_event(stream) == {}


async def test_successful_poll_without_price_changes_sends_event():
    cache = PriceCache()
    cache.update("AAPL", 190.50)
    stream = await open_stream(cache)
    first = await next_event(stream)
    cache.mark_feed_success()
    assert await next_event(stream) == first


async def test_no_event_while_nothing_changes():
    cache = PriceCache()
    stream = await open_stream(cache, checks=5)
    await next_event(stream)
    assert [chunk async for chunk in stream] == []


def test_each_router_uses_its_own_cache():
    assert len(create_stream_router(PriceCache()).routes) == 1
    assert len(create_stream_router(PriceCache()).routes) == 1
```

### 9.5 Tickers and tracking

```python
@pytest.mark.parametrize(
    ("raw", "expected"), [("AAPL", "AAPL"), ("  pypl ", "PYPL"), ("v", "V"), ("brk.b", "BRK.B")]
)
def test_valid_tickers(raw, expected):
    assert normalize_ticker(raw) == expected


@pytest.mark.parametrize("raw", ["", "  ", "TOOLONG", "AAPL,TSLA", "A B", "BRK.", "123", "AAPL\nV"])
def test_invalid_tickers(raw):
    with pytest.raises(ValueError):
        normalize_ticker(raw)


async def test_sync_adds_and_removes():
    cache = PriceCache()
    source = SimulatorDataSource(price_cache=cache, update_interval=60.0)
    await source.start(["AAPL", "GOOGL"])

    await sync_tracked_tickers(source, {"AAPL", "PYPL"}, last_prices={"PYPL": 61.50})

    assert set(source.get_tickers()) == {"AAPL", "PYPL"}
    assert cache.get_price("PYPL") == 61.50
    assert "GOOGL" not in cache
    await source.stop()
```

### 9.6 Running them

```bash
cd backend && uv run --extra dev pytest --cov=app
```

```bash
cd backend && uv run --extra dev ruff check app/ tests/
```

---

## 10. Settings and build order

| Setting | Where | Default |
|---|---|---|
| `MASSIVE_API_KEY` | Environment | Empty, which selects the simulator |
| `update_interval` | `SimulatorDataSource` | 0.5 s |
| `event_probability` | `SimulatorDataSource` | 0.0001 per ticker per step |
| `poll_interval` | `MassiveDataSource` | 15 s (2-15 is reasonable) |
| Connect and read timeouts | `create_client` | 5 s and 10 s |
| `MAX_FEED_AGE` | `cache.py` | 60 s |
| `MIN_PRICE` | `simulator.py` | $0.01 |
| SSE check interval, reconnect delay | `stream.py` | 0.5 s, 1000 ms |

Build in this order, running the tests after each step:

1. `models.py` and `cache.py`, with their tests.
2. `interface.py` and `simulator.py`.
3. `massive_client.py`, with `test_massive.py` rewritten first so that it fails.
4. `stream.py`, `tickers.py` and `__init__.py`, with their tests.
5. Update `backend/CLAUDE.md` and `planning/MARKET_DATA_SUMMARY.md` to match.
6. If a Massive key is available, start the app with it once. Check that prices appear and that their timestamps are in the last few days, not far in the past or future.

---

## 11. Open question

**Is one US-style ticker pattern enough?** `[A-Z]{1,5}(\.[A-Z]{1,2})?` accepts `BRK.B` but not symbols with lowercase letters, such as Massive's preferred shares (`BACpL`). `PLAN.md` asks for a pattern but does not define one.
