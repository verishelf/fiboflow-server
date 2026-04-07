import { pennyWatchlist, replacePennyWatchlist, type PennyWatchlistItem } from '../data/watchlist';

/**
 * When `ai_asset_selection.penny_stock_mode` is true on the server, only symbols
 * from the daily penny scan are eligible for auto-trades. This class mirrors that
 * filtering in the app (e.g. UI pre-checks).
 */
export class PennyStockMode {
  private static allow = new Set<string>();

  /** Sync allowlist from API rows; also updates `pennyWatchlist`. */
  static hydrate(rows: PennyWatchlistItem[]): void {
    replacePennyWatchlist(rows);
    PennyStockMode.allow = new Set(rows.map((r) => r.symbol.trim().toUpperCase()).filter(Boolean));
  }

  /** Restrict candidate symbols to the hydrated penny watchlist. */
  static filterSymbols(symbols: string[]): string[] {
    if (PennyStockMode.allow.size === 0) {
      return [];
    }
    const out: string[] = [];
    const seen = new Set<string>();
    for (const raw of symbols) {
      const s = raw.trim().toUpperCase();
      if (!s || seen.has(s) || !PennyStockMode.allow.has(s)) continue;
      seen.add(s);
      out.push(s);
    }
    return out;
  }

  static isAllowed(symbol: string): boolean {
    const s = symbol.trim().toUpperCase();
    return PennyStockMode.allow.size > 0 && PennyStockMode.allow.has(s);
  }

  /** Latest scores from the last hydrate (same reference as `pennyWatchlist`). */
  static snapshot(): readonly PennyWatchlistItem[] {
    return pennyWatchlist;
  }
}
