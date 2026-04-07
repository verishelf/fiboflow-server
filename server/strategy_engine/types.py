"""Shared types for the modular strategy engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

Signal = Literal["BUY", "SELL", "HOLD"]


@dataclass
class StrategySignal:
    """Output of a single professional strategy module."""

    strategy_id: str
    signal: Signal
    confidence: float  # 0..100
    entry: float | None = None
    stop_loss: float | None = None
    take_profit: float | None = None
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class EngineResult:
    """Aggregated evaluation for a symbol."""

    symbol: str
    consensus: Signal
    confidence: float
    components: list[StrategySignal]
    indicators: dict[str, Any] = field(default_factory=dict)
    risk: dict[str, Any] = field(default_factory=dict)
