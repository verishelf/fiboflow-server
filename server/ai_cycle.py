"""AI scanner trading pass: rank assets, filter, size with smart risk, execute, trailing exits."""

from __future__ import annotations

import logging
import math
from concurrent.futures import ThreadPoolExecutor
from typing import Any

logger = logging.getLogger(__name__)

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
from trade_attribution import ai_scanner_buy_decision, build_decision
from market_data import bars_for_symbol
from market_hours import is_us_equity_regular_session_open
from news_filter import is_news_blocked
from performance import metrics_for_strategy
from portfolio_manager import allows_new_entry, position_market_value
from risk_manager import clamp_buy_qty_for_equity, equity_for_position_sizing, shares_for_risk
from scanner import scan_opportunities
from session_filter import current_session_utc
from smart_risk import smart_risk_pct
from symbols import is_crypto_symbol, normalize_symbol, quote_symbol_for_data, symbols_same_instrument
from trade_filter import DailyTradeCounter, TradeFilterConfig, estimate_rr, passes_trade_filter
from trailing_stop import TrailState, hold_time_exceeded, init_trail, should_exit_long, update_trail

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

    indices: tuple[int, ...] | range = range(len(ranked))
    if not is_us_equity_regular_session_open():
        indices = tuple(
            i
            for i in range(len(ranked))
            if is_crypto_symbol(normalize_symbol(str(ranked[i].get("symbol") or "")))
        )
        if not indices:
            return None

    best_i = max(indices, key=lambda i: (conf_at(i), -i))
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
    """Returns notes for exits.

    Exits a long when EITHER the trailing-stop price is breached OR the position
    has been held longer than `settings.max_position_hold_sec` (time-stop).
    Without the time-stop a flat / drifting position can sit indefinitely while
    the trail line never moves enough to force an exit.
    """
    import time as _time

    notes: list[str] = []
    trails: dict[str, dict] = getattr(state, "trailing_by_symbol", {})
    if not trails:
        return notes
    new_trails = dict(trails)
    max_hold = float(getattr(settings, "max_position_hold_sec", 0) or 0)
    now_ts = _time.time()
    pos_list = broker_mod.get_positions(brokers, mode)
    for key, td in list(trails.items()):
        sym_key = str(td.get("symbol") or key)
        qty_open = 0.0
        for p in pos_list:
            if symbols_same_instrument(str(p.get("symbol") or ""), sym_key):
                try:
                    qty_open = float(p.get("qty") or 0)
                except (TypeError, ValueError):
                    qty_open = 0.0
                break
        if qty_open <= 1e-9:
            new_trails.pop(key, None)
            notes.append(f"trail dropped (flat) {sym_key}")
            continue
        _, _, _, closes = bars_for_symbol(sym_key, mode, settings)
        if closes.size == 0:
            continue
        last = float(closes[-1])
        st = TrailState.from_dict(td)
        st = update_trail(st, last)
        time_stop = hold_time_exceeded(st, now_ts, max_hold)
        if should_exit_long(last, st) or time_stop:
            exit_reason_label = (
                "time_stop" if time_stop and not should_exit_long(last, st) else "trail_stop"
            )
            try:
                order = broker_mod.close_position(brokers, mode, sym_key)
                qty = float(st.qty)
                exit_dec = build_decision(
                    side="SELL",
                    exit_reason=exit_reason_label,
                    extra={
                        "symbol": sym_key,
                        "stop_price": st.stop_price,
                        "peak_price": st.peak_price,
                        "held_sec": max(0.0, now_ts - st.entry_ts) if st.entry_ts > 0 else None,
                    },
                )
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
                    decision=exit_dec,
                )
                try:
                    from qengine.bandit import get_bandit

                    win = bool(last > float(getattr(st, "entry_price", last)))
                    arm_strategy = (
                        "AI_ML_HYBRID" if getattr(settings, "ml_enabled", False) else "AI_SCANNER"
                    )
                    get_bandit(settings).record_outcome(
                        getattr(st, "regime", None), arm_strategy, win=win,
                    )
                except Exception:
                    pass
                notes.append(f"{exit_reason_label} {sym_key}")
            except Exception as ex:
                notes.append(f"Trail exit fail {sym_key}: {ex}")
            new_trails.pop(key, None)
        else:
            new_trails[key] = st.to_dict()
    state.trailing_by_symbol = new_trails
    return notes


