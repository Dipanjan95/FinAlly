# FinAlly — AI Trading Workstation

## Project Specification

## 1. Vision

FinAlly (Finance Ally) is a visually stunning AI-powered trading workstation that streams live market data, lets users trade a simulated portfolio, and integrates an LLM chat assistant that can analyze positions and execute trades on the user's behalf. It looks and feels like a modern Bloomberg terminal with an AI copilot.

This is the capstone project for an agentic AI coding course. It is built entirely by Coding Agents demonstrating how orchestrated AI agents can produce a production-quality full-stack application. Agents interact through files in `planning/`.

## 2. User Experience

### First Launch

The user runs `docker compose up --build` and opens `http://localhost:8080`. No login, no signup. They immediately see:

- A watchlist of 10 default tickers with live-updating prices in a grid
- $10,000 in virtual cash
- A dark, data-rich trading terminal aesthetic
- An AI chat panel ready to assist

### What the User Can Do

- **Watch prices stream** — prices flash green (uptick) or red (downtick) with subtle CSS animations that fade
- **View sparkline mini-charts** — price action beside each ticker in the watchlist, accumulated on the frontend from the SSE stream since page load (sparklines fill in progressively)
- **Click a ticker** to see a larger detailed chart in the main chart area
- **Buy and sell shares** — market orders only, instant fill at current price, no fees, no confirmation dialog
- **Monitor their portfolio** — a heatmap (treemap) showing positions sized by weight and colored by P&L, plus a P&L chart tracking total portfolio value over time
- **View a positions table** — ticker, quantity, average cost, current price, unrealized P&L, % change
- **Chat with the AI assistant** — ask about their portfolio, get analysis, and have the AI execute trades and manage the watchlist through natural language
- **Manage the watchlist** — add/remove tickers manually or via the AI chat

### Visual Design

- **Dark theme**: backgrounds around `#0d1117` or `#1a1a2e`, muted gray borders, no pure black
- **Price flash animations**: brief green/red background highlight on price change, fading over ~500ms via CSS transitions
- **Connection status indicator**: a small colored dot (green = connected, yellow = reconnecting, red = disconnected) visible in the header
- **Professional, data-dense layout**: inspired by Bloomberg/trading terminals — every pixel earns its place
- **Responsive but desktop-first**: optimized for wide screens, functional on tablet

### Color Scheme
- Accent Yellow: `#ecad0a`
- Blue Primary: `#209dd7`
- Purple Secondary: `#753991` (submit buttons)

## 3. Architecture Overview

### Single Container, Single Port

```
┌─────────────────────────────────────────────────┐
│  Docker Container (port 8080)                   │
│                                                 │
│  FastAPI (Python/uv)                            │
│  ├── /api/*          REST endpoints             │
│  ├── /api/stream/*   SSE streaming              │
│  └── /*              Static file serving         │
│                      (Next.js export)            │
│                                                 │
│  SQLite database (volume-mounted)               │
│  Background task: market data polling/sim        │
└─────────────────────────────────────────────────┘
```

- **Frontend**: Next.js with TypeScript, built as a static export (`output: 'export'`), served by FastAPI as static files
- **Backend**: FastAPI (Python), managed as a `uv` project
- **Database**: SQLite, single file at `db/finally.db`, volume-mounted for persistence
- **Real-time data**: Server-Sent Events (SSE) — simpler than WebSockets, one-way server→client push, works everywhere
- **AI integration**: LiteLLM → OpenRouter (Cerebras for fast inference), with structured outputs for trade execution
- **Market data**: Environment-variable driven — simulator by default, real data via Massive API if key provided

### Why These Choices

| Decision | Rationale |
|---|---|
| SSE over WebSockets | One-way push is all we need; simpler, no bidirectional complexity, universal browser support |
| Static Next.js export | Single origin, no CORS issues, one port, one container, simple deployment |
| SQLite over Postgres | No auth = no multi-user = no need for a database server; self-contained, zero config |
| Single Docker container | Students run one command; `docker-compose.yml` only wraps the build and run settings for this one container, no service orchestration |
| uv for Python | Fast, modern Python project management; reproducible lockfile; what students should learn |
| Market orders only | Eliminates order book, limit order logic, partial fills — dramatically simpler portfolio math |

