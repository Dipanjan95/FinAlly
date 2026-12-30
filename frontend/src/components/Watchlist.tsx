import { useState } from "react";
import { addToWatchlist, removeFromWatchlist } from "@/lib/api";
import { formatPercent, toneOf } from "@/lib/format";
import type { Prices, WatchlistEntry } from "@/lib/types";
import type { PriceBuffers } from "@/lib/usePriceStream";
import { dailyChangePercent } from "@/lib/valuation";
import { FlashPrice } from "./FlashPrice";
import { EmptyNote, Panel } from "./Panel";
import { Sparkline } from "./Sparkline";

interface WatchlistProps {
  entries: WatchlistEntry[] | null;
  prices: Prices;
  buffers: PriceBuffers;
  selected: string | null;
  onSelect: (ticker: string) => void;
  onChange: () => Promise<void>;
}

export function Watchlist(props: WatchlistProps) {
  const { entries, prices, buffers, selected, onSelect, onChange } = props;
  const [ticker, setTicker] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function run(change: () => Promise<unknown>): Promise<boolean> {
    setError(null);
    try {
      await change();
      return true;
    } catch (e) {
      setError((e as Error).message);
      return false;
    } finally {
      await onChange();
    }
  }

  async function add(event: React.FormEvent) {
    event.preventDefault();
    if (await run(() => addToWatchlist(ticker))) setTicker("");
  }

  return (
    <Panel title="Watchlist" className="[grid-area:watch]">
      <div className="min-h-0 flex-1 overflow-y-auto">
        {entries?.length === 0 && <EmptyNote>Add a ticker below to follow its price.</EmptyNote>}
        {!!entries?.length && (
          <table className="w-full">
            <thead className="sr-only">
              <tr>
                <th>Ticker</th>
                <th>Since page load</th>
                <th>Price</th>
                <th>Change today</th>
                <th>Remove</th>
              </tr>
            </thead>
            <tbody>
              {entries.map(({ ticker }) => {
                const update = prices[ticker];
                const change = update && dailyChangePercent(update);
                const isSelected = ticker === selected;
                return (
                  <tr
                    key={ticker}
                    onClick={() => onSelect(ticker)}
                    className={`group h-9 cursor-pointer border-l-3 hover:bg-raised ${
                      isSelected ? "border-focus bg-raised" : "border-transparent"
                    }`}
                  >
                    <td className="pl-2">
                      <button
                        type="button"
                        aria-pressed={isSelected}
                        className={`font-semibold [font-stretch:90%] ${isSelected ? "text-focus" : ""}`}
                      >
                        {ticker}
                      </button>
                    </td>
                    <td>
                      <Sparkline
                        points={buffers[ticker] ?? []}
                        color={change && change < 0 ? "var(--color-down)" : "var(--color-up)"}
                      />
                    </td>
                    {update ? (
                      <>
                        <td className="text-right">
                          <FlashPrice price={update.price} />
                        </td>
                        <td className={`figures w-17 text-right ${toneOf(Number(change.toFixed(2)))}`}>
                          {formatPercent(change)}
                        </td>
                      </>
                    ) : (
                      <td colSpan={2} className="pr-1 text-right text-muted">
                        No price yet
                      </td>
                    )}
                    <td className="w-8 text-center">
                      <button
                        type="button"
                        aria-label={`Remove ${ticker} from the watchlist`}
                        onClick={(event) => {
                          event.stopPropagation();
                          void run(() => removeFromWatchlist(ticker));
                        }}
                        className="px-1.5 text-base text-muted hover:text-ink"
                      >
                        ×
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
      <form onSubmit={add} className="flex gap-2 border-t border-line p-2">
        <input
          aria-label="Ticker to add"
          placeholder="Add a ticker, e.g. PYPL"
          value={ticker}
          onChange={(event) => setTicker(event.target.value.toUpperCase())}
          className="field min-w-0 flex-1"
        />
        <button type="submit" disabled={!ticker.trim()} className="submit">
          Add
        </button>
      </form>
      {error && (
        <p role="alert" className="px-3 pb-2 text-down">
          {error}
        </p>
      )}
    </Panel>
  );
}
