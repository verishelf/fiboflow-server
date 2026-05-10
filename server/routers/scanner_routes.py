from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from alpaca.data.timeframe import TimeFrame, TimeFrameUnit
from market_bars import fetch_bars_dataframe
from market_regime import detect_regime
from scanner import scan_opportunities, top_opportunities

router = APIRouter()


@router.get("/opportunities")
def get_opportunities() -> list[dict[str, Any]]:
    import main as main_mod

    mode = main_mod._resolved_broker_mode()
    return scan_opportunities(
        mode,
        main_mod.settings,
        main_mod.state.user_id,
        learning=main_mod._learning_for_scan(),
    )


@router.get("/opportunities/top")
def get_opportunities_top() -> list[dict[str, Any]]:
    import main as main_mod

    mode = main_mod._resolved_broker_mode()
    st = main_mod.settings
    return top_opportunities(
        mode,
        st,
        main_mod.state.user_id,
        n=st.scanner_top_n,
        learning=main_mod._learning_for_scan(),
    )


@router.get("/ml-opportunities")
def get_ml_opportunities() -> list[dict[str, Any]]:
    """Ranked scan including ML fields (same pipeline as /opportunities when ML_ENABLED)."""
    import main as main_mod

    mode = main_mod._resolved_broker_mode()
    return scan_opportunities(
        mode,
        main_mod.settings,
        main_mod.state.user_id,
        learning=main_mod._learning_for_scan(),
    )


@router.post("/ml-retrain")
def post_ml_retrain(train_lstm: bool = False) -> dict[str, Any]:
    """Trigger XGBoost (+ optional LSTM) retrain from latest bars and labeled samples."""
    from data_manager import run_ml_retrain

    import main as main_mod

    mode = main_mod._resolved_broker_mode()
    uid = main_mod.state.user_id
    st = main_mod.settings
    return run_ml_retrain(
        st,
        paper_or_live=mode,
        train_lstm=train_lstm or bool(st.ml_use_lstm),
        user_id=uid,
    )


@router.get("/regime")
def get_regime(symbol: str | None = None) -> dict[str, Any]:
    import main as main_mod

    sym = (symbol or main_mod.state.default_symbol).strip()
    if not sym:
        raise HTTPException(status_code=400, detail="symbol required")
    mode = main_mod._resolved_broker_mode()
    st = main_mod.settings
    df = fetch_bars_dataframe(
        sym,
        mode,
        TimeFrame(5, TimeFrameUnit.Minute),
        settings=st,
        lookback_days=14,
    )
    if df is None or len(df) < 40:
        raise HTTPException(status_code=400, detail="Insufficient bars for regime")
    return detect_regime(df)