---

## 4. Directory Structure

```
finally/
├── frontend/                 # Next.js TypeScript project (static export)
├── backend/                  # FastAPI uv project (Python)
│   ├── .python-version       # Pins Python 3.12
│   └── app/db/               # Schema definitions, seed data, migration logic
├── planning/                 # Project-wide documentation for agents
│   ├── PLAN.md               # This document
│   └── ...                   # Additional agent reference docs
├── test/                     # Playwright E2E tests + docker-compose.test.yml
├── db/                       # SQLite file for local runs outside Docker
│   └── .gitkeep              # Directory exists in repo; finally.db is gitignored
├── Dockerfile                # Multi-stage build (Node → Python)
├── docker-compose.yml        # Starts and stops the app on every platform
├── .env.example              # Template for .env (committed)
├── .env                      # Environment variables (gitignored)
└── .gitignore
```

### Key Boundaries

- **`frontend/`** is a self-contained Next.js project. It knows nothing about Python. It talks to the backend via `/api/*` endpoints and `/api/stream/*` SSE endpoints. Internal structure is up to the Frontend Engineer agent.
- **`backend/`** is a self-contained uv project with its own `pyproject.toml`. It owns all server logic including database initialization, schema, seed data, API routes, SSE streaming, market data, and LLM integration. Internal structure is up to the Backend/Market Data agents.
- **`backend/app/db/`** contains schema SQL definitions and seed logic, inside the installed `app` package. The backend initializes the database at startup — creating tables and seeding default data if the SQLite file doesn't exist or is empty.
- **`db/`** at the top level holds the SQLite file (`db/finally.db`) when the backend runs outside Docker. In Docker, the file lives at `/app/db/finally.db` on a named volume instead, and this directory is not used.
- **`planning/`** contains project-wide documentation, including this plan. All agents reference files here as the shared contract.
- **`test/`** contains Playwright E2E tests and supporting infrastructure (e.g., `docker-compose.test.yml`). Unit tests live within `frontend/` and `backend/` respectively, following each framework's conventions.

---

## 5. Environment Variables

```bash
# Required: OpenRouter API key for LLM chat functionality
OPENROUTER_API_KEY=your-openrouter-api-key-here

# Optional: Massive (Polygon.io) API key for real market data
# Requires a Stocks Starter plan or higher; the free plan does not include the snapshot endpoint
# If not set, the built-in market simulator is used (recommended for most users)
MASSIVE_API_KEY=

# Optional: Set to "true" for deterministic mock LLM responses (testing)
LLM_MOCK=false

# Optional: SQLite file location (defaults to db/finally.db in the project root)
# DB_PATH=
```

### Behavior

- If `MASSIVE_API_KEY` is set and non-empty → backend uses Massive REST API for market data
- If `MASSIVE_API_KEY` is absent or empty → backend uses the built-in market simulator
- If `LLM_MOCK=true` → backend returns deterministic mock LLM responses (for E2E tests)
- If `OPENROUTER_API_KEY` is missing → chat replies with a friendly error message, and everything else works normally
- `DB_PATH` sets the SQLite file location. The Dockerfile sets it to `/app/db/finally.db`; tests point it at a temporary file
- The backend reads `.env` from the project root (passed to the container by `env_file` in `docker-compose.yml`). Create it by copying `.env.example`

---

## 6. Market Data

### Two Implementations, One Interface

Both the simulator and the Massive client implement the same abstract interface. The backend selects which to use based on the environment variable. All downstream code (SSE streaming, price cache, frontend) is agnostic to the source.

### Simulator (Default)

- Generates prices using geometric Brownian motion (GBM) with configurable drift and volatility per ticker
- Updates at ~500ms intervals
- Correlated moves across tickers (e.g., tech stocks move together)
- Occasional random "events" — sudden 2-5% moves on a ticker for drama
- Starts each ticker from its last saved price (`last_prices` table, §7) if there is one, so P&L doesn't jump after a restart; otherwise from realistic seed prices (e.g., AAPL ~$190, GOOGL ~$175, etc.), or a random $50-$300 for tickers with no seed
- Runs as an in-process background task — no external dependencies

