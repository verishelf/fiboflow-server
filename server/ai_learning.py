"""OpenAI-assisted learning from trade history and portfolio equity curves: persisted nudges for the scanner."""

from __future__ import annotations

import json
from typing import Any

import httpx

import broker as broker_mod
from config import Settings
from database import (
    fetch_latest_ai_learning_suggestion,
    fetch_trades,
    insert_ai_learning_suggestion,
)


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(x)))


# When the equity curve is under pressure we tighten the *upper* bound on
# risk_multiplier so the learning loop can never tell the trader to size up
# during a drawdown. The lower bound stays at 0.7 — defensive nudges are still
# allowed. These mirror the labels emitted by `_collect_equity_curve_features`.
RISK_MULT_LOWER_BOUND = 0.7
RISK_MULT_UPPER_DEFAULT = 1.3
RISK_MULT_UPPER_BY_HINT: dict[str, float] = {
    "equity_curve_under_pressure": 0.95,
    "equity_soft_drift_lower": 1.05,
}


def _composite_hint_from_market_conditions(mc: dict[str, Any] | None) -> str:
    if not isinstance(mc, dict):
        return ""
    cpm = mc.get("computed_portfolio_metrics")
    if not isinstance(cpm, dict):
        return ""
    return str(cpm.get("composite_hint") or "").strip()


def _risk_multiplier_upper_bound(mc: dict[str, Any] | None) -> float:
    hint = _composite_hint_from_market_conditions(mc)
    return RISK_MULT_UPPER_BY_HINT.get(hint, RISK_MULT_UPPER_DEFAULT)


def suggestion_to_runtime(row: dict[str, Any] | None) -> dict[str, Any]:
    """Normalize a DB suggestion row (or raw model JSON) into values consumed by scanner / sizing."""
    if not row:
        return {}
    swr = row.get("strategy_win_rates")
    if not isinstance(swr, dict):
        swr = {}
    sa = row.get("scoring_adjustments")
    if not isinstance(sa, dict):
        sa = {}
    rp = row.get("recommended_position_size")
    if not isinstance(rp, dict):
        rp = {}
    mc = row.get("market_conditions") or row.get("best_market_conditions")
    if not isinstance(mc, dict):
        mc = {}

    mult: dict[str, float] = {}
    raw_mult = sa.get("strategy_weight_multipliers")
    if isinstance(raw_mult, dict):
        for k, v in raw_mult.items():
            try:
                mult[str(k)] = _clamp(float(v), 0.7, 1.35)
            except (TypeError, ValueError):
                continue
    if not mult and swr:
        for strat, wr in swr.items():
            try:
                wv = float(wr)
            except (TypeError, ValueError):
                continue
            key = str(strat)
            if wv >= 0.56:
                mult[key] = 1.06
            elif wv < 0.42:
                mult[key] = 0.94

    ml_blend = sa.get("ml_blend_ai_weight")
    if ml_blend is not None:
        try:
            ml_blend = _clamp(float(ml_blend), 0.2, 0.9)
        except (TypeError, ValueError):
            ml_blend = None

    regimes = mc.get("favored_regimes") or mc.get("regimes") or []
    if not isinstance(regimes, list):
        regimes = []

    try:
        regime_boost = float(mc.get("regime_confidence_boost", 3.0))
    except (TypeError, ValueError):
        regime_boost = 3.0
    regime_boost = _clamp(regime_boost, 0.0, 12.0)

    try:
        cd = float(sa.get("confidence_delta", 0))
    except (TypeError, ValueError):
        cd = 0.0
    cd = _clamp(cd, -15.0, 15.0)

    try:
        min_cd = float(sa.get("min_confidence_delta", 0))
    except (TypeError, ValueError):
        min_cd = 0.0
    min_cd = _clamp(min_cd, -15.0, 15.0)

    try:
        risk_m = float(rp.get("risk_multiplier", 1.0))
    except (TypeError, ValueError):
        risk_m = 1.0
    # Tighten the upper bound when the equity curve is bleeding so the LLM
    # can't propose a size-up while we're recovering from drawdown.
    risk_m_upper = _risk_multiplier_upper_bound(mc)
    risk_m = _clamp(risk_m, RISK_MULT_LOWER_BOUND, risk_m_upper)

    max_trades_out: int | None = None
    raw_mtd = sa.get("max_trades_per_day")
    if raw_mtd is not None:
        try:
            max_trades_out = int(round(_clamp(float(raw_mtd), 8.0, 24.0)))
        except (TypeError, ValueError):
            max_trades_out = None

    apr = mc.get("ai_portfolio_response")
    ms = str(mc.get("summary") or "").strip()
    if isinstance(apr, dict):
        ca = str(apr.get("curve_assessment") or "").strip()
        posture = str(apr.get("posture") or "").strip()
        bits = [x for x in (ms, posture, ca) if x]
        ms = " · ".join(bits)[:500] if bits else ""
    else:
        ms = ms[:500]

    out_rt: dict[str, Any] = {
        "confidence_delta": cd,
        "min_confidence_delta": min_cd,
        "ml_blend_ai_weight": ml_blend,
        "risk_multiplier": risk_m,
        "favored_regimes": [str(r) for r in regimes],
        "regime_confidence_boost": regime_boost,
        "strategy_weight_multipliers": mult,
        "strategy_win_rates": swr,
        "market_summary": ms,
    }
    if max_trades_out is not None:
        out_rt["max_trades_per_day"] = max_trades_out
    return out_rt


