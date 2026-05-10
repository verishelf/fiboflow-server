import axios, { type AxiosInstance, isAxiosError } from 'axios';
import Constants from 'expo-constants';

import type {
    AccountInfo,
    AiAssetsResponse,
    AppSettingsResponse,
    AutoTogglePayload,
    BarsResponse,
    DashboardChatMessage,
    DashboardChatResponse,
    ExitReasonAttributionResponse,
    LiveTogglePayload,
    PennyWatchlistResponse,
  PerformanceAnalyticsResponse,
  PerformanceRow,
  PortfolioHistoryResponse,
  PositionRow,
  ProfileStatsResponse,
  PerformanceInsightsResponse,
  SelectedAssetsPayload,
    SettingsPatch,
    SlippageSummaryResponse,
    StrategyEngineEvaluateResponse,
    TickerMarqueeResponse,
    TradeRow,
    TraderActivityResponse,
    TraderActivityHistoryResponse,
    TraderStatusSnapshot,
} from '@/lib/types';

function baseUrl(): string {
  // Prefer .env: EXPO_PUBLIC_API_URL=http://192.168.x.x:8000 (restart Metro after change)
  const fromEnv =
    typeof process !== 'undefined' && process.env.EXPO_PUBLIC_API_URL
      ? String(process.env.EXPO_PUBLIC_API_URL).trim()
      : '';
  if (fromEnv) return fromEnv.replace(/\/$/, '');

  const fromExtra = Constants.expoConfig?.extra?.apiUrl as string | undefined;
  if (fromExtra) return fromExtra.replace(/\/$/, '');
  return 'http://127.0.0.1:8000';
}

function apiBearerToken(): string {
  const fromEnv =
    typeof process !== 'undefined' && process.env.EXPO_PUBLIC_API_BEARER_TOKEN
      ? String(process.env.EXPO_PUBLIC_API_BEARER_TOKEN).trim()
      : '';
  if (fromEnv) return fromEnv;
  const fromExtra = Constants.expoConfig?.extra?.apiBearerToken as string | undefined;
  return (fromExtra || '').trim();
}

function client(): AxiosInstance {
  const token = apiBearerToken();
  return axios.create({
    baseURL: baseUrl(),
    timeout: 20_000,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
  });
}

const http = client();

/* ----------------------------------------------------------------------------
 * Tiny TTL + stale-while-revalidate cache for GET endpoints.
 *
 * Why: every screen used to refetch from scratch on focus + interval, even when
 * an identical request had just resolved on another screen. We keep the same
 * call sites (`getAccount()` etc.) but route reads through `cachedGet`, which:
 *   - Returns the cached value immediately if it is still within `ttlMs`.
 *   - Returns stale data right away when within `staleMs` and revalidates in
 *     the background so the screen still gets fresh data without a flicker.
 *   - De-duplicates concurrent in-flight requests against the same key.
 *
 * Mutations (`patchSettings`, `setAutoTrade`, etc.) call `invalidateCache(prefix)`
 * so the next read pulls fresh data from the server.
 * -------------------------------------------------------------------------- */

interface CacheEntry<T> {
  value: T;
  fetchedAt: number;
}

interface CachedGetOptions {
  /** Treat the cached value as fresh (no network) for this many ms. */
  ttlMs: number;
  /**
   * Beyond `ttlMs`, return stale data immediately and revalidate in the
   * background. After `ttlMs + staleMs` the cache is dropped and the call
   * blocks on a fresh network response. Defaults to `ttlMs * 4`.
   */
  staleMs?: number;
}

const responseCache = new Map<string, CacheEntry<unknown>>();
const inflight = new Map<string, Promise<unknown>>();
/** Bumped when `invalidateCache` runs so in-flight GETs skip writing superseded responses. */
const cacheEpoch = new Map<string, number>();

function cacheKey(path: string, params?: Record<string, unknown>): string {
  if (!params) return path;
  const cleaned: Record<string, unknown> = {};
  for (const k of Object.keys(params).sort()) {
    const v = params[k];
    if (v === undefined) continue;
    cleaned[k] = v;
  }
  return `${path}?${JSON.stringify(cleaned)}`;
}