### Massive API (Optional)

- REST API polling (not WebSocket) — simpler
- Requires a Stocks Starter plan or higher. The free Stocks Basic plan does not include the snapshot endpoint. Starter and Developer data is 15 minutes delayed; Advanced is real-time
- Polls for all tracked tickers in one call on a configurable interval (default 15 seconds; 2-15 seconds is reasonable)
- Uses the last trade price where the plan includes it (Developer and higher), otherwise the latest minute bar, then the day bar
- Parses REST response into the same format as the simulator

### Tracked Tickers

- The backend tracks the union of watchlist tickers and tickers with an open position
- Removing a ticker from the watchlist only stops tracking it if there is no open position; selling a position to zero only stops tracking it if it is not on the watchlist
- Tickers are trimmed, uppercased and pattern-checked at the API boundary, for both manual and AI requests, before they reach the data source

### Shared Price Cache

- A single background task (simulator or Massive poller) writes to an in-memory price cache
- The cache holds the latest price, previous price, reference price, and timestamp for each ticker
- The reference price is the baseline for daily change %: the session's starting price for the simulator, the previous close for Massive
- SSE streams read from this cache and push updates to connected clients
- This architecture supports future multi-user scenarios without changes to the data layer

### SSE Streaming

- Endpoint: `GET /api/stream/prices`
- Long-lived SSE connection; client uses native `EventSource` API
- Server pushes price updates for all tracked tickers at a regular cadence (~500ms). This can include held tickers that are not on the watchlist, so the frontend filters for the watchlist panel
- Each SSE event is one JSON object containing every tracked ticker, keyed by symbol:

```json
{
  "AAPL": {
    "ticker": "AAPL", "price": 190.52, "previous_price": 190.50, "reference_price": 190.00,
    "timestamp": 1767100000.0, "change": 0.02, "change_percent": 0.0105, "direction": "up"
  }
}
```

- `timestamp` is Unix seconds. `change`, `change_percent` and `direction` compare with the previous update, not the day; daily change % is calculated from `reference_price`
- Client handles reconnection automatically (EventSource has built-in retry)

### Changes Needed to the Existing Code

The market data component is complete, but these decisions came later and still need to be added:

- Accept starting prices in `start()` and `add_ticker()`, so the simulator can resume from `last_prices`
- Add `reference_price` to `PriceUpdate`, the cache and the SSE payload
- Fall back to the minute and day bars in `MassiveDataSource` when there is no last trade

---

## 7. Database

### SQLite, Initialized at Startup

The backend checks for the SQLite database at startup, before the market data task starts, because that task needs the tracked tickers and last prices. If the file doesn't exist or tables are missing, it creates the schema and seeds default data. This means:

- No separate migration step
- No manual database setup
- Fresh Docker volumes start with a clean, seeded database automatically
- A first portfolio snapshot is written at first startup, so the P&L chart is never empty

### Schema

The app is single-user, so tables have no `user_id` column.

**users_profile** — User state (cash balance)
- `id` TEXT PRIMARY KEY (default: `"default"`)
- `cash_balance` REAL (default: `10000.0`)
- `created_at` TEXT (ISO timestamp)

**watchlist** — Tickers the user is watching
- `ticker` TEXT PRIMARY KEY
- `added_at` TEXT (ISO timestamp)

**positions** — Current holdings (one row per ticker)
- `ticker` TEXT PRIMARY KEY
- `quantity` REAL (fractional shares supported)
- `avg_cost` REAL
- `updated_at` TEXT (ISO timestamp)

**last_prices** — Latest price per ticker, saved with every portfolio snapshot. Rows are kept when a ticker is no longer tracked, so it resumes from the same price if added again.
- `ticker` TEXT PRIMARY KEY
- `price` REAL
- `updated_at` TEXT (ISO timestamp)