def _merge_open_long_symbols_into_assets(
    assets: list[str],
    pos_list: list[dict[str, Any]],
) -> list[str]:
    """Ensure every open long is in the scan universe so SELL rows can match positions."""

    seen: set[str] = set()
    out: list[str] = []
    for s in assets:
        raw = str(s or "").strip()
        if not raw:
            continue
        n = normalize_symbol(raw)
        if n in seen:
            continue
        seen.add(n)
        out.append(raw)

    for p in pos_list:
        try:
            qty = float(p.get("qty") or 0)
        except (TypeError, ValueError):
            continue
        if qty <= 1e-9:
            continue
        raw_sym = str(p.get("symbol") or "").strip()
        if not raw_sym:
            continue
        n = normalize_symbol(quote_symbol_for_data(raw_sym))
        if n in seen:
            continue
        seen.add(n)
        out.append(raw_sym)
    return out


def _strip_trails_for_broker_symbol(state: Any, raw_sym: str) -> None:
    trails = getattr(state, "trailing_by_symbol", None) or {}
    if not trails:
        return
    new_trails: dict[str, Any] = {}
    for key, td in trails.items():
        t_sym = str((td or {}).get("symbol") or key)
        if symbols_same_instrument(t_sym, raw_sym):
            continue
        new_trails[key] = td
    state.trailing_by_symbol = new_trails


def execute_scanner_signal_exits(
    *,
    settings: Settings,
    brokers: broker_mod.BrokerClients,
    mode: str,
    uid: str,
    state: Any,
    ranked: list[dict[str, Any]],
    strat_label: str,
    session: str,
    pos_list: list[dict[str, Any]],
) -> dict[str, Any]:
    """Close long positions whose scanner row signal is SELL.

    Returns JSON-safe summary for HTTP or loop snapshots.
    """
    closed: list[str] = []
    skipped: list[str] = []
    failed: list[str] = []

    for p in pos_list:
        try:
            qty = float(p.get("qty") or 0)
        except (TypeError, ValueError):
            continue
        if qty <= 1e-9:
            continue
        raw_sym = str(p.get("symbol") or "").strip()
        if not raw_sym:
            continue

        row = next(
            (
                r
                for r in ranked
                if symbols_same_instrument(str(r.get("symbol") or "").strip(), raw_sym)
            ),
            None,
        )
        if row is None:
            skipped.append(f"{raw_sym}: not_in_scanner_rank")
            continue
        row_sig = str(row.get("signal") or "").upper()
        rule_sig = str(row.get("rule_signal") or "").upper()
        if row_sig != "SELL" and rule_sig != "SELL":
            skipped.append(f"{raw_sym}: scanner_not_sell")
            continue

        sym_quote = quote_symbol_for_data(raw_sym)
        _, _, _, closes = bars_for_symbol(sym_quote, mode, settings)
        last = float(closes[-1]) if closes.size > 0 else 0.0

        conf = float(
            row.get("confidence_for_risk")
            or row.get("confidence_blended")
            or row.get("confidence_adjusted")
            or row.get("confidence")
            or 0.0,
        )
        ml_prob_up_row: float | None
        try:
            _mlp = row.get("ml_prob_up")
            ml_prob_up_row = float(_mlp) if _mlp is not None else None
        except (TypeError, ValueError):
            ml_prob_up_row = None

        exit_extra = {
            "symbol": normalize_symbol(sym_quote),
            "scanner_signal": row.get("signal"),
            "strategy": strat_label,
            "scanner_row": {
                k: row.get(k)
                for k in (
                    "score",
                    "regime",
                    "mtf_ok",
                    "confidence",
                    "confidence_blended",
                    "confidence_adjusted",
                    "confidence_for_risk",
                    "ml_prob_up",
                )
                if k in row
            },
        }

        exit_dec = build_decision(
            side="SELL",
            exit_reason="scanner_signal",
            regime=str(row.get("regime") or "") or None,
            mtf_ok=bool(row.get("mtf_ok")) if row.get("mtf_ok") is not None else None,
            confidence=conf if conf > 0 else None,
            ml_prob_up=ml_prob_up_row,
            extra=exit_extra,
        )

        try:
            order = broker_mod.close_position(brokers, mode, raw_sym) or broker_mod.place_market_order(
                brokers,
                mode,
                raw_sym,
                "SELL",
                qty,
            )
            insert_trade(
                settings,
                uid,
                strat_label,
                mode,
                "SELL",
                normalize_symbol(sym_quote),
                qty,
                last if last > 0 else None,
                None,
                "submitted",
                str(order.get("id")) if isinstance(order, dict) and order.get("id") else None,
                regime=str(row.get("regime") or "") or None,
                session=session,
                confidence=conf if conf > 0 else None,
                asset_score=float(row.get("score") or 0) if row.get("score") is not None else None,
                risk_used=None,
                decision=exit_dec,
            )
            _strip_trails_for_broker_symbol(state, raw_sym)
            try:
                from qengine.bandit import get_bandit

                entry_px = float(p.get("avg_entry_price") or 0)
                win = bool(last > entry_px) if entry_px > 0 and last > 0 else False
                arm_strategy = "AI_ML_HYBRID" if getattr(settings, "ml_enabled", False) else "AI_SCANNER"
                get_bandit(settings).record_outcome(str(row.get("regime") or "") or None, arm_strategy, win=win)
            except Exception:
                pass
            closed.append(raw_sym)
        except Exception as ex:
            insert_trade(
                settings,
                uid,
                strat_label,
                mode,
                "SELL",
                normalize_symbol(sym_quote),
                qty,
                last if last > 0 else None,
                None,
                f"error:{ex}",
                None,
                regime=str(row.get("regime") or "") or None,
                session=session,
                confidence=conf if conf > 0 else None,
                asset_score=float(row.get("score") or 0) if row.get("score") is not None else None,
                risk_used=None,
                decision=build_decision(
                    side="SELL",
                    exit_reason="submit_error",
                    regime=str(row.get("regime") or "") or None,
                    extra={**exit_extra, "submit_error": str(ex), "intended_exit_reason": "scanner_signal"},
                ),
            )
            failed.append(f"{raw_sym}: {ex}")

    return {"closed": closed, "skipped": skipped, "failed": failed}


