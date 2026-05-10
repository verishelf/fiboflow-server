"""AI-driven asset ranking for API + trading: combines scanner (indicators, Fib, regime, ML) with user selection rules."""

from __future__ import annotations

from typing import Any

from config import Settings
from penny_scanner import load_watchsymbol_strings
from scanner import scan_opportunities
from market_hours import (
    SESSION_CRYPTO_ALLOW,
    filter_scan_assets_for_equity_session,
    is_us_equity_regular_session_open,
)
from symbols import is_crypto_symbol, normalize_symbol


def normalize_selection_maps(sel: dict[str, Any] | None) -> dict[str, Any]:
    """Canonical keys: normalized symbols + penny_stock_mode."""
    if not sel or not isinstance(sel, dict):
        return {"selected_symbols": [], "auto_trade_by_symbol": {}, "penny_stock_mode": False}
    raw_sym = sel.get("selected_symbols") or []
    if not isinstance(raw_sym, list):
        raw_sym = []
    selected = [normalize_symbol(str(s)) for s in raw_sym if str(s).strip()]
    auto_raw = sel.get("auto_trade_by_symbol") or {}
    auto_norm: dict[str, bool] = {}
    if isinstance(auto_raw, dict):
        for k, v in auto_raw.items():
            auto_norm[normalize_symbol(str(k))] = bool(v)
    penny = bool(sel.get("penny_stock_mode"))
    return {"selected_symbols": selected, "auto_trade_by_symbol": auto_norm, "penny_stock_mode": penny}


def is_symbol_allowed_for_auto_trade(selection: dict[str, Any] | None, symbol: str) -> bool:
    """Respect penny allowlist, user whitelist, and per-symbol auto_trade off."""
    sel = normalize_selection_maps(selection)
    ns = normalize_symbol(symbol)
    if sel.get("penny_stock_mode"):
        pw = {normalize_symbol(s) for s in load_watchsymbol_strings()}
        if not pw:
            return False
        if ns not in pw:
            return False
    whitelisted = sel["selected_symbols"]
    if whitelisted:
        allowed_set = {normalize_symbol(s) for s in whitelisted}
        if ns not in allowed_set:
            if (
                not is_us_equity_regular_session_open()
                and allowed_set.isdisjoint(SESSION_CRYPTO_ALLOW)
                and ns in SESSION_CRYPTO_ALLOW
            ):
                pass
            else:
                return False
    auto = sel["auto_trade_by_symbol"]
    if ns in auto and not auto[ns]:
        return False
    return True


def resolve_dashboard_universe(
    settings: Settings,
    selection: dict[str, Any] | None,
    tradable_full: list[str],
) -> list[str]:
    """Full symbol list for GET /ai-assets: penny watchlist replaces Alpaca universe when mode on."""
    sel = normalize_selection_maps(selection)
    if sel.get("penny_stock_mode"):
        pw = load_watchsymbol_strings()
        if pw:
            return pw
        return list(settings.scan_assets_list())
    return tradable_full if tradable_full else list(settings.scan_assets_list())


def resolve_assets_for_execution(settings: Settings, selection: dict[str, Any] | None) -> list[str]:
    """Universe passed to scan_opportunities for the auto-trader loop."""
    sel = normalize_selection_maps(selection)
    if sel.get("penny_stock_mode"):
        syms = load_watchsymbol_strings()
        if syms:
            return filter_scan_assets_for_equity_session(syms)
        return filter_scan_assets_for_equity_session(list(settings.scan_assets_list()))
    if not sel["selected_symbols"]:
        return filter_scan_assets_for_equity_session(list(settings.scan_assets_list()))
    seen: set[str] = set()
    ordered: list[str] = []
    for raw in sel["selected_symbols"]:
        st = str(raw).strip()
        if not st:
            continue
        ns = normalize_symbol(st)
        if not ns or ns in seen:
            continue
        seen.add(ns)
        ordered.append(ns)
    return filter_scan_assets_for_equity_session(ordered)