**trades** — Trade history (append-only log)
- `id` TEXT PRIMARY KEY (UUID)
- `ticker` TEXT
- `side` TEXT (`"buy"` or `"sell"`)
- `quantity` REAL (fractional shares supported)
- `price` REAL
- `executed_at` TEXT (ISO timestamp)

**portfolio_snapshots** — Portfolio value over time (for P&L chart). Recorded every 30 seconds by a background task, and immediately after each trade execution.
- `id` TEXT PRIMARY KEY (UUID)
- `total_value` REAL
- `recorded_at` TEXT (ISO timestamp)

**chat_messages** — Conversation history with LLM
- `id` TEXT PRIMARY KEY (UUID)
- `role` TEXT (`"user"` or `"assistant"`)
- `content` TEXT
- `actions` TEXT (JSON — trades and watchlist changes attempted, each with its success or error; null for user messages)
- `created_at` TEXT (ISO timestamp)

### Default Seed Data

- One user profile: `id="default"`, `cash_balance=10000.0`
- Ten watchlist entries: AAPL, GOOGL, MSFT, AMZN, TSLA, NVDA, META, JPM, V, NFLX

---

## 8. API Endpoints

### Market Data
| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/stream/prices` | SSE stream of live price updates |

### Portfolio
| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/portfolio` | Current positions, cash balance, total value, unrealized P&L |
| POST | `/api/portfolio/trade` | Execute a trade: `{ticker, quantity, side}` |
| GET | `/api/portfolio/history` | Portfolio value snapshots for the last 24 hours (for P&L chart) |

**Trade rules:**
- Quantity must be greater than 0; fractional quantities are allowed
- Buys need enough cash and update `avg_cost` as a weighted average. Sells need enough shares and leave `avg_cost` unchanged
- A position is deleted when its quantity reaches zero, with a small tolerance for fractional rounding
- The cash, position, trade and snapshot writes share one database transaction
- Trading a ticker that isn't on the watchlist adds it to the watchlist first. If it has no price yet (with Massive, up to one poll interval), the trade fails with a clear "price not available yet" error

### Watchlist
| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/watchlist` | Current watchlist tickers (prices come only from the SSE stream) |
| POST | `/api/watchlist` | Add a ticker: `{ticker}` |
| DELETE | `/api/watchlist/{ticker}` | Remove a ticker (an open position in it is unaffected) |

### Chat
| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/chat` | Conversation history, so the chat panel survives a page refresh |
| POST | `/api/chat` | Send a message, receive complete JSON response (message + the result of each action) |

### System
| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/health` | Health check (for Docker/deployment) |

### Response Shapes

This is the contract between the frontend and backend agents.

```
GET    /api/portfolio           {cash_balance, total_value, unrealized_pnl,
                                 positions: [{ticker, quantity, avg_cost, current_price,
                                              unrealized_pnl, pnl_percent}]}
POST   /api/portfolio/trade     {trade: {ticker, side, quantity, price, executed_at},
                                 portfolio: <same as GET /api/portfolio>}
GET    /api/portfolio/history   [{recorded_at, total_value}]                 oldest first
GET    /api/watchlist           [{ticker, added_at}]
POST   /api/watchlist           {ticker, added_at}
DELETE /api/watchlist/{ticker}  204, no body
GET    /api/chat                [{role, content, actions, created_at}]       oldest first
POST   /api/chat                {message, trades: [{ticker, side, quantity, status, price, error}],
                                 watchlist_changes: [{ticker, action, status, error}]}
