"""Risk posture presets for day vs swing (longer-hold) style.

Broker rules (PDT, margin, halts) are unchanged — this only tunes Fiboflow's
kill switch, portfolio gates, and max-hold time-stop (see ai_cycle trailing loop).
"""

from config import Settings

# Day: shorter holds, fewer concurrent names, slightly tighter gates.
_DAY_MAX_POSITION_HOLD_SEC = 6.5 * 3600.0  # 6.5h — session-ish intraday cap
_DAY_MAX_OPEN_POSITIONS = 4
_DAY_MAX_CORRELATION_BUCKET_PCT = 0.50
_DAY_MAX_ASSET_EXPOSURE_PCT = 0.28
_DAY_KILL_SWITCH_MAX_DAILY_DD = 0.18
_DAY_KILL_SWITCH_MAX_LOSS_STREAK = 4

# Swing: longer holds allowed; time-stop off so exits follow trails/signals.
_SWING_MAX_POSITION_HOLD_SEC = 0.0
_SWING_MAX_OPEN_POSITIONS = 8
_SWING_MAX_CORRELATION_BUCKET_PCT = 0.60
_SWING_MAX_ASSET_EXPOSURE_PCT = 0.35
_SWING_KILL_SWITCH_MAX_DAILY_DD = 0.25
_SWING_KILL_SWITCH_MAX_LOSS_STREAK = 5


def apply_day_trading_style(settings: Settings, *, day_trading: bool) -> None:
    """Mutate live Settings in-process (same pattern as POST /settings risk_controls)."""
    if day_trading:
        settings.max_position_hold_sec = _DAY_MAX_POSITION_HOLD_SEC
        settings.max_open_positions = _DAY_MAX_OPEN_POSITIONS
        settings.max_correlation_bucket_pct = _DAY_MAX_CORRELATION_BUCKET_PCT
        settings.max_asset_exposure_pct = _DAY_MAX_ASSET_EXPOSURE_PCT
        settings.kill_switch_max_daily_dd = _DAY_KILL_SWITCH_MAX_DAILY_DD
        settings.kill_switch_max_loss_streak = _DAY_KILL_SWITCH_MAX_LOSS_STREAK
    else:
        settings.max_position_hold_sec = _SWING_MAX_POSITION_HOLD_SEC
        settings.max_open_positions = _SWING_MAX_OPEN_POSITIONS
        settings.max_correlation_bucket_pct = _SWING_MAX_CORRELATION_BUCKET_PCT
        settings.max_asset_exposure_pct = _SWING_MAX_ASSET_EXPOSURE_PCT
        settings.kill_switch_max_daily_dd = _SWING_KILL_SWITCH_MAX_DAILY_DD
        settings.kill_switch_max_loss_streak = _SWING_KILL_SWITCH_MAX_LOSS_STREAK
