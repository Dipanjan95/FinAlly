"use client";

import { useCallback, useState } from "react";
import type { Portfolio } from "@/lib/types";
import { useAccount } from "@/lib/useAccount";
import { useIsWide } from "@/lib/useIsWide";
import { usePriceStream } from "@/lib/usePriceStream";
import { valuePortfolio } from "@/lib/valuation";
import { ChatPanel } from "./ChatPanel";
import { Header } from "./Header";
import { Heatmap } from "./Heatmap";
import { PositionsTable } from "./PositionsTable";
import { PriceChart } from "./PriceChart";
import { TradeBar } from "./TradeBar";
import { ValueChart } from "./ValueChart";
import { Watchlist } from "./Watchlist";

const NOTHING: Portfolio["positions"] = [];

export function Workstation() {
  const stream = usePriceStream();
  const { prices, buffers } = stream;
  const account = useAccount(stream.connections);
  const { watchlist } = account;

  const portfolio = account.portfolio && valuePortfolio(account.portfolio, prices);
  const positions = portfolio?.positions ?? [];

  // Fall back to the top of the watchlist when the chosen ticker is no longer tracked
  const tickers = [...(watchlist ?? []), ...(account.portfolio?.positions ?? NOTHING)].map(
    (entry) => entry.ticker,
  );
  const [chosen, setChosen] = useState<string | null>(null);
  const selected = chosen && tickers.includes(chosen) ? chosen : (tickers[0] ?? null);

  // The trade bar follows the selected ticker until the user types a different one
  const [typedTicker, setTypedTicker] = useState<string | null>(null);
  const select = (ticker: string) => {
    setChosen(ticker);
    setTypedTicker(null);
  };

  // Open by default only where it fits beside everything else
  const isWide = useIsWide();
  const [chatChoice, setChatChoice] = useState<boolean | null>(null);
  const chatOpen = chatChoice ?? isWide;
  const closeChat = useCallback(() => setChatChoice(false), []);

  const warning = findWarning(stream, account.loadFailed, tickers.length > 0);

  return (
    <div className="flex min-h-dvh flex-col xl:h-dvh">
      <Header
        portfolio={portfolio}
        status={stream.status}
        chatOpen={chatOpen}
        onToggleChat={() => setChatChoice(!chatOpen)}
      />
      {warning && (
        <p role="alert" className="border-b border-line bg-focus px-3 py-1.5 font-medium text-ground">
          {warning}
        </p>
      )}
      <main className="workspace min-h-0 flex-1">
        <section aria-label="Chart and trading" className="flex min-h-0 min-w-0 flex-col overflow-hidden bg-panel [grid-area:chart]">
          <PriceChart
            ticker={selected}
            update={selected ? prices[selected] : undefined}
            points={(selected && buffers[selected]) || []}
          />
          <TradeBar
            ticker={typedTicker ?? selected ?? ""}
            onTickerChange={setTypedTicker}
            prices={prices}
            positions={positions}
            onTraded={account.refresh}
          />
        </section>
        <Watchlist
          entries={watchlist}
          prices={prices}
          buffers={buffers}
          selected={selected}
          onSelect={select}
          onChange={account.reloadWatchlist}
        />
        <Heatmap positions={positions} selected={selected} onSelect={select} />
        <ValueChart history={account.history} />
        <PositionsTable positions={positions} selected={selected} onSelect={select} />
        <ChatPanel
          onReply={account.refresh}
          onClose={closeChat}
          className={`${chatOpen ? "flex" : "hidden"} fixed inset-y-0 right-0 z-10 w-80 max-w-[85vw] border-l border-line xl:static xl:border-0 xl:[grid-area:chat]`}
        />
      </main>
    </div>
  );
}

function findWarning(
  stream: ReturnType<typeof usePriceStream>,
  loadFailed: boolean,
  hasTickers: boolean,
): string | null {
  if (loadFailed) return "Your portfolio couldn't be updated. It reloads when the server is back.";
  if (stream.stale) return "Prices are out of date: nothing new has arrived for over a minute.";
  if (stream.waitedForPrices && hasTickers && Object.keys(stream.prices).length === 0) {
    return "No prices have arrived. If you use a Massive API key, check that its plan includes snapshots (Stocks Starter or higher).";
  }
  return null;
}