def apply_learning_post_ml(rows: list[dict[str, Any]], learning: dict[str, Any] | None) -> None:
    """After ML enrichment: nudge confidence / hybrid rank from learning runtime."""
    if not learning or not rows:
        return
    cd = float(learning.get("confidence_delta") or 0)
    regimes = {str(x) for x in (learning.get("favored_regimes") or [])}
    boost = float(learning.get("regime_confidence_boost") or 0)

    for r in rows:
        base_blended = float(
            r.get("confidence_blended")
            or r.get("confidence_adjusted")
            or r.get("confidence")
            or 0.0
        )
        base_risk = float(r.get("confidence_for_risk") or base_blended)
        reg = str(r.get("regime") or "")
        extra = cd
        if regimes and reg in regimes:
            extra += boost
        r["confidence_blended"] = round(_clamp(base_blended + extra, 0.0, 100.0), 2)
        r["confidence_for_risk"] = round(_clamp(base_risk + extra, 0.0, 100.0), 2)
        r["hybrid_rank_score"] = float(r["confidence_blended"]) + float(r.get("score") or 0.0) * 0.01

    rows.sort(key=lambda x: float(x.get("hybrid_rank_score") or 0.0), reverse=True)


def _compute_curve_features(
    equity: list[float],
    *,
    label: str,
) -> dict[str, Any]:
    """Compact stats derived from the same equity series as the app portfolio chart (Alpaca)."""
    if not equity or len(equity) < 2:
        return {"period": label, "status": "insufficient_data", "n": len(equity)}

    vals = [float(x) for x in equity]
    start = vals[0]
    end = vals[-1]
    peak = start
    max_dd = 0.0
    for e in vals:
        peak = max(peak, e)
        if peak > 0:
            dd = (peak - e) / peak * 100.0
            max_dd = max(max_dd, dd)

    chg = ((end - start) / start * 100.0) if start > 0 else None
    k = min(24, len(vals))
    tail = vals[-k:]
    n = len(tail)
    norm_slope = 0.0
    if n >= 3:
        xs = list(range(n))
        mx = sum(xs) / n
        my = sum(tail) / n
        var_x = sum((xs[i] - mx) ** 2 for i in range(n)) or 1.0
        cov = sum((xs[i] - mx) * (tail[i] - my) for i in range(n))
        slope = cov / var_x
        denom = abs(my) if my else 1.0
        norm_slope = (slope / denom) * 100.0

    trend = "flat"
    if chg is not None:
        if chg < -1.5 or norm_slope < -0.08:
            trend = "down_slope"
        elif chg > 1.5 or norm_slope > 0.08:
            trend = "up_slope"
        elif chg < -0.4:
            trend = "weak_down"
        elif chg > 0.4:
            trend = "weak_up"

    return {
        "period": label,
        "status": "ok",
        "n": len(vals),
        "equity_start": round(start, 4),
        "equity_end": round(end, 4),
        "return_pct": round(chg, 4) if chg is not None else None,
        "max_drawdown_pct": round(max_dd, 4),
        "recent_normalized_slope_pct_per_bar": round(norm_slope, 6),
        "trend_label": trend,
    }