async function cachedGet<T>(
  path: string,
  params: Record<string, unknown> | undefined,
  opts: CachedGetOptions,
): Promise<T> {
  const key = cacheKey(path, params);
  const ttl = Math.max(0, opts.ttlMs);
  const stale = Math.max(0, opts.staleMs ?? ttl * 4);
  const now = Date.now();
  const cached = responseCache.get(key) as CacheEntry<T> | undefined;
  const age = cached ? now - cached.fetchedAt : Infinity;

  if (cached && age <= ttl) {
    return cached.value;
  }

  const fetchFresh = async (): Promise<T> => {
    const existing = inflight.get(key) as Promise<T> | undefined;
    if (existing) return existing;
    const p = (async () => {
      try {
        const maxAttempts = 5;
        for (let attempt = 0; attempt < maxAttempts; attempt++) {
          const startEpoch = cacheEpoch.get(key) ?? 0;
          const { data } = await http.get<T>(path, params ? { params } : undefined);
          if ((cacheEpoch.get(key) ?? 0) !== startEpoch) {
            continue;
          }
          responseCache.set(key, { value: data, fetchedAt: Date.now() });
          return data;
        }
        const { data } = await http.get<T>(path, params ? { params } : undefined);
        responseCache.set(key, { value: data, fetchedAt: Date.now() });
        return data;
      } finally {
        inflight.delete(key);
      }
    })();
    inflight.set(key, p);
    return p;
  };

  if (cached && age <= ttl + stale) {
    void fetchFresh().catch(() => undefined);
    return cached.value;
  }

  return fetchFresh();
}

/** Drop every cached GET whose key starts with `prefix` (typically the path). */
export function invalidateCache(prefix: string): void {
  const keys = new Set([
    ...Array.from(responseCache.keys()).filter((k) => k.startsWith(prefix)),
    ...Array.from(inflight.keys()).filter((k) => k.startsWith(prefix)),
  ]);
  for (const key of keys) {
    cacheEpoch.set(key, (cacheEpoch.get(key) ?? 0) + 1);
    responseCache.delete(key);
  }
}

/** Drop the entire response cache (e.g. on logout / base URL change). */
export function clearApiCache(): void {
  responseCache.clear();
  inflight.clear();
  cacheEpoch.clear();
}

/** Cache settles after a write that affects most of the dashboard surface. */
function invalidateSettingsSurface(): void {
  invalidateCache('/settings');
  invalidateCache('/ai-assets');
  invalidateCache('/profile/stats');
  invalidateCache('/trader/status');
  invalidateCache('/trader/activity');
  invalidateCache('/trader/activity/history');
  invalidateCache('/performance/insights');
}

export async function getAccount(): Promise<AccountInfo> {
  return cachedGet<AccountInfo>('/account', undefined, { ttlMs: 4_000, staleMs: 20_000 });
}

export async function getPositions(): Promise<PositionRow[]> {
  return cachedGet<PositionRow[]>('/positions', undefined, { ttlMs: 4_000, staleMs: 20_000 });
}

export async function getTrades(params?: {
  strategy?: string;
  paper_or_live?: string;
  limit?: number;
  since?: string;
  until?: string;
}): Promise<TradeRow[]> {
  return cachedGet<TradeRow[]>('/trades', params as Record<string, unknown> | undefined, {
    ttlMs: 5_000,
    staleMs: 30_000,
  });
}

export async function getPerformance(strategy?: string): Promise<PerformanceRow | PerformanceRow[]> {
  return cachedGet<PerformanceRow | PerformanceRow[]>(
    '/performance',
    strategy ? { strategy } : undefined,
    { ttlMs: 10_000, staleMs: 60_000 },
  );
}

export async function getPerformanceAnalytics(params?: {
  limit?: number;
  /** Last N days UTC (alternative to explicit since/until on server) */
  days?: number;
  since?: string;
  until?: string;
}): Promise<PerformanceAnalyticsResponse> {
  return cachedGet<PerformanceAnalyticsResponse>(
    '/performance/analytics',
    params as Record<string, unknown> | undefined,
    { ttlMs: 15_000, staleMs: 120_000 },
  );
}

/** PnL share by structured `decision_json.exit_reason` (Dashboard donut). */
export async function getPerformanceByExitReason(params?: {
  limit?: number;
  days?: number;
  since?: string;
  until?: string;
}): Promise<ExitReasonAttributionResponse> {
  return cachedGet<ExitReasonAttributionResponse>(
    '/performance/by-exit-reason',
    params as Record<string, unknown> | undefined,
    { ttlMs: 15_000, staleMs: 120_000 },
  );
}

