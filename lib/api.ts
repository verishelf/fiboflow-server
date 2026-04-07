import axios, { type AxiosInstance, isAxiosError } from 'axios';
import Constants from 'expo-constants';

import type {
    AccountInfo,
    AiAssetsResponse,
    AppSettingsResponse,
    AutoTogglePayload,
    DashboardChatMessage,
    DashboardChatResponse,
    LiveTogglePayload,
    PerformanceAnalyticsResponse,
    PerformanceRow,
    PennyWatchlistResponse,
    PortfolioHistoryResponse,
    PositionRow,
    ProfileStatsResponse,
    SelectedAssetsPayload,
    SettingsPatch,
    StrategyEngineEvaluateResponse,
    TickerMarqueeResponse,
    TradeRow,
    TraderActivityResponse,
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

function client(): AxiosInstance {
  return axios.create({
    baseURL: baseUrl(),
    timeout: 20_000,
    headers: { 'Content-Type': 'application/json' },
  });
}

const http = client();

export async function getAccount(): Promise<AccountInfo> {
  const { data } = await http.get<AccountInfo>('/account');
  return data;
}

export async function getPositions(): Promise<PositionRow[]> {
  const { data } = await http.get<PositionRow[]>('/positions');
  return data;
}

export async function getTrades(params?: {
  strategy?: string;
  paper_or_live?: string;
  limit?: number;
  since?: string;
  until?: string;
}): Promise<TradeRow[]> {
  const { data } = await http.get<TradeRow[]>('/trades', { params });
  return data;
}

export async function getPerformance(strategy?: string): Promise<PerformanceRow | PerformanceRow[]> {
  const { data } = await http.get<PerformanceRow | PerformanceRow[]>('/performance', {
    params: strategy ? { strategy } : undefined,
  });
  return data;
}

export async function getPerformanceAnalytics(params?: {
  limit?: number;
  /** Last N days UTC (alternative to explicit since/until on server) */
  days?: number;
  since?: string;
  until?: string;
}): Promise<PerformanceAnalyticsResponse> {
  const { data } = await http.get<PerformanceAnalyticsResponse>('/performance/analytics', { params });
  return data;
}

/** Q-engine benchmark curve + metrics (same as server/scripts/backtest_qengine.py). */
export async function getQengineBacktestReport(params?: {
  symbol?: string;
  lookback_days?: number;
}): Promise<Record<string, unknown>> {
  const { data } = await http.get<Record<string, unknown>>('/qengine/backtest-report', { params });
  return data;
}

export async function getSettings(): Promise<AppSettingsResponse> {
  const { data } = await http.get<AppSettingsResponse>('/settings');
  return data;
}

export async function getTraderStatus(): Promise<TraderStatusSnapshot> {
  const { data } = await http.get<TraderStatusSnapshot>('/trader/status');
  return data;
}

export async function getTraderActivity(): Promise<TraderActivityResponse> {
  const { data } = await http.get<TraderActivityResponse>('/trader/activity');
  return data;
}

export async function getTickerMarquee(): Promise<TickerMarqueeResponse> {
  const { data } = await http.get<TickerMarqueeResponse>('/ticker-marquee');
  return data;
}

export async function getAiAssets(): Promise<AiAssetsResponse> {
  const { data } = await http.get<AiAssetsResponse>('/ai-assets');
  return data;
}

export async function postSelectedAssets(body: SelectedAssetsPayload): Promise<AppSettingsResponse> {
  const { data } = await http.post<AppSettingsResponse>('/selected-assets', body);
  return data;
}

export async function getPennyWatchlist(): Promise<PennyWatchlistResponse> {
  const { data } = await http.get<PennyWatchlistResponse>('/penny-watchlist');
  return data;
}

/** Triggers full Alpaca penny universe scan (may take several minutes). */
export async function postPennyWatchlistScan(): Promise<Record<string, unknown>> {
  const { data } = await http.post<Record<string, unknown>>('/penny-watchlist/scan', {}, { timeout: 600_000 });
  return data;
}

export async function getPortfolioHistory(params?: {
  period?: string;
  timeframe?: string;
}): Promise<PortfolioHistoryResponse> {
  const { data } = await http.get<PortfolioHistoryResponse>('/portfolio/history', { params });
  return data;
}

export async function getProfileStats(): Promise<ProfileStatsResponse> {
  const { data } = await http.get<ProfileStatsResponse>('/profile/stats');
  return data;
}

export async function patchSettings(body: SettingsPatch): Promise<AppSettingsResponse> {
  const { data } = await http.post<AppSettingsResponse>('/settings', body);
  return data;
}

export async function setAutoTrade(body: AutoTogglePayload): Promise<AppSettingsResponse> {
  const { data } = await http.post<AppSettingsResponse>('/auto-trade-toggle', body);
  return data;
}

export async function setLiveMode(body: LiveTogglePayload): Promise<AppSettingsResponse> {
  const { data } = await http.post<AppSettingsResponse>('/live-toggle', body);
  return data;
}

export function getApiBaseUrl(): string {
  return baseUrl();
}

export async function getStrategyEngineEvaluate(
  symbol?: string,
): Promise<StrategyEngineEvaluateResponse> {
  const { data } = await http.get<StrategyEngineEvaluateResponse>('/strategy-engine/evaluate', {
    params: symbol ? { symbol } : undefined,
  });
  return data;
}

export async function getStrategyEngineIndicators(symbol?: string): Promise<Record<string, number>> {
  const { data } = await http.get<Record<string, number>>('/strategy-engine/indicators', {
    params: symbol ? { symbol } : undefined,
  });
  return data;
}

export async function postStrategyEngineBacktest(body: {
  symbol: string;
  strategy_keys?: string[];
  lookback_days?: number;
}): Promise<{ trades?: number; wins?: number; win_rate?: number | null; pnl_proxy?: number; error?: string }> {
  const { data } = await http.post('/strategy-engine/backtest', body);
  return data;
}

export async function postDashboardChat(body: {
  messages: DashboardChatMessage[];
}): Promise<DashboardChatResponse> {
  const { data } = await http.post<DashboardChatResponse>('/dashboard/chat', body, {
    timeout: 120_000,
  });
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
