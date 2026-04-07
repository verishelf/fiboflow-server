"""Load environment — never commit real keys; use server/.env from .env.example."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    alpaca_paper_key: str = Field(default="", alias="ALPACA_PAPER_KEY")
    alpaca_paper_secret: str = Field(default="", alias="ALPACA_PAPER_SECRET")
    alpaca_live_key: str = Field(default="", alias="ALPACA_LIVE_KEY")
    alpaca_live_secret: str = Field(default="", alias="ALPACA_LIVE_SECRET")
    # US equities: free Alpaca plans use IEX only; SIP needs Market Data+ / Algo Trader Plus.
    alpaca_stock_feed: str = Field(default="iex", alias="ALPACA_STOCK_FEED")

    supabase_url: str = Field(default="", alias="SUPABASE_URL")
    supabase_service_role: str = Field(default="", alias="SUPABASE_SERVICE_ROLE_KEY")
    supabase_publishable_key: str = Field(default="", alias="SUPABASE_PUBLISHABLE_KEY")
    default_user_id: str = Field(default="00000000-0000-0000-0000-000000000001", alias="DEFAULT_USER_ID")

    default_symbol: str = Field(default="BTC/USD", alias="DEFAULT_SYMBOL")
    poll_interval_sec: float = Field(default=45.0, alias="POLL_INTERVAL_SEC")

    # Advisory thresholds for live_gate_details / UI; routing to live no longer depends on these.
    min_win_rate_live: float = Field(default=0.60, alias="MIN_WIN_RATE_LIVE")
    max_drawdown_live: float = Field(default=0.05, alias="MAX_DRAWDOWN_LIVE")
    # Legacy: ignored for routing (live = UI live + live keys). Kept so existing .env does not error.
    live_skip_paper_gate: bool = Field(default=False, alias="LIVE_SKIP_PAPER_GATE")

    # Kill switch (scanner + strategy-engine paths): halt new risk if tripped.
    # Higher defaults suit small balances ($25-style) where 3% is ~$0.75 and trips on noise.
    kill_switch_max_daily_dd: float = Field(default=0.25, alias="KILL_SWITCH_MAX_DAILY_DD")
    kill_switch_max_loss_streak: int = Field(default=5, alias="KILL_SWITCH_MAX_LOSS_STREAK")
    # Below this equity cap (USD), ignore daily % drawdown vs start-of-day so ~$25 accounts can keep trading.
    kill_switch_skip_daily_dd_under_usd: float = Field(default=200.0, alias="KILL_SWITCH_SKIP_DAILY_DD_UNDER_USD")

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

    # ML layer (XGBoost + optional LSTM)
    ml_enabled: bool = Field(default=True, alias="ML_ENABLED")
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

    # OpenAI learning layer (server-only; never expose to clients)
    openai_api_key: str = Field(default="", alias="OPENAI_API_KEY")
    openai_model: str = Field(default="gpt-4-turbo", alias="OPENAI_MODEL")
    ai_learning_interval_sec: float = Field(default=3600.0, alias="AI_LEARNING_INTERVAL_SEC")
    ai_learning_trade_limit: int = Field(default=120, alias="AI_LEARNING_TRADE_LIMIT")

    # Q-engine: execution confidence (0–1), move regressor, epsilon rank exploration (extends ML/scanner)
    qengine_enabled: bool = Field(default=True, alias="QENGINE_ENABLED")
    qengine_min_execution_confidence: float = Field(default=0.70, alias="QENGINE_MIN_EXECUTION_CONFIDENCE")
    qengine_epsilon_greedy: float = Field(default=0.20, alias="QENGINE_EPSILON_GREEDY")
    qengine_move_model_enabled: bool = Field(default=True, alias="QENGINE_MOVE_MODEL_ENABLED")

    def scan_assets_list(self) -> list[str]:
        parts = [p.strip() for p in self.scan_assets.replace(";", ",").split(",") if p.strip()]
        if parts:
            return parts
        return ["AAPL", "TSLA", "BTC/USD", "ETH/USD"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