def to_ai_asset_row(
    r: dict[str, Any],
    rank: int | None,
    top_n: int,
    selection: dict[str, Any] | None,
    *,
    scanner_ready: bool = True,
    in_scan_batch: bool | None = None,
) -> dict[str, Any]:
    sym = str(r.get("symbol", ""))
    ns = normalize_symbol(sym)
    sel = normalize_selection_maps(selection)
    if not scanner_ready:
        conf_f = None
    else:
        conf = r.get("confidence_blended")
        if conf is None:
            conf = r.get("confidence_adjusted", r.get("confidence", 0))
        try:
            conf_f = float(conf) if conf is not None else None
        except (TypeError, ValueError):
            conf_f = None
    score = r.get("hybrid_rank_score")
    if score is None and scanner_ready:
        try:
            score = float(r.get("score", 0)) + (conf_f or 0) * 0.01
        except (TypeError, ValueError):
            score = None
    elif not scanner_ready:
        score = None
    try:
        score_f = float(score) if score is not None else None
    except (TypeError, ValueError):
        score_f = None

    in_whitelist = True
    if sel.get("penny_stock_mode"):
        pw = {normalize_symbol(s) for s in load_watchsymbol_strings()}
        in_whitelist = bool(pw) and ns in pw
    elif sel["selected_symbols"]:
        in_whitelist = ns in {normalize_symbol(s) for s in sel["selected_symbols"]}
    auto_enabled = True
    if ns in sel["auto_trade_by_symbol"]:
        auto_enabled = sel["auto_trade_by_symbol"][ns]

    rank_out: int | None
    if rank is None or not scanner_ready:
        rank_out = None
    else:
        rank_out = rank + 1
    in_top = scanner_ready and rank is not None and rank < top_n
    batch_flag = True if scanner_ready else (True if in_scan_batch is None else bool(in_scan_batch))

    row_out: dict[str, Any] = {
        "symbol": sym,
        "score": round(score_f, 4) if score_f is not None else None,
        "signal": str(r.get("signal", "HOLD")).upper(),
        "confidence": round(conf_f, 2) if conf_f is not None else None,
        "regime": r.get("regime"),
        "session": r.get("session"),
        "asset_type": "crypto" if is_crypto_symbol(sym) else "stock",
        "rank": rank_out,
        "scanner_ready": scanner_ready,
        "in_scan_batch": batch_flag,
        "in_top_n": in_top,
        "ml_applied": bool(r.get("ml_applied")) if scanner_ready else False,
        "ml_prob_up": r.get("ml_prob_up") if scanner_ready else None,
        "mtf_ok": r.get("mtf_ok") if scanner_ready else None,
        "near_fib_zone": r.get("near_fib_zone") if scanner_ready else None,
        "in_selection_whitelist": in_whitelist
        if (sel["selected_symbols"] or sel.get("penny_stock_mode"))
        else True,
        "auto_trade_enabled": auto_enabled,
        "ai_selected": in_top,
    }
    if scanner_ready:
        apr = r.get("ai_profit_rank")
        if apr is not None:
            try:
                row_out["ai_profit_rank"] = int(apr)
            except (TypeError, ValueError):
                pass
        aps = r.get("ai_profit_score")
        if aps is not None:
            try:
                row_out["ai_profit_score"] = round(float(aps), 4)
            except (TypeError, ValueError):
                pass
    return row_out


