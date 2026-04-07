"""Central strategy manager — loads bars, indicators, runs enabled modules, aggregates."""

from __future__ import annotations

from typing import Any

import pandas as pd
from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

from config import Settings
from market_bars import fetch_bars_dataframe
from strategy_engine.indicators_extended import last_values
from strategy_engine.liquidity import passes_liquidity
from strategy_engine.risk_limits import apply_rr_levels, position_size_shares
from strategy_engine.strategies import STRATEGY_REGISTRY
from strategy_engine.types import EngineResult, Signal, StrategySignal


def engine_result_to_dict(er: EngineResult | None) -> dict[str, Any] | None:
    if er is None:
        return None
    return {
        "symbol": er.symbol,
        "consensus": er.consensus,
        "confidence": er.confidence,
        "components": [
            {
                "strategy_id": c.strategy_id,
                "signal": c.signal,
                "confidence": c.confidence,
                "entry": c.entry,
                "stop_loss": c.stop_loss,
                "take_profit": c.take_profit,
                "meta": c.meta,
            }
            for c in er.components
        ],
        "indicators": er.indicators,
        "risk": er.risk,
    }


def _consensus(components: list[StrategySignal]) -> tuple[Signal, float]:
    """Pick strongest directional signal by confidence."""
    best: StrategySignal | None = None
    for s in components:
        if s.signal == "HOLD":
            continue
        if best is None or s.confidence > best.confidence:
            best = s
    if best is None:
        cmax = max((s.confidence for s in components), default=0.0)
        return "HOLD", cmax
    return best.signal, best.confidence


def evaluate_symbol(
    symbol: str,
    paper_or_live: str,
    settings: Settings,
    *,
    toggles: dict[str, bool],
    timeframe: TimeFrame | None = None,
    lookback_days: int = 14,
    equity: float = 0.0,
    risk_pct: float = 0.20,
    rr_ratio: float = 2.0,
    enforce_liquidity: bool = True,
) -> EngineResult | None:
    tf = timeframe or TimeFrame(5, TimeFrameUnit.Minute)
    df = fetch_bars_dataframe(symbol, paper_or_live, tf, settings=settings, lookback_days=lookback_days)
    if df is None or df.empty or len(df) < 30:
        return EngineResult(
            symbol=symbol,
            consensus="HOLD",
            confidence=0.0,
            components=[],
            indicators={},
            risk={"reason": "no_bars"},
        )
    ind = last_values(df)
    if enforce_liquidity and not passes_liquidity(
        float(ind.get("volume", 0)),
        float(ind.get("volume_ma20", 0)),
    ):
        return EngineResult(
            symbol=symbol,
            consensus="HOLD",
            confidence=0.0,
            components=[],
            indicators=ind,
            risk={"reason": "liquidity_filter"},
        )

    components: list[StrategySignal] = []
    for key, enabled in toggles.items():
        if not enabled:
            continue
        fn = STRATEGY_REGISTRY.get(key)
        if not fn:
            continue
        try:
            sig = fn(df, ind)
            if sig.signal != "HOLD" and sig.entry and (sig.stop_loss is not None or sig.take_profit is not None):
                lv = apply_rr_levels(sig.entry, sig.stop_loss, sig.take_profit, rr_default=rr_ratio)
                sig.stop_loss = lv.get("stop_loss")
                sig.take_profit = lv.get("take_profit")
            components.append(sig)
        except Exception as ex:
            components.append(
                StrategySignal(
                    strategy_id=key,
                    signal="HOLD",
                    confidence=0.0,
                    meta={"error": str(ex)},
                )
            )

    cons, conf = _consensus(components)
    risk_meta: dict[str, Any] = {"rr_default": rr_ratio}
    if equity > 0 and components:
        for s in components:
            if s.signal == cons and s.entry and s.stop_loss:
                risk_meta["suggested_qty"] = position_size_shares(
                    equity=equity,
                    risk_pct=risk_pct,
                    entry=float(s.entry),
                    stop=float(s.stop_loss),
                )
                break

    return EngineResult(
        symbol=symbol,
        consensus=cons,
        confidence=round(conf, 2),
        components=components,
        indicators=ind,
        risk=risk_meta,
    )


def indicator_snapshot(symbol: str, paper_or_live: str, settings: Settings) -> dict[str, Any]:
    """Public helper: RSI/MACD/ADX/volume snapshot for a symbol."""
    df = fetch_bars_dataframe(
        symbol,
        paper_or_live,
        TimeFrame(5, TimeFrameUnit.Minute),
        settings=settings,
        lookback_days=14,
    )
    if df is None or df.empty:
        return {}
    return last_values(df)
