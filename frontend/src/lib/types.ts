// The backend's response shapes (planning/PLAN.md §6 and §8)

export interface PriceUpdate {
  ticker: string;
  price: number;
  previous_price: number;
  reference_price: number;
  timestamp: number; // Unix seconds
  change: number;
  change_percent: number;
  direction: "up" | "down" | "flat";
}

export type Prices = Record<string, PriceUpdate>;

export interface Position {
  ticker: string;
  quantity: number;
  avg_cost: number;
  current_price: number;
  unrealized_pnl: number;
  pnl_percent: number;
  price_as_of: string;
}

export interface Portfolio {
  cash_balance: number;
  total_value: number;
  unrealized_pnl: number;
  positions: Position[];
}

export interface Snapshot {
  recorded_at: string;
  total_value: number;
}

export interface WatchlistEntry {
  ticker: string;
  added_at: string;
}

export type Side = "buy" | "sell";

export interface Trade {
  ticker: string;
  side: Side;
  quantity: number;
  price: number;
  executed_at: string;
}

export type ActionStatus = "ok" | "error" | "pending";

export interface TradeAction {
  ticker: string;
  side: Side;
  quantity: number;
  status: ActionStatus;
  price: number | null;
  error: string | null;
}

export interface WatchlistAction {
  ticker: string;
  action: "add" | "remove";
  status: ActionStatus;
  error: string | null;
}

export interface Actions {
  trades: TradeAction[];
  watchlist_changes: WatchlistAction[];
}

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  actions: Actions | null;
  created_at: string;
}

export interface ChatReply extends Actions {
  message: string;
}

export interface PricePoint {
  time: number; // Unix seconds
  price: number;
}
