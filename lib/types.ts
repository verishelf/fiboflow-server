export type PaperOrLive = 'paper' | 'live';

export type StrategyKey = 'standard' | 'fibonacci' | 'hybrid' | 'combined';

export interface AccountInfo {
  equity: string;
  cash: string;
  portfolio_value: string;
  buying_power: string;
  status: string;
  paper_or_live: PaperOrLive | OrderModeLabel;
  /** Present when Alpaca is unreachable or keys are missing (see server/.env). */
  detail?: string;
}

/** Effective Alpaca mode used for orders (paper until live gate passes). */
export type OrderModeLabel = 'paper' | 'live';

export interface PositionRow {
  symbol: string;
  qty: string;
  avg_entry_price: string;
  market_value: string;
  unrealized_pl: string;
}

export interface TradeRow {
  id?: string;
  user_id?: string;
  strategy: string;
  paper_or_live: PaperOrLive;
  side: string;
  symbol: string;
  qty: number | string | null;
  price: number | string | null;
  pnl: number | string | null;
  status?: string | null;
  external_id?: string | null;
  created_at?: string;
  /** Server attribution JSON (gates, signal, sizing) when present */
  decision_json?: Record<string, unknown> | null;
}

export interface PerformanceRow {
  strategy: string;
  win_rate: number;
  drawdown: number;
  total_pnl: number;
  trades_count: number;
  updated_at?: string;
}

/** Per-strategy trade-history analytics (GET /performance/analytics). */
export interface StrategyRegimeStat {
  regime: string;
  trades: number;
  pnl_sum: number;
}

export interface StrategyAnalyticsRow {
  strategy: string;
  sample_trades: number;
  trades_with_pnl: number;
  wins: number;
  losses: number;
  win_rate: number;
  total_pnl: number;
  avg_pnl_per_trade: number;
  avg_win: number | null;
  avg_loss: number | null;
  profit_factor: number | null;
  by_regime: StrategyRegimeStat[];
}

export interface PerformanceAnalyticsWindowMeta {
  start: string | null;
  end: string | null;
  preset_days?: number | null;
}

export interface PerformanceAnalyticsResponse {
  broker_mode: PaperOrLive | string;
  strategies: StrategyAnalyticsRow[];
  date: string;
  window?: PerformanceAnalyticsWindowMeta | null;
}

export interface StrategyToggles {
  standard: boolean;
  fibonacci: boolean;
  hybrid: boolean;
  /** When true, the trading loop uses the multi-asset AI scanner (Dashboard AI / AI+ML metrics). */
  ai_scanner: boolean;
}

/** Normalized server shape: whitelist (empty = all SCAN_ASSETS) + per-symbol auto-trade. */
export interface AiAssetSelection {
  selected_symbols: string[];
  auto_trade_by_symbol: Record<string, boolean>;
  /** When true, bot + AI assets universe is the daily penny watchlist only. */
  penny_stock_mode?: boolean;
}

/** One row from GET /penny-watchlist (Alpaca penny scanner output). */
export interface PennyWatchlistEntry {
  symbol: string;
  price: number;
  volume: number;
  changePercent: number;
  score: number;
  avgVolumeSma20?: number;
  spreadPct?: number;
}

export interface PennyWatchlistMeta {
  symbols_considered?: number;
  symbols_snapshotted?: number;
  valid_count?: number;
  exclusion_counts?: Record<string, number>;
  exclusion_samples?: Record<string, string[]>;
}

export interface PennyWatchlistResponse {
  pennyWatchlist: PennyWatchlistEntry[];
  updated_at?: string | null;
  meta?: PennyWatchlistMeta | null;
}

