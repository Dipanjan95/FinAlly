import { useEffect, useState } from "react";
import type { PricePoint, Prices } from "./types";

export const MAX_POINTS = 1000;
export const STALE_AFTER = 60_000;
export const NO_PRICES_AFTER = 20_000;
const REOPEN_AFTER = 5_000;

export type ConnectionStatus = "connected" | "reconnecting" | "disconnected";
export type PriceBuffers = Record<string, PricePoint[]>;

interface Feed {
  prices: Prices;
  buffers: PriceBuffers;
}

/** Replace the prices with a new event, and add a point for each price that is new. */
export function applyEvent(feed: Feed, prices: Prices): Feed {
  const buffers = { ...feed.buffers };
  for (const { ticker, price, timestamp } of Object.values(prices)) {
    const points = buffers[ticker] ?? [];
    if (points.at(-1)?.time !== timestamp) {
      buffers[ticker] = [...points.slice(1 - MAX_POINTS), { time: timestamp, price }];
    }
  }
  return { prices, buffers };
}

/** Live prices from the server, and how healthy the connection is. */
export function usePriceStream() {
  const [feed, setFeed] = useState<Feed>({ prices: {}, buffers: {} });
  const [status, setStatus] = useState<ConnectionStatus>("reconnecting");
  /** How many times the stream has opened, so that data can be reloaded after a gap. */
  const [connections, setConnections] = useState(0);
  const [stale, setStale] = useState(false);
  const [waitedForPrices, setWaitedForPrices] = useState(false);

  useEffect(() => {
    let source: EventSource;
    let staleTimer: ReturnType<typeof setTimeout>;
    let reopenTimer: ReturnType<typeof setTimeout>;

    const watchForSilence = () => {
      clearTimeout(staleTimer);
      staleTimer = setTimeout(() => setStale(true), STALE_AFTER);
    };

    const open = () => {
      source = new EventSource("/api/stream/prices");
      source.onopen = () => {
        setStatus("connected");
        setConnections((count) => count + 1);
      };
      source.onmessage = (event) => {
        const prices: Prices = JSON.parse(event.data);
        setFeed((current) => applyEvent(current, prices));
        setStale(false);
        watchForSilence();
      };
      source.onerror = () => {
        // The browser retries dropped connections, but gives up on an error response
        if (source.readyState === EventSource.CLOSED) {
          setStatus("disconnected");
          reopenTimer = setTimeout(open, REOPEN_AFTER);
        } else {
          setStatus("reconnecting");
        }
      };
    };

    open();
    watchForSilence();
    const waitTimer = setTimeout(() => setWaitedForPrices(true), NO_PRICES_AFTER);
    return () => {
      source.close();
      clearTimeout(staleTimer);
      clearTimeout(reopenTimer);
      clearTimeout(waitTimer);
    };
  }, []);

  return { ...feed, status, connections, stale, waitedForPrices };
}
