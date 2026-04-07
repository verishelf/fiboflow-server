"""Multi-asset opportunity scan — indicators, Fib, regime, MTF, scoring, ranking."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

from ai_learning import apply_learning_post_ml
from ai_scorer import OpportunityScore, score_opportunity, to_opportunity_dict
from config import Settings
from fibonacci_engine import near_fib_zone_from_df
from indicators import compute_indicators, indicator_bundle_dict
from market_bars import fetch_bars_dataframes_batch
from market_regime import detect_regime
from multi_timeframe import confirm_multi_timeframe_from_htf
from session_filter import current_session_utc
from strategy_optimizer import booster_for_fib, strategy_weight_map
from confidence_engine import adjust_confidence
from ml_scanner import enrich_opportunities_ml
from qengine.pipeline import finalize_scan_rows
from symbols import normalize_symbol


@dataclass
class ScanConfig:
    assets: list[str]
    min_bars_ltf: int = 60


def _norm_symbol(s: str) -> str:
    return normalize_symbol(s.strip())


def scan_opportunities(
    paper_or_live: str,
    settings: Settings,
    user_id: str,
    *,
    assets: list[str] | None = None,
    learning: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    cfg_symbols = assets or settings.scan_assets_list()
    sym_norm = [_norm_symbol(s) for s in cfg_symbols if s.strip()]
    if not sym_norm:
        return []

    weights = strategy_weight_map(settings, user_id, learning=learning, paper_or_live=paper_or_live)
    fib_w = booster_for_fib(weights)
    session = current_session_utc()
    ranked: list[tuple[float, dict[str, Any]]] = []

    ltf_tf = TimeFrame(5, TimeFrameUnit.Minute)
    ltf_by_sym = fetch_bars_dataframes_batch(
        sym_norm,
        paper_or_live,
        ltf_tf,
        settings=settings,
        lookback_days=14,
        copy_cached=False,
    )
    htf_by_sym = fetch_bars_dataframes_batch(
        sym_norm,
        paper_or_live,
        TimeFrame.Hour,
        settings=settings,
        lookback_days=45,
        copy_cached=False,
    )

    for symbol in sym_norm:
        df_ltf = ltf_by_sym.get(symbol)
        if df_ltf is None or len(df_ltf) < 50:
            continue

        ind = compute_indicators(df_ltf)
        near, prox, fib_levels = near_fib_zone_from_df(df_ltf)
        reg = detect_regime(df_ltf)
        regime = str(reg["regime"])

        opp = score_opportunity(
            symbol,
            ind,
            near_fib=near,
            fib_prox=prox,
            regime=regime,
            session=session,
            weight_fib=fib_w,
        )
        conf_adj = adjust_confidence(opp.confidence, weights)

        mtf_ok, mtf_reason = confirm_multi_timeframe_from_htf(
            opp.signal,
            htf_by_sym.get(symbol),
        )

        extra = {
            "regime": regime,
            "session": session,
            "near_fib_zone": near,
            "fib_proximity": round(prox, 4),
            "fib_levels": fib_levels,
            "mtf_ok": mtf_ok,
            "mtf_reason": mtf_reason,
            "indicators": indicator_bundle_dict(ind) if ind else {},
            "confidence_adjusted": round(conf_adj, 2),
        }
        row = to_opportunity_dict(
            OpportunityScore(
                symbol=opp.symbol,
                score=opp.score,
                signal=opp.signal,
                confidence=conf_adj,
                breakdown=opp.breakdown,
            ),
            extra=extra,
        )
        # Use adjusted confidence for sort
        ranked.append((conf_adj + opp.score * 0.01, row))

    ranked.sort(key=lambda x: x[0], reverse=True)
    rows_out = [r[1] for r in ranked]
    blend_override = None
    if learning:
        bw = learning.get("ml_blend_ai_weight")
        if bw is not None:
            try:
                blend_override = float(bw)
            except (TypeError, ValueError):
                blend_override = None
    if getattr(settings, "ml_enabled", False):
        rows_out = enrich_opportunities_ml(
            rows_out,
            ltf_by_sym,
            settings,
            user_id,
            paper_or_live=paper_or_live,
            ml_blend_ai_weight_override=blend_override,
        )

    if learning:
        apply_learning_post_ml(rows_out, learning)
    if getattr(settings, "qengine_enabled", True):
        rows_out = finalize_scan_rows(rows_out, settings)
    return rows_out


def top_opportunities(
    paper_or_live: str,
    settings: Settings,
    user_id: str,
    *,
    n: int = 3,
    assets: list[str] | None = None,
    learning: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    all_rows = scan_opportunities(
        paper_or_live,
        settings,
        user_id,
        assets=assets,
        learning=learning,
    )
    return all_rows[:n]
