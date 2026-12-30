import { useCallback, useEffect, useRef, useState } from "react";
import { getHistory, getPortfolio, getWatchlist } from "./api";

const HISTORY_INTERVAL = 30_000;

/** Data from one endpoint. Only the newest request counts, so a slow old one can't undo it. */
function useResource<T>(load: () => Promise<T>) {
  const [data, setData] = useState<T | null>(null);
  const [failed, setFailed] = useState(false);
  const newest = useRef(0);

  const reload = useCallback(async () => {
    const request = ++newest.current;
    try {
      const result = await load();
      if (request !== newest.current) return;
      setData(result);
      setFailed(false);
    } catch {
      if (request === newest.current) setFailed(true);
    }
  }, [load]);

  return { data, failed, reload };
}

/** The portfolio, watchlist and value history. Reloads them each time the stream connects. */
export function useAccount(connections: number) {
  const { data: portfolio, failed: portfolioFailed, reload: reloadPortfolio } =
    useResource(getPortfolio);
  const { data: watchlist, failed: watchlistFailed, reload: reloadWatchlist } =
    useResource(getWatchlist);
  const { data: history, reload: reloadHistory } = useResource(getHistory);

  const refresh = useCallback(async () => {
    await Promise.all([reloadPortfolio(), reloadWatchlist(), reloadHistory()]);
  }, [reloadPortfolio, reloadWatchlist, reloadHistory]);

  useEffect(() => {
    void refresh();
  }, [refresh, connections]);

  useEffect(() => {
    const timer = setInterval(reloadHistory, HISTORY_INTERVAL);
    return () => clearInterval(timer);
  }, [reloadHistory]);

  return {
    portfolio,
    watchlist,
    history,
    loadFailed: portfolioFailed || watchlistFailed,
    refresh,
    reloadWatchlist,
  };
}