def fetch_portfolio_learning_context(
    brokers: broker_mod.BrokerClients | None,
    paper_or_live: str,
) -> dict[str, Any]:
    """Pull 1W + 1M equity curves (broker dashboard–aligned) for the learning model."""
    ctx: dict[str, Any] = {"paper_or_live": paper_or_live, "periods": {}}
    if brokers is None:
        ctx["note"] = "no_broker_clients"
        return ctx

    for period in ("1W", "1M"):
        hist = broker_mod.get_portfolio_history(brokers, paper_or_live, period=period)
        if str(hist.get("status") or "") != "ok":
            ctx["periods"][period] = {
                "status": hist.get("status", "error"),
                "detail": hist.get("detail"),
            }
            continue
        eq = hist.get("equity") or []
        try:
            eq_f = [float(x) for x in eq]
        except (TypeError, ValueError):
            eq_f = []
        ctx["periods"][period] = _compute_curve_features(eq_f, label=period)

    # Overall hint for the prompt
    labels = []
    for meta in ctx["periods"].values():
        if isinstance(meta, dict) and meta.get("status") == "ok":
            labels.append(str(meta.get("trend_label") or ""))
    if any(t == "down_slope" for t in labels):
        ctx["composite_hint"] = "equity_curve_under_pressure"
    elif any(t == "weak_down" for t in labels):
        ctx["composite_hint"] = "equity_soft_drift_lower"
    elif labels and all(t in ("up_slope", "weak_up") for t in labels if t):
        ctx["composite_hint"] = "equity_generally_rising"
    else:
        ctx["composite_hint"] = "mixed_or_flat"
    return ctx


def _apply_portfolio_response_extras(
    sa: dict[str, Any],
    rp_pos: dict[str, Any],
    mc: dict[str, Any],
    pr: dict[str, Any],
) -> None:
    """Merge portfolio_response (equity-curve-driven) into scoring, sizing, and regimes."""
    shifts = pr.get("strategy_weight_multipliers") or pr.get("strategy_shifts")
    if isinstance(shifts, dict):
        cur = sa.get("strategy_weight_multipliers")
        merged: dict[str, Any] = dict(cur) if isinstance(cur, dict) else {}
        for k, v in shifts.items():
            merged[str(k)] = v
        sa["strategy_weight_multipliers"] = merged

    try:
        acd = float(pr.get("additional_confidence_delta") or 0)
    except (TypeError, ValueError):
        acd = 0.0
    if acd:
        try:
            base_cd = float(sa.get("confidence_delta") or 0)
        except (TypeError, ValueError):
            base_cd = 0.0
        sa["confidence_delta"] = _clamp(base_cd + acd, -15.0, 15.0)

    try:
        amc = float(pr.get("additional_min_confidence_delta") or 0)
    except (TypeError, ValueError):
        amc = 0.0
    if amc:
        try:
            base_m = float(sa.get("min_confidence_delta") or 0)
        except (TypeError, ValueError):
            base_m = 0.0
        sa["min_confidence_delta"] = _clamp(base_m + amc, -15.0, 15.0)

    mb = pr.get("ml_blend_ai_weight")
    if mb is not None:
        try:
            sa["ml_blend_ai_weight"] = _clamp(float(mb), 0.2, 0.9)
        except (TypeError, ValueError):
            pass

    extra_reg = pr.get("favored_regimes")
    if isinstance(extra_reg, list) and extra_reg:
        cur_mc = mc.get("favored_regimes")
        base = [str(x) for x in cur_mc] if isinstance(cur_mc, list) else []
        for x in extra_reg:
            s = str(x).strip()
            if s and s not in base:
                base.append(s)
        mc["favored_regimes"] = base[:12]

    try:
        r_adj = float(pr.get("risk_multiplier_adjustment") or 0)
    except (TypeError, ValueError):
        r_adj = 0.0
    if r_adj:
        _merge_portfolio_risk_adjustment(rp_pos, r_adj, mc=mc)


