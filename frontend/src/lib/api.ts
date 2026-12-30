import type {
  ChatMessage,
  ChatReply,
  Portfolio,
  Side,
  Snapshot,
  Trade,
  WatchlistEntry,
} from "./types";

export class RequestError extends Error {
  constructor(
    message: string,
    /** False if we can't tell whether the server acted: no response, or a 5xx. */
    readonly answered: boolean,
  ) {
    super(message);
  }
}

async function request<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  let response: Response;
  let data: unknown;
  try {
    response = await fetch(path, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const text = await response.text();
    data = text && response.headers.get("content-type")?.includes("json") ? JSON.parse(text) : null;
  } catch {
    throw new RequestError("The server didn't respond.", false);
  }
  if (!response.ok) {
    const detail = (data as { detail?: unknown } | null)?.detail;
    throw new RequestError(
      typeof detail === "string" ? detail : `The server returned an error (${response.status}).`,
      response.status < 500,
    );
  }
  return data as T;
}

export const getPortfolio = () => request<Portfolio>("/api/portfolio");
export const getHistory = () => request<Snapshot[]>("/api/portfolio/history");
export const getWatchlist = () => request<WatchlistEntry[]>("/api/watchlist");
export const getChat = () => request<ChatMessage[]>("/api/chat");

export const addToWatchlist = (ticker: string) =>
  request<WatchlistEntry>("/api/watchlist", "POST", { ticker });

export const removeFromWatchlist = (ticker: string) =>
  request<void>(`/api/watchlist/${encodeURIComponent(ticker)}`, "DELETE");

export const placeTrade = (requestId: string, ticker: string, side: Side, quantity: number) =>
  request<{ trade: Trade; portfolio: Portfolio }>("/api/portfolio/trade", "POST", {
    request_id: requestId,
    ticker,
    side,
    quantity,
  });

export const sendChat = (requestId: string, message: string) =>
  request<ChatReply>("/api/chat", "POST", { request_id: requestId, message });
