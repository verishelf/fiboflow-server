"""Dynamic position risk%: base + confidence + performance, capped 0.5%–20%."""

from __future__ import annotations

from risk_manager import adjusted_risk_pct


def smart_risk_pct(
    base: float,
    *,
    confidence: float,
    win_rate: float | None,
    drawdown: float | None,
) -> float:
    r = adjusted_risk_pct(base, win_rate, drawdown)
    if confidence >= 80:
        r *= 1.12
    elif confidence < 50:
        r *= 0.88
    return max(0.005, min(0.20, float(r)))
