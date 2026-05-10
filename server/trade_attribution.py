"""Compact JSON blobs stored on trades.decision_json for post-hoc attribution.

Every fill — entry or exit, success or error — should land here through one of
the helpers so the frontend can render a structured "why this trade" panel and
the `/performance/by-exit-reason` aggregator can attribute PnL by mechanism.

Schema invariant (all helpers guarantee these top-level keys):

    source:        "ai_scanner" | "strategy_engine" | "classic" | "manual_*" | exit-reason
    side:          "BUY" | "SELL"
    entry_reason:  ENTRY_REASONS member, only set on BUYs
    exit_reason:   EXIT_REASONS member, only set on SELLs
    regime:        market regime label or None
    mtf_ok:        bool | None
    confidence:    0..100 or None
    ml_prob_up:    0..1 or None
    atr_pct_used:  decimal (e.g. 0.018) or None
    risk_pct_used: decimal (e.g. 0.005) or None

Anything legacy (gates / signal / sizing / consensus / components / trail_atr_abs / etc.)
is preserved alongside the structured fields so we don't lose context.
"""

from __future__ import annotations

from typing import Any, Literal

# ---------------------------------------------------------------------------
# Enums (string literals — Pydantic-friendly without an import dep)
# ---------------------------------------------------------------------------

EntryReason = Literal[
    "ai_scanner",          # multi-asset AI scanner picked the symbol
    "strategy_engine",     # modular strategy engine (toggles) consensus BUY
    "classic_hybrid",      # classic loop hybrid strategy BUY
    "classic_standard",    # classic MA + RSI BUY
    "classic_fibonacci",   # classic Fibonacci-zone BUY
    "manual_bracket",      # user-submitted bracket BUY
    "manual_market",       # user-submitted plain market BUY
]

ExitReason = Literal[
    "counter_signal",      # strategy flipped to SELL while long
    "trail_stop",          # ATR trailing stop hit
    "time_stop",           # max-hold-time exceeded
    "kill_switch",         # daily DD / loss-streak forced flatten
    "bracket_tp",          # bracket take-profit child filled
    "bracket_sl",          # bracket stop-loss child filled
    "manual",              # user-initiated SELL
    "scanner_signal",      # AI scanner row flipped to SELL while long
    "submit_error",        # order submission failed (no fill, but recorded for trail of why)
]

ENTRY_REASONS: tuple[str, ...] = (
    "ai_scanner",
    "strategy_engine",
    "classic_hybrid",
    "classic_standard",
    "classic_fibonacci",
    "manual_bracket",
    "manual_market",
)

EXIT_REASONS: tuple[str, ...] = (
    "counter_signal",
    "trail_stop",
    "time_stop",
    "kill_switch",
    "bracket_tp",
    "bracket_sl",
    "manual",
    "scanner_signal",
    "submit_error",
)


def _coerce_float(x: Any) -> float | None:
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v


def _coerce_bool(x: Any) -> bool | None:
    if x is None:
        return None
    if isinstance(x, bool):
        return x
    if isinstance(x, (int, float)):
        return bool(x)
    if isinstance(x, str):
        s = x.strip().lower()
        if s in ("true", "1", "yes", "y"):
            return True
        if s in ("false", "0", "no", "n"):
            return False
    return None


