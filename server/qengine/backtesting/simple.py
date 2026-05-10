"""Backtest helpers — signal-conditioned long-only sim with fees + slippage.

Historically this module ran a *buy-and-hold* forward-return curve. That tells
you nothing about whether the live strategy would have actually made money on
the same bars (you'd only know if the asset itself trended up). The function
below now runs a real signal-conditioned simulation:

    1. Walk the bar history one step at a time.
    2. At each bar evaluate the hybrid strategy (same one the live trader uses).
    3. If we're flat and the signal is BUY, enter at the next bar's open
       (or close, if open is missing) — accounting for slippage + a per-side fee.
    4. While long, walk an ATR-based trailing stop and a max-hold cap; exit on
       trailing-stop hit, opposite signal, or max bars.
    5. Aggregate trades into an equity curve so we can compute the same Sharpe /
       drawdown / profit-factor / win-rate metrics as before.

The legacy buy-and-hold curve is still available via `mode="buyhold"` for the
"is the strategy beating the asset itself?" benchmark.
"""

from __future__ import annotations

from typing import Any, Literal

import numpy as np
import pandas as pd

from qengine.analytics.metrics import backtest_series_metrics
from strategy import hybrid_strategy

BacktestMode = Literal["signal", "buyhold"]

DEFAULT_FEE_BPS = 2.0
DEFAULT_SLIPPAGE_BPS = 2.0
DEFAULT_ATR_STOP_MULT = 2.0
DEFAULT_MAX_HOLD_BARS = 96


def _bps_to_mult(bps: float) -> float:
    return float(bps) / 10_000.0


def _atr_pct(highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, period: int = 14) -> float:
    n = int(closes.size)
    if n < 2:
        return 0.01
    prev_close = np.concatenate(([closes[0]], closes[:-1]))
    tr = np.maximum.reduce(
        [highs - lows, np.abs(highs - prev_close), np.abs(lows - prev_close)]
    )
    window = min(period, tr.size)
    atr = float(np.mean(tr[-window:])) if window else 0.0
    last = float(closes[-1]) if closes[-1] else 1.0
    return max(atr / last, 1e-4) if last else 0.01