def scan_targets_for_ai_ranking(
    settings: Settings,
    selection: dict[str, Any] | None,
    universe: list[str],
    *,
    scan_cap: int | None = None,
) -> list[str]:
    """Subset of `universe` to run heavy scanner on (capped); priority: SCAN_ASSETS then user picks."""
    sel = normalize_selection_maps(selection)
    cap = max(1, int(scan_cap)) if scan_cap is not None else max(
        1, int(getattr(settings, "ai_assets_scan_max", 80))
    )
    if sel.get("penny_stock_mode"):
        pw_n = len(load_watchsymbol_strings())
        if pw_n > 0:
            cap = max(cap, pw_n)
    universe_ns = {normalize_symbol(u) for u in universe}
    seen_ns: set[str] = set()
    ordered: list[str] = []

    def push(raw: str) -> None:
        st = str(raw).strip()
        if not st:
            return
        ns = normalize_symbol(st)
        if ns not in universe_ns or ns in seen_ns:
            return
        seen_ns.add(ns)
        canon = next((u for u in universe if normalize_symbol(u) == ns), ns)
        ordered.append(canon)

    if sel.get("penny_stock_mode"):
        for s in load_watchsymbol_strings():
            if len(ordered) >= cap:
                break
            push(s)
        if ordered:
            return ordered

    for s in settings.scan_assets_list():
        if len(ordered) >= cap:
            break
        push(s)
    for s in sel["selected_symbols"]:
        if len(ordered) >= cap:
            break
        push(s)
    if not ordered:
        for s in resolve_assets_for_execution(settings, sel):
            if len(ordered) >= cap:
                break
            push(s)
    return ordered


def run_ai_asset_ranking(
    paper_or_live: str,
    settings: Settings,
    user_id: str,
    *,
    assets: list[str] | None = None,
    scan_only: list[str] | None = None,
    selection: dict[str, Any] | None = None,
    learning: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """
    Rank assets using the full scanner pipeline (technical + Fib + regime + MTF + ML).

    Returns one row per configured symbol. Symbols skipped by the scanner (e.g. not enough
    bars yet) still appear so clients can whitelist / toggle auto-trade for the full universe.
    """
    raw_list = list(assets) if assets is not None else settings.scan_assets_list()
    seen: set[str] = set()
    universe_order: list[str] = []
    for s in raw_list:
        st = str(s).strip()
        if not st:
            continue
        ns = normalize_symbol(st)
        if ns in seen:
            continue
        seen.add(ns)
        universe_order.append(st)

    scan_raw = list(scan_only) if scan_only is not None else universe_order
    scan_seen: set[str] = set()
    scan_order: list[str] = []
    for s in scan_raw:
        st = str(s).strip()
        if not st:
            continue
        ns = normalize_symbol(st)
        if ns in scan_seen:
            continue
        scan_seen.add(ns)
        scan_order.append(st)

    rows = scan_opportunities(
        paper_or_live,
        settings,
        user_id,
        assets=scan_order,
        learning=learning,
    )
    by_ns: dict[str, dict[str, Any]] = {}
    scan_rank: dict[str, int] = {}
    for i, r in enumerate(rows):
        ns = normalize_symbol(str(r.get("symbol", "")))
        if ns:
            by_ns[ns] = r
            scan_rank[ns] = i

    scan_ns = {normalize_symbol(s) for s in scan_order}
    n = int(getattr(settings, "scanner_top_n", 3))
    out: list[dict[str, Any]] = []
    for sym in universe_order:
        ns = normalize_symbol(sym)
        r = by_ns.get(ns)
        if r is not None:
            pos = scan_rank.get(ns, 0)
            out.append(to_ai_asset_row(r, pos, n, selection, scanner_ready=True))
        else:
            placeholder: dict[str, Any] = {
                "symbol": sym,
                "signal": "HOLD",
                "confidence_adjusted": None,
                "score": None,
                "regime": None,
                "session": None,
            }
            in_batch = ns in scan_ns
            out.append(
                to_ai_asset_row(
                    placeholder,
                    None,
                    n,
                    selection,
                    scanner_ready=False,
                    in_scan_batch=in_batch,
                )
            )
    return out


def snapshot_rows_from_ranked(
    ranked: list[dict[str, Any]],
    settings: Settings,
    selection: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    n = int(getattr(settings, "scanner_top_n", 3))
    return [to_ai_asset_row(r, i, n, selection, scanner_ready=True) for i, r in enumerate(ranked)]
