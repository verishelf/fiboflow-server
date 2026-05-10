from __future__ import annotations

from typing import Any

from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
def health() -> dict[str, Any]:
    """Liveness + lightweight trading readiness (no secrets). Safe without lock — health checks only."""
    out: dict[str, Any] = {"status": "ok"}
    try:
        import main as main_mod

        st = main_mod.state
        cfg = main_mod.settings
        se = main_mod._merge_strategy_engine(getattr(st, "strategy_engine", {}))
        use_se = se.get("mode") == "ai" and bool(se.get("auto_execute"))
        toggles_on = any((se.get("toggles") or {}).values())
        strat = dict(getattr(st, "strategies", {}))
        out["trading"] = {
            "auto_trade": bool(getattr(st, "auto_trade", False)),
            "ai_scanner_enabled": bool(getattr(cfg, "ai_scanner_enabled", True)),
            "ai_scanner_strategy_on": bool(strat.get("ai_scanner", True)),
            "active_path": (
                "strategy_engine_auto"
                if use_se
                else (
                    "ai_scanner"
                    if getattr(cfg, "ai_scanner_enabled", True) and strat.get("ai_scanner", True)
                    else "classic_ma_fib"
                )
            ),
            "strategy_engine_evaluates": bool(toggles_on or use_se),
            "poll_interval_sec": float(getattr(cfg, "poll_interval_sec", 45) or 45),
        }
    except Exception:
        pass
    return out


@router.get("/qengine/status")
def qengine_status() -> dict[str, Any]:
    """Self-improving layer flags + move-regressor artifact (no secrets)."""
    import main as main_mod

    from qengine.models.move_regressor import get_move_model, move_model_path

    settings = main_mod.settings
    mm = get_move_model(settings)
    mp = move_model_path(settings)
    return {
        "qengine_enabled": bool(getattr(settings, "qengine_enabled", True)),
        "min_execution_confidence": float(getattr(settings, "qengine_min_execution_confidence", 0.7)),
        "epsilon_greedy": float(getattr(settings, "qengine_epsilon_greedy", 0.2)),
        "move_model_enabled": bool(getattr(settings, "qengine_move_model_enabled", True)),
        "move_model_path": str(mp),
        "move_model_available": mm.is_available,
        "layout": {
            "data": "server/qengine/features",
            "models": "server/qengine/models",
            "strategies": "server/qengine/strategies",
            "backtesting": "server/qengine/backtesting",
            "risk": "server/qengine/risk (use trade_filter + smart_risk + trailing_stop)",
            "analytics": "server/qengine/analytics",
            "rl": "server/qengine/rl",
        },
    }
