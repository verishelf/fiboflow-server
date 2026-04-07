"""AI scanner trading pass: rank assets, filter, size with smart risk, execute, trailing exits."""

from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import broker as broker_mod
from ai_asset_selector import (
    is_symbol_allowed_for_auto_trade,
    resolve_assets_for_execution,
    snapshot_rows_from_ranked,
)
from config import Settings
from database import fetch_trades, insert_trade, upsert_asset_ai_snapshots
from equity_baseline import (
    ensure_equity_baseline_attrs,
    equity_start_of_day_for_mode,
    rollover_equity_day as rollover_equity_day_for_mode,
)
from kill_switch import check_kill_switch, consecutive_losses_from_trades
from trade_attribution import ai_scanner_buy_decision
from market_data import bars_for_symbol
from news_filter import is_news_blocked
from performance import metrics_for_strategy
from portfolio_manager import allows_new_entry, position_market_value
from risk_manager import clamp_buy_qty_for_equity, equity_for_position_sizing, shares_for_risk
from scanner import scan_opportunities
from session_filter import current_session_utc
from smart_risk import smart_risk_pct
from symbols import normalize_symbol, quote_symbol_for_data, symbols_same_instrument
from trade_filter import DailyTradeCounter, TradeFilterConfig, estimate_rr, passes_trade_filter
from trailing_stop import TrailState, init_trail, should_exit_long, update_trail

AI_STRATEGY = "AI_SCANNER"
AI_ML_STRATEGY = "AI_ML_HYBRID"


def pick_highest_confidence_symbol(ranked: list[dict[str, Any]]) -> str | None:
    """
    Choose the scanner row with the highest risk/scoring confidence (same fields as sizing).
    On a tie, prefers the earlier row (scanner sort order).
    """
    if not ranked:
        return None

    def conf_at(i: int) -> float:
        r = ranked[i]
        return float(
            r.get("confidence_for_risk")
            or r.get("confidence_blended")
            or r.get("confidence_adjusted")
            or r.get("confidence")
            or 0.0,
        )

    best_i = max(range(len(ranked)), key=lambda i: (conf_at(i), -i))
    sym = ranked[best_i].get("symbol")
    if not sym:
        return None
    return normalize_symbol(str(sym))


def _sim_position_add_notional(sim_pos: list[dict[str, Any]], sym: str, notional: float) -> None:
    """Pretend we already hold `notional` in `sym` so batch plans honor per-asset concentration."""
    for p in sim_pos:
        if symbols_same_instrument(str(p.get("symbol", "")), sym):
            try:
                mv = float(p.get("market_value", 0) or 0) + notional
            except (TypeError, ValueError):
                mv = notional
            p["market_value"] = str(mv)
            return
    sim_pos.append(
        {
            "symbol": sym,
            "qty": "0",
            "avg_entry_price": "0",
            "market_value": str(notional),
            "unrealized_pl": "0",
        }
    )


def _ensure_state_defaults(state: Any) -> None:
    if not hasattr(state, "trailing_by_symbol") or state.trailing_by_symbol is None:
        state.trailing_by_symbol = {}
    if not hasattr(state, "daily_trade_counter") or state.daily_trade_counter is None:
        state.daily_trade_counter = DailyTradeCounter()
    ensure_equity_baseline_attrs(state)


def _trail_covers_symbol(trails: dict[str, Any], sym: str) -> bool:
    for k, td in trails.items():
        t_sym = str((td or {}).get("symbol") or k)
        if symbols_same_instrument(t_sym, sym):
            return True
    return False


