"""Gates: min confidence, risk/reward, max opportunities per cycle."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone


@dataclass
class TradeFilterConfig:
    min_confidence: float = 70.0
    min_risk_reward: float = 2.0
    max_opportunities_per_cycle: int = 3
    max_trades_per_day: int = 12


@dataclass
class DailyTradeCounter:
    day: str = ""
    count: int = 0

    def touch_today(self) -> None:
        d = date.today().isoformat()
        if self.day != d:
            self.day = d
            self.count = 0

    def can_trade(self, max_per_day: int) -> bool:
        self.touch_today()
        return self.count < max_per_day

    def record(self) -> None:
        self.touch_today()
        self.count += 1


def estimate_rr(
    *,
    entry: float,
    atr_pct: float,
    signal: str,
    reward_multiple: float = 2.0,
) -> float:
    """Approximate R:R using ATR% as stop distance; reward = reward_multiple * stop."""
    if entry <= 0 or atr_pct <= 0:
        return 0.0
    stop_dist = entry * max(atr_pct, 0.003)
    reward = stop_dist * reward_multiple
    if signal == "BUY":
        return reward / stop_dist
    if signal == "SELL":
        return reward / stop_dist
    return 0.0


def passes_trade_filter(
    *,
    confidence: float,
    rr: float,
    cfg: TradeFilterConfig,
    daily: DailyTradeCounter,
) -> tuple[bool, str]:
    if confidence < cfg.min_confidence:
        return False, f"confidence {confidence:.0f} < {cfg.min_confidence}"
    if rr < cfg.min_risk_reward and rr > 0:
        return False, f"rr {rr:.2f} < {cfg.min_risk_reward}"
    if not daily.can_trade(cfg.max_trades_per_day):
        return False, "max_trades_per_day"
    return True, "ok"
