import type { Portfolio, PriceUpdate, Prices } from "./types";

export interface LivePosition {
  ticker: string;
  quantity: number;
  avgCost: number;
  price: number;
  value: number;
  pnl: number;
  pnlPercent: number;
  /** When a price that isn't live was current, or null if the price is live. */
  asOf: string | null;
}

export interface LivePortfolio {
  cash: number;
  total: number;
  pnl: number;
  positions: LivePosition[];
}

/** Value the portfolio at the latest prices, or the backend's price where there is none. */
export function valuePortfolio(portfolio: Portfolio, prices: Prices): LivePortfolio {
  const positions = portfolio.positions.map((position) => {
    const live = prices[position.ticker];
    const price = live?.price ?? position.current_price;
    const { quantity, avg_cost: avgCost } = position;
    return {
      ticker: position.ticker,
      quantity,
      avgCost,
      price,
      value: price * quantity,
      pnl: (price - avgCost) * quantity,
      pnlPercent: ((price - avgCost) / avgCost) * 100,
      asOf: live ? null : position.price_as_of,
    };
  });
  return {
    cash: portfolio.cash_balance,
    total: positions.reduce((sum, p) => sum + p.value, portfolio.cash_balance),
    pnl: positions.reduce((sum, p) => sum + p.pnl, 0),
    positions,
  };
}

export const dailyChangePercent = (update: PriceUpdate) =>
  ((update.price - update.reference_price) / update.reference_price) * 100;