def _bootstrap_trailing_for_open_longs(
    settings: Settings,
    brokers: broker_mod.BrokerClients,
    mode: str,
    state: Any,
) -> None:
    """
    When AI scanner mode is on, classic hybrid SELL never runs — only trailing exits close longs.
    Positions opened before a scanner BUY (hybrid, manual, or server restart) had no trail row; add one.
    """
    _ensure_state_defaults(state)
    pos_list = broker_mod.get_positions(brokers, mode)
    for p in pos_list:
        trails_live: dict[str, Any] = getattr(state, "trailing_by_symbol", None) or {}
        try:
            qty = float(p.get("qty") or 0)
        except (TypeError, ValueError):
            continue
        if qty <= 1e-9:
            continue
        raw_sym = str(p.get("symbol") or "").strip()
        if not raw_sym:
            continue
        sym_data = quote_symbol_for_data(raw_sym)
        sym_norm = normalize_symbol(sym_data)
        if _trail_covers_symbol(trails_live, sym_norm):
            continue
        try:
            entry = float(p.get("avg_entry_price") or 0)
        except (TypeError, ValueError):
            entry = 0.0
        if entry <= 0:
            continue
        _, _, _, closes = bars_for_symbol(sym_data, mode, settings)
        if closes.size < 2:
            continue
        last = float(closes[-1])
        recent = closes[max(0, int(closes.size) - 20) :]
        deltas = [abs(float(recent[i]) - float(recent[i - 1])) for i in range(1, int(recent.size))]
        atr_est = (sum(deltas) / len(deltas)) if deltas else last * 0.01
        atr_est = max(atr_est, last * 0.005, entry * 0.003)
        trail = init_trail(sym_norm, entry, qty, atr_est)
        state.trailing_by_symbol[sym_norm.upper()] = trail.to_dict()


def _process_trailing_exits(
    settings: Settings,
    brokers: broker_mod.BrokerClients,
    mode: str,
    uid: str,
    state: Any,
) -> list[str]:
    """Returns notes for exits."""
    notes: list[str] = []
    trails: dict[str, dict] = getattr(state, "trailing_by_symbol", {})
    if not trails:
        return notes
    new_trails = dict(trails)
    for key, td in list(trails.items()):
        sym_key = str(td.get("symbol") or key)
        _, _, _, closes = bars_for_symbol(sym_key, mode, settings)
        if closes.size == 0:
            continue
        last = float(closes[-1])
        st = TrailState.from_dict(td)
        st = update_trail(st, last)
        if should_exit_long(last, st):
            try:
                order = broker_mod.close_position(brokers, mode, sym_key)
                pos_list = broker_mod.get_positions(brokers, mode)
                qty = float(st.qty)
                insert_trade(
                    settings,
                    uid,
                    (AI_ML_STRATEGY if getattr(settings, "ml_enabled", False) else AI_STRATEGY),
                    mode,
                    "SELL",
                    normalize_symbol(sym_key),
                    qty,
                    last,
                    None,
                    "filled",
                    (order or {}).get("id") if isinstance(order, dict) else None,
                    regime=None,
                    session=current_session_utc(),
                    confidence=None,
                    asset_score=None,
                    risk_used=None,
                    decision={
                        "source": "trailing_stop",
                        "symbol": sym_key,
                        "stop_price": st.stop_price,
                        "peak_price": st.peak_price,
                    },
                )
                notes.append(f"Trailing exit {sym_key}")
            except Exception as ex:
                notes.append(f"Trail exit fail {sym_key}: {ex}")
            new_trails.pop(key, None)
        else:
            new_trails[key] = st.to_dict()
    state.trailing_by_symbol = new_trails
    return notes


