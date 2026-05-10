/**
 * Browser-safe API client for the Fiboflow FastAPI server.
 * Set NEXT_PUBLIC_API_URL and optional NEXT_PUBLIC_API_BEARER_TOKEN in .env.local
 * (same semantics as the Expo app’s EXPO_PUBLIC_* vars).
 */

import type {
  AccountInfo,
  AiAssetsResponse,
  AppSettingsResponse,
  AutoTogglePayload,
  ExitReasonAttributionResponse,
  LiveTogglePayload,
  PerformanceInsightsResponse,
  PerformanceRow,
  PortfolioHistoryResponse,
  PositionRow,
  SettingsPatch,
  TradeRow,
  TraderActivityResponse,
  TraderStatusSnapshot,
} from '@/lib/types';

function baseUrl(): string {
  const u =
    (typeof process !== 'undefined' && process.env.NEXT_PUBLIC_API_URL?.trim()) ||
    'http://127.0.0.1:8000';
  return u.replace(/\/$/, '');
}

function authHeaders(): HeadersInit {
  const h: HeadersInit = { 'Content-Type': 'application/json' };
  const t = process.env.NEXT_PUBLIC_API_BEARER_TOKEN?.trim();
  if (t) (h as Record<string, string>)['Authorization'] = `Bearer ${t}`;
  return h;
}

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public body?: string,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

async function parseResponse<T>(res: Response): Promise<T> {
  const text = await res.text();
  if (!res.ok) {
    throw new ApiError(text || res.statusText, res.status, text);
  }
  if (!text) return {} as T;
  try {
    return JSON.parse(text) as T;
  } catch {
    return {} as T;
  }
}

export async function apiGet<T>(path: string): Promise<T> {
  const res = await fetch(`${baseUrl()}${path}`, {
    headers: authHeaders(),
    cache: 'no-store',
  });
  return parseResponse<T>(res);
}

export async function apiGetParams<T>(path: string, params: Record<string, string | number>): Promise<T> {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined) continue;
    q.set(k, String(v));
  }
  const qs = q.toString();
  const res = await fetch(`${baseUrl()}${path}${qs ? `?${qs}` : ''}`, {
    headers: authHeaders(),
    cache: 'no-store',
  });
  return parseResponse<T>(res);
}

export async function apiPost<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`${baseUrl()}${path}`, {
    method: 'POST',
    headers: authHeaders(),
    body: JSON.stringify(body),
    cache: 'no-store',
  });
  return parseResponse<T>(res);
}

export function getConfiguredApiBase(): string {
  return baseUrl();
}

export const fiboflowApi = {
  getAccount: () => apiGet<AccountInfo>('/account'),
  getPositions: () => apiGet<PositionRow[]>('/positions'),
  getSettings: () => apiGet<AppSettingsResponse>('/settings'),
  getTraderStatus: () => apiGet<TraderStatusSnapshot>('/trader/status'),
  getTraderActivity: () => apiGet<TraderActivityResponse>('/trader/activity'),
  getTrades: (limit = 80) => apiGetParams<TradeRow[]>('/trades', { limit }),
  getPerformance: () => apiGet<PerformanceRow | PerformanceRow[]>('/performance'),
  getPerformanceByExitReason: (params?: { limit?: number; days?: number }) =>
    apiGetParams<ExitReasonAttributionResponse>('/performance/by-exit-reason', {
      limit: params?.limit ?? 400,
      ...(params?.days != null ? { days: params.days } : {}),
    }),
  getPortfolioHistory: (params?: { period?: string; timeframe?: string }) =>
    apiGetParams<PortfolioHistoryResponse>('/portfolio/history', {
      period: params?.period ?? '1W',
      ...(params?.timeframe ? { timeframe: params.timeframe } : {}),
    }),
  getPerformanceInsights: (days = 14, slippage_days = 7) =>
    apiGetParams<PerformanceInsightsResponse>('/performance/insights', { days, slippage_days }),
  getAiAssets: () => apiGet<AiAssetsResponse>('/ai-assets'),
  patchSettings: (body: SettingsPatch) => apiPost<AppSettingsResponse>('/settings', body),
  setAutoTrade: (body: AutoTogglePayload) => apiPost<AppSettingsResponse>('/auto-trade-toggle', body),
  setLiveMode: (body: LiveTogglePayload) => apiPost<AppSettingsResponse>('/live-toggle', body),
};