/** Average bps slippage vs decision-time price for the last `days` of fills. */
export async function getSlippageSummary(params?: {
  days?: number;
  limit?: number;
}): Promise<SlippageSummaryResponse> {
  return cachedGet<SlippageSummaryResponse>(
    '/performance/slippage',
    params as Record<string, unknown> | undefined,
    { ttlMs: 30_000, staleMs: 120_000 },
  );
}

/** Edge / slippage / parity / regime bundle for the Dashboard insights card. */
export async function getPerformanceInsights(params?: {
  days?: number;
  slippage_days?: number;
}): Promise<PerformanceInsightsResponse> {
  return cachedGet<PerformanceInsightsResponse>(
    '/performance/insights',
    params as Record<string, unknown> | undefined,
    { ttlMs: 30_000, staleMs: 120_000 },
  );
}

/** Recent close bars for a symbol — backs the TradeDetail mini-chart. */
export async function getBars(
  symbol: string,
  params?: { limit?: number; days?: number },
): Promise<BarsResponse> {
  const sym = encodeURIComponent(symbol.trim());
  return cachedGet<BarsResponse>(
    `/bars/${sym}`,
    params as Record<string, unknown> | undefined,
    { ttlMs: 30_000, staleMs: 120_000 },
  );
}

/** Q-engine benchmark curve + metrics (same as server/scripts/backtest_qengine.py). */
export async function getQengineBacktestReport(params?: {
  symbol?: string;
  lookback_days?: number;
}): Promise<Record<string, unknown>> {
  return cachedGet<Record<string, unknown>>(
    '/qengine/backtest-report',
    params as Record<string, unknown> | undefined,
    { ttlMs: 60_000, staleMs: 300_000 },
  );
}

export async function getSettings(): Promise<AppSettingsResponse> {
  return cachedGet<AppSettingsResponse>('/settings', undefined, { ttlMs: 30_000, staleMs: 120_000 });
}

export async function getTraderStatus(): Promise<TraderStatusSnapshot> {
  return cachedGet<TraderStatusSnapshot>('/trader/status', undefined, {
    ttlMs: 4_000,
    staleMs: 20_000,
  });
}

export async function getTraderActivity(): Promise<TraderActivityResponse> {
  return cachedGet<TraderActivityResponse>('/trader/activity', undefined, {
    ttlMs: 2_000,
    staleMs: 12_000,
  });
}

export async function getTraderActivityHistory(
  params?: { limit?: number },
): Promise<TraderActivityHistoryResponse> {
  return cachedGet<TraderActivityHistoryResponse>(
    '/trader/activity/history',
    params as Record<string, unknown> | undefined,
    { ttlMs: 5_000, staleMs: 20_000 },
  );
}

export async function getTickerMarquee(): Promise<TickerMarqueeResponse> {
  return cachedGet<TickerMarqueeResponse>('/ticker-marquee', undefined, {
    ttlMs: 15_000,
    staleMs: 60_000,
  });
}

export async function getAiAssets(): Promise<AiAssetsResponse> {
  return cachedGet<AiAssetsResponse>('/ai-assets', undefined, { ttlMs: 20_000, staleMs: 120_000 });
}

export async function postSelectedAssets(body: SelectedAssetsPayload): Promise<AppSettingsResponse> {
  const { data } = await http.post<AppSettingsResponse>('/selected-assets', body);
  invalidateSettingsSurface();
  return data;
}

export async function getPennyWatchlist(): Promise<PennyWatchlistResponse> {
  return cachedGet<PennyWatchlistResponse>('/penny-watchlist', undefined, {
    ttlMs: 30_000,
    staleMs: 300_000,
  });
}

/** Triggers full Alpaca penny universe scan (may take several minutes). */
export async function postPennyWatchlistScan(): Promise<Record<string, unknown>> {
  const { data } = await http.post<Record<string, unknown>>('/penny-watchlist/scan', {}, { timeout: 600_000 });
  invalidateCache('/penny-watchlist');
  invalidateCache('/ai-assets');
  return data;
}

export async function getPortfolioHistory(params?: {
  period?: string;
  timeframe?: string;
}): Promise<PortfolioHistoryResponse> {
  return cachedGet<PortfolioHistoryResponse>(
    '/portfolio/history',
    params as Record<string, unknown> | undefined,
    { ttlMs: 20_000, staleMs: 120_000 },
  );
}

export async function getProfileStats(): Promise<ProfileStatsResponse> {
  return cachedGet<ProfileStatsResponse>('/profile/stats', undefined, {
    ttlMs: 10_000,
    staleMs: 60_000,
  });
}