def build_decision(
    *,
    side: str,
    entry_reason: EntryReason | None = None,
    exit_reason: ExitReason | None = None,
    source: str | None = None,
    regime: str | None = None,
    mtf_ok: bool | None = None,
    confidence: float | None = None,
    ml_prob_up: float | None = None,
    atr_pct_used: float | None = None,
    risk_pct_used: float | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a `decision_json` payload with the structured fields the UI uses.

    `source` defaults to `entry_reason` (BUYs) or `exit_reason` (SELLs) so the
    legacy frontend that just shows `decision.source` keeps working. `extra` is
    merged in last and can carry strategy-specific blobs (gates, components,
    sizing, trail_atr_abs, etc.).
    """
    side_u = (side or "").upper()
    if side_u not in ("BUY", "SELL"):
        side_u = side_u or "UNKNOWN"

    # Validate enum membership defensively — pass through unknowns tagged so we
    # can spot integration bugs without losing data.
    er = entry_reason if entry_reason in ENTRY_REASONS else None
    xr = exit_reason if exit_reason in EXIT_REASONS else None

    payload: dict[str, Any] = {
        "side": side_u,
        "source": source or er or xr or "unknown",
    }
    if er:
        payload["entry_reason"] = er
    if xr:
        payload["exit_reason"] = xr
    if regime is not None:
        payload["regime"] = str(regime)
    mb = _coerce_bool(mtf_ok)
    if mb is not None:
        payload["mtf_ok"] = mb
    cf = _coerce_float(confidence)
    if cf is not None:
        payload["confidence"] = cf
    pu = _coerce_float(ml_prob_up)
    if pu is not None:
        payload["ml_prob_up"] = pu
    av = _coerce_float(atr_pct_used)
    if av is not None:
        payload["atr_pct_used"] = av
    rv = _coerce_float(risk_pct_used)
    if rv is not None:
        payload["risk_pct_used"] = rv
    if extra:
        for k, v in extra.items():
            if k in payload and k not in ("source",):
                # Don't let extras silently overwrite the structured fields.
                continue
            payload[k] = v
    return payload


def normalize_decision(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Best-effort upgrade of a legacy `decision_json` blob to the new schema.

    Used by `/performance/by-exit-reason` and the Trades UI so historical rows
    written before this module landed still render the structured chips.
    """
    if not isinstance(raw, dict):
        return {}
    out = dict(raw)
    src = str(raw.get("source") or "").strip()
    side = str(raw.get("side") or "").upper()
    if "entry_reason" not in out and src in ENTRY_REASONS:
        out["entry_reason"] = src
        if not side:
            side = "BUY"
    if "exit_reason" not in out:
        # Legacy AI-cycle exits set source to the exit reason directly.
        legacy_exit_map = {
            "trailing_stop": "trail_stop",
            "trail_stop": "trail_stop",
            "time_stop": "time_stop",
            "kill_switch": "kill_switch",
            "counter_signal": "counter_signal",
            "manual": "manual",
            "scanner_signal": "scanner_signal",
            "bracket_tp": "bracket_tp",
            "bracket_sl": "bracket_sl",
        }
        if src in legacy_exit_map:
            out["exit_reason"] = legacy_exit_map[src]
            if not side:
                side = "SELL"
    if side and "side" not in out:
        out["side"] = side
    return out


# ---------------------------------------------------------------------------
# Strategy-specific builders (kept for backward compat with existing call sites)
# ---------------------------------------------------------------------------


def ai_scanner_buy_decision(
    *,
    min_confidence: float,
    max_trades_per_day: int,
    gates: dict[str, Any],
    signal: dict[str, Any],
    sizing: dict[str, Any],
    trail_atr_abs: float | None = None,
    regime: str | None = None,
    mtf_ok: bool | None = None,
    confidence: float | None = None,
    ml_prob_up: float | None = None,
    atr_pct_used: float | None = None,
    risk_pct_used: float | None = None,
) -> dict[str, Any]:
    extra: dict[str, Any] = {
        "gates": {**gates, "min_confidence": min_confidence, "max_trades_per_day": max_trades_per_day},
        "signal": signal,
        "sizing": sizing,
    }
    if trail_atr_abs is not None:
        extra["trail_atr_abs"] = trail_atr_abs
    return build_decision(
        side="BUY",
        entry_reason="ai_scanner",
        regime=regime,
        mtf_ok=mtf_ok,
        confidence=confidence,
        ml_prob_up=ml_prob_up,
        atr_pct_used=atr_pct_used,
        risk_pct_used=risk_pct_used,
        extra=extra,
    )


def strategy_engine_buy_decision(
    *,
    consensus: str,
    components: list[dict[str, str]],
    risk_use: float,
    daily_loss_limit_pct: float,
    gates: dict[str, Any],
    sizing: dict[str, Any],
    regime: str | None = None,
    mtf_ok: bool | None = None,
    confidence: float | None = None,
    ml_prob_up: float | None = None,
    atr_pct_used: float | None = None,
) -> dict[str, Any]:
    extra: dict[str, Any] = {
        "consensus": consensus,
        "components": components,
        "gates": {**gates, "daily_loss_limit_pct": daily_loss_limit_pct},
        "sizing": {**sizing, "risk_pct_effective": risk_use},
    }
    return build_decision(
        side="BUY",
        entry_reason="strategy_engine",
        regime=regime,
        mtf_ok=mtf_ok,
        confidence=confidence,
        ml_prob_up=ml_prob_up,
        atr_pct_used=atr_pct_used,
        risk_pct_used=risk_use,
        extra=extra,
    )