Errors                          4xx with {detail: "human-readable reason"}
```

- The request body for `POST /api/chat` is `{message}`
- `status` is `"ok"` or `"error"`. `error` is null on success, and `price` is null on failure
- `actions` in the chat history is `{trades, watchlist_changes}` in the same shape as the `POST /api/chat` response, or null for user messages

---

## 9. LLM Integration

When writing code to make calls to LLMs, use cerebras-inference skill to use LiteLLM via OpenRouter to the `openrouter/openai/gpt-oss-120b` model with Cerebras as the inference provider. Structured Outputs should be used to interpret the results.

There is an OPENROUTER_API_KEY in the .env file in the project root.

The skill's examples use the synchronous `completion()`. Use LiteLLM's `acompletion()` instead: a synchronous call inside an `async` route would freeze price streaming for every client until the LLM replies.

### How It Works

When the user sends a chat message, the backend:

1. Loads the user's current portfolio context (cash, positions with P&L, watchlist with live prices, total portfolio value)
2. Loads the last 20 messages from the `chat_messages` table, including the results of past actions
3. Constructs a prompt with a system message, portfolio context, conversation history, and the user's new message
4. Calls the LLM via LiteLLM → OpenRouter, requesting structured output, using the cerebras-inference skill
5. Parses the complete structured JSON response
6. Auto-executes any watchlist changes, then any trades, specified in the response (in that order, so "add PYPL and buy 5" works)
7. Stores the message and the result of each action in `chat_messages`
8. Returns the complete JSON response to the frontend (no token-by-token streaming — Cerebras inference is fast enough that a loading indicator is sufficient)

### Structured Output Schema

The LLM is instructed to respond with JSON matching this schema:

```json
{
  "message": "Your conversational response to the user",
  "trades": [
    {"ticker": "AAPL", "side": "buy", "quantity": 10}
  ],
  "watchlist_changes": [
    {"ticker": "PYPL", "action": "add"}
  ]
}
```

- `message` (required): The conversational text shown to the user
- `trades` (optional): Array of trades to auto-execute. Each trade goes through the same validation as manual trades (sufficient cash for buys, sufficient shares for sells)
- `watchlist_changes` (optional): Array of watchlist modifications

### Auto-Execution

Trades specified by the LLM execute automatically — no confirmation dialog. This is a deliberate design choice:
- It's a simulated environment with fake money, so the stakes are zero
- It creates an impressive, fluid demo experience
- It demonstrates agentic AI capabilities — the core theme of the course

There is one LLM call per user message, so the LLM writes its reply before the trades run. If an action fails (e.g., insufficient cash), its error is returned with that action and the frontend shows it inline in the chat. The LLM sees the outcome in the conversation history on the next turn.

### LLM Failures

The LLM call has a 30-second timeout. On a timeout, rate limit, invalid JSON or missing API key, the backend executes no actions and returns a normal chat response with a friendly message explaining the problem.

### System Prompt Guidance

The LLM should be prompted as "FinAlly, an AI trading assistant" with instructions to:
- Analyze portfolio composition, risk concentration, and P&L
- Suggest trades with reasoning
- Execute trades when the user asks or agrees
- Manage the watchlist proactively
- Be concise and data-driven in responses
- Always respond with valid structured JSON

### LLM Mock Mode

When `LLM_MOCK=true`, the backend returns deterministic mock responses instead of calling OpenRouter. This enables:
- Fast, free, reproducible E2E tests
- Development without an API key
- CI/CD pipelines

Mock responses depend on the user's message (case-insensitive):

| Message contains | Mock action |
|---|---|
| "buy" | Buys 1 AAPL |
| "add" | Adds PYPL to the watchlist |
| Anything else | None, just a fixed message |

If a message contains both, "buy" wins. Mock actions go through the normal execution path.

---

## 10. Frontend Design

### Layout

The frontend is a single-page application with a dense, terminal-inspired layout. The specific component architecture and layout system is up to the Frontend Engineer, but the UI should include these elements:

- **Watchlist panel** — grid/table of watched tickers with: ticker symbol, current price (flashing green/red on change), daily change % (from `reference_price`, §6), and a sparkline mini-chart (accumulated from SSE since page load)
- **Main chart area** — larger chart for the currently selected ticker, with at minimum price over time since page load (the backend keeps no price history). Clicking a ticker in the watchlist selects it here.
- **Portfolio heatmap** — treemap visualization where each rectangle is a position, sized by portfolio weight, colored by P&L (green = profit, red = loss)
- **P&L chart** — line chart showing total portfolio value over time, using data from `portfolio_snapshots`
- **Positions table** — tabular view of all positions: ticker, quantity, avg cost, current price, unrealized P&L, % change
- **Trade bar** — simple input area: ticker field, quantity field, buy button, sell button. Market orders, instant fill.
- **AI chat panel** — docked/collapsible sidebar. Message input, scrolling conversation history, loading indicator while waiting for LLM response. Trades and watchlist changes shown inline, each with its success or error. Loads past messages from `GET /api/chat`.
- **Header** — portfolio total value (updating live), connection status indicator, cash balance

### Technical Notes

- Use `EventSource` for SSE connection to `/api/stream/prices`
- Use Recharts for all charts: main chart, P&L chart, sparklines and treemap
- Keep one price buffer per ticker, shared by the sparkline and main chart and capped at about 1,000 points
- Calculate total value and P&L live from SSE prices plus cash and positions. Refetch `/api/portfolio` after each trade or chat response; no polling
- Show a visible error if no prices arrive within 20 seconds of page load (e.g., a Massive key whose plan doesn't include snapshots)
- Price flash effect: on receiving a new price, briefly apply a CSS class with background color transition, then remove it
- All API calls go to the same origin (`/api/*`) — no CORS configuration needed
- Tailwind CSS for styling with a custom dark theme

---

## 11. Docker & Deployment

### Multi-Stage Dockerfile

```
Stage 1: Node 20 slim
  - Copy frontend/
  - npm install && npm run build (produces static export)

Stage 2: Python 3.12 slim
  - Install uv
  - Copy backend/
  - uv sync (install Python dependencies from lockfile)
  - Copy frontend build output into a static/ directory
  - Expose port 8080
  - Set DB_PATH=/app/db/finally.db
  - CMD: uvicorn serving FastAPI app on 0.0.0.0:8080
```

FastAPI serves the static frontend files and all API routes on port 8080.

### Running with Docker Compose

`docker-compose.yml` is the one way to start and stop the app on every platform:

```yaml
services:
  finally:
    build: .
    ports:
      - "8080:8080"
    env_file: .env
    volumes:
      - finally-data:/app/db

volumes:
  finally-data:
    name: finally-data
```

```bash
cp .env.example .env           # first time only, then add your OpenRouter key
docker compose up --build      # start, then open http://localhost:8080
docker compose down            # stop; the data volume is kept
```

Both commands are safe to run repeatedly. The SQLite database persists on the named volume `finally-data`, mounted at `/app/db`.

---

## 12. Testing Strategy

### Unit Tests (within `frontend/` and `backend/`)

**Backend (pytest)**:
- Market data: simulator generates valid prices, GBM math is correct, Massive API response parsing works, both implementations conform to the abstract interface
- Portfolio: trade execution logic, P&L calculations, edge cases (selling more than owned, buying with insufficient cash, selling at a loss)
- LLM: structured output parsing handles all valid schemas, graceful handling of malformed responses, timeouts and a missing API key, trade validation within chat flow
- API routes: correct status codes, response shapes, error handling

**Frontend (React Testing Library or similar)**:
- Component rendering with mock data
- Price flash animation triggers correctly on price changes
- Watchlist CRUD operations
- Portfolio display calculations
- Chat message rendering and loading state
- Heatmap colors match P&L
- SSE reconnection updates the connection status indicator

### E2E Tests (in `test/`)

**Infrastructure**: A separate `docker-compose.test.yml` in `test/` that spins up the app container plus a Playwright container. This keeps browser dependencies out of the production image.

**Environment**: Tests run with `LLM_MOCK=true` by default for speed and determinism. Each run starts with a fresh database.

**Key Scenarios**:
- Fresh start: default watchlist appears, $10k balance shown, prices are streaming
- Add and remove a ticker from the watchlist
- Buy then sell shares: cash and position update after each trade, and the position disappears when fully sold
- AI chat (mocked): send a message, receive a response, trade execution appears inline

---

## 13. Build Order

1. **Repo basics** (done): `.gitignore`, `.env.example`, `backend/.python-version` and `README.md`.
2. **Market data changes** listed at the end of §6.
3. **Database, portfolio and watchlist APIs**, in parallel with the **frontend** built against the response shapes in §8.
4. **Chat**, starting with mock mode.
5. **Docker and E2E tests.**
