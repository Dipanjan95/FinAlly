import { act } from "@testing-library/react";
import { vi } from "vitest";
import type { ChatMessage, Portfolio, Prices, PriceUpdate, Snapshot } from "@/lib/types";

/** The price stream, controlled by the test. */
export class FakeEventSource {
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSED = 2;
  static latest: FakeEventSource | null = null;

  readyState = FakeEventSource.CONNECTING;
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onerror: (() => void) | null = null;

  constructor(readonly url: string) {
    FakeEventSource.latest = this;
  }

  close() {
    this.readyState = FakeEventSource.CLOSED;
  }
}

export const stream = {
  open: () =>
    act(async () => {
      FakeEventSource.latest!.readyState = FakeEventSource.OPEN;
      FakeEventSource.latest!.onopen?.();
    }),
  send: (prices: Prices) =>
    act(async () => FakeEventSource.latest!.onmessage?.({ data: JSON.stringify(prices) })),
  fail: (readyState: number) =>
    act(async () => {
      FakeEventSource.latest!.readyState = readyState;
      FakeEventSource.latest!.onerror?.();
    }),
};

let clock = 1767100800;

/** A stream event from {ticker: price}, or {ticker: [price, reference price]}. */
export function priceEvent(prices: Record<string, number | [number, number]>): Prices {
  clock += 0.5;
  return Object.fromEntries(
    Object.entries(prices).map(([ticker, value]) => {
      const [price, reference_price] = Array.isArray(value) ? value : [value, 100];
      const update: PriceUpdate = {
        ticker,
        price,
        reference_price,
        previous_price: price,
        timestamp: clock,
        change: 0,
        change_percent: 0,
        direction: "flat",
      };
      return [ticker, update];
    }),
  );
}

export const position = (ticker: string, quantity: number, avg_cost: number) => ({
  ticker,
  quantity,
  avg_cost,
  current_price: avg_cost,
  unrealized_pnl: 0,
  pnl_percent: 0,
  price_as_of: "2025-12-30T13:20:00.000000+00:00",
});

type Handler = (body: Record<string, unknown>) => Response | Promise<Response>;

export const json = (body: unknown, status = 200) => Response.json(body, { status });
export const noResponse = () => Promise.reject(new TypeError("Failed to fetch"));

/** A small stand-in for the backend. Tests change its data and handlers as they need. */
export function fakeServer() {
  const server = {
    portfolio: {
      cash_balance: 10000,
      total_value: 10000,
      unrealized_pnl: 0,
      positions: [],
    } as Portfolio,
    watchlist: ["AAPL", "V"],
    history: [] as Snapshot[],
    chat: [] as ChatMessage[],
    onTrade: (() => json({ detail: "No trades expected" }, 400)) as Handler,
    onChat: (() => json({ detail: "No chat expected" }, 400)) as Handler,
    requests: [] as { route: string; body: Record<string, unknown> }[],
    count: (route: string) => server.requests.filter((r) => r.route === route).length,
    bodies: (route: string) =>
      server.requests.filter((r) => r.route === route).map((r) => r.body),
  };

  const entry = (ticker: string) => ({ ticker, added_at: "2025-12-30T13:20:00.000000+00:00" });

  vi.stubGlobal("fetch", async (path: string, init: RequestInit = {}) => {
    const route = `${init.method ?? "GET"} ${path}`;
    const body = init.body ? JSON.parse(init.body as string) : {};
    server.requests.push({ route, body });

    if (route === "GET /api/portfolio") return json(server.portfolio);
    if (route === "GET /api/portfolio/history") return json(server.history);
    if (route === "GET /api/watchlist") return json(server.watchlist.map(entry));
    if (route === "GET /api/chat") return json(server.chat);
    if (route === "POST /api/portfolio/trade") return server.onTrade(body);
    if (route === "POST /api/chat") return server.onChat(body);
    if (route === "POST /api/watchlist") {
      if (!/^[A-Z.]+$/.test(body.ticker)) {
        return json({ detail: `'${body.ticker}' is not a valid ticker symbol.` }, 422);
      }
      server.watchlist.push(body.ticker);
      return json(entry(body.ticker));
    }
    if (route.startsWith("DELETE /api/watchlist/")) {
      server.watchlist = server.watchlist.filter((t) => t !== path.split("/").at(-1));
      return new Response(null, { status: 204 });
    }
    throw new Error(`Unexpected request: ${route}`);
  });
  return server;
}