export interface AiAssetRow {
  symbol: string;
  score: number | null;
  signal: string;
  confidence: number | null;
  regime?: string | null;
  session?: string | null;
  asset_type: 'stock' | 'crypto';
  /** 1-based among scanner-ranked symbols; null when bars/model data not ready yet */
  rank: number | null;
  /** False when symbol is on the watchlist but the scanner had no bar window yet */
  scanner_ready?: boolean;
  /** False when symbol is outside AI_ASSETS_SCAN_MAX batch (no heavy scan this request) */
  in_scan_batch?: boolean;
  /** Among BUY rows, 1 = highest AI profit-priority (qengine sort). */
  ai_profit_rank?: number | null;
  ai_profit_score?: number | null;
  in_top_n: boolean;
  ml_applied: boolean;
  ml_prob_up?: number | null;
  mtf_ok?: boolean | null;
  near_fib_zone?: boolean | null;
  in_selection_whitelist: boolean;
  auto_trade_enabled: boolean;
  ai_selected: boolean;
}

export interface AiAssetsResponse {
  assets: AiAssetRow[];
  universe: string[];
  top_n: number;
  selection: AiAssetSelection;
  /** Mirrors selection.penny_stock_mode for quick layout switches. */
  penny_stock_mode?: boolean;
  /** True when penny mode is on but server/watchlist file has no symbols yet. */
  penny_watchlist_empty?: boolean;
  /** Count of symbols in the penny watchlist file (0 if not in penny mode). */
  penny_watchlist_count?: number;
  /** Symbols that received a full AI scan on this response (rest are list-only placeholders). */
  scored_symbols?: string[];
  scored_symbols_count?: number;
  ai_assets_scan_max?: number;
}

/** Last OpenAI learning cycle (from GET /settings); no API keys exposed. */
export interface AiLearningInfo {
  enabled: boolean;
  openai_configured: boolean;
  interval_sec: number;
  last_suggestion?: {
    created_at?: string;
    strategy_win_rates: Record<string, number>;
    scoring_adjustments: Record<string, unknown>;
    recommended_position_size: Record<string, unknown>;
    market_conditions: Record<string, unknown>;
  } | null;
}

/** Modular day-trading strategy engine (server strategy_engine package). */
export type StrategyEngineMode = 'manual' | 'ai';

export interface StrategyEngineToggles {
  breakout: boolean;
  momentum: boolean;
  scalping: boolean;
  range: boolean;
  gap: boolean;
  pullback: boolean;
}

export interface StrategyEngineConfig {
  mode: StrategyEngineMode;
  /** When mode is ai and auto_execute, the trading loop may place orders from the engine. */
  auto_execute: boolean;
  toggles: StrategyEngineToggles;
  /** Percent of account equity — daily loss halts new engine trades (e.g. 5 = 5%). */
  daily_loss_limit_pct: number;
  max_risk_per_trade_pct: number;
  rr_ratio: number;
  enforce_liquidity: boolean;
}

export interface StrategyEngineComponentRow {
  strategy_id: string;
  signal: string;
  confidence: number;
  entry?: number | null;
  stop_loss?: number | null;
  take_profit?: number | null;
  meta?: Record<string, unknown>;
}

export interface StrategyEngineEvaluateResponse {
  symbol?: string;
  consensus?: string;
  confidence?: number;
  components?: StrategyEngineComponentRow[];
  indicators?: Record<string, number>;
  risk?: Record<string, unknown>;
}

export interface AppSettingsResponse {
  auto_trade: boolean;
  risk_pct: number;
  /** When true (default), server sets default_symbol to the AI scanner name with highest confidence each loop. */
  auto_follow_ai_top_symbol?: boolean;
  strategies: StrategyToggles;
  paper_or_live: PaperOrLive;
  default_symbol: string;
  user_id: string;
  strategy_engine?: StrategyEngineConfig;
  ai_asset_selection?: AiAssetSelection;
  /** When true, server periodically runs ai_learning_cycle and applies nudges to scoring/sizing. */
  ai_learning_enabled?: boolean;
  ai_learning?: AiLearningInfo;
  /** Server has ALPACA_LIVE_KEY + ALPACA_LIVE_SECRET (user may enable live mode). */
  live_eligible: boolean;
  /** Legacy API field; always true — paper metrics do not block live routing. */
  live_paper_gate_skipped?: boolean;
  live_threshold: {
    min_win_rate: number;
    max_drawdown: number;
  };
  live_gate_details?: Record<
    string,
    {
      win_rate: number;
      drawdown: number;
      total_pnl: number;
      trades_count: number;
      wr_ok: boolean;
      dd_ok: boolean;
      eligible: boolean;
    }
  >;
}

