import {
  formatMoment,
  formatPercent,
  formatPrice,
  formatQuantity,
  formatSignedMoney,
  toneOf,
} from "@/lib/format";
import type { LivePosition } from "@/lib/valuation";
import { FlashPrice } from "./FlashPrice";
import { EmptyNote, Panel } from "./Panel";

interface PositionsTableProps {
  positions: LivePosition[];
  selected: string | null;
  onSelect: (ticker: string) => void;
}

const columns = ["Ticker", "Quantity", "Average cost", "Price", "Unrealized P&L", "Change"];

export function PositionsTable({ positions, selected, onSelect }: PositionsTableProps) {
  return (
    <Panel title="Positions" className="[grid-area:positions]">
      {positions.length === 0 ? (
        <EmptyNote>You don&rsquo;t own any shares yet. Enter a quantity above and press Buy.</EmptyNote>
      ) : (
        <div className="min-h-0 flex-1 overflow-auto">
          <table className="figures w-full">
            <thead className="sticky top-0 bg-panel text-muted">
              <tr>
                {columns.map((column, i) => (
                  <th
                    key={column}
                    className={`px-2 pb-1 align-bottom font-normal sm:px-3 sm:whitespace-nowrap ${i ? "text-right" : "text-left"}`}
                  >
                    {column}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {positions.map((p) => (
                <tr
                  key={p.ticker}
                  onClick={() => onSelect(p.ticker)}
                  className="h-7 cursor-pointer border-t border-line/60 text-right hover:bg-raised"
                >
                  <td className="px-2 text-left sm:px-3">
                    <button
                      type="button"
                      aria-pressed={p.ticker === selected}
                      className={`font-semibold ${p.ticker === selected ? "text-focus" : ""}`}
                    >
                      {p.ticker}
                    </button>
                  </td>
                  <td className="px-2 sm:px-3">{formatQuantity(p.quantity)}</td>
                  <td className="px-2 sm:px-3">{formatPrice(p.avgCost)}</td>
                  <td className="px-1 whitespace-nowrap sm:px-2">
                    {p.asOf && (
                      <span className="text-muted">as of {formatMoment(new Date(p.asOf))}</span>
                    )}
                    <FlashPrice price={p.price} />
                  </td>
                  <td className={`px-2 sm:px-3 ${toneOf(p.pnl)}`}>{formatSignedMoney(p.pnl)}</td>
                  <td className={`px-2 sm:px-3 ${toneOf(p.pnl)}`}>{formatPercent(p.pnlPercent)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}