def _merge_portfolio_risk_adjustment(
    rp: dict[str, Any],
    delta: float,
    *,
    mc: dict[str, Any] | None = None,
) -> None:
    if not delta:
        return
    try:
        cur = float(rp.get("risk_multiplier", 1.0)) + float(delta)
    except (TypeError, ValueError):
        cur = 1.0 + float(delta)
    upper = _risk_multiplier_upper_bound(mc)
    rp["risk_multiplier"] = _clamp(cur, RISK_MULT_LOWER_BOUND, upper)


def _labeled_pnl_outcomes(trades: list[dict[str, Any]]) -> int:
    """Count trades with resolved win/loss from stored pnl (excludes None and flat)."""
    n = 0
    for t in trades:
        pnl_raw = t.get("pnl")
        try:
            pnl = float(pnl_raw) if pnl_raw is not None else None
        except (TypeError, ValueError):
            pnl = None
        if pnl is not None and pnl != 0:
            n += 1
    return n


def qengine_learning_snapshot(settings: Settings, trades: list[dict[str, Any]]) -> dict[str, Any]:
    """Config + executed-trade confidence stats so the LLM aligns with scanner gates."""
    out: dict[str, Any] = {
        "qengine_enabled": bool(getattr(settings, "qengine_enabled", True)),
        "min_execution_confidence_threshold": float(getattr(settings, "qengine_min_execution_confidence", 0.7)),
        "epsilon_greedy": float(getattr(settings, "qengine_epsilon_greedy", 0.2)),
        "move_model_enabled": bool(getattr(settings, "qengine_move_model_enabled", True)),
        "note": (
            "Scanner rows below min_execution_confidence get qengine_no_trade; that feed is not persisted. "
            "Use thresholds with aggregate strategy performance, not as literal fill prices."
        ),
    }
    confs: list[float] = []
    for t in trades:
        c = t.get("confidence")
        if c is None:
            continue
        try:
            confs.append(float(c))
        except (TypeError, ValueError):
            continue
    if confs:
        s = sum(confs)
        n = len(confs)
        out["reported_confidence_on_fills"] = {
            "n": n,
            "avg": round(s / n, 2),
            "min": round(min(confs), 2),
            "max": round(max(confs), 2),
        }
    return out


def _learning_payload_has_signal(parsed: dict[str, Any]) -> bool:
    """Reject empty JSON objects so we never persist no-op rows."""
    swr = parsed.get("strategy_win_rates")
    if isinstance(swr, dict) and swr:
        return True
    sa = parsed.get("scoring_adjustments")
    if isinstance(sa, dict) and sa:
        return True
    mc = parsed.get("market_conditions") or parsed.get("best_market_conditions")
    if isinstance(mc, dict) and (str(mc.get("summary") or "").strip() or mc.get("favored_regimes")):
        return True
    rp = parsed.get("recommended_position_size")
    if isinstance(rp, dict) and rp:
        return True
    pr = parsed.get("portfolio_response")
    if isinstance(pr, dict) and pr:
        return True
    return False


