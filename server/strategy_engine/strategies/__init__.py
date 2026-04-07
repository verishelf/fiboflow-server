"""Pluggable professional strategies — import for registry."""

from __future__ import annotations

from typing import Callable

import pandas as pd

from strategy_engine.types import StrategySignal

from strategy_engine.strategies.breakout import evaluate as breakout_eval
from strategy_engine.strategies.gap import evaluate as gap_eval
from strategy_engine.strategies.momentum import evaluate as momentum_eval
from strategy_engine.strategies.pullback import evaluate as pullback_eval
from strategy_engine.strategies.range_trading import evaluate as range_eval
from strategy_engine.strategies.scalping import evaluate as scalping_eval

StrategyFn = Callable[[pd.DataFrame, dict], StrategySignal]

STRATEGY_REGISTRY: dict[str, StrategyFn] = {
    "breakout": breakout_eval,
    "momentum": momentum_eval,
    "scalping": scalping_eval,
    "range": range_eval,
    "gap": gap_eval,
    "pullback": pullback_eval,
}

__all__ = ["STRATEGY_REGISTRY", "StrategyFn"]
