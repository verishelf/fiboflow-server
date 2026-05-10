"""Lightweight historical sweep for strategy win-rate / PnL (per-symbol)."""

from __future__ import annotations

from typing import Any

import pandas as pd

from strategy_engine.indicators_extended import last_values
from strategy_engine.strategies import STRATEGY_REGISTRY
from strategy_engine.types import StrategySignal


# Realistic execution costs: 2 bps slippage and 2 bps fees per side ≈ 8 bps
# round-trip. Without these costs a noisy strategy looks profitable on paper
# but bleeds in live trading; including them means strategies must clear the
# friction floor before counting a win.
DEFAULT_FEE_BPS = 2.0
DEFAULT_SLIPPAGE_BPS = 2.0


def run_simple_backtest(
    df: pd.DataFrame,
    strategy_keys: list[str],
    *,
    forward_bars: int = 10,
    fee_bps: float = DEFAULT_FEE_BPS,
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
) -> dict[str, Any]:
    """
    Walk forward: at each bar run strategies on history up to t; measure if forward
    return — *net of round-trip fees and slippage* — aligns with signal direction.
    Win threshold is now `cost_pct` instead of an arbitrary 0.001 so a strategy
    only counts a win when it would have actually beaten the friction floor.
    """
    if df is None or len(df) < 80:
        return {"error": "insufficient_bars", "trades": 0, "win_rate": None}
    cost_pct = (float(fee_bps) + float(slippage_bps)) * 2.0 / 10_000.0
    wins = 0
    total = 0
    pnl_pct_total = 0.0
    closes = df["close"].astype(float).values
    equity_curve: list[dict[str, Any]] = []
    cum_pnl = 0.0
    cum_peak = 0.0
    max_drawdown = 0.0
    ts_index = df.index
    for t in range(60, len(df) - forward_bars - 1):
        hist = df.iloc[: t + 1].copy()
        ind = last_values(hist)
        bar_pnl = 0.0
        bar_trades = 0
        for key in strategy_keys:
            fn = STRATEGY_REGISTRY.get(key)
            if not fn:
                continue
            sig: StrategySignal = fn(hist, ind)
            if sig.signal == "HOLD":
                continue
            entry = float(closes[t])
            ret = (float(closes[t + forward_bars]) - entry) / max(abs(entry), 1e-9)
            if sig.signal == "BUY":
                net = ret - cost_pct
                total += 1
                pnl_pct_total += net
                bar_pnl += net
                bar_trades += 1
                if net > 0:
                    wins += 1
            elif sig.signal == "SELL":
                # SELL = synthetic short; profit when forward return is negative.
                net = -ret - cost_pct
                total += 1
                pnl_pct_total += net
                bar_pnl += net
                bar_trades += 1
                if net > 0:
                    wins += 1
        if bar_trades:
            cum_pnl += bar_pnl
            cum_peak = max(cum_peak, cum_pnl)
            dd = cum_peak - cum_pnl
            if dd > max_drawdown:
                max_drawdown = dd
            try:
                ts = ts_index[t]
                ts_str = ts.isoformat() if hasattr(ts, "isoformat") else str(ts)
            except Exception:
                ts_str = str(t)
            equity_curve.append(
                {
                    "t": ts_str,
                    "cum_pnl_pct": round(cum_pnl, 6),
                    "trades": bar_trades,
                }
            )
    wr = (wins / total) if total else None
    return {
        "trades": total,
        "wins": wins,
        "win_rate": round(wr, 4) if wr is not None else None,
        "pnl_pct_sum": round(pnl_pct_total, 6),
        "fee_bps": fee_bps,
        "slippage_bps": slippage_bps,
        "round_trip_cost_pct": round(cost_pct * 100.0, 4),
        "max_drawdown_pct": round(max_drawdown, 6),
        "equity_curve": equity_curve,
    }