export interface AutoTogglePayload {
  enabled: boolean;
}

export interface LiveTogglePayload {
  enabled: boolean;
}

export interface SettingsPatch {
  auto_trade?: boolean;
  risk_pct?: number;
  strategies?: Partial<StrategyToggles>;
  paper_or_live?: PaperOrLive;
  default_symbol?: string;
  auto_follow_ai_top_symbol?: boolean;
  ai_learning_enabled?: boolean;
  /** Partial merge; toggles are merged key-by-key. */
  strategy_engine?: Partial<StrategyEngineConfig> & {
    toggles?: Partial<StrategyEngineToggles>;
  };
}

export interface SelectedAssetsPayload {
  selected_symbols: string[];
  auto_trade_by_symbol: Record<string, boolean>;
  /** Omit to keep server’s current penny mode flag. */
  penny_stock_mode?: boolean;
}

/** One sample from GET /trader/activity (server trading loop ring buffer). */
export interface TraderActivityEvent {
  t?: string;
  auto_trade?: boolean;
  symbol?: string;
  order_mode?: string;
  equity?: number;
  account_status?: string;
  signal?: string;
  strategy_profile?: string;
  bars?: number;
  position_qty?: number;
  note?: string;
}

export interface TraderActivityResponse {
  poll_interval_sec: number;
  events: TraderActivityEvent[];
}

/** Last trading-loop snapshot from the server (poll interval in server config). */
export interface TraderStatusSnapshot {
  last_check_at?: string;
  auto_trade?: boolean;
  symbol?: string;
  note?: string;
  signal?: string;
  strategy_profile?: string;
  bars?: number;
  equity?: number;
  order_mode?: string;
  position_qty?: number;
  hint?: string;
  account_status?: string;
  strategy_engine?: StrategyEngineEvaluateResponse | null;
  strategy_engine_daily_halt?: boolean;
  kill_switch?: boolean;
}

/** Alpaca GET /v2/account/portfolio/history — same series as the broker dashboard chart. */
export interface PortfolioHistoryResponse {
  status: 'ok' | 'error' | 'disconnected';
  paper_or_live?: PaperOrLive | OrderModeLabel;
  period?: string;
  timeframe?: string;
  timestamps: string[];
  equity: number[];
  profit_loss?: number[];
  profit_loss_pct?: (number | null)[];
  detail?: string;
}

export interface TickerMarqueeItem {
  symbol: string;
  price: number | null;
  change_pct: number | null;
}

export interface TickerMarqueeResponse {
  items: TickerMarqueeItem[];
}

/** POST /dashboard/chat — conversation turns (OpenAI on server). */
export interface DashboardChatMessage {
  role: 'user' | 'assistant';
  content: string;
}

export interface DashboardChatResponse {
  reply: string;
}

/** GET /profile/stats — consolidated profile + AI learning transparency. */
export interface ProfileStatsResponse {
  broker_mode: string;
  settings_wants_live: boolean;
  account: AccountInfo;
  all_time_chart: {
    period: string;
    equity_start: number | null;
    first_ts?: string | null;
    equity_now: number;
    change: number | null;
    change_pct: number | null;
    chart_points: number;
    history_status?: string;
  };
  trades_lifetime: {
    count: number;
    closed_with_pnl: number;
    wins: number;
    losses: number;
    realized_pnl_sum: number;
  };
  performance: PerformanceRow[];
  ai_learning: {
    enabled: boolean;
    last_suggestion?: AiLearningInfo['last_suggestion'] | null;
    runtime_active: boolean;
    effective_scanner_min_confidence: number;
    base_opportunity_min_confidence: number;
    max_trades_per_day_from_learning?: number | null;
  };
}
