# FinAlly — AI Trading Workstation

A visually stunning AI-powered trading workstation that streams live market data, simulates portfolio trading, and integrates an LLM chat assistant that can analyze positions and execute trades via natural language.

Built entirely by coding agents as a capstone project for an agentic AI coding course.

## Features

- **Live price streaming** via SSE with green/red flash animations
- **Simulated portfolio** — $10k virtual cash, market orders, instant fills
- **Portfolio visualizations** — heatmap (treemap), P&L chart, positions table
- **AI chat assistant** — analyzes holdings, suggests and auto-executes trades
- **Watchlist management** — track tickers manually or via AI
- **Dark terminal aesthetic** — Bloomberg-inspired, data-dense layout

## Architecture

Single Docker container serving everything on port 8080:

- **Frontend**: Next.js (static export) with TypeScript and Tailwind CSS
- **Backend**: FastAPI (Python/uv) with SSE streaming
- **Database**: SQLite, created and seeded automatically at startup
- **AI**: LiteLLM → OpenRouter (Cerebras inference) with structured outputs
- **Market data**: Built-in GBM simulator (default) or Massive API (optional, paid plan)

## Quick Start

You need Docker with Docker Compose 2.24 or later. No setup or API key is needed to start:

```bash
docker compose up --build
```

Then open http://localhost:8080. To stop it and keep your data:

```bash
docker compose down
```

To use AI chat, copy `.env.example` to `.env`, add your [OpenRouter API key](https://openrouter.ai/keys), and start the app again.

### Running without Docker

You need [uv](https://docs.astral.sh/uv/) and Node 20.9 or later. Build the frontend once, link it to where the backend looks for it, and start the backend:

```bash
cd frontend && npm install && npm run build && cd ..
ln -sfn ../frontend/out backend/static
cd backend && uv run uvicorn app.main:app --port 8080 --timeout-graceful-shutdown 3
```

Then open http://localhost:8080. To work on the frontend with live reload, see [frontend/README.md](frontend/README.md).

## Environment Variables

| Variable | Required | Description |
|---|---|---|
| `OPENROUTER_API_KEY` | For chat | OpenRouter API key for AI chat; everything else works without it |
| `MASSIVE_API_KEY` | No | Massive (Polygon.io) key for real market data, Stocks Starter plan or higher; omit to use simulator |
| `LLM_MOCK` | No | Set `true` for deterministic mock LLM responses (testing) |
| `DB_PATH` | No | SQLite file location; defaults to `db/finally.db` |

## Tests

End-to-end tests, in a browser against a throwaway copy of the app. They don't touch your data, `.env` or ports, so they can run while the app is running:

```bash
docker compose -f test/docker-compose.test.yml up --build --abort-on-container-exit --exit-code-from tests
```

Unit tests:

```bash
cd backend && uv run --extra dev pytest
```

```bash
cd frontend && npm install && npm test
```

## Project Structure

```
finally/
├── frontend/    # Next.js static export
├── backend/     # FastAPI uv project
├── planning/    # Project documentation and agent contracts
├── test/        # Playwright E2E tests
└── db/          # SQLite file for local runs outside Docker
```

## License

See [LICENSE](LICENSE).