def run_ai_scanner_pass(
    *,
    settings: Settings,
    brokers: broker_mod.BrokerClients,
    mode: str,
    uid: str,
    risk: float,
    equity: float,
    snap: dict[str, Any],
    state: Any,
    learning: dict[str, Any] | None = None,
    buying_power: float | None = None,
) -> None:
    _ensure_state_defaults(state)
    if is_news_blocked():
        snap["note"] = "News filter: trading paused."
        snap["signal"] = "HOLD"
        return

    rollover_equity_day_for_mode(state, equity, mode)
    rows_hist = fetch_trades(settings, uid, strategy=None, paper_or_live=mode, limit=40)
    streak = consecutive_losses_from_trades(rows_hist)
    kill, reason = check_kill_switch(
        equity_baseline=equity_start_of_day_for_mode(state, mode),
        equity_now=equity,
        consecutive_losses=streak,
        max_daily_dd=float(settings.kill_switch_max_daily_dd),
        max_loss_streak=int(settings.kill_switch_max_loss_streak),
        skip_daily_dd_under_usd=float(settings.kill_switch_skip_daily_dd_under_usd),
    )
    if kill:
        snap["note"] = f"Kill switch: {reason}"
        snap["signal"] = "HOLD"
        snap["kill_switch"] = True
        return

    _bootstrap_trailing_for_open_longs(settings, brokers, mode, state)
    trail_notes = _process_trailing_exits(settings, brokers, mode, uid, state)
    if trail_notes:
        snap["trail_events"] = trail_notes

    session = current_session_utc()
    selection = getattr(state, "ai_asset_selection", None) or {}
    exec_assets = resolve_assets_for_execution(settings, selection)
    ranked = scan_opportunities(mode, settings, uid, assets=exec_assets, learning=learning)
    ai_snap_rows: list[dict[str, Any]] = []
    if ranked:
        try:
            ai_snap_rows = snapshot_rows_from_ranked(ranked, settings, selection)
            upsert_asset_ai_snapshots(settings, uid, mode, ai_snap_rows)
        except Exception:
            ai_snap_rows = []
    snap["scanner_results"] = ranked[: max(5, settings.scanner_top_n + 2)]
    snap["ai_assets_ranked"] = ai_snap_rows[: max(8, settings.scanner_top_n + 2)]
    snap["strategy_profile"] = (
        AI_ML_STRATEGY if getattr(settings, "ml_enabled", False) else AI_STRATEGY
    )
    snap["session"] = session

    if not ranked:
        snap["note"] = "AI scanner: no opportunities."
        snap["signal"] = "HOLD"
        return

    pos_list = broker_mod.get_positions(brokers, mode)
    min_conf = float(settings.opportunity_min_confidence)
    if learning:
        try:
            min_conf += float(learning.get("min_confidence_delta") or 0)
        except (TypeError, ValueError):
            pass
    min_conf = max(40.0, min(95.0, min_conf))
    max_day = 12
    if learning:
        mtd = learning.get("max_trades_per_day")
        if mtd is not None:
            try:
                max_day = int(max(8, min(24, float(mtd))))
            except (TypeError, ValueError):
                pass
    cfg = TradeFilterConfig(min_confidence=min_conf, max_trades_per_day=max_day)
    daily: DailyTradeCounter = state.daily_trade_counter
    m_primary = metrics_for_strategy(
        settings,
        uid,
        AI_ML_STRATEGY if getattr(settings, "ml_enabled", False) else AI_STRATEGY,
        paper_or_live=mode,
    )

    executed = 0
    notes: list[str] = []
    top_signal = ranked[0].get("signal", "HOLD")
    snap["signal"] = top_signal
    strat_label = AI_ML_STRATEGY if getattr(settings, "ml_enabled", False) else AI_STRATEGY

    # Only the top scanner_top_n ranks (same AI #1…#N tier as Assets) may get new BUYs — do not fall through to lower confidence rows.
    top_n = max(1, int(settings.scanner_top_n))
    confidence_tier = ranked[: min(top_n, len(ranked))]
    snap["ai_confidence_tier"] = [
        {
            "symbol": str(r.get("symbol", "")),
            "confidence": round(
                float(
                    r.get("confidence_for_risk")
                    or r.get("confidence_blended")
                    or r.get("confidence_adjusted")
                    or r.get("confidence")
                    or 0.0,
                ),
                2,
            ),
            "signal": str(r.get("signal", "HOLD")),
        }
        for r in confidence_tier
    ]

    sim_pos: list[dict[str, Any]] = [dict(p) for p in pos_list]
    prepared: list[dict[str, Any]] = []
    eq_risk = equity_for_position_sizing(equity, buying_power)

    for row in confidence_tier:
        if len(prepared) >= top_n:
            break
        sym = row["symbol"]
        if not is_symbol_allowed_for_auto_trade(selection, sym):
            notes.append(f"skip {sym}: not allowed (selection / auto off)")
            continue
        if row.get("signal") != "BUY":
            continue
        if row.get("mtf_ok") is False:
            continue
        conf = float(
            row.get("confidence_for_risk")
            or row.get("confidence_blended")
            or row.get("confidence_adjusted")
            or row.get("confidence")
            or 0
        )
        ind = row.get("indicators") or {}
        _, _, _, closes = bars_for_symbol(sym, mode, settings)
        if closes.size < 10:
            continue
        price = float(closes[-1])
        atr_pct = float(ind.get("atr_14_pct") or 0.02)
        rr = estimate_rr(entry=price, atr_pct=atr_pct, signal="BUY")
        if rr <= 0:
            rr = 2.0
        ok, why = passes_trade_filter(confidence=conf, rr=rr, cfg=cfg, daily=daily)
        if not ok:
            notes.append(f"skip {sym}: {why}")
            continue

        cur = next(
            (p for p in pos_list if symbols_same_instrument(p["symbol"], sym)),
            None,
        )
        if cur and float(cur.get("qty") or 0) > 0:
            notes.append(f"skip {sym}: already long")
            continue

        risk_use = smart_risk_pct(
            risk,
            confidence=conf,
            win_rate=m_primary.get("win_rate"),
            drawdown=m_primary.get("drawdown"),
        )
        if learning:
            try:
                lm = float(learning.get("risk_multiplier") or 1.0)
                risk_use = max(1e-6, risk_use * max(0.5, min(1.35, lm)))
            except (TypeError, ValueError):
                pass
        q = shares_for_risk(equity, risk_use, price)
        q = max(0.0, math.floor(q * 1_000_000) / 1_000_000)
        if q <= 0:
            q = 1.0 if price * 1.0 <= equity * 0.95 else 0.0
        if q <= 0:
            continue
        existing_mv = position_market_value(pos_list, sym)
        q = clamp_buy_qty_for_equity(
            q,
            price,
            equity=equity,
            existing_notional_for_symbol=existing_mv,
            max_asset_pct=float(settings.max_asset_exposure_pct),
            max_equity_spend_frac=float(settings.max_equity_spend_fraction),
            min_notional_usd=float(settings.min_order_notional_usd),
        )
        if q <= 0:
            notes.append(f"skip {sym}: size 0 after exposure/min-notional caps")
            continue

        notional = q * price
        ok_exp, _ = allows_new_entry(
            symbol=sym,
            positions=sim_pos,
            equity=equity,
            planned_notional=notional,
            max_asset_pct=settings.max_asset_exposure_pct,
        )
        if not ok_exp:
            notes.append(f"skip {sym}: concentration")
            continue

        _sim_position_add_notional(sim_pos, sym, notional)
        regime = str(row.get("regime") or "")
        score = float(row.get("score") or 0)
        prepared.append(
            {
                "sym": sym,
                "q": q,
                "price": price,
                "conf": conf,
                "score": score,
                "regime": regime,
                "risk_use": risk_use,
                "atr_pct": atr_pct,
                "rr": rr,
            }
        )

    def _submit_buy(item: dict[str, Any]) -> tuple[dict[str, Any] | None, BaseException | None]:
        try:
            order = broker_mod.place_market_order(brokers, mode, item["sym"], "BUY", item["q"])
            return order, None
        except BaseException as ex:
            return None, ex

    if prepared:
        workers = min(top_n, len(prepared))
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            outcomes = list(pool.map(_submit_buy, prepared))
        for item, (order, ex) in zip(prepared, outcomes, strict=True):
            sym = item["sym"]
            q = item["q"]
            price = item["price"]
            conf = item["conf"]
            score = item["score"]
            regime = item["regime"]
            risk_use = item["risk_use"]
            atr_pct = item["atr_pct"]
            rr = float(item.get("rr") or 0.0)
            if ex is not None:
                insert_trade(
                    settings,
                    uid,
                    strat_label,
                    mode,
                    "BUY",
                    sym,
                    q,
                    price,
                    None,
                    f"error:{ex}",
                    None,
                    confidence=conf,
                    asset_score=score,
                    regime=regime,
                    session=session,
                    risk_used=risk_use,
                )
                notes.append(f"BUY fail {sym}: {ex}")
                continue
            atr_abs = price * max(atr_pct, 0.008)
            buy_dec = ai_scanner_buy_decision(
                min_confidence=min_conf,
                max_trades_per_day=max_day,
                gates={"kill_switch": False, "news": "ok"},
                signal={
                    "symbol": sym,
                    "regime": regime,
                    "confidence": conf,
                    "asset_score": score,
                },
                sizing={
                    "qty": q,
                    "price": price,
                    "risk_pct_effective": risk_use,
                    "notional": round(q * price, 4),
                    "rr": rr,
                },
                trail_atr_abs=atr_abs,
            )
            insert_trade(
                settings,
                uid,
                strat_label,
                mode,
                "BUY",
                sym,
                q,
                price,
                None,
                "filled",
                (order or {}).get("id"),
                confidence=conf,
                asset_score=score,
                regime=regime,
                session=session,
                risk_used=risk_use,
                decision=buy_dec,
            )
            daily.record()
            executed += 1
            trail = init_trail(sym, price, q, atr_abs)
            state.trailing_by_symbol[sym.upper()] = trail.to_dict()
            notes.append(f"BUY {sym} q={q} score={score} conf={conf:.0f}")

    snap["note"] = "; ".join(notes) if notes else f"AI scanner: selected {top_signal}, executed {executed}"
    snap["ai_executed"] = executed