def run_scanner_signal_exits_http(
    *,
    settings: Settings,
    brokers: broker_mod.BrokerClients,
    mode: str,
    uid: str,
    state: Any,
    learning: dict[str, Any] | None,
) -> dict[str, Any]:
    """One-shot scan + exit pass for POST /trade/scanner-exit."""
    out: dict[str, Any] = {"closed": [], "skipped": [], "failed": [], "mode": mode}
    try:
        selection = getattr(state, "ai_asset_selection", None) or {}
        exec_assets = resolve_assets_for_execution(settings, selection)
        pos_list = broker_mod.get_positions(brokers, mode)
        scan_assets = _merge_open_long_symbols_into_assets(exec_assets, pos_list)
        ranked = scan_opportunities(mode, settings, uid, assets=scan_assets, learning=learning)
        strat_label = AI_ML_STRATEGY if getattr(settings, "ml_enabled", False) else AI_STRATEGY
        session = current_session_utc()
        if not ranked:
            out["skipped"] = ["scanner_returned_no_rows"]
            return out
        result = execute_scanner_signal_exits(
            settings=settings,
            brokers=brokers,
            mode=mode,
            uid=uid,
            state=state,
            ranked=ranked,
            strat_label=strat_label,
            session=session,
            pos_list=pos_list,
        )
        out.update(result)
        return out
    except Exception as ex:
        logger.exception("POST /trade/scanner-exit failed")
        out["failed"].append(str(ex))
        out["skipped"].append("scanner_exit_aborted")
        return out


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
    pos_list = broker_mod.get_positions(brokers, mode)
    scan_assets = _merge_open_long_symbols_into_assets(exec_assets, pos_list)
    ranked = scan_opportunities(mode, settings, uid, assets=scan_assets, learning=learning)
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

    strat_label = AI_ML_STRATEGY if getattr(settings, "ml_enabled", False) else AI_STRATEGY

    if getattr(state, "auto_sell_scanner_signal", False):
        exit_pass = execute_scanner_signal_exits(
            settings=settings,
            brokers=brokers,
            mode=mode,
            uid=uid,
            state=state,
            ranked=ranked,
            strat_label=strat_label,
            session=session,
            pos_list=pos_list,
        )
        snap["scanner_exit_pass"] = exit_pass
        if exit_pass.get("closed"):
            pos_list = broker_mod.get_positions(brokers, mode)

    if not ranked:
        snap["note"] = "AI scanner: no opportunities."
        snap["signal"] = "HOLD"
        return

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
        # Pass `atr_pct` (clamped inside shares_for_risk to [0.4%, 4%]) so volatile
        # names size down and calm names don't get a single-share order.
        q = shares_for_risk(equity, risk_use, price, atr_pct=atr_pct)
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
        # Per-symbol concentration + portfolio-wide caps (max open positions and
        # per asset-class bucket). `sim_pos` already includes any prior BUYs
        # accepted in this same scan cycle, so we never blow the bucket cap by
        # picking 4 crypto names in one tick.
        ok_exp, why_exp = allows_new_entry(
            symbol=sym,
            positions=sim_pos,
            equity=equity,
            planned_notional=notional,
            max_asset_pct=settings.max_asset_exposure_pct,
            max_open_positions=int(settings.max_open_positions),
            max_bucket_pct=float(settings.max_correlation_bucket_pct),
        )
        if not ok_exp:
            notes.append(f"skip {sym}: {why_exp}")
            continue
        try:
            from corr_buckets import passes_corr_gate

            ok_corr, why_corr, _corr_dbg = passes_corr_gate(
                candidate=sym,
                planned_notional=notional,
                positions=sim_pos,
                equity=equity,
                mode=mode,
                settings=settings,
            )
            if not ok_corr:
                notes.append(f"skip {sym}: {why_corr}")
                continue
        except Exception:
            pass

        _sim_position_add_notional(sim_pos, sym, notional)
        regime = str(row.get("regime") or "")
        score = float(row.get("score") or 0)
        ml_prob_up_row: float | None
        try:
            _mlp = row.get("ml_prob_up")
            ml_prob_up_row = float(_mlp) if _mlp is not None else None
        except (TypeError, ValueError):
            ml_prob_up_row = None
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
                "mtf_ok": bool(row.get("mtf_ok")) if row.get("mtf_ok") is not None else None,
                "ml_prob_up": ml_prob_up_row,
            }
        )

    def _submit_buy(item: dict[str, Any]) -> tuple[dict[str, Any] | None, BaseException | None]:
        try:
            order = broker_mod.smart_buy(
                brokers,
                mode,
                item["sym"],
                item["q"],
                reference_price=float(item["price"]),
                equity=float(equity),
                settings=settings,
            )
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
            mtf_ok_item = item.get("mtf_ok")
            ml_prob_up_item = item.get("ml_prob_up")
            if ex is not None:
                err_dec = ai_scanner_buy_decision(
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
                    regime=regime or None,
                    mtf_ok=mtf_ok_item,
                    confidence=conf,
                    ml_prob_up=ml_prob_up_item,
                    atr_pct_used=atr_pct,
                    risk_pct_used=risk_use,
                )
                err_dec["submit_error"] = str(ex)
                err_dec["status"] = "error"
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
                    decision=err_dec,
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
                regime=regime or None,
                mtf_ok=mtf_ok_item,
                confidence=conf,
                ml_prob_up=ml_prob_up_item,
                atr_pct_used=atr_pct,
                risk_pct_used=risk_use,
            )
            if order:
                if order.get("execution_path"):
                    buy_dec["execution_path"] = order.get("execution_path")
                if order.get("limit_price") is not None:
                    buy_dec["limit_price"] = order.get("limit_price")
                if order.get("filled_avg_price") is not None:
                    buy_dec["fill_price"] = order.get("filled_avg_price")
                if order.get("children_count"):
                    buy_dec["children_count"] = order.get("children_count")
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