def _signal_conditioned_backtest(
    df: pd.DataFrame,
    *,
    initial: float = 100_000.0,
    fee_bps: float = DEFAULT_FEE_BPS,
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
    atr_stop_mult: float = DEFAULT_ATR_STOP_MULT,
    max_hold_bars: int = DEFAULT_MAX_HOLD_BARS,
    warmup: int = 60,
) -> dict[str, Any]:
    d = df.rename(columns={c: c.lower() for c in df.columns})
    closes_all = d["close"].astype(float).to_numpy()
    highs_all = d["high"].astype(float).to_numpy() if "high" in d.columns else closes_all
    lows_all = d["low"].astype(float).to_numpy() if "low" in d.columns else closes_all
    if "open" in d.columns:
        opens_all = d["open"].astype(float).to_numpy()
    else:
        opens_all = closes_all
    n = closes_all.size
    if n < warmup + 5:
        return {"error": "insufficient_bars", "metrics": {}}

    fee = _bps_to_mult(fee_bps)
    slip = _bps_to_mult(slippage_bps)
    equity = initial
    trades: list[dict[str, Any]] = []
    eq_curve: list[float] = [equity]
    returns: list[float] = []

    in_pos = False
    entry_price = 0.0
    entry_idx = 0
    trail_stop = 0.0
    held_bars = 0

    for t in range(warmup, n - 1):
        hist_c = closes_all[: t + 1]
        hist_h = highs_all[: t + 1]
        hist_l = lows_all[: t + 1]
        out = hybrid_strategy(hist_c, hist_h, hist_l)
        sig = out.signal

        if in_pos:
            held_bars += 1
            stop_hit = float(lows_all[t]) <= trail_stop
            time_stop = held_bars >= max_hold_bars
            opposite = sig == "SELL"
            if stop_hit or time_stop or opposite:
                # Exit at next bar's open (or close fallback) minus slippage + fee.
                raw_exit = float(opens_all[t + 1]) if t + 1 < n else float(closes_all[t])
                if stop_hit:
                    raw_exit = min(raw_exit, trail_stop)
                exit_price = raw_exit * (1.0 - slip) * (1.0 - fee)
                pnl_pct = (exit_price - entry_price) / max(entry_price, 1e-9)
                equity *= 1.0 + pnl_pct
                returns.append(pnl_pct)
                eq_curve.append(equity)
                trades.append(
                    {
                        "entry_idx": int(entry_idx),
                        "exit_idx": int(t + 1 if t + 1 < n else t),
                        "entry_price": round(entry_price, 6),
                        "exit_price": round(exit_price, 6),
                        "bars_held": int(held_bars),
                        "pnl_pct": round(pnl_pct, 6),
                        "exit_reason": (
                            "trail_stop" if stop_hit else ("time_stop" if time_stop else "signal_sell")
                        ),
                    }
                )
                in_pos = False
                entry_price = 0.0
                entry_idx = 0
                trail_stop = 0.0
                held_bars = 0
                continue
            new_atr = _atr_pct(hist_h, hist_l, hist_c)
            new_stop = float(closes_all[t]) * (1.0 - atr_stop_mult * new_atr)
            trail_stop = max(trail_stop, new_stop)
            continue

        if sig == "BUY":
            raw_entry = float(opens_all[t + 1]) if t + 1 < n else float(closes_all[t])
            entry_price = raw_entry * (1.0 + slip) * (1.0 + fee)
            entry_idx = t + 1
            atr_at_entry = _atr_pct(hist_h, hist_l, hist_c)
            trail_stop = entry_price * (1.0 - atr_stop_mult * atr_at_entry)
            held_bars = 0
            in_pos = True

    if in_pos:
        raw_exit = float(closes_all[-1])
        exit_price = raw_exit * (1.0 - slip) * (1.0 - fee)
        pnl_pct = (exit_price - entry_price) / max(entry_price, 1e-9)
        equity *= 1.0 + pnl_pct
        returns.append(pnl_pct)
        eq_curve.append(equity)
        trades.append(
            {
                "entry_idx": int(entry_idx),
                "exit_idx": int(n - 1),
                "entry_price": round(entry_price, 6),
                "exit_price": round(exit_price, 6),
                "bars_held": int(held_bars),
                "pnl_pct": round(pnl_pct, 6),
                "exit_reason": "end_of_series",
            }
        )

    metrics = backtest_series_metrics(eq_curve, returns=returns)
    wins = sum(1 for r in returns if r > 0)
    losses = sum(1 for r in returns if r <= 0)
    avg_win = float(np.mean([r for r in returns if r > 0])) if wins else 0.0
    avg_loss = float(np.mean([r for r in returns if r <= 0])) if losses else 0.0
    expectancy = (
        (wins / len(returns)) * avg_win + (losses / len(returns)) * avg_loss
        if returns
        else 0.0
    )
    return {
        "mode": "signal",
        "n_trades": len(trades),
        "fee_bps": fee_bps,
        "slippage_bps": slippage_bps,
        "atr_stop_mult": atr_stop_mult,
        "max_hold_bars": max_hold_bars,
        "final_equity": round(float(equity), 2),
        "expectancy_per_trade": round(float(expectancy), 6),
        "avg_win_pct": round(float(avg_win) * 100.0, 4),
        "avg_loss_pct": round(float(avg_loss) * 100.0, 4),
        "trades": trades[-20:],  # cap payload; full list lives in callers if needed
        "metrics": metrics,
    }


def _buyhold_backtest(
    df: pd.DataFrame, *, horizon: int, initial: float
) -> dict[str, Any]:
    d = df.rename(columns={c: c.lower() for c in df.columns})
    c = d["close"].astype(float)
    pct = (c.shift(-horizon) / c - 1.0).replace([np.inf, -np.inf], np.nan).dropna()
    if len(pct) < 10:
        return {"error": "insufficient_returns", "metrics": {}}
    r = [min(max(float(x), -0.95), 3.0) for x in pct.tolist()]
    mult = np.cumprod([1.0 + x for x in r])
    equity = (initial * mult).tolist()
    metrics = backtest_series_metrics(equity, returns=r)
    return {
        "mode": "buyhold",
        "horizon": horizon,
        "n_steps": len(r),
        "final_equity": round(float(equity[-1]), 2),
        "metrics": metrics,
    }


def simple_long_only_backtest(
    df: pd.DataFrame,
    *,
    horizon: int = 3,
    initial: float = 100_000.0,
    mode: BacktestMode = "signal",
    fee_bps: float = DEFAULT_FEE_BPS,
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
    atr_stop_mult: float = DEFAULT_ATR_STOP_MULT,
    max_hold_bars: int = DEFAULT_MAX_HOLD_BARS,
) -> dict[str, Any]:
    """Default behaviour is signal-conditioned. Pass `mode="buyhold"` for the legacy benchmark."""
    if df is None or len(df) < 25:
        return {"error": "insufficient_bars", "metrics": {}}
    if mode == "buyhold":
        return _buyhold_backtest(df, horizon=horizon, initial=initial)
    return _signal_conditioned_backtest(
        df,
        initial=initial,
        fee_bps=fee_bps,
        slippage_bps=slippage_bps,
        atr_stop_mult=atr_stop_mult,
        max_hold_bars=max_hold_bars,
    )
