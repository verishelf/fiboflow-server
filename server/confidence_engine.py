"""Scale scanner confidence using learned strategy weights."""

from __future__ import annotations


def adjust_confidence(raw_confidence: float, strategy_weights: dict[str, float]) -> float:
    w_scan = max(
        float(strategy_weights.get("AI_SCANNER", 1.0)),
        float(strategy_weights.get("AI_ML_HYBRID", 1.0)),
    )
    w = w_scan * 0.5 + strategy_weights.get("fibonacci", 1.0) * 0.5
    adj = raw_confidence * max(0.5, min(1.3, w))
    return float(max(0.0, min(100.0, adj)))