def _trade_slices(rows: list[dict[str, Any]], max_rows: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Compact trade list + coarse aggregates for the model."""
    out: list[dict[str, Any]] = []
    for t in rows[:max_rows]:
        out.append(
            {
                "symbol": t.get("symbol"),
                "side": t.get("side"),
                "strategy": t.get("strategy"),
                "paper_or_live": t.get("paper_or_live"),
                "price": t.get("price"),
                "qty": t.get("qty"),
                "pnl": t.get("pnl"),
                "confidence": t.get("confidence"),
                "asset_score": t.get("asset_score"),
                "regime": t.get("regime"),
                "session": t.get("session"),
                "status": t.get("status"),
                "created_at": t.get("created_at"),
            }
        )

    by_strat: dict[str, dict[str, float | int]] = {}
    for t in rows:
        st = str(t.get("strategy") or "unknown")
        agg = by_strat.setdefault(st, {"n": 0, "wins": 0, "losses": 0, "pnl_sum": 0.0})
        agg["n"] += 1
        pnl_raw = t.get("pnl")
        try:
            pnl = float(pnl_raw) if pnl_raw is not None else None
        except (TypeError, ValueError):
            pnl = None
        if pnl is not None:
            agg["pnl_sum"] += pnl
            if pnl > 0:
                agg["wins"] += 1
            elif pnl < 0:
                agg["losses"] += 1

    agg2: dict[str, Any] = {}
    for k, v in by_strat.items():
        n = int(v["n"])
        wins = int(v["wins"])
        losses = int(v["losses"])
        denom = wins + losses
        wr = (wins / denom) if denom else None
        agg2[k] = {
            "trades": n,
            "labeled_outcomes": denom,
            "approx_win_rate": round(wr, 4) if wr is not None else None,
            "total_pnl": round(float(v["pnl_sum"]), 4),
        }

    return out, agg2


def _extract_json_obj(text: str) -> dict[str, Any]:
    text = (text or "").strip()
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        try:
            data = json.loads(text[start : end + 1])
            return data if isinstance(data, dict) else {}
        except json.JSONDecodeError:
            pass
    return {}


def _call_openai(settings: Settings, system: str, user_payload: str) -> dict[str, Any]:
    key = (settings.openai_api_key or "").strip()
    if not key:
        return {}
    model = (settings.openai_model or "gpt-4-turbo").strip() or "gpt-4-turbo"
    body: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user_payload},
        ],
        "temperature": 0.25,
        "response_format": {"type": "json_object"},
    }
    try:
        with httpx.Client(timeout=120.0) as client:
            r = client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                },
                json=body,
            )
            r.raise_for_status()
            data = r.json()
    except Exception:
        return {}

    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return {}
    return _extract_json_obj(str(content))


def ai_learning_cycle(
    settings: Settings,
    user_id: str,
    *,
    brokers: broker_mod.BrokerClients | None = None,
    paper_or_live: str = "paper",
) -> dict[str, Any] | None:
    """Fetch trades + portfolio chart metrics (Alpaca equity curve), ask OpenAI for structured adjustments."""
    key = (settings.openai_api_key or "").strip()
    if not key:
        return None

    limit = max(20, min(500, int(getattr(settings, "ai_learning_trade_limit", 120))))
    trades = fetch_trades(settings, user_id, strategy=None, paper_or_live=None, limit=limit)
    min_tr = max(1, int(getattr(settings, "ai_learning_min_trades", 24)))
    min_lbl = max(0, int(getattr(settings, "ai_learning_min_labeled", 8)))
    if len(trades) < min_tr:
        return None
    if _labeled_pnl_outcomes(trades) < min_lbl:
        return None

    sample, aggregates = _trade_slices(trades, max_rows=min(80, limit))
    portfolio_ctx = fetch_portfolio_learning_context(brokers, paper_or_live)
    qengine_ctx = qengine_learning_snapshot(settings, trades)

    system = (
        "You analyze systematic trading logs AND portfolio equity-curve summaries for a multi-strategy bot "
        "(standard, fibonacci, hybrid, combined, AI_SCANNER, AI_ML_HYBRID). "
        "The equity metrics are derived from the same history as the user's portfolio chart (1W and 1M windows). "
        "When you see down_slope or equity_curve_under_pressure, lean defensive: tighter entries, lower risk, "
        "de-emphasize strategies that bleed in aggregates unless trades prove otherwise. "
        "If aggregate_by_strategy shows sustained losses on fibonacci, hybrid, or standard while others hold up, "
        "use strategy_weight_multipliers below 1.0 on the laggards until data improves. "
        "If recent trades cluster on one symbol (e.g. only BTC/USD), mention concentration risk in market_conditions.summary "
        "and slightly favor regime/scanner nudges that encourage breadth when the watchlist supports it. "
        "When appropriate, bias toward AI_ML_HYBRID or AI_SCANNER multipliers to experiment with stronger ranking "
        "(recovery_explore posture) — but never suggest reckless size-ups while drawdown is severe. "
        "Bracket stop/take-profit orders are not placed by this app; do not claim they are — sizing and gates are what you control here. "
        "Return ONLY a JSON object with these keys (portfolio_response may be null):\n"
        "strategy_win_rates: object mapping strategy name string to estimated win rate 0-1 "
        "(your estimate from the data, can disagree slightly from naive counts);\n"
        "scoring_adjustments: object with optional fields: "
        "confidence_delta (-15 to 15, additive to model confidence), "
        "min_confidence_delta (-15 to 15): NEGATIVE lowers scanner confidence floor (fewer missed entries when curve healthy); "
        "positive raises bar (stricter). "
        "max_trades_per_day (8-24): optional cap on AI-scanner BUYs per day — lift slightly in recovery_explore if under-trading; "
        "lower when curve is stressed. "
        "ml_blend_ai_weight (0.2-0.9 or null to leave default), "
        "strategy_weight_multipliers: optional object strategy->factor 0.85-1.15;\n"
        "recommended_position_size: object with risk_multiplier (0.7-1.3 vs baseline smart risk);\n"
        "market_conditions: object with favored_regimes: string[] (e.g. TRENDING_UP, RANGING), "
        "regime_confidence_boost (0-10, extra points when regime matches), "
        "summary (one short paragraph tying trades + curve together);\n"
        "portfolio_response: null or object (null if curve data missing): "
        "posture: defensive | neutral | recovery_explore; "
        "curve_assessment: one short paragraph; "
        "strategy_weight_multipliers OR strategy_shifts: optional strategy->factor 0.85-1.15 curve-driven tweaks; "
        "additional_confidence_delta (-8 to 8, added to confidence_delta intent from the equity path); "
        "additional_min_confidence_delta (0 to 8 when defensive); "
        "ml_blend_ai_weight (0.2-0.9, optional override when testing ML-heavy recovery); "
        "favored_regimes optional string[] appended to market_conditions; "
        "risk_multiplier_adjustment (-0.2 to 0.2) ADDED to recommended_position_size.risk_multiplier after clamping. "
        "If data is sparse, keep deltas small and risk_multiplier near 1."
        "\nYou receive qengine_runtime: scanner/threshold context plus confidence stats on executed trades; "
        "tie recommendations to those gates (do not invent no-trade counts)."
    )
    user_msg = json.dumps(
        {
            "trade_count_available": len(trades),
            "labeled_pnl_outcomes": _labeled_pnl_outcomes(trades),
            "recent_trades_sample": sample,
            "aggregate_by_strategy": aggregates,
            "portfolio_equity_curve_summary": portfolio_ctx,
            "qengine_runtime": qengine_ctx,
        },
        default=str,
    )

    parsed = _call_openai(settings, system, user_msg)
    if not parsed or not _learning_payload_has_signal(parsed):
        return None

    swr = parsed.get("strategy_win_rates")
    if not isinstance(swr, dict):
        swr = {}
    sa = parsed.get("scoring_adjustments")
    if not isinstance(sa, dict):
        sa = {}

    rp = parsed.get("recommended_position_size")
    if not isinstance(rp, dict):
        rp = {}
    mc = parsed.get("best_market_conditions") or parsed.get("market_conditions")
    if not isinstance(mc, dict):
        mc = {}
    # Inject computed equity-curve context up front so downstream clamping
    # (notably risk_multiplier upper bound) can react to drawdown signals
    # before any LLM-suggested risk_multiplier_adjustment is applied.
    if portfolio_ctx:
        mc["computed_portfolio_metrics"] = portfolio_ctx

    pr_raw = parsed.get("portfolio_response")
    pr = pr_raw if isinstance(pr_raw, dict) else {}
    if pr:
        _apply_portfolio_response_extras(sa, rp, mc, pr)

    mc_out = dict(mc)
    if pr:
        mc_out["ai_portfolio_response"] = pr

    saved = insert_ai_learning_suggestion(
        settings,
        user_id,
        strategy_win_rates=swr,
        scoring_adjustments=sa,
        recommended_position_size=rp,
        market_conditions=mc_out,
    )
    if saved:
        return saved
    return {
        "user_id": user_id,
        "strategy_win_rates": swr,
        "scoring_adjustments": sa,
        "recommended_position_size": rp,
        "market_conditions": mc_out,
    }



def public_learning_summary(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """Strip fields for API responses (no secrets)."""
    if not row:
        return None
    return {
        "created_at": row.get("created_at"),
        "strategy_win_rates": row.get("strategy_win_rates") or {},
        "scoring_adjustments": row.get("scoring_adjustments") or {},
        "recommended_position_size": row.get("recommended_position_size") or {},
        "market_conditions": row.get("market_conditions") or {},
    }


def hydrate_runtime_from_db(settings: Settings, user_id: str) -> dict[str, Any]:
    row = fetch_latest_ai_learning_suggestion(settings, user_id)
    return suggestion_to_runtime(row)
