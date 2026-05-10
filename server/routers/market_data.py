from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from market_data import bars_for_symbol

router = APIRouter()


@router.get("/bars/{symbol}")
def bars_endpoint(
    symbol: str,
    limit: int = Query(120, ge=2, le=600, description="Most-recent bars to return (chronological)"),
    days: int = Query(5, ge=1, le=30, description="History window pulled from data feed"),
) -> dict[str, Any]:
    """Recent close bars for a symbol — backs the TradeDetail mini-chart on the
    Trades screen. Pure read-only and unauthenticated to match the rest of the
    market-data routes."""
    import main as main_mod

    mode = main_mod._resolved_broker_mode()
    settings = main_mod.settings
    sym = symbol.strip()
    if not sym:
        raise HTTPException(status_code=400, detail="symbol required")
    try:
        _, _, _, closes = bars_for_symbol(sym, mode, settings, limit_days=int(days))
    except Exception as ex:
        raise HTTPException(status_code=400, detail=str(ex)) from ex
    n = int(closes.size)
    if n < 1:
        return {"symbol": sym.upper(), "closes": [], "count": 0}
    take = min(int(limit), n)
    tail = closes[-take:]
    return {
        "symbol": sym.upper(),
        "closes": [float(x) for x in tail.tolist()],
        "count": int(tail.size),
    }


@router.get("/ticker-marquee")
def ticker_marquee() -> dict[str, Any]:
    """Latest price + change vs ~4h lookback on 1m bars for SCAN_ASSETS (watchlist ticker)."""
    import main as main_mod

    mode = main_mod._resolved_broker_mode()
    settings = main_mod.settings
    items: list[dict[str, Any]] = []
    for sym_raw in settings.scan_assets_list():
        sym = sym_raw.strip()
        if not sym:
            continue
        _, _, _, closes = bars_for_symbol(sym, mode, settings, limit_days=3)
        if closes.size < 2:
            items.append({"symbol": sym.upper(), "price": None, "change_pct": None})
            continue
        last = float(closes[-1])
        look = min(240, int(closes.size) - 1)
        prev = float(closes[-1 - look]) if look > 0 else last
        chg = ((last - prev) / prev * 100.0) if prev else 0.0
        crypto = "/" in sym
        price_r = round(last, 6 if (last < 1.0 and crypto) else (4 if crypto else 2))
        items.append(
            {
                "symbol": sym.upper(),
                "price": price_r,
                "change_pct": round(float(chg), 2),
            }
        )
    return {"items": items}
