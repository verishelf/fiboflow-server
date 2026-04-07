/**
 * Client-side penny watchlist mirror. The source of truth is the server file
 * `server/data/penny_watchlist.json` updated by POST /penny-watchlist/scan or the
 * daily scheduler (PENNY_SCAN_SCHEDULER_ENABLED).
 *
 * Call `replacePennyWatchlist()` after `getPennyWatchlist()` so PennyStockMode stays in sync.
 */

export interface PennyWatchlistItem {
  symbol: string;
  price: number;
  volume: number;
  changePercent: number;
  score: number;
  avgVolumeSma20?: number;
  spreadPct?: number;
}

/** Mutable list, sorted by score descending when refreshed from the server. */
export const pennyWatchlist: PennyWatchlistItem[] = [];

export function replacePennyWatchlist(rows: PennyWatchlistItem[]): void {
  pennyWatchlist.length = 0;
  for (const r of rows) {
    pennyWatchlist.push({ ...r });
  }
  pennyWatchlist.sort((a, b) => b.score - a.score);
}