export async function patchSettings(body: SettingsPatch): Promise<AppSettingsResponse> {
  const { data } = await http.post<AppSettingsResponse>('/settings', body);
  invalidateSettingsSurface();
  return data;
}

export async function setAutoTrade(body: AutoTogglePayload): Promise<AppSettingsResponse> {
  const { data } = await http.post<AppSettingsResponse>('/auto-trade-toggle', body);
  invalidateSettingsSurface();
  return data;
}

export async function setLiveMode(body: LiveTogglePayload): Promise<AppSettingsResponse> {
  const { data } = await http.post<AppSettingsResponse>('/live-toggle', body);
  invalidateSettingsSurface();
  invalidateCache('/account');
  invalidateCache('/portfolio/history');
  return data;
}

export function getApiBaseUrl(): string {
  return baseUrl();
}

export async function getStrategyEngineEvaluate(
  symbol?: string,
): Promise<StrategyEngineEvaluateResponse> {
  return cachedGet<StrategyEngineEvaluateResponse>(
    '/strategy-engine/evaluate',
    symbol ? { symbol } : undefined,
    { ttlMs: 8_000, staleMs: 60_000 },
  );
}

export async function getStrategyEngineIndicators(symbol?: string): Promise<Record<string, number>> {
  return cachedGet<Record<string, number>>(
    '/strategy-engine/indicators',
    symbol ? { symbol } : undefined,
    { ttlMs: 8_000, staleMs: 60_000 },
  );
}

export async function postStrategyEngineBacktest(body: {
  symbol: string;
  strategy_keys?: string[];
  lookback_days?: number;
}): Promise<StrategyEngineBacktestResult> {
  const { data } = await http.post<StrategyEngineBacktestResult>(
    '/strategy-engine/backtest',
    body,
  );
  return data;
}

export interface StrategyEngineBacktestEquityPoint {
  t: string;
  cum_pnl_pct: number;
  trades: number;
}

export interface StrategyEngineBacktestResult {
  trades?: number;
  wins?: number;
  win_rate?: number | null;
  pnl_pct_sum?: number;
  /** Legacy field still surfaced for older clients. */
  pnl_proxy?: number;
  fee_bps?: number;
  slippage_bps?: number;
  round_trip_cost_pct?: number;
  max_drawdown_pct?: number;
  equity_curve?: StrategyEngineBacktestEquityPoint[];
  error?: string;
}

export async function postDashboardChat(body: {
  messages: DashboardChatMessage[];
}): Promise<DashboardChatResponse> {
  const { data } = await http.post<DashboardChatResponse>('/dashboard/chat', body, {
    timeout: 120_000,
  });
  return data;
}

export interface ManualTradePayload {
  symbol: string;
  side: 'BUY' | 'SELL';
  qty: number;
  strategy?: string;
}

export interface ScannerExitResponse {
  closed: string[];
  skipped: string[];
  failed: string[];
  mode?: string;
}

function invalidateTradeSurface(): void {
  invalidateCache('/positions');
  invalidateCache('/trades');
  invalidateCache('/account');
  invalidateCache('/trader/status');
  invalidateCache('/trader/activity');
  invalidateCache('/trader/activity/history');
  invalidateCache('/portfolio/history');
}

/** Plain market / close via POST /trade (server prefers Alpaca close_position on SELL). */
export async function postManualTrade(
  body: ManualTradePayload,
): Promise<{ order: Record<string, unknown>; mode: string }> {
  const { data } = await http.post<{ order: Record<string, unknown>; mode: string }>('/trade', {
    strategy: body.strategy ?? 'manual',
    symbol: body.symbol,
    side: body.side,
    qty: body.qty,
  });
  invalidateTradeSurface();
  return data;
}

/** One-shot scanner evaluation + exit longs where ranked signal is SELL. */
export async function postScannerExit(): Promise<ScannerExitResponse> {
  const { data } = await http.post<ScannerExitResponse>('/trade/scanner-exit', {}, { timeout: 180_000 });
  invalidateTradeSurface();
  return data;
}

export function formatApiError(e: unknown): string {
  if (isAxiosError(e)) {
    const d = e.response?.data as { detail?: unknown } | undefined;
    if (d?.detail != null) {
      if (typeof d.detail === 'string') return d.detail;
      try {
        return JSON.stringify(d.detail);
      } catch {
        return 'Request failed';
      }
    }
    return e.message;
  }
  if (e instanceof Error) return e.message;
  return 'Request failed';
}
