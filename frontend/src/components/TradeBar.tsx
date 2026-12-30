import { useRef, useState } from "react";
import { placeTrade, RequestError } from "@/lib/api";
import { formatMoney, formatPrice, formatQuantity } from "@/lib/format";
import { RequestIds } from "@/lib/requestId";
import type { Prices, Side } from "@/lib/types";
import type { LivePosition } from "@/lib/valuation";

interface TradeBarProps {
  ticker: string;
  onTickerChange: (ticker: string) => void;
  prices: Prices;
  positions: LivePosition[];
  /** Called after every attempt, because a failed trade can still change the watchlist. */
  onTraded: () => Promise<void>;
}

export function TradeBar({ ticker, onTickerChange, prices, positions, onTraded }: TradeBarProps) {
  const [quantity, setQuantity] = useState("");
  const [sending, setSending] = useState(false);
  const [result, setResult] = useState<{ text: string; failed: boolean } | null>(null);
  const requestIds = useRef(new RequestIds());

  const symbol = ticker.trim();
  const amount = Number(quantity);
  const price = prices[symbol]?.price;
  const held = positions.find((p) => p.ticker === symbol)?.quantity ?? 0;

  function edited() {
    requestIds.current.settle();
    setResult(null);
  }

  async function trade(side: Side) {
    if (!symbol || !(amount > 0)) {
      setResult({ text: "Enter a ticker and a quantity above zero.", failed: true });
      return;
    }
    setSending(true);
    setResult(null);
    try {
      const requestId = requestIds.current.idFor(`${side} ${amount} ${symbol}`);
      const { trade } = await placeTrade(requestId, symbol, side, amount);
      requestIds.current.settle();
      const verb = side === "buy" ? "Bought" : "Sold";
      setResult({
        text: `${verb} ${formatQuantity(trade.quantity)} ${trade.ticker} at ${formatMoney(trade.price)}`,
        failed: false,
      });
      setQuantity("");
    } catch (e) {
      const { message, answered } = e as RequestError;
      if (answered) requestIds.current.settle();
      const button = side === "buy" ? "Buy" : "Sell";
      setResult({
        text: answered ? message : `${message} Press ${button} again: it won't trade twice.`,
        failed: true,
      });
    } finally {
      setSending(false);
      await onTraded();
    }
  }

  const hint =
    price === undefined
      ? "Fills at the current price"
      : amount > 0
        ? `About ${formatMoney(amount * price)} at ${formatPrice(price)}`
        : `Current price ${formatPrice(price)}`;

  return (
    <form
      aria-label="Trade"
      onSubmit={(event) => {
        event.preventDefault();
        void trade("buy");
      }}
      className="flex flex-wrap items-center gap-2 border-t border-line px-3 py-2"
    >
      <input
        aria-label="Ticker"
        placeholder="Ticker"
        value={ticker}
        onChange={(event) => {
          edited();
          onTickerChange(event.target.value.toUpperCase());
        }}
        className="field w-24 font-semibold"
      />
      <input
        aria-label="Quantity"
        placeholder="Quantity"
        inputMode="decimal"
        value={quantity}
        onChange={(event) => {
          edited();
          setQuantity(event.target.value);
        }}
        className="field figures w-28"
      />
      <button type="submit" disabled={sending} className="submit px-5">
        Buy
      </button>
      <button type="button" disabled={sending} onClick={() => trade("sell")} className="submit px-5">
        Sell
      </button>
      <p role="status" className={`figures min-w-40 flex-1 pl-1 ${result ? "" : "text-muted"}`}>
        {result ? (
          <span className={result.failed ? "text-down" : ""}>{result.text}</span>
        ) : (
          <>
            {hint}
            {held > 0 && `, you hold ${formatQuantity(held)}`}
          </>
        )}
      </p>
    </form>
  );
}
