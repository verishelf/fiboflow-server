"""Load environment — never commit real keys; use server/.env from .env.example."""

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Always load server/.env regardless of process cwd (uvicorn from repo root, IDEs, etc.).
_SERVER_DIR = Path(__file__).resolve().parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_SERVER_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    alpaca_paper_key: str = Field(default="", alias="ALPACA_PAPER_KEY")
    alpaca_paper_secret: str = Field(default="", alias="ALPACA_PAPER_SECRET")
    alpaca_live_key: str = Field(default="", alias="ALPACA_LIVE_KEY")
    alpaca_live_secret: str = Field(default="", alias="ALPACA_LIVE_SECRET")
    # US equities: free Alpaca plans use IEX only; SIP needs Market Data+ / Algo Trader Plus.
    alpaca_stock_feed: str = Field(default="iex", alias="ALPACA_STOCK_FEED")

    supabase_url: str = Field(default="", alias="SUPABASE_URL")
    supabase_service_role: str = Field(default="", alias="SUPABASE_SERVICE_ROLE_KEY")
    supabase_publishable_key: str = Field(
        default="",
        validation_alias=AliasChoices("SUPABASE_PUBLISHABLE_KEY", "SUPABASE_ANON_KEY"),
    )
    default_user_id: str = Field(default="00000000-0000-0000-0000-000000000001", alias="DEFAULT_USER_ID")

    @field_validator("supabase_url", "supabase_service_role", "supabase_publishable_key", mode="before")
    @classmethod
    def _strip_supabase_env(cls, v: object) -> str:
        if v is None:
            return ""
        return str(v).strip()

    default_symbol: str = Field(default="BTC/USD", alias="DEFAULT_SYMBOL")
    poll_interval_sec: float = Field(default=45.0, ge=1.0, le=7200.0, alias="POLL_INTERVAL_SEC")

    # Advisory thresholds for live_gate_details / UI; routing to live no longer depends on these.
    min_win_rate_live: float = Field(default=0.60, alias="MIN_WIN_RATE_LIVE")
    max_drawdown_live: float = Field(default=0.05, alias="MAX_DRAWDOWN_LIVE")
    # Legacy: ignored for routing (live = UI live + live keys). Kept so existing .env does not error.
    live_skip_paper_gate: bool = Field(default=False, alias="LIVE_SKIP_PAPER_GATE")

    # Advisory only (GET /settings live_scale_advisory): paper closed-trade stats vs these thresholds.
    # Does not block live routing. See docs/live-scale-rules.md.
    live_scale_min_paper_trades: int = Field(
        default=30,
        ge=5,
        alias="LIVE_SCALE_MIN_PAPER_TRADES",
    )
    live_scale_min_win_rate: float = Field(
        default=0.52,
        ge=0.0,
        le=1.0,
        alias="LIVE_SCALE_MIN_WIN_RATE",
    )
    live_scale_max_rolling_drawdown: float = Field(
        default=0.12,
        ge=0.0,
        le=1.0,
        alias="LIVE_SCALE_MAX_ROLLING_DRAWDOWN",
    )
    live_scale_lookback_trades: int = Field(
        default=120,
        ge=20,
        le=2000,
        alias="LIVE_SCALE_LOOKBACK_TRADES",
    )

    # Kill switch (scanner + strategy-engine paths): halt new risk if tripped.
    # Higher defaults suit small balances ($25-style) where 3% is ~$0.75 and trips on noise.
    kill_switch_max_daily_dd: float = Field(default=0.25, alias="KILL_SWITCH_MAX_DAILY_DD")
    kill_switch_max_loss_streak: int = Field(default=5, alias="KILL_SWITCH_MAX_LOSS_STREAK")
    # Below this equity cap (USD), ignore daily % drawdown vs start-of-day so ~$25 accounts can keep trading.
    kill_switch_skip_daily_dd_under_usd: float = Field(default=200.0, alias="KILL_SWITCH_SKIP_DAILY_DD_UNDER_USD")

    # Maximum seconds a long position can stay open before the trailing-stop loop
    # force-flattens it. Default 28800s (8 hours intraday). Set to 0 to disable.
    max_position_hold_sec: float = Field(default=28800.0, alias="MAX_POSITION_HOLD_SEC")
    # Cap on simultaneously open positions across all strategies (0 = unlimited).
    # Prevents the auto-trader from opening 12 positions on a strong-signal day and
    # then giving back gains on a single regime change.
    max_open_positions: int = Field(default=8, alias="MAX_OPEN_POSITIONS")
    # Per asset-class concentration cap (e.g. don't let "crypto" or "equity"
    # exceed this fraction of equity). Crypto in particular tends to move as a
    # bucket, so capping the bucket protects against correlated drawdowns.
    max_correlation_bucket_pct: float = Field(
        default=0.60, alias="MAX_CORRELATION_BUCKET_PCT"
    )

    # Multi-asset AI scanner
    ai_scanner_enabled: bool = Field(default=True, alias="AI_SCANNER_ENABLED")
    scan_assets: str = Field(
        default="AAPL,TSLA,BTC/USD,ETH/USD",
        alias="SCAN_ASSETS",
    )
    opportunity_min_confidence: float = Field(default=70.0, alias="OPPORTUNITY_MIN_CONFIDENCE")
    max_asset_exposure_pct: float = Field(default=0.35, alias="MAX_ASSET_EXPOSURE_PCT")
    # Cap US dollar spend per BUY vs total equity (leave cash for fees); used with max_asset_exposure_pct.
    max_equity_spend_fraction: float = Field(default=0.92, alias="MAX_EQUITY_SPEND_FRACTION")
    # Alpaca fractional / notional floor (~$1); below max(min_notional, room) we skip the BUY.
    min_order_notional_usd: float = Field(default=1.0, alias="MIN_ORDER_NOTIONAL_USD")
    scanner_top_n: int = Field(default=3, alias="SCANNER_TOP_N")
    # GET /ai-assets lists all Alpaca symbols; scanner scores at most this many per request (rest are placeholders).
    ai_assets_scan_max: int = Field(default=80, alias="AI_ASSETS_SCAN_MAX")
    alpaca_universe_cache_sec: float = Field(default=900.0, alias="ALPACA_UNIVERSE_CACHE_SEC")

    # Penny stock scanner (NYSE/NASDAQ, Alpaca snapshots + daily watchlist file)
    penny_scan_scheduler_enabled: bool = Field(default=False, alias="PENNY_SCAN_SCHEDULER_ENABLED")
    penny_scan_hour_et: int = Field(default=9, alias="PENNY_SCAN_HOUR_ET", ge=0, le=23)
    penny_scan_minute_et: int = Field(default=30, alias="PENNY_SCAN_MINUTE_ET", ge=0, le=59)
    penny_min_price: float = Field(default=0.30, alias="PENNY_MIN_PRICE")
    penny_max_price: float = Field(default=5.0, alias="PENNY_MAX_PRICE")
    penny_min_avg_volume: float = Field(default=1_000_000.0, alias="PENNY_MIN_AVG_VOLUME")
    penny_max_spread_pct: float = Field(default=0.025, alias="PENNY_MAX_SPREAD_PCT")
    penny_momentum_pct: float = Field(default=0.03, alias="PENNY_MOMENTUM_PCT")
    penny_volume_spike_ratio: float = Field(default=1.5, alias="PENNY_VOLUME_SPIKE_RATIO")
    penny_max_universe_symbols: int = Field(default=5000, alias="PENNY_MAX_UNIVERSE_SYMBOLS")
    penny_snapshot_chunk: int = Field(default=80, alias="PENNY_SNAPSHOT_CHUNK")
    penny_bars_chunk: int = Field(default=40, alias="PENNY_BARS_CHUNK")
    penny_request_pause_sec: float = Field(default=0.15, alias="PENNY_REQUEST_PAUSE_SEC")
    penny_top_n: int = Field(default=10, alias="PENNY_TOP_N")

    # Latency: in-memory bar TTLs (seconds). Lower = fresher data, more API calls.
    bars_cache_ttl_sec: float = Field(default=30.0, alias="BARS_CACHE_TTL_SEC")
    minute_bars_cache_ttl_sec: float = Field(default=20.0, alias="MINUTE_BARS_CACHE_TTL_SEC")

    # ML layer (XGBoost + optional LSTM). Default off until a retrain schedule exists; see
    # docs/runtime-and-optional-subsystems.md — set ML_ENABLED=true after train_qengine_models / refresh.
    ml_enabled: bool = Field(default=False, alias="ML_ENABLED")
    ml_blend_ai_weight: float = Field(default=0.6, alias="ML_BLEND_AI_WEIGHT")
    ml_use_lstm: bool = Field(default=False, alias="ML_USE_LSTM")
    ml_lstm_blend_weight: float = Field(default=0.35, alias="ML_LSTM_BLEND_WEIGHT")
    ml_artifacts_dir: str = Field(default="", alias="ML_ARTIFACTS_DIR")
    ml_label_horizon: int = Field(default=3, alias="ML_LABEL_HORIZON")
    ml_retrain_interval_sec: float = Field(default=86400.0, alias="ML_RETRAIN_INTERVAL_SEC")
    ml_retrain_on_startup: bool = Field(default=False, alias="ML_RETRAIN_ON_STARTUP")
    ml_log_samples: bool = Field(default=True, alias="ML_LOG_SAMPLES")
    ml_xgb_estimators: int = Field(default=120, alias="ML_XGB_ESTIMATORS")
    ml_xgb_max_depth: int = Field(default=5, alias="ML_XGB_MAX_DEPTH")
    ml_xgb_learning_rate: float = Field(default=0.08, alias="ML_XGB_LEARNING_RATE")
    ml_lstm_seq_len: int = Field(default=20, alias="ML_LSTM_SEQ_LEN")
    ml_lstm_epochs: int = Field(default=8, alias="ML_LSTM_EPOCHS")
    ml_promotion_margin: float = Field(
        default=0.005,
        alias="ML_PROMOTION_MARGIN",
        description="Min log-loss improvement vs baseline/previous model required to promote a candidate.",
    )
    ml_promotion_min_auc: float = Field(
        default=0.52,
        alias="ML_PROMOTION_MIN_AUC",
        description="Min walk-forward CV AUC required before a candidate XGB model is promoted.",
    )
    ml_drift_window: int = Field(
        default=200,
        alias="ML_DRIFT_WINDOW",
        description="Rolling window of (prob_up, y_true) pairs used by the drift monitor.",
    )
    ml_drift_horizon_sec: float = Field(
        default=900.0,
        alias="ML_DRIFT_HORIZON_SEC",
        description="Seconds between scoring and label-resolution for live Brier (default 15min).",
    )
    ml_drift_max_brier: float = Field(
        default=0.27,
        alias="ML_DRIFT_MAX_BRIER",
        description="Rolling Brier threshold; above this the live blend zeroes ML weight.",
    )
    ml_drift_max_ks: float = Field(
        default=0.25,
        alias="ML_DRIFT_MAX_KS",
        description="Two-sample KS stat (live prob_up vs baseline) that triggers drift mode.",
    )
    ml_drift_min_samples: int = Field(
        default=60,
        alias="ML_DRIFT_MIN_SAMPLES",
        description="Warm-up sample count before drift evaluation can flip on.",
    )
    bandit_enabled: bool = Field(
        default=False,
        alias="BANDIT_ENABLED",
        description="When True, Thompson-sampling bandit perturbs BUY ranking by (regime,strategy).",
    )
    bandit_explore_weight: float = Field(
        default=0.25,
        alias="BANDIT_EXPLORE_WEIGHT",
        description="0=no perturbation, 1=full Thompson sample replaces base score (clamped).",
    )
    bandit_decay_per_day: float = Field(
        default=0.005,
        alias="BANDIT_DECAY_PER_DAY",
        description="Exponential decay applied to alpha/beta per day so old arms reset over time.",
    )
    news_feature_enabled: bool = Field(
        default=True,
        alias="NEWS_FEATURE_ENABLED",
        description="Pull last-24h Alpaca News headlines and feed sentiment into the ML feature vector.",
    )
    news_cache_ttl_sec: float = Field(
        default=600.0,
        alias="NEWS_CACHE_TTL_SEC",
        description="Per-symbol cache lifetime for news sentiment scoring (10min default).",
    )
    news_max_articles: int = Field(
        default=25,
        alias="NEWS_MAX_ARTICLES",
        description="Headline cap per symbol per call to bound latency on noisy tickers.",
    )
    mtf_stack_enabled: bool = Field(
        default=True,
        alias="MTF_STACK_ENABLED",
        description="When True, hybrid BUYs are gated by a real Daily+1H+5m MTF stack score.",
    )
    mtf_min_score: int = Field(
        default=2,
        alias="MTF_MIN_SCORE",
        description="Min combined MTF score required for a hybrid BUY (max 3 with all 3 timeframes bullish).",
    )
    mtf_cache_ttl_sec: float = Field(
        default=600.0,
        alias="MTF_CACHE_TTL_SEC",
        description="Cache TTL for the Daily+1H bar bias (10min default).",
    )
    corr_buckets_enabled: bool = Field(
        default=True,
        alias="CORR_BUCKETS_ENABLED",
        description="Use 30d rolling correlation matrix (instead of crypto-vs-equity) for the portfolio bucket gate.",
    )
    corr_lookback_days: int = Field(
        default=30,
        alias="CORR_LOOKBACK_DAYS",
        description="Daily-bar lookback used to compute pairwise return correlations.",
    )
    corr_high_threshold: float = Field(
        default=0.70,
        alias="CORR_HIGH_THRESHOLD",
        description="|corr| >= this lumps two symbols into the same correlation bucket.",
    )
    corr_cache_ttl_sec: float = Field(
        default=1800.0,
        alias="CORR_CACHE_TTL_SEC",
        description="Per-symbol cache TTL for daily returns used in the correlation bucket (30min default).",
    )
    execution_limit_first_enabled: bool = Field(
        default=True,
        alias="EXECUTION_LIMIT_FIRST_ENABLED",
        description="When True (equities only), BUYs go through a marketable limit with market-fallback after timeout.",
    )
    execution_limit_timeout_sec: float = Field(
        default=30.0,
        alias="EXECUTION_LIMIT_TIMEOUT_SEC",
        description="Seconds to wait for a limit fill before cancelling and falling back to market.",
    )
    execution_limit_offset_bps: float = Field(
        default=5.0,
        alias="EXECUTION_LIMIT_OFFSET_BPS",
        description="Marketable limit offset above (BUY) / below (SELL) reference price, in basis points.",
    )
    execution_split_enabled: bool = Field(
        default=True,
        alias="EXECUTION_SPLIT_ENABLED",
        description="Split BUYs whose notional exceeds equity_split_threshold_pct into N child orders.",
    )
    execution_split_threshold_pct: float = Field(
        default=0.05,
        alias="EXECUTION_SPLIT_THRESHOLD_PCT",
        description="Notional / equity above this triggers child-order splitting (default 5%).",
    )
    execution_split_children: int = Field(
        default=3,
        alias="EXECUTION_SPLIT_CHILDREN",
        description="How many child orders to create when splitting (clamped 2..5).",
    )
    dynamic_universe_enabled: bool = Field(
        default=False,
        alias="DYNAMIC_UNIVERSE_ENABLED",
        description="When True, scan_assets_list() merges in symbols from the rebuilt dynamic universe file.",
    )
    dynamic_universe_path: str = Field(
        default="dynamic_universe.json",
        alias="DYNAMIC_UNIVERSE_PATH",
        description="JSON file (relative to server/) holding the latest rebuilt universe.",
    )
    dynamic_universe_size: int = Field(
        default=80,
        alias="DYNAMIC_UNIVERSE_SIZE",
        description="Cap on how many symbols the rebuild script writes (top-N by score).",
    )
    dynamic_universe_min_adv_usd: float = Field(
        default=20_000_000.0,
        alias="DYNAMIC_UNIVERSE_MIN_ADV_USD",
        description="Min 30d average daily $ volume for a candidate to enter the universe.",
    )
    dynamic_universe_min_atr_pct: float = Field(
        default=0.012,
        alias="DYNAMIC_UNIVERSE_MIN_ATR_PCT",
        description="Min 14d ATR% (close-relative) — too quiet symbols don't move enough to trade.",
    )
    dynamic_universe_max_atr_pct: float = Field(
        default=0.08,
        alias="DYNAMIC_UNIVERSE_MAX_ATR_PCT",
        description="Max 14d ATR% — caps risk on hyper-volatile names.",
    )
    dynamic_universe_seed: str = Field(
        default="",
        alias="DYNAMIC_UNIVERSE_SEED",
        description="Optional comma-separated candidate seed list. Empty = use Alpaca tradable equities.",
    )
    fundamentals_feature_enabled: bool = Field(
        default=False,
        alias="FUNDAMENTALS_FEATURE_ENABLED",
        description="When True, include market-cap / earnings-distance / sector features in the ML vector.",
    )
    fundamentals_overrides_path: str = Field(
        default="fundamentals.json",
        alias="FUNDAMENTALS_OVERRIDES_PATH",
        description="JSON map of {SYMBOL: {sector, market_cap_usd, next_earnings_iso}} feeding the fundamentals provider.",
    )
    fundamentals_cache_ttl_sec: float = Field(
        default=21_600.0,
        alias="FUNDAMENTALS_CACHE_TTL_SEC",
        description="Per-symbol cache lifetime for fundamentals lookups (default 6h).",
    )

    # OpenAI learning layer (server-only; never expose to clients)
    openai_api_key: str = Field(default="", alias="OPENAI_API_KEY")
    openai_model: str = Field(default="gpt-4-turbo", alias="OPENAI_MODEL")
    ai_learning_interval_sec: float = Field(
        default=3600.0,
        alias="AI_LEARNING_INTERVAL_SEC",
        description="Minimum seconds between OpenAI learning cycles in the trading loop.",
    )
    ai_learning_trade_limit: int = Field(
        default=120,
        alias="AI_LEARNING_TRADE_LIMIT",
        description="Max trades fetched from DB for learning prompts (clamped 20–500).",
    )
    ai_learning_min_trades: int = Field(
        default=24,
        alias="AI_LEARNING_MIN_TRADES",
        description="Skip persisting LLM learning suggestions until at least this many trades exist.",
    )
    ai_learning_min_labeled: int = Field(
        default=8,
        alias="AI_LEARNING_MIN_LABELED",
        description="Minimum trades with PnL outcomes (wins+losses) before applying structured learning.",
    )

    # Q-engine: execution confidence (0–1), move regressor, epsilon rank exploration (extends ML/scanner).
    # Default off until refresh pipeline; scanner still ranks on classical scores when False.
    qengine_enabled: bool = Field(
        default=False,
        alias="QENGINE_ENABLED",
        description="Master switch: rank exploration, execution confidence gate, move model in scanner pipeline.",
    )
    qengine_min_execution_confidence: float = Field(
        default=0.70,
        ge=0.0,
        le=1.0,
        alias="QENGINE_MIN_EXECUTION_CONFIDENCE",
        description="Rows below this execution_confidence get qengine_no_trade. Typical range 0.50–0.85: higher = fewer trades.",
    )
    qengine_epsilon_greedy: float = Field(
        default=0.20,
        ge=0.0,
        le=1.0,
        alias="QENGINE_EPSILON_GREEDY",
        description="Probability of shuffled rank exploration vs profit-sorted order. Typical 0.05–0.35.",
    )
    qengine_move_model_enabled: bool = Field(
        default=True,
        alias="QENGINE_MOVE_MODEL_ENABLED",
        description="When True, blend move-regressor edge into execution / rank scoring where artifacts exist.",
    )
    # When non-empty, require `Authorization: Bearer <value>` (except /health, /docs, /openapi, /redoc). Leave empty for LAN dev.
    api_bearer_token: str = Field(default="", alias="API_BEARER_TOKEN")
    # Supabase Auth JWT secret (Project Settings → API → JWT Secret) — verify `Authorization: Bearer <user_jwt>`.
    supabase_jwt_secret: str = Field(default="", alias="SUPABASE_JWT_SECRET")
    # Optional Fernet key for encrypting Alpaca keys in `trading_settings.alpaca_credentials_enc`.
    # Generate: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    fiboflow_credentials_fernet_key: str = Field(default="", alias="FIBOFLOW_CREDENTIALS_FERNET_KEY")
    # Optional rate limit: max requests per client IP per minute (0 = disabled).
    api_rate_limit_per_minute: int = Field(default=0, ge=0, le=10_000, alias="API_RATE_LIMIT_PER_MINUTE")

    def scan_assets_list(self) -> list[str]:
        parts = [p.strip() for p in self.scan_assets.replace(";", ",").split(",") if p.strip()]
        out = list(parts) if parts else ["AAPL", "TSLA", "BTC/USD", "ETH/USD"]
        if not bool(getattr(self, "dynamic_universe_enabled", False)):
            return out
        seen = {s.upper() for s in out}
        try:
            import json
            from pathlib import Path

            path = Path(self.dynamic_universe_path)
            if not path.is_absolute():
                path = Path(__file__).resolve().parent / path
            if path.exists():
                payload = json.loads(path.read_text(encoding="utf-8"))
                rows = payload.get("symbols") if isinstance(payload, dict) else payload
                if isinstance(rows, list):
                    for row in rows:
                        sym = (
                            row.get("symbol") if isinstance(row, dict) else str(row)
                        )
                        if not sym:
                            continue
                        sym_u = str(sym).strip().upper()
                        if sym_u and sym_u not in seen:
                            seen.add(sym_u)
                            out.append(sym_u)
        except Exception:
            pass
        return out


@lru_cache
def get_settings() -> Settings:
    return Settings()
