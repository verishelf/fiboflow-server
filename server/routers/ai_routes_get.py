from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from ai_asset_selector import (
    normalize_selection_maps,
    resolve_dashboard_universe,
    run_ai_asset_ranking,
    scan_targets_for_ai_ranking,
)
from ai_learning import public_learning_summary
from alpaca_universe import fetch_tradable_universe_symbols
from database import fetch_asset_ai_snapshots, fetch_latest_ai_learning_suggestion
from market_hours import filter_scan_assets_for_equity_session
from performance import metrics_for_strategy
from penny_scanner import load_watchlist_json, load_watchsymbol_strings
from strategy_optimizer import strategy_weight_map

router = APIRouter()


@router.get("/ai-assets")
def get_ai_assets() -> dict[str, Any]:
    """Ranked watchlist with combined AI/ML/Fib scores for the mobile asset picker."""
    import main as main_mod

    mode = main_mod._resolved_broker_mode()
    state = main_mod.state
    st = main_mod.settings
    sel = normalize_selection_maps(getattr(state, "ai_asset_selection", {}))
    full = fetch_tradable_universe_symbols(st, mode)
    if not full:
        full = list(st.scan_assets_list())
    universe = filter_scan_assets_for_equity_session(
        resolve_dashboard_universe(st, sel, full)
    )
    scan_subset = scan_targets_for_ai_ranking(st, sel, universe)
    assets = run_ai_asset_ranking(
        mode,
        st,
        state.user_id,
        assets=universe,
        scan_only=scan_subset,
        selection=sel,
        learning=main_mod._learning_for_scan(),
    )
    pw_list = load_watchsymbol_strings() if sel.get("penny_stock_mode") else []
    return {
        "assets": assets,
        "universe": universe,
        "top_n": st.scanner_top_n,
        "selection": sel,
        "penny_stock_mode": bool(sel.get("penny_stock_mode")),
        "penny_watchlist_empty": bool(sel.get("penny_stock_mode")) and len(pw_list) == 0,
        "penny_watchlist_count": len(pw_list),
        "scored_symbols": scan_subset,
        "scored_symbols_count": len(scan_subset),
        "ai_assets_scan_max": st.ai_assets_scan_max,
    }


@router.get("/selected-assets")
def get_selected_assets_route() -> dict[str, Any]:
    import main as main_mod

    return normalize_selection_maps(getattr(main_mod.state, "ai_asset_selection", {}))


@router.get("/penny-watchlist")
def get_penny_watchlist_route() -> dict[str, Any]:
    data = load_watchlist_json()
    if not data:
        return {"pennyWatchlist": [], "updated_at": None, "meta": None}
    return data


@router.get("/asset-ai-snapshots")
def get_asset_ai_snapshots_route() -> dict[str, Any]:
    """Last persisted ranking from the trading loop (Supabase or memory)."""
    import main as main_mod

    mode = main_mod._resolved_broker_mode()
    st = main_mod.settings
    uid = main_mod.state.user_id
    return {
        "items": fetch_asset_ai_snapshots(st, uid, paper_or_live=mode, limit=80),
    }


@router.get("/ai-learning-suggestions")
def ai_learning_suggestions_route() -> dict[str, Any]:
    import main as main_mod

    uid = main_mod.state.user_id
    st = main_mod.settings
    row = fetch_latest_ai_learning_suggestion(st, uid)
    active = main_mod._learning_for_scan()
    return {
        "latest": public_learning_summary(row),
        "runtime_nudges": active if active is not None else {},
    }


@router.get("/strategy-performance")
def get_strategy_performance() -> dict[str, Any]:
    import main as main_mod

    st = main_mod.settings
    uid = main_mod.state.user_id
    learn = main_mod._learning_for_scan()
    bm = main_mod._resolved_broker_mode()
    weights = strategy_weight_map(st, uid, learning=learn, paper_or_live=bm)
    keys = ("standard", "fibonacci", "hybrid", "combined", "AI_SCANNER", "AI_ML_HYBRID")
    strategies: list[dict[str, Any]] = []
    for key in keys:
        mrow = metrics_for_strategy(st, uid, key, paper_or_live=bm)
        w = weights.get(key)
        if w is None and key == "combined":
            w = (weights.get("standard", 1.0) + weights.get("fibonacci", 1.0)) / 2
        strategies.append(
            {
                "strategy": key,
                "metrics": mrow,
                "optimizer_weight": w,
            }
        )
    return {"strategies": strategies, "weights": weights}
