"""Combine rule-based AI/Fib scores with ML prediction for ranking and signals."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from config import Settings
from data_manager import insert_ml_training_sample
from ml_drift import effective_ai_weight, get_drift_monitor
from ml_model import (
    FEATURE_ORDER,
    LSTMDirectionModel,
    MLPredictResult,
    build_feature_vector,
    get_xgb_model,
)
from fundamentals import fundamentals_features
from news_sentiment import news_sentiment_24h


def _blend_confidence(ai_conf: float, ml_conf: float, ai_weight: float) -> float:
    ml_w = 1.0 - ai_weight
    return float(max(0.0, min(100.0, ai_conf * ai_weight + ml_conf * ml_w)))


def _merge_signals(rule_signal: str, prob_up: float) -> str:
    """Reduce false entries when rule and ML disagree."""
    ml_buy = prob_up >= 0.55
    ml_sell = prob_up <= 0.45
    if rule_signal == "BUY":
        if ml_sell and prob_up < 0.48:
            return "HOLD"
        return "BUY"
    if rule_signal == "SELL":
        if ml_buy and prob_up > 0.52:
            return "HOLD"
        return "SELL"
    if rule_signal == "HOLD":
        if ml_buy and prob_up >= 0.58:
            return "BUY"
        if ml_sell and prob_up <= 0.42:
            return "SELL"
    return "HOLD"


def _ensemble_prob(xgb_r: MLPredictResult, lstm_r: MLPredictResult | None, settings: Settings) -> MLPredictResult:
    if lstm_r is None:
        return xgb_r
    w = float(getattr(settings, "ml_lstm_blend_weight", 0.35))
    w = max(0.0, min(0.8, w))
    p = (1.0 - w) * xgb_r.prob_up + w * lstm_r.prob_up
    direction = 1 if p >= 0.5 else 0
    certainty = abs(p - 0.5) * 2.0
    conf = float(max(0.0, min(100.0, certainty * 100.0)))
    return MLPredictResult(prob_up=float(p), direction=direction, confidence=conf)


def enrich_opportunities_ml(
    rows: list[dict[str, Any]],
    ltf_by_sym: dict[str, pd.DataFrame],
    settings: Settings,
    user_id: str,
    *,
    paper_or_live: str,
    ml_blend_ai_weight_override: float | None = None,
) -> list[dict[str, Any]]:
    """
    Adds ml_* fields and refreshes signal/confidence using AI/ML blend.
    Falls back to rule-only when ML disabled or model unavailable.
    """
    if not getattr(settings, "ml_enabled", False):
        for r in rows:
            r["ml_applied"] = False
            r["confidence_blended"] = float(r.get("confidence_adjusted") or r.get("confidence") or 0.0)
            r["hybrid_rank_score"] = float(r["confidence_blended"]) + float(r.get("score") or 0.0) * 0.01
        return sorted(rows, key=lambda x: x["hybrid_rank_score"], reverse=True)

    xgb = get_xgb_model(settings)
    lstm: LSTMDirectionModel | None = None
    if getattr(settings, "ml_use_lstm", False):
        lstm = LSTMDirectionModel(settings)

    ai_w = float(getattr(settings, "ml_blend_ai_weight", 0.6))
    if ml_blend_ai_weight_override is not None:
        ai_w = float(ml_blend_ai_weight_override)
    ai_w = max(0.2, min(0.9, ai_w))
    ai_w, drift_snap = effective_ai_weight(settings, ai_w)
    drift_monitor = get_drift_monitor(settings)
    drift_active = bool(drift_snap.get("drift_active"))

    move_m = None
    if getattr(settings, "qengine_move_model_enabled", True):
        try:
            from qengine.models.move_regressor import get_move_model

            move_m = get_move_model(settings)
        except Exception:
            move_m = None

    out: list[dict[str, Any]] = []
    for row in rows:
        sym = row.get("symbol") or ""
        df = ltf_by_sym.get(sym)
        d = dict(row)
        rule_sig = str(d.get("signal") or "HOLD")
        d["rule_signal"] = rule_sig
        ai_conf = float(d.get("confidence_adjusted") or d.get("confidence") or 0.0)
        fib_prox = float(d.get("fib_proximity") or 0.0)
        near_fib = bool(d.get("near_fib_zone"))
        regime = str(d.get("regime") or "RANGING")
        session = str(d.get("session") or "OFF")

        if not xgb.is_available or df is None:
            d["ml_applied"] = False
            d["ml_prob_up"] = None
            d["ml_confidence"] = None
            d["confidence_blended"] = ai_conf
            d["signal"] = rule_sig
            d["hybrid_rank_score"] = ai_conf + float(d.get("score") or 0.0) * 0.01
            out.append(d)
            continue

        ind_snap = None
        try:
            from indicators import compute_indicators

            ind_snap = compute_indicators(df)
        except Exception:
            ind_snap = None
        sent = news_sentiment_24h(sym, settings)
        if sent != 0.0:
            d["news_sentiment_24h"] = round(float(sent), 4)
        fund = fundamentals_features(sym, settings)
        if any(abs(v) > 1e-9 for v in fund.values()):
            d["fundamentals"] = {k: round(v, 4) for k, v in fund.items()}
        X = build_feature_vector(
            df,
            fib_prox=fib_prox,
            near_fib=near_fib,
            regime=regime,
            session=session,
            ind=ind_snap,
            news_sentiment_24h=sent,
            fundamentals=fund,
        )
        if X is None:
            d["ml_applied"] = False
            d["confidence_blended"] = ai_conf
            d["hybrid_rank_score"] = ai_conf + float(d.get("score") or 0.0) * 0.01
            out.append(d)
            continue

        try:
            xgb_r = xgb.predict_row(X)
        except Exception:
            d["ml_applied"] = False
            d["confidence_blended"] = ai_conf
            d["hybrid_rank_score"] = ai_conf + float(d.get("score") or 0.0) * 0.01
            out.append(d)
            continue

        lstm_r: MLPredictResult | None = None
        if lstm is not None and lstm.is_available:
            try:
                lstm_r = lstm.predict_row(df)
            except Exception:
                lstm_r = None
        combined = _ensemble_prob(xgb_r, lstm_r, settings)

        if sent != 0.0:
            # Soft sentiment nudge so the new feature has impact even before the
            # next retrain promotes a model that learns it. Capped to ±5pp on
            # prob_up so it can't flip a signal on noisy headlines alone.
            nudged = float(combined.prob_up) + 0.05 * float(sent)
            nudged = max(0.0, min(1.0, nudged))
            certainty = abs(nudged - 0.5) * 2.0
            combined = MLPredictResult(
                prob_up=nudged,
                direction=1 if nudged >= 0.5 else 0,
                confidence=float(max(0.0, min(100.0, certainty * 100.0))),
            )

        ml_conf = combined.confidence
        blended = _blend_confidence(ai_conf, ml_conf, ai_w)
        merged_sig = _merge_signals(rule_sig, combined.prob_up)

        extra_risk_nudge = 1.0
        if merged_sig == "BUY" and rule_sig == "BUY" and combined.prob_up >= 0.6:
            extra_risk_nudge = 1.06
        elif merged_sig == "BUY" and combined.prob_up < 0.52:
            extra_risk_nudge = 0.94
        blended_for_risk = min(100.0, blended * extra_risk_nudge)

        d["ml_applied"] = True
        d["ml_prob_up"] = round(float(combined.prob_up), 4)
        d["ml_confidence"] = round(ml_conf, 2)
        d["ml_direction"] = combined.direction
        d["confidence_blended"] = round(blended, 2)
        d["confidence_for_risk"] = round(blended_for_risk, 2)
        d["signal"] = merged_sig
        d["strategy_profile"] = "AI_ML_HYBRID"
        d["hybrid_rank_score"] = blended + float(d.get("score") or 0.0) * 0.01
        if drift_active:
            d["ml_drift_active"] = True
            d["ml_drift_reason"] = drift_snap.get("last_reason")

        try:
            ts_now = float(getattr(df.index[-1], "timestamp", lambda: 0.0)())
            close_now = float(df["close"].iloc[-1])
            if ts_now > 0 and np.isfinite(close_now):
                drift_monitor.observe_bar(sym, ts_now, close_now)
                drift_monitor.record_prediction(sym, ts_now, combined.prob_up, close_now)
        except Exception:
            pass

        if move_m is not None and getattr(move_m, "is_available", False):
            try:
                mv = move_m.predict_row(X)
                if mv is not None:
                    d["ml_expected_move_bps"] = round(float(mv), 4)
            except Exception:
                pass
        try:
            from qengine.features.extended import compute_extended_features

            ext = compute_extended_features(df, ind=ind_snap)
            if ext:
                d["qengine_features"] = ext
        except Exception:
            pass

        if getattr(settings, "ml_log_samples", True):
            try:
                feat_dict = {k: float(v) for k, v in zip(FEATURE_ORDER, X.ravel(), strict=True)}
                insert_ml_training_sample(
                    settings,
                    user_id=user_id,
                    symbol=sym,
                    paper_or_live=paper_or_live,
                    features=feat_dict,
                    label=None,
                    horizon=int(getattr(settings, "ml_label_horizon", 3)),
                    meta={"prob_up": combined.prob_up, "signal": merged_sig},
                )
            except Exception:
                pass

        out.append(d)

    out.sort(key=lambda x: float(x.get("hybrid_rank_score") or 0.0), reverse=True)
    return out
