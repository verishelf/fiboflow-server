"""Portfolio / equity-series analytics for backtests and dashboards."""

from __future__ import annotations

import math
from typing import Any


def backtest_series_metrics(equity: list[float], returns: list[float] | None = None) -> dict[str, Any]:
    """Sharpe (simple), max drawdown, profit factor from equity steps or explicit returns."""
    if not equity and not returns:
        return {"n": 0, "sharpe": None, "max_drawdown_pct": None, "profit_factor": None}
    if returns is None:
        r: list[float] = []
        for i in range(1, len(equity)):
            a, b = float(equity[i - 1]), float(equity[i])
            if a != 0:
                r.append((b - a) / abs(a))
            else:
                r.append(0.0)
    else:
        r = [float(x) for x in returns]
    if not r:
        return {"n": 0, "sharpe": None, "max_drawdown_pct": None, "profit_factor": None}

    mu = sum(r) / len(r)
    var = sum((x - mu) ** 2 for x in r) / max(len(r) - 1, 1)
    std = math.sqrt(var) if var > 0 else 0.0
    sharpe = (mu / std * math.sqrt(252)) if std > 1e-12 else None

    peak = float(equity[0]) if equity else 1.0
    max_dd = 0.0
    for e in equity[1:] if len(equity) > 1 else []:
        v = float(e)
        peak = max(peak, v)
        if peak > 0:
            dd = (peak - v) / peak
            max_dd = max(max_dd, dd)

    gains = sum(x for x in r if x > 0)
    losses = -sum(x for x in r if x < 0)
    pf = (gains / losses) if losses > 1e-12 else None

    wins = sum(1 for x in r if x > 0)
    win_rate = wins / len(r) if r else None

    return {
        "n": len(r),
        "sharpe": round(float(sharpe), 4) if sharpe is not None else None,
        "max_drawdown_pct": round(max_dd * 100.0, 4),
        "profit_factor": round(float(pf), 4) if pf is not None else None,
        "win_rate": round(float(win_rate), 4) if win_rate is not None else None,
    }
