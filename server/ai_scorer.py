"""Rule-based score → signal + confidence for opportunity ranking."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from indicators import IndicatorSnapshot


Signal = Literal["BUY", "SELL", "HOLD"]


@dataclass
class OpportunityScore:
    symbol: str
    score: float
    signal: Signal
    confidence: float  # 0..100
    breakdown: dict[str, Any]


def score_opportunity(
    symbol: str,
    ind: IndicatorSnapshot | None,
    *,
    near_fib: bool,
    fib_prox: float,
    regime: str,
    session: str,
    weight_fib: float = 1.0,
) -> OpportunityScore:
    """
    Points (example system from spec):
      RSI < 30 → +2 (oversold buy bias); RSI > 70 → -2 / sell bias
      Trend up → +2; trend down → -2
      Near Fibonacci → +3 scaled by proximity
      Volume spike → +1
    Regime/session nudges.
    """
    if ind is None:
        return OpportunityScore(
            symbol=symbol,
            score=0.0,
            signal="HOLD",
            confidence=0.0,
            breakdown={"reason": "insufficient_data"},
        )

    pts = 0.0
    br: dict[str, Any] = {}

    if ind.rsi_14 < 30:
        pts += 2.0
        br["rsi"] = +2.0
    elif ind.rsi_14 > 70:
        pts -= 2.0
        br["rsi"] = -2.0
    else:
        br["rsi"] = 0.0

    if ind.trend_up:
        pts += 2.0
        br["trend"] = +2.0
    elif ind.trend_down:
        pts -= 2.0
        br["trend"] = -2.0
    else:
        br["trend"] = 0.0

    if near_fib:
        fib_pts = 3.0 * max(0.2, min(1.0, fib_prox)) * weight_fib
        pts += fib_pts
        br["fibonacci"] = round(fib_pts, 2)
    else:
        br["fibonacci"] = 0.0

    if ind.volume_spike:
        pts += 1.0
        br["volume"] = 1.0
    else:
        br["volume"] = 0.0

    if regime == "TRENDING" and ind.trend_up:
        pts += 0.5
        br["regime"] = 0.5
    elif regime == "RANGING" and near_fib:
        pts += 0.5
        br["regime"] = 0.5
    elif regime == "VOLATILE":
        pts -= 0.5
        br["regime"] = -0.5
    else:
        br["regime"] = 0.0

    if session == "NY" and ind.golden_cross:
        pts += 0.5
        br["session"] = 0.5
    elif session == "ASIA" and regime == "RANGING" and near_fib:
        pts += 0.25
        br["session"] = 0.25
    else:
        br["session"] = 0.0

    if pts >= 3.0:
        sig: Signal = "BUY"
    elif pts <= -3.0:
        sig = "SELL"
    else:
        sig = "HOLD"

    # Confidence: saturate score to 0..100
    confidence = float(max(0.0, min(100.0, abs(pts) / 8.0 * 100.0)))

    return OpportunityScore(
        symbol=symbol,
        score=float(round(pts, 3)),
        signal=sig,
        confidence=confidence,
        breakdown=br,
    )


def to_opportunity_dict(o: OpportunityScore, *, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    d: dict[str, Any] = {
        "symbol": o.symbol,
        "score": o.score,
        "signal": o.signal,
        "rule_signal": o.signal,
        "confidence": round(o.confidence, 2),
        "breakdown": o.breakdown,
    }
    if extra:
        d.update(extra)
    return d
