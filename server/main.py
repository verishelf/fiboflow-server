"""FastAPI app: Alpaca multi-strategy auto-trader with paper/live gating."""

from __future__ import annotations

import asyncio
import math
import time
import uuid
from collections import deque
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator

import broker as broker_mod
from ai_cycle import pick_highest_confidence_symbol, run_ai_scanner_pass
from ai_chat import run_dashboard_chat
from ai_learning import (
    ai_learning_cycle,
    hydrate_runtime_from_db,
    public_learning_summary,
    suggestion_to_runtime,
)
from config import get_settings
from database import (
    fetch_asset_ai_snapshots,
    fetch_latest_ai_learning_suggestion,
    fetch_trades,
    insert_trade,
    load_settings_row,
    persist_settings_row,
)
from equity_baseline import read_day_start, set_day_start
from market_data import bars_for_symbol
from performance import aggregate_paper_eligibility, detailed_strategy_analytics, metrics_for_strategy
from strategy_optimizer import strategy_weight_map
from portfolio_manager import position_market_value
from risk_manager import (
    adjusted_risk_pct,
    clamp_buy_qty_for_equity,
    equity_for_position_sizing,
    shares_for_risk,
)
from strategy import StrategyOutput, fibonacci_strategy, hybrid_strategy, standard_strategy
from market_hours import effective_symbol_for_loop, is_us_equity_regular_session_open
from symbols import normalize_symbol, symbols_same_instrument
from trade_filter import DailyTradeCounter
from market_regime import detect_regime
from kill_switch import check_kill_switch, consecutive_losses_from_trades
from market_bars import fetch_bars_dataframe
from alpaca.data.timeframe import TimeFrame, TimeFrameUnit
from ai_asset_selector import (
    normalize_selection_maps,
    resolve_dashboard_universe,
    run_ai_asset_ranking,
    scan_targets_for_ai_ranking,
)
from penny_scanner import (
    load_watchlist_json,
    load_watchsymbol_strings,
    maybe_run_scheduled_penny_scan,
    run_penny_scan_job,
)
from alpaca_universe import fetch_tradable_universe_symbols
from scanner import scan_opportunities, top_opportunities
from strategy_engine.backtest import run_simple_backtest
from strategy_engine.manager import engine_result_to_dict, evaluate_symbol, indicator_snapshot
from strategy_engine.risk_limits import daily_loss_hit
from trade_attribution import strategy_engine_buy_decision

SE_STRATEGY = "STRATEGY_ENGINE"

ACTIVITY_LOG_MAX = 96


def _activity_event_from_snap(snap: dict[str, Any]) -> dict[str, Any]:
    """Slim, JSON-safe row for GET /trader/activity (matches client TraderActivityEvent)."""
    out: dict[str, Any] = {}
    t = snap.get("last_check_at")
    if t is not None:
        out["t"] = str(t)
    if "auto_trade" in snap:
        out["auto_trade"] = bool(snap["auto_trade"])
    for key in ("symbol", "order_mode", "signal", "strategy_profile", "note", "account_status"):
        val = snap.get(key)
        if val is not None:
            out[key] = val
    eq = snap.get("equity")
    if eq is not None:
        try:
            out["equity"] = float(eq)
        except (TypeError, ValueError):
            pass
    pq = snap.get("position_qty")
    if pq is not None:
        try:
            out["position_qty"] = float(pq)
        except (TypeError, ValueError):
            pass
    bars = snap.get("bars")
    if bars is not None:
        try:
            out["bars"] = int(bars)
        except (TypeError, ValueError):
            pass
    return out


PERF_KEYS = (
    "standard",
    "fibonacci",
    "hybrid",
    "combined",
    "AI_SCANNER",
    "AI_ML_HYBRID",
    SE_STRATEGY,
)


def _data_broker_mode(ui_wants_live: str, effective: str) -> str:
    """Metrics, trade history reads, and equity baselines: paper when UI is paper; live when UI is live (effective)."""
    return effective if ui_wants_live == "live" else "paper"


def _default_strategy_engine() -> dict[str, Any]:
    return {
        "mode": "manual",
        "auto_execute": False,
        "toggles": {
            "breakout": False,
            "momentum": False,
            "scalping": False,
            "range": False,
            "gap": False,
            "pullback": False,
        },
        "daily_loss_limit_pct": 5.0,
        "max_risk_per_trade_pct": 0.20,
        "rr_ratio": 2.0,
        "enforce_liquidity": True,
    }


def _merge_strategy_engine(raw: Any) -> dict[str, Any]:
    base = _default_strategy_engine()
    if not isinstance(raw, dict):
        return base
    out = dict(base)
    if raw.get("mode") in ("manual", "ai"):
        out["mode"] = str(raw["mode"])
    if "auto_execute" in raw:
        out["auto_execute"] = bool(raw["auto_execute"])
    for k in ("daily_loss_limit_pct", "max_risk_per_trade_pct", "rr_ratio", "enforce_liquidity"):
        if k in raw and raw[k] is not None:
            out[k] = raw[k]
    if isinstance(raw.get("toggles"), dict):
        for k, v in raw["toggles"].items():
            if k in out["toggles"]:
                out["toggles"][k] = bool(v)
    try:
        out["max_risk_per_trade_pct"] = max(0.005, min(0.20, float(out["max_risk_per_trade_pct"])))
    except (TypeError, ValueError):
        out["max_risk_per_trade_pct"] = 0.20
    try:
        out["rr_ratio"] = max(1.0, min(5.0, float(out["rr_ratio"])))
    except (TypeError, ValueError):
        out["rr_ratio"] = 2.0
    try:
        out["daily_loss_limit_pct"] = max(0.5, min(50.0, float(out["daily_loss_limit_pct"])))
    except (TypeError, ValueError):
        out["daily_loss_limit_pct"] = 5.0
    out["enforce_liquidity"] = bool(out.get("enforce_liquidity", True))
    return out


def _signal_plain(sig: str) -> str:
    u = (sig or "").strip().upper()
    if u == "BUY":
        return "buy"
    if u == "SELL":
        return "sell"
    if u == "HOLD":
        return "hold"
    return (sig or "—").lower()


def format_trader_hint(meta: Any, strategy_profile: str) -> str:
    """Human-readable strategy breakdown for the app (not Python repr)."""
    if not isinstance(meta, dict) or not meta:
        return ""

    comps = meta.get("components")
    if isinstance(comps, list) and comps:
        parts: list[str] = []
        for c in comps:
            if not isinstance(c, dict):
                continue
            raw_name = str(c.get("s", "")).strip() or "strategy"
            label = raw_name.replace("_", " ").title()
            parts.append(f"{label} suggests {_signal_plain(str(c.get('sig', '')))}")
        if parts:
            return " · ".join(parts)

    if strategy_profile == "hybrid" or "probability" in meta:
        bits: list[str] = []
        if meta.get("standard") is not None:
            bits.append(f"Standard suggests {_signal_plain(str(meta['standard']))}")
        if meta.get("fibonacci") is not None:
            bits.append(f"Fibonacci suggests {_signal_plain(str(meta['fibonacci']))}")
        p = meta.get("probability")
        if isinstance(p, (int, float)):
            bits.append(f"blend score {float(p):.2f}")
        prox = meta.get("fib_proximity")
        if isinstance(prox, (int, float)):
            bits.append(f"Fib zone strength {float(prox):.2f}")
        if bits:
            return " · ".join(bits)

    if strategy_profile == "standard" and "rsi" in meta:
        rsi = meta.get("rsi")
        tr = meta.get("trend")
        if isinstance(rsi, (int, float)):
            tail = f" Trend strength {float(tr):.2f}." if isinstance(tr, (int, float)) else ""
            return f"RSI near {float(rsi):.0f} (momentum).{tail}"

    if strategy_profile == "fibonacci" and "fib_proximity" in meta:
        prox = meta.get("fib_proximity")
        if isinstance(prox, (int, float)):
            return f"Near a Fibonacci level with strength {float(prox):.2f} (0–1 scale)."

    return ""


settings = get_settings()
brokers = broker_mod.get_brokers(settings)


class AppState:
    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self.auto_trade = False
        self.risk_pct = 0.20
        self.auto_follow_ai_top_symbol = True
        self.strategies: dict[str, bool] = {
            "standard": True,
            "fibonacci": True,
            "hybrid": False,
            "ai_scanner": True,
        }
        self.paper_or_live: str = "paper"
        self.default_symbol: str = settings.default_symbol.strip() or "BTC/USD"
        self.user_id: str = settings.default_user_id
        self.trader_snapshot: dict[str, Any] = {}
        self.trailing_by_symbol: dict[str, dict[str, Any]] = {}
        self.daily_trade_counter = DailyTradeCounter()
        self.equity_day_key_paper: str = ""
        self.equity_start_of_day_paper: float | None = None
        self.equity_day_key_live: str = ""
        self.equity_start_of_day_live: float | None = None
        self.ai_asset_selection: dict[str, Any] = {"selected_symbols": [], "auto_trade_by_symbol": {}}
        self.ai_learning_enabled: bool = False
        self.ai_learning_runtime: dict[str, Any] = {}
        self.ai_learning_last_monotonic: float = 0.0
        self.strategy_engine: dict[str, Any] = _default_strategy_engine()
        self.activity_log: deque[dict[str, Any]] = deque(maxlen=ACTIVITY_LOG_MAX)

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "auto_trade": self.auto_trade,
            "risk_pct": self.risk_pct,
            "auto_follow_ai_top_symbol": self.auto_follow_ai_top_symbol,
            "strategies": self.strategies,
            "paper_or_live": self.paper_or_live,
            "default_symbol": self.default_symbol,
            "user_id": self.user_id,
            "ai_asset_selection": normalize_selection_maps(self.ai_asset_selection),
            "ai_learning_enabled": self.ai_learning_enabled,
            "strategy_engine": _merge_strategy_engine(self.strategy_engine),
        }


state = AppState()


def _learning_for_scan() -> dict[str, Any] | None:
    if not getattr(state, "ai_learning_enabled", False):
        return None
    rt = getattr(state, "ai_learning_runtime", None) or {}
    return dict(rt)


def _load_persisted_state() -> None:
    row = load_settings_row(settings, state.user_id)
    if not row:
        return
    if row.get("auto_trade") is not None:
        state.auto_trade = bool(row["auto_trade"])
    if row.get("risk_pct") is not None:
        state.risk_pct = float(row["risk_pct"])
    if row.get("strategies") is not None:
        st = row["strategies"]
        if isinstance(st, dict):
            state.strategies.update({k: bool(v) for k, v in st.items() if k in state.strategies})
    if row.get("paper_or_live") in ("paper", "live"):
        state.paper_or_live = row["paper_or_live"]
    if row.get("default_symbol"):
        state.default_symbol = str(row["default_symbol"])
    if row.get("auto_follow_ai_top_symbol") is not None:
        state.auto_follow_ai_top_symbol = bool(row["auto_follow_ai_top_symbol"])
    if row.get("ai_asset_selection") is not None and isinstance(row["ai_asset_selection"], dict):
        state.ai_asset_selection = normalize_selection_maps(row["ai_asset_selection"])
    if row.get("strategy_engine") is not None and isinstance(row["strategy_engine"], dict):
        state.strategy_engine = _merge_strategy_engine(row["strategy_engine"])


def enabled_profile_keys(enabled: dict[str, bool]) -> list[str]:
    if enabled.get("hybrid"):
        return ["hybrid"]
    s = enabled.get("standard")
    f = enabled.get("fibonacci")
    if s and f:
        return ["combined"]
    if s:
        return ["standard"]
    if f:
        return ["fibonacci"]
    return []


def _persist_state() -> None:
    persist_settings_row(
        settings,
        state.user_id,
        {
            "auto_trade": state.auto_trade,
            "risk_pct": state.risk_pct,
            "auto_follow_ai_top_symbol": state.auto_follow_ai_top_symbol,
            "strategies": state.strategies,
            "paper_or_live": state.paper_or_live,
            "default_symbol": state.default_symbol,
            "ai_asset_selection": normalize_selection_maps(state.ai_asset_selection),
            "ai_learning_enabled": state.ai_learning_enabled,
            "strategy_engine": _merge_strategy_engine(state.strategy_engine),
        },
    )


def _strategy_engine_eval_sync(
    symbol: str,
    mode: str,
    se_cfg: dict[str, Any],
    equity: float,
    risk_pct: float,
):
    toggles = {k: bool(v) for k, v in (se_cfg.get("toggles") or {}).items()}
    rr = float(se_cfg.get("rr_ratio") or 2.0)
    max_risk = float(se_cfg.get("max_risk_per_trade_pct") or 0.20)
    risk_use = min(max(float(risk_pct), 0.005), max_risk)
    enforce_liq = bool(se_cfg.get("enforce_liquidity", True))
    return evaluate_symbol(
        symbol,
        mode,
        settings,
        toggles=toggles,
        equity=equity,
        risk_pct=risk_use,
        rr_ratio=rr,
        enforce_liquidity=enforce_liq,
    )


def resolve_strategy_signal(
    closes,
    highs,
    lows,
    enabled: dict[str, bool],
) -> StrategyOutput:
    if enabled.get("hybrid"):
        return hybrid_strategy(closes, highs, lows)

    outs: list[StrategyOutput] = []
    if enabled.get("standard"):
        outs.append(standard_strategy(closes, highs, lows))
    if enabled.get("fibonacci"):
        outs.append(fibonacci_strategy(closes, highs, lows))
    if not outs:
        return StrategyOutput("HOLD", "none", {})

    score = 0
    for o in outs:
        if o.signal == "BUY":
            score += 1
        elif o.signal == "SELL":
            score -= 1
    if score > 0:
        sig = "BUY"
    elif score < 0:
        sig = "SELL"
    else:
        sig = "HOLD"
    tag = "combined" if len(outs) == 2 else outs[0].strategy
    return StrategyOutput(sig, tag, {"components": [{"s": o.strategy, "sig": o.signal} for o in outs]})


async def _effective_mode() -> tuple[str, dict[str, Any] | None]:
    """Live when UI asks for live and Alpaca live keys exist. Paper metrics are advisory only (see live_gate_details)."""
    async with state.lock:
        enabled = dict(state.strategies)
        uid = state.user_id
        want_live = state.paper_or_live == "live"
    if not want_live:
        return "paper", None
    if not settings.alpaca_live_key or not settings.alpaca_live_secret:
        return "paper", {"reason": "live_keys_missing"}
    strats = enabled_profile_keys(enabled)
    if not strats:
        strats = ["standard"]
    ok, details = aggregate_paper_eligibility(settings, uid, strats)
    snap: dict[str, Any] = {
        "reason": "live",
        "paper_metrics_advisory_ok": ok,
        "details": details,
    }
    return "live", snap


async def trading_loop() -> None:
    """Runs immediately on startup; sleeps at end of each pass (not before)."""
    interval = settings.poll_interval_sec
    while True:
        snap: dict[str, Any] = {
            "last_check_at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            async with state.lock:
                auto = state.auto_trade
                symbol_cfg = state.default_symbol
                enabled = dict(state.strategies)
                risk = state.risk_pct
                uid = state.user_id
                learn_en = state.ai_learning_enabled
                learn_last = state.ai_learning_last_monotonic
                se_cfg_locked = _merge_strategy_engine(state.strategy_engine)

            symbol = effective_symbol_for_loop(symbol_cfg)

            if learn_en and settings.openai_api_key.strip():
                now_m = time.monotonic()
                if now_m - learn_last >= float(settings.ai_learning_interval_sec):
                    try:
                        mode_learn, _ = await _effective_mode()
                        ev_loop = asyncio.get_running_loop()

                        def _job() -> dict[str, Any] | None:
                            return ai_learning_cycle(
                                settings,
                                uid,
                                brokers=brokers,
                                paper_or_live=mode_learn,
                            )

                        saved = await ev_loop.run_in_executor(None, _job)
                        if saved:
                            async with state.lock:
                                state.ai_learning_runtime = suggestion_to_runtime(saved)
                                state.ai_learning_last_monotonic = time.monotonic()
                    except Exception:
                        pass

            snap["auto_trade"] = auto
            snap["symbol"] = symbol
            snap["us_equity_rth_open"] = is_us_equity_regular_session_open()
            cfg_n = normalize_symbol((symbol_cfg or "").strip())
            if cfg_n != symbol:
                snap["equity_session_note"] = (
                    f"US equity RTH closed — loop uses {symbol} (saved default {symbol_cfg})."
                )
            if not auto:
                snap["note"] = "Auto-trading is OFF — start it from the app Dashboard."
                try:
                    mode_fetch, _ = await _effective_mode()
                    snap["order_mode"] = mode_fetch
                    acct_bg = broker_mod.get_account(brokers, mode_fetch)
                    snap["account_status"] = acct_bg.get("status")
                    snap["equity"] = float(acct_bg.get("equity", 0) or 0)
                except Exception:
                    pass
            else:
                mode, _ = await _effective_mode()
                snap["order_mode"] = mode
                acct = broker_mod.get_account(brokers, mode)
                equity = float(acct.get("equity", 0) or 0)
                buying_power = broker_mod.resolve_buying_power_for_sizing(acct)
                snap["account_status"] = acct.get("status")
                snap["equity"] = equity
                equity_size = equity_for_position_sizing(equity, buying_power or None)

                if equity <= 0 or acct.get("status") == "disconnected":
                    snap["note"] = "Cannot trade: account equity is 0 or Alpaca keys missing."
                else:
                    se_cfg = se_cfg_locked
                    toggles_on = any((se_cfg.get("toggles") or {}).values())
                    use_se_trading = se_cfg.get("mode") == "ai" and bool(se_cfg.get("auto_execute"))

                    er = None
                    if toggles_on or use_se_trading:
                        ev_loop = asyncio.get_running_loop()

                        def _job_se():
                            return _strategy_engine_eval_sync(symbol, mode, se_cfg, equity, risk)

                        er = await ev_loop.run_in_executor(None, _job_se)
                        snap["strategy_engine"] = engine_result_to_dict(er)

                    if use_se_trading:
                        snap["strategy_profile"] = SE_STRATEGY
                        snap["signal"] = er.consensus if er else "HOLD"
                        _, _, _, closes_se = bars_for_symbol(symbol, mode, settings)
                        snap["bars"] = int(closes_se.size)
                        price = float(closes_se[-1]) if closes_se.size else 0.0
                        pos_list = broker_mod.get_positions(brokers, mode)
                        cur = next(
                            (p for p in pos_list if symbols_same_instrument(p["symbol"], symbol)),
                            None,
                        )
                        qty_float = float(cur["qty"]) if cur else 0.0
                        snap["position_qty"] = qty_float

                        if er is None:
                            snap["note"] = "Strategy engine: no evaluation."
                        else:
                            snap["hint"] = format_trader_hint(
                                {
                                    "components": [
                                        {"s": c.strategy_id, "sig": c.signal} for c in er.components
                                    ],
                                },
                                "combined",
                            )

                            async with state.lock:
                                dkey = date.today().isoformat()
                                dk_cur, _ = read_day_start(state, mode)
                                if dk_cur != dkey:
                                    set_day_start(state, mode, dkey, float(equity))

                            daily_lim = float(se_cfg.get("daily_loss_limit_pct") or 0)
                            async with state.lock:
                                _, eq0 = read_day_start(state, mode)

                            if daily_loss_hit(eq0, equity, daily_lim):
                                snap["note"] = "Strategy engine: daily loss limit — no new trades."
                                snap["strategy_engine_daily_halt"] = True
                            else:
                                rows_hist = fetch_trades(
                                    settings, uid, strategy=None, paper_or_live=mode, limit=40
                                )
                                streak = consecutive_losses_from_trades(rows_hist)
                                kill, reason = check_kill_switch(
                                    equity_baseline=eq0,
                                    equity_now=equity,
                                    consecutive_losses=streak,
                                    max_daily_dd=float(settings.kill_switch_max_daily_dd),
                                    max_loss_streak=int(settings.kill_switch_max_loss_streak),
                                    skip_daily_dd_under_usd=float(
                                        settings.kill_switch_skip_daily_dd_under_usd
                                    ),
                                )
                                if kill:
                                    snap["note"] = f"Kill switch: {reason}"
                                    snap["kill_switch"] = True
                                else:
                                    sig_se = er.consensus
                                    max_risk = float(se_cfg.get("max_risk_per_trade_pct") or 0.20)
                                    risk_use = min(max(float(risk), 0.005), max_risk)
                                    risk_blob = er.risk if isinstance(er.risk, dict) else {}
                                    q_sug = float(risk_blob.get("suggested_qty") or 0)

                                    if sig_se == "HOLD":
                                        snap["note"] = "Strategy engine: HOLD."
                                    elif sig_se == "BUY" and qty_float <= 0:
                                        q = q_sug if q_sug > 0 else shares_for_risk(equity_size, risk_use, price)
                                        q = max(0.0, math.floor(q * 1000000) / 1000000)
                                        if q <= 0:
                                            q = 1.0 if price * 1.0 <= equity_size * 0.95 else 0.0
                                        q_pre_cap = q
                                        if q > 0:
                                            existing_mv = position_market_value(pos_list, symbol)
                                            q = clamp_buy_qty_for_equity(
                                                q,
                                                price,
                                                equity=equity,
                                                existing_notional_for_symbol=existing_mv,
                                                max_asset_pct=float(settings.max_asset_exposure_pct),
                                                max_equity_spend_frac=float(
                                                    settings.max_equity_spend_fraction
                                                ),
                                                min_notional_usd=float(settings.min_order_notional_usd),
                                                buying_power_cap=buying_power if buying_power > 0 else None,
                                            )
                                        if q > 0:
                                            se_dec = strategy_engine_buy_decision(
                                                consensus=sig_se,
                                                components=[
                                                    {"s": c.strategy_id, "sig": c.signal}
                                                    for c in er.components
                                                ],
                                                risk_use=risk_use,
                                                daily_loss_limit_pct=daily_lim,
                                                gates={
                                                    "kill_switch": False,
                                                    "daily_loss_halt": False,
                                                },
                                                sizing={"qty": q, "price": price, "suggested_qty": q_sug},
                                            )
                                            try:
                                                order = broker_mod.place_market_order(
                                                    brokers, mode, symbol, "BUY", q
                                                )
                                                insert_trade(
                                                    settings,
                                                    uid,
                                                    SE_STRATEGY,
                                                    mode,
                                                    "BUY",
                                                    symbol,
                                                    q,
                                                    price,
                                                    None,
                                                    "filled",
                                                    order.get("id"),
                                                    decision=se_dec,
                                                )
                                                snap["note"] = f"Strategy engine BUY qty={q}"
                                            except Exception as ex:
                                                insert_trade(
                                                    settings,
                                                    uid,
                                                    SE_STRATEGY,
                                                    mode,
                                                    "BUY",
                                                    symbol,
                                                    q,
                                                    price,
                                                    None,
                                                    f"error:{ex}",
                                                    None,
                                                    decision={**se_dec, "submit_error": str(ex)},
                                                )
                                                snap["note"] = f"Strategy engine BUY failed: {ex}"
                                        else:
                                            if q_pre_cap <= 0:
                                                snap["note"] = (
                                                    "Strategy engine BUY: size 0 — 1 share costs more than "
                                                    "~95% of deployable equity/buying power; use a cheaper "
                                                    "DEFAULT_SYMBOL or enable AI scanner."
                                                )
                                            else:
                                                snap["note"] = (
                                                    "Strategy engine BUY: size 0 after exposure/buying-power "
                                                    "caps (raise MAX_ASSET_EXPOSURE_PCT or free buying power; "
                                                    "check existing position in this symbol)."
                                                )
                                    elif sig_se == "SELL" and qty_float > 0:
                                        close_sym = cur["symbol"] if cur else symbol
                                        try:
                                            order = broker_mod.close_position(brokers, mode, close_sym)
                                            est = (
                                                (price - float(cur["avg_entry_price"])) * qty_float
                                                if cur
                                                else None
                                            )
                                            insert_trade(
                                                settings,
                                                uid,
                                                SE_STRATEGY,
                                                mode,
                                                "SELL",
                                                symbol,
                                                qty_float,
                                                price,
                                                est,
                                                "filled",
                                                order.get("id") if order else None,
                                            )
                                            snap["note"] = "Strategy engine: position closed."
                                        except Exception as ex:
                                            insert_trade(
                                                settings,
                                                uid,
                                                SE_STRATEGY,
                                                mode,
                                                "SELL",
                                                symbol,
                                                qty_float,
                                                price,
                                                None,
                                                f"error:{ex}",
                                                None,
                                            )
                                            snap["note"] = f"Strategy engine SELL failed: {ex}"
                                    else:
                                        snap["note"] = (
                                            f"Strategy engine: {sig_se} (no action for current position)."
                                        )
                    elif settings.ai_scanner_enabled and state.strategies.get("ai_scanner", True):
                        run_ai_scanner_pass(
                            settings=settings,
                            brokers=brokers,
                            mode=mode,
                            uid=uid,
                            risk=risk,
                            equity=equity,
                            snap=snap,
                            state=state,
                            learning=_learning_for_scan(),
                            buying_power=buying_power if buying_power > 0 else None,
                        )
                        sym_for_bars = symbol
                        async with state.lock:
                            if state.auto_follow_ai_top_symbol:
                                tier = snap.get("scanner_results") or []
                                picked = pick_highest_confidence_symbol(tier)
                                if picked and not symbols_same_instrument(picked, state.default_symbol):
                                    state.default_symbol = picked
                                    _persist_state()
                                    snap["auto_default_symbol"] = picked
                            sym_for_bars = effective_symbol_for_loop(state.default_symbol)
                        _, _, _, closes = bars_for_symbol(sym_for_bars, mode, settings)
                        snap["bars"] = int(closes.size)
                        pos_list = broker_mod.get_positions(brokers, mode)
                        cur_ai = next(
                            (p for p in pos_list if symbols_same_instrument(p["symbol"], sym_for_bars)),
                            None,
                        )
                        snap["position_qty"] = float(cur_ai["qty"]) if cur_ai else 0.0
                        top_rows = (snap.get("scanner_results") or [])[:3]
                        snap["hint"] = format_trader_hint(
                            {"components": [{"s": x.get("symbol"), "sig": x.get("signal")} for x in top_rows]},
                            "AI_SCANNER",
                        )
                        snap["symbol"] = sym_for_bars
                    else:
                        _, highs, lows, closes = bars_for_symbol(symbol, mode, settings)
                        snap["bars"] = int(closes.size)
                        if closes.size < 30:
                            snap["note"] = f"Loading price history ({closes.size}/30 bars)…"
                        else:
                            out = resolve_strategy_signal(closes, highs, lows, enabled)
                            strat_label = out.strategy
                            snap["signal"] = out.signal
                            snap["strategy_profile"] = strat_label
                            snap["hint"] = format_trader_hint(out.meta, strat_label)

                            m_combined = metrics_for_strategy(settings, uid, strat_label, paper_or_live=mode)
                            risk_use = adjusted_risk_pct(
                                risk,
                                m_combined.get("win_rate"),
                                m_combined.get("drawdown"),
                            )

                            price = float(closes[-1])
                            pos_list = broker_mod.get_positions(brokers, mode)
                            cur = next(
                                (p for p in pos_list if symbols_same_instrument(p["symbol"], symbol)),
                                None,
                            )
                            qty_float = float(cur["qty"]) if cur else 0.0
                            snap["position_qty"] = qty_float

                            sig = out.signal
                            if sig == "HOLD":
                                snap["note"] = (
                                    "No trade: strategy output is HOLD (wait for MA/Fib/hybrid alignment). "
                                    "Try enabling Hybrid only, or a shorter poll interval in server .env."
                                )
                            elif sig == "BUY" and qty_float <= 0:
                                q = shares_for_risk(equity_size, risk_use, price)
                                q = max(0.0, math.floor(q * 1000000) / 1000000)
                                if q <= 0:
                                    q = 1.0 if price * 1.0 <= equity_size * 0.95 else 0.0
                                if q > 0:
                                    existing_mv = position_market_value(pos_list, symbol)
                                    q = clamp_buy_qty_for_equity(
                                        q,
                                        price,
                                        equity=equity,
                                        existing_notional_for_symbol=existing_mv,
                                        max_asset_pct=float(settings.max_asset_exposure_pct),
                                        max_equity_spend_frac=float(
                                            settings.max_equity_spend_fraction
                                        ),
                                        min_notional_usd=float(settings.min_order_notional_usd),
                                        buying_power_cap=buying_power if buying_power > 0 else None,
                                    )
                                if q > 0:
                                    try:
                                        order = broker_mod.place_market_order(brokers, mode, symbol, "BUY", q)
                                        insert_trade(
                                            settings,
                                            uid,
                                            strat_label,
                                            mode,
                                            "BUY",
                                            symbol,
                                            q,
                                            price,
                                            None,
                                            "filled",
                                            order.get("id"),
                                        )
                                        snap["note"] = f"BUY submitted qty={q}"
                                    except Exception as ex:
                                        insert_trade(
                                            settings,
                                            uid,
                                            strat_label,
                                            mode,
                                            "BUY",
                                            symbol,
                                            q,
                                            price,
                                            None,
                                            f"error:{ex}",
                                            None,
                                        )
                                        snap["note"] = f"BUY failed: {ex}"
                                else:
                                    snap["note"] = (
                                        "BUY signal but size 0 after exposure/min-notional caps "
                                        "(raise MAX_ASSET_EXPOSURE_PCT or lower MIN_ORDER_NOTIONAL_USD in .env)."
                                    )
                            elif sig == "SELL" and qty_float > 0:
                                close_sym = cur["symbol"] if cur else symbol
                                try:
                                    order = broker_mod.close_position(brokers, mode, close_sym)
                                    est = (price - float(cur["avg_entry_price"])) * qty_float if cur else None
                                    insert_trade(
                                        settings,
                                        uid,
                                        strat_label,
                                        mode,
                                        "SELL",
                                        symbol,
                                        qty_float,
                                        price,
                                        est,
                                        "filled",
                                        order.get("id") if order else None,
                                    )
                                    snap["note"] = "SELL / close position submitted."
                                except Exception as ex:
                                    insert_trade(
                                        settings,
                                        uid,
                                        strat_label,
                                        mode,
                                        "SELL",
                                        symbol,
                                        qty_float,
                                        price,
                                        None,
                                        f"error:{ex}",
                                        None,
                                    )
                                    snap["note"] = f"SELL failed: {ex}"
                            elif sig == "SELL" and qty_float <= 0:
                                snap["note"] = "SELL signal but no open position (check symbol match)."
                            elif sig == "BUY" and qty_float > 0:
                                snap["note"] = (
                                    "BUY signal ignored — you already have a long position. "
                                    "This bot only opens when flat; it does not add to size. "
                                    "Wait for SELL to exit."
                                )
                            else:
                                snap["note"] = f"{sig}: skipped (already long or logic)."

        except asyncio.CancelledError:
            raise
        except Exception as e:
            snap["note"] = f"Loop error: {e}"
        finally:
            async with state.lock:
                state.trader_snapshot = dict(snap)
                state.activity_log.append(_activity_event_from_snap(snap))
            await asyncio.sleep(interval)


async def _ml_retrain_loop() -> None:
    """Periodic XGBoost/LSTM retrain in thread pool (non-blocking event loop)."""
    await asyncio.sleep(5.0)
    first = True
    from data_manager import run_ml_retrain

    while True:
        s = get_settings()
        if s.ml_enabled and ((first and s.ml_retrain_on_startup) or not first):
            try:
                loop = asyncio.get_running_loop()
                await loop.run_in_executor(
                    None,
                    lambda: run_ml_retrain(
                        get_settings(),
                        paper_or_live="paper",
                        train_lstm=bool(getattr(s, "ml_use_lstm", False)),
                        user_id=get_settings().default_user_id,
                    ),
                )
            except Exception:
                pass
        first = False
        s2 = get_settings()
        await asyncio.sleep(max(300.0, float(s2.ml_retrain_interval_sec)))


async def _penny_scheduler_loop() -> None:
    await asyncio.sleep(15.0)
    while True:
        try:
            mode, _ = await _effective_mode()
            maybe_run_scheduled_penny_scan(get_settings(), mode)
        except Exception:
            pass
        await asyncio.sleep(55.0)


@asynccontextmanager
async def lifespan(app: FastAPI):
    _load_persisted_state()
    state.ai_learning_last_monotonic = time.monotonic()
    task = asyncio.create_task(trading_loop())
    ml_task: asyncio.Task | None = None
    if settings.ml_enabled:
        ml_task = asyncio.create_task(_ml_retrain_loop())
    penny_task = asyncio.create_task(_penny_scheduler_loop())
    yield
    task.cancel()
    penny_task.cancel()
    if ml_task is not None:
        ml_task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    try:
        await penny_task
    except asyncio.CancelledError:
        pass
    if ml_task is not None:
        try:
            await ml_task
        except asyncio.CancelledError:
            pass


app = FastAPI(title="Fiboflow Trader API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ToggleBody(BaseModel):
    enabled: bool


class LiveToggleBody(BaseModel):
    enabled: bool


class TradeBody(BaseModel):
    symbol: str
    side: str
    qty: float
    strategy: str = "manual"

    @field_validator("side")
    @classmethod
    def normalize_side(cls, v: str) -> str:
        u = v.strip().upper()
        if u not in ("BUY", "SELL"):
            raise ValueError("side must be BUY or SELL")
        return u


class BracketTradeBody(BaseModel):
    """Equity bracket: market entry + take-profit limit + stop-loss (Alpaca). Not supported for crypto."""

    symbol: str
    qty: float = Field(gt=0)
    take_profit_limit: float = Field(gt=0, description="Limit price to take profit")
    stop_loss_stop: float = Field(gt=0, description="Stop triggers at this price")
    stop_loss_limit: float | None = Field(
        default=None,
        description="Optional stop-limit; omit for stop-market exit",
    )
    strategy: str = "manual_bracket"


class ToggleStrategyNameBody(BaseModel):
    strategy: str
    enabled: bool


class SelectedAssetsBody(BaseModel):
    """Whitelist (empty = all SCAN_ASSETS) + per-symbol auto-trade enable."""

    selected_symbols: list[str] = Field(default_factory=list)
    auto_trade_by_symbol: dict[str, bool] = Field(default_factory=dict)
    penny_stock_mode: bool | None = None


class SettingsPatch(BaseModel):
    auto_trade: bool | None = None
    risk_pct: float | None = None
    strategies: dict[str, bool] | None = None
    paper_or_live: str | None = None
    default_symbol: str | None = None
    auto_follow_ai_top_symbol: bool | None = None
    ai_learning_enabled: bool | None = None
    strategy_engine: dict[str, Any] | None = None


class StrategyEngineBacktestBody(BaseModel):
    symbol: str
    strategy_keys: list[str] | None = None
    lookback_days: int = Field(default=14, ge=3, le=120)


class DashboardChatMessageIn(BaseModel):
    role: str
    content: str

    @field_validator("role")
    @classmethod
    def normalize_role(cls, v: str) -> str:
        u = v.strip().lower()
        if u not in ("user", "assistant"):
            raise ValueError("role must be user or assistant")
        return u


class DashboardChatBody(BaseModel):
    messages: list[DashboardChatMessageIn] = Field(..., min_length=1)


async def _dashboard_chat_context() -> dict[str, Any]:
    async with state.lock:
        uid = state.user_id
        trader = dict(state.trader_snapshot)
        pub: dict[str, Any] = {
            "auto_trade": state.auto_trade,
            "risk_pct": round(float(state.risk_pct), 4),
            "strategies": dict(state.strategies),
            "paper_or_live_ui": state.paper_or_live,
            "default_symbol": state.default_symbol,
            "ai_learning_enabled": state.ai_learning_enabled,
        }
    mode, gate = await _effective_mode()
    use = _data_broker_mode(str(pub["paper_or_live_ui"]), mode)
    acct = broker_mod.get_account(brokers, use)
    positions = broker_mod.get_positions(brokers, use)
    ph = broker_mod.get_portfolio_history(brokers, use, period="1D")
    perf_rows = [metrics_for_strategy(settings, uid, s, paper_or_live=use) for s in PERF_KEYS]
    perf_compact: list[dict[str, Any]] = []
    for r in perf_rows:
        if not isinstance(r, dict):
            continue
        perf_compact.append(
            {
                "strategy": r.get("strategy"),
                "win_rate": round(float(r.get("win_rate") or 0), 4),
                "drawdown": round(float(r.get("drawdown") or 0), 4),
                "total_pnl": round(float(r.get("total_pnl") or 0), 2),
                "trades_count": int(r.get("trades_count") or 0),
            }
        )
    raw_trades = fetch_trades(settings, uid, None, use, 18)
    trades_compact: list[dict[str, Any]] = []
    for t in raw_trades[:18]:
        trades_compact.append(
            {
                "symbol": t.get("symbol"),
                "side": t.get("side"),
                "strategy": t.get("strategy"),
                "qty": t.get("qty"),
                "price": t.get("price"),
                "pnl": t.get("pnl"),
                "status": t.get("status"),
                "created_at": t.get("created_at"),
                "mode": t.get("paper_or_live"),
            }
        )
    portfolio_sample: dict[str, Any] = {}
    if isinstance(ph, dict) and ph.get("status") == "ok":
        eq_raw = ph.get("equity") or []
        ts = ph.get("timestamps") or []
        if eq_raw:
            eq_f = [float(x) for x in eq_raw]
            portfolio_sample = {
                "period": ph.get("period"),
                "points": len(eq_f),
                "first_equity": round(eq_f[0], 2),
                "last_equity": round(eq_f[-1], 2),
                "first_ts": ts[0] if isinstance(ts, list) and ts else None,
                "last_ts": ts[-1] if isinstance(ts, list) and ts else None,
            }
            if len(eq_f) >= 2 and abs(eq_f[0]) > 1e-9:
                portfolio_sample["period_return_pct"] = round((eq_f[-1] - eq_f[0]) / eq_f[0] * 100, 3)

    sug = public_learning_summary(fetch_latest_ai_learning_suggestion(settings, uid))
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "effective_broker_mode": mode,
        "live_eligibility_snapshot": gate,
        "settings": pub,
        "account": acct,
        "open_positions": positions[:30],
        "performance_by_strategy": perf_compact,
        "recent_trades": trades_compact,
        "trader_loop": trader,
        "portfolio_curve_1d": portfolio_sample,
        "ai_learning_last": sug,
    }


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/qengine/status")
def qengine_status() -> dict[str, Any]:
    """Self-improving layer flags + move-regressor artifact (no secrets)."""
    from qengine.models.move_regressor import get_move_model, move_model_path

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


@app.get("/ticker-marquee")
def ticker_marquee() -> dict[str, Any]:
    """Latest price + change vs ~4h lookback on 1m bars for SCAN_ASSETS (watchlist ticker)."""
    mode = _resolved_broker_mode()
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


@app.get("/trader/status")
async def trader_status() -> dict[str, Any]:
    async with state.lock:
        return dict(state.trader_snapshot)


@app.get("/trader/activity")
async def trader_activity() -> dict[str, Any]:
    """Recent trading-loop samples for live dashboards (newest first)."""
    async with state.lock:
        events = list(reversed(state.activity_log))
    return {
        "poll_interval_sec": float(settings.poll_interval_sec),
        "events": events,
    }


@app.get("/account")
async def get_account() -> dict[str, Any]:
    async with state.lock:
        mode = state.paper_or_live
    eff, _ = await _effective_mode()
    use = eff if mode == "live" else "paper"
    return broker_mod.get_account(brokers, use)


@app.get("/profile/stats")
async def profile_stats() -> dict[str, Any]:
    """Aggregated stats for mobile profile: balance path, lifetime trades, AI learning knobs."""
    async with state.lock:
        uid = state.user_id
        mode_ui = state.paper_or_live
        learn_en = state.ai_learning_enabled
        runtime = dict(state.ai_learning_runtime) if learn_en else {}
    eff, _ = await _effective_mode()
    use = eff if mode_ui == "live" else "paper"
    acct = broker_mod.get_account(brokers, use)
    hist = broker_mod.get_portfolio_history(brokers, use, period="1A")
    eq = hist.get("equity") or []
    ts = hist.get("timestamps") or []
    start_eq: float | None = float(eq[0]) if eq else None
    cur_raw = acct.get("equity", "0")
    try:
        cur_equity = float(cur_raw)
    except (TypeError, ValueError):
        cur_equity = 0.0
    change: float | None = None
    pct: float | None = None
    if start_eq is not None and start_eq > 0:
        change = cur_equity - start_eq
        pct = (change / start_eq) * 100.0

    rows = fetch_trades(settings, uid, None, use, limit=2500)
    wins = losses = 0
    realized = 0.0
    for t in rows:
        p = t.get("pnl")
        if p is None:
            continue
        try:
            pv = float(p)
        except (TypeError, ValueError):
            continue
        realized += pv
        if pv > 0:
            wins += 1
        elif pv < 0:
            losses += 1

    base_min = float(settings.opportunity_min_confidence)
    eff_min = base_min + float(runtime.get("min_confidence_delta") or 0) if runtime else base_min
    eff_min = max(40.0, min(95.0, eff_min))
    mtd = runtime.get("max_trades_per_day") if runtime else None

    sug = fetch_latest_ai_learning_suggestion(settings, uid)
    perf_rows = [metrics_for_strategy(settings, uid, s, paper_or_live=use) for s in PERF_KEYS]

    return {
        "broker_mode": use,
        "settings_wants_live": mode_ui == "live",
        "account": acct,
        "all_time_chart": {
            "period": "1A",
            "equity_start": start_eq,
            "first_ts": ts[0] if ts else None,
            "equity_now": cur_equity,
            "change": change,
            "change_pct": pct,
            "chart_points": len(eq),
            "history_status": hist.get("status"),
        },
        "trades_lifetime": {
            "count": len(rows),
            "closed_with_pnl": wins + losses,
            "wins": wins,
            "losses": losses,
            "realized_pnl_sum": round(realized, 2),
        },
        "performance": perf_rows,
        "ai_learning": {
            "enabled": learn_en,
            "last_suggestion": public_learning_summary(sug),
            "runtime_active": bool(runtime),
            "effective_scanner_min_confidence": round(eff_min, 2),
            "base_opportunity_min_confidence": base_min,
            "max_trades_per_day_from_learning": mtd,
        },
    }


@app.get("/positions")
async def get_positions() -> list[dict[str, Any]]:
    async with state.lock:
        mode = state.paper_or_live
    eff, _ = await _effective_mode()
    use = eff if mode == "live" else "paper"
    return broker_mod.get_positions(brokers, use)


PORTFOLIO_PERIODS = frozenset({"1D", "1W", "1M", "3M", "1A", "all"})


@app.get("/portfolio/history")
async def portfolio_history(
    period: str = "1D",
    timeframe: str | None = None,
) -> dict[str, Any]:
    """Equity time series from Alpaca (same portfolio history as the broker dashboard)."""
    p = period.strip()
    if p not in PORTFOLIO_PERIODS:
        raise HTTPException(
            status_code=400,
            detail=f"period must be one of {sorted(PORTFOLIO_PERIODS)}",
        )
    tf = timeframe.strip() if timeframe and timeframe.strip() else None
    async with state.lock:
        mode = state.paper_or_live
    eff, _ = await _effective_mode()
    use = eff if mode == "live" else "paper"
    return broker_mod.get_portfolio_history(brokers, use, period=p, timeframe=tf)


@app.post("/dashboard/chat")
async def dashboard_chat_route(body: DashboardChatBody) -> dict[str, Any]:
    """OpenAI copilot with server-built account / performance / trades context (no API key to client)."""
    if not settings.openai_api_key.strip():
        raise HTTPException(
            status_code=503,
            detail="OpenAI not configured on server (set OPENAI_API_KEY in server/.env)",
        )
    ctx = await _dashboard_chat_context()
    msgs = [m.model_dump() for m in body.messages]

    def _work() -> tuple[str | None, str | None]:
        return run_dashboard_chat(settings, messages=msgs, context=ctx)

    loop = asyncio.get_running_loop()
    reply, err = await loop.run_in_executor(None, _work)
    if err:
        raise HTTPException(status_code=400, detail=err)
    return {"reply": reply}


async def build_public_settings() -> dict[str, Any]:
    async with state.lock:
        base = state.to_public_dict()
        en = dict(state.strategies)
        uid = state.user_id
    prof = enabled_profile_keys(en)
    _metrics_ok, details = aggregate_paper_eligibility(
        settings, uid, prof if prof else ["standard"]
    )
    has_live_keys = bool(
        str(settings.alpaca_live_key or "").strip()
        and str(settings.alpaca_live_secret or "").strip()
    )
    base["live_eligible"] = has_live_keys
    base["live_paper_gate_skipped"] = True
    base["live_threshold"] = {
        "min_win_rate": settings.min_win_rate_live,
        "max_drawdown": settings.max_drawdown_live,
    }
    base["live_gate_details"] = details
    sug = fetch_latest_ai_learning_suggestion(settings, uid)
    base["ai_learning"] = {
        "enabled": bool(base.get("ai_learning_enabled")),
        "openai_configured": bool(settings.openai_api_key.strip()),
        "interval_sec": float(settings.ai_learning_interval_sec),
        "last_suggestion": public_learning_summary(sug),
    }
    return base


@app.get("/settings")
async def get_settings_route() -> dict[str, Any]:
    return await build_public_settings()


@app.post("/settings")
async def patch_settings(body: SettingsPatch) -> dict[str, Any]:
    async with state.lock:
        if body.auto_trade is not None:
            state.auto_trade = body.auto_trade
        if body.risk_pct is not None:
            state.risk_pct = max(0.005, min(0.20, float(body.risk_pct)))
        if body.strategies is not None:
            for k, v in body.strategies.items():
                if k in state.strategies:
                    state.strategies[k] = bool(v)
        if body.paper_or_live is not None and body.paper_or_live in ("paper", "live"):
            state.paper_or_live = body.paper_or_live
        if body.auto_follow_ai_top_symbol is not None:
            state.auto_follow_ai_top_symbol = bool(body.auto_follow_ai_top_symbol)
        if body.default_symbol:
            state.default_symbol = body.default_symbol.strip().upper()
            state.auto_follow_ai_top_symbol = False
        if body.ai_learning_enabled is not None:
            state.ai_learning_enabled = bool(body.ai_learning_enabled)
            if state.ai_learning_enabled:
                state.ai_learning_runtime = hydrate_runtime_from_db(settings, state.user_id)
            else:
                state.ai_learning_runtime = {}
        if body.strategy_engine is not None:
            merged = dict(state.strategy_engine)
            inc = body.strategy_engine
            for k, v in inc.items():
                if k == "toggles" and isinstance(v, dict) and isinstance(merged.get("toggles"), dict):
                    merged["toggles"] = {
                        **merged["toggles"],
                        **{k2: bool(v2) for k2, v2 in v.items()},
                    }
                else:
                    merged[k] = v
            state.strategy_engine = _merge_strategy_engine(merged)
        _persist_state()
    return await build_public_settings()


@app.get("/strategy-engine")
async def strategy_engine_config() -> dict[str, Any]:
    async with state.lock:
        return {"strategy_engine": _merge_strategy_engine(state.strategy_engine)}


@app.get("/strategy-engine/evaluate")
async def strategy_engine_evaluate_route(symbol: str | None = None) -> dict[str, Any]:
    async with state.lock:
        sym = (symbol or state.default_symbol).strip().upper()
        se_cfg = _merge_strategy_engine(state.strategy_engine)
        risk = state.risk_pct
        want_live = state.paper_or_live
    mode_eff, _ = await _effective_mode()
    use = mode_eff if want_live == "live" else "paper"
    acct = broker_mod.get_account(brokers, use)
    equity = float(acct.get("equity", 0) or 0)
    er = _strategy_engine_eval_sync(sym, use, se_cfg, equity, risk)
    out = engine_result_to_dict(er)
    return out if out else {}


@app.get("/strategy-engine/indicators")
def strategy_engine_indicators_route(symbol: str | None = None) -> dict[str, Any]:
    sym = (symbol or state.default_symbol).strip().upper()
    mode = _resolved_broker_mode()
    return indicator_snapshot(sym, mode, settings)


@app.post("/strategy-engine/backtest")
def strategy_engine_backtest_route(body: StrategyEngineBacktestBody) -> dict[str, Any]:
    sym = body.symbol.strip().upper()
    keys = body.strategy_keys or list(_default_strategy_engine()["toggles"].keys())
    mode = _resolved_broker_mode()
    tf = TimeFrame(5, TimeFrameUnit.Minute)
    df = fetch_bars_dataframe(sym, mode, tf, settings=settings, lookback_days=body.lookback_days)
    if df is None or getattr(df, "empty", True):
        return {"error": "no_bars", "trades": 0, "win_rate": None}
    return run_simple_backtest(df, keys)


@app.get("/qengine/backtest-report")
def qengine_backtest_report(
    symbol: str | None = None,
    lookback_days: int = Query(30, ge=5, le=365),
) -> dict[str, Any]:
    """Benchmark long-only forward-return curve from qengine + Alpaca bars (same engine as scripts/backtest_qengine.py)."""
    from market_bars import fetch_bars_dataframes_batch
    from qengine.backtesting.simple import simple_long_only_backtest

    mode = _resolved_broker_mode()
    sym = (symbol or settings.scan_assets_list()[0] or "AAPL").strip().upper()
    tf = TimeFrame(5, TimeFrameUnit.Minute)
    batch = fetch_bars_dataframes_batch(
        [sym],
        mode,
        tf,
        settings=settings,
        lookback_days=lookback_days,
        copy_cached=False,
    )
    df = batch.get(sym)
    horizon = int(getattr(settings, "ml_label_horizon", 3) or 3)
    out = simple_long_only_backtest(df, horizon=horizon)
    return {
        "symbol": sym,
        "lookback_days": lookback_days,
        "timeframe": "5Min",
        "horizon_bars": horizon,
        **out,
    }


@app.post("/auto-trade-toggle")
async def auto_toggle(body: ToggleBody) -> dict[str, Any]:
    async with state.lock:
        state.auto_trade = body.enabled
        _persist_state()
    return await build_public_settings()


@app.post("/live-toggle")
async def live_toggle(body: LiveToggleBody) -> dict[str, Any]:
    if body.enabled:
        if not settings.alpaca_live_key.strip() or not settings.alpaca_live_secret.strip():
            raise HTTPException(
                status_code=400,
                detail={"message": "Live API keys not configured (ALPACA_LIVE_KEY and ALPACA_LIVE_SECRET)"},
            )
    async with state.lock:
        state.paper_or_live = "live" if body.enabled else "paper"
        _persist_state()
    return await build_public_settings()


@app.post("/trade/bracket")
async def manual_trade_bracket(body: BracketTradeBody) -> dict[str, Any]:
    """Submit a bracket market BUY (US equities). Crypto symbols return 400."""
    async with state.lock:
        mode = state.paper_or_live
    eff, _ = await _effective_mode()
    use = eff if mode == "live" else "paper"
    sym = body.symbol.strip().upper()
    try:
        o = broker_mod.place_bracket_market_order(
            brokers,
            use,
            sym,
            "BUY",
            body.qty,
            take_profit_limit=body.take_profit_limit,
            stop_loss_stop=body.stop_loss_stop,
            stop_loss_limit=body.stop_loss_limit,
        )
        insert_trade(
            settings,
            state.user_id,
            body.strategy,
            use,
            "BUY",
            sym,
            body.qty,
            None,
            None,
            "submitted",
            str(o.get("id")) if isinstance(o, dict) and o.get("id") else None,
            decision={
                "source": "manual_bracket",
                "take_profit_limit": body.take_profit_limit,
                "stop_loss_stop": body.stop_loss_stop,
                "stop_loss_limit": body.stop_loss_limit,
            },
        )
        return {"order": o, "mode": use}
    except ValueError as ex:
        raise HTTPException(status_code=400, detail=str(ex)) from ex
    except Exception as ex:
        raise HTTPException(status_code=400, detail=str(ex)) from ex


@app.post("/trade")
async def manual_trade(body: TradeBody) -> dict[str, Any]:
    async with state.lock:
        mode = state.paper_or_live
    eff, _ = await _effective_mode()
    use = eff if mode == "live" else "paper"
    sym = body.symbol.upper()
    try:
        if body.side.upper() == "BUY":
            o = broker_mod.place_market_order(brokers, use, sym, "BUY", body.qty)
        else:
            o = broker_mod.close_position(brokers, use, sym) or broker_mod.place_market_order(
                brokers, use, sym, "SELL", body.qty
            )
        insert_trade(
            settings,
            state.user_id,
            body.strategy,
            use,
            body.side.upper(),
            sym,
            body.qty,
            None,
            None,
            "submitted",
            str(o.get("id")) if isinstance(o, dict) and o.get("id") else None,
        )
        return {"order": o, "mode": use}
    except Exception as ex:
        raise HTTPException(status_code=400, detail=str(ex)) from ex


@app.get("/performance")
async def performance(strategy: str | None = None) -> Any:
    eff, _ = await _effective_mode()
    use = _data_broker_mode(state.paper_or_live, eff)
    if strategy:
        return metrics_for_strategy(settings, state.user_id, strategy, paper_or_live=use)
    return [metrics_for_strategy(settings, state.user_id, s, paper_or_live=use) for s in PERF_KEYS]


@app.get("/performance/analytics")
async def performance_analytics(
    limit: int = Query(600, ge=50, le=2000, description="Max trades scanned per aggregation"),
    days: int | None = Query(
        None,
        ge=1,
        le=366,
        description="If set, only trades in the last N calendar days (UTC). Ignored if since/until set.",
    ),
    since: str | None = Query(None, description="ISO-8601 UTC start (inclusive); overrides days"),
    until: str | None = Query(None, description="ISO-8601 UTC end (inclusive)"),
) -> dict[str, Any]:
    """Rich per-strategy metrics (PnL-bearing trades, averages, regime buckets) for current broker mode."""
    async with state.lock:
        uid = state.user_id
        mode_ui = state.paper_or_live
    eff, _ = await _effective_mode()
    use = eff if mode_ui == "live" else "paper"
    since_dt: datetime | None = None
    until_dt: datetime | None = None
    if since:
        try:
            since_dt = datetime.fromisoformat(since.replace("Z", "+00:00")).astimezone(timezone.utc)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=f"invalid since: {e}") from e
    if until:
        try:
            until_dt = datetime.fromisoformat(until.replace("Z", "+00:00")).astimezone(timezone.utc)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=f"invalid until: {e}") from e
    if since_dt is None and until_dt is None and days is not None:
        since_dt = datetime.now(timezone.utc) - timedelta(days=int(days))
    strategies = detailed_strategy_analytics(
        settings,
        uid,
        use,
        limit=limit,
        since_utc=since_dt,
        until_utc=until_dt,
    )
    window: dict[str, Any] | None = None
    if since_dt is not None or until_dt is not None:
        window = {
            "start": since_dt.isoformat() if since_dt else None,
            "end": until_dt.isoformat() if until_dt else datetime.now(timezone.utc).isoformat(),
            "preset_days": days,
        }
    elif days is not None:
        window = {
            "start": (datetime.now(timezone.utc) - timedelta(days=int(days))).isoformat(),
            "end": datetime.now(timezone.utc).isoformat(),
            "preset_days": days,
        }
    return {
        "broker_mode": use,
        "strategies": strategies,
        "date": datetime.now(timezone.utc).isoformat(),
        "window": window,
    }


@app.get("/trades")
async def trades(
    strategy: str | None = None,
    paper_or_live: str | None = None,
    limit: int = Query(500, ge=1, le=2000, description="Max rows to return (newest first)"),
    since: str | None = Query(None, description="ISO-8601: only trades at or after this instant (UTC)"),
    until: str | None = Query(None, description="ISO-8601: only trades at or before this instant (UTC)"),
) -> list[dict[str, Any]]:
    since_dt: datetime | None = None
    until_dt: datetime | None = None
    if since:
        try:
            since_dt = datetime.fromisoformat(since.replace("Z", "+00:00")).astimezone(timezone.utc)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=f"invalid since: {e}") from e
    if until:
        try:
            until_dt = datetime.fromisoformat(until.replace("Z", "+00:00")).astimezone(timezone.utc)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=f"invalid until: {e}") from e
    return fetch_trades(
        settings,
        state.user_id,
        strategy,
        paper_or_live,
        limit,
        since_utc=since_dt,
        until_utc=until_dt,
    )


def _resolved_broker_mode() -> str:
    """Sync helper: same routing as _effective_mode for /opportunities (UI live + live keys → live)."""
    want_live = state.paper_or_live == "live"
    if not want_live:
        return "paper"
    if not settings.alpaca_live_key or not settings.alpaca_live_secret:
        return "paper"
    return "live"


@app.get("/opportunities")
def get_opportunities() -> list[dict[str, Any]]:
    mode = _resolved_broker_mode()
    return scan_opportunities(
        mode,
        settings,
        state.user_id,
        learning=_learning_for_scan(),
    )


@app.get("/opportunities/top")
def get_opportunities_top() -> list[dict[str, Any]]:
    mode = _resolved_broker_mode()
    return top_opportunities(
        mode,
        settings,
        state.user_id,
        n=settings.scanner_top_n,
        learning=_learning_for_scan(),
    )


@app.get("/ml-opportunities")
def get_ml_opportunities() -> list[dict[str, Any]]:
    """Ranked scan including ML fields (same pipeline as /opportunities when ML_ENABLED)."""
    mode = _resolved_broker_mode()
    return scan_opportunities(
        mode,
        settings,
        state.user_id,
        learning=_learning_for_scan(),
    )


@app.post("/ml-retrain")
def post_ml_retrain(train_lstm: bool = False) -> dict[str, Any]:
    """Trigger XGBoost (+ optional LSTM) retrain from latest bars and labeled samples."""
    from data_manager import run_ml_retrain

    mode = _resolved_broker_mode()
    uid = state.user_id
    return run_ml_retrain(
        settings,
        paper_or_live=mode,
        train_lstm=train_lstm or bool(settings.ml_use_lstm),
        user_id=uid,
    )


@app.get("/ai-assets")
def get_ai_assets() -> dict[str, Any]:
    """Ranked watchlist with combined AI/ML/Fib scores for the mobile asset picker."""
    mode = _resolved_broker_mode()
    sel = normalize_selection_maps(getattr(state, "ai_asset_selection", {}))
    full = fetch_tradable_universe_symbols(settings, mode)
    if not full:
        full = list(settings.scan_assets_list())
    universe = resolve_dashboard_universe(settings, sel, full)
    scan_subset = scan_targets_for_ai_ranking(settings, sel, universe)
    assets = run_ai_asset_ranking(
        mode,
        settings,
        state.user_id,
        assets=universe,
        scan_only=scan_subset,
        selection=sel,
        learning=_learning_for_scan(),
    )
    pw_list = load_watchsymbol_strings() if sel.get("penny_stock_mode") else []
    return {
        "assets": assets,
        "universe": universe,
        "top_n": settings.scanner_top_n,
        "selection": sel,
        "penny_stock_mode": bool(sel.get("penny_stock_mode")),
        "penny_watchlist_empty": bool(sel.get("penny_stock_mode")) and len(pw_list) == 0,
        "penny_watchlist_count": len(pw_list),
        "scored_symbols": scan_subset,
        "scored_symbols_count": len(scan_subset),
        "ai_assets_scan_max": settings.ai_assets_scan_max,
    }


@app.get("/selected-assets")
def get_selected_assets_route() -> dict[str, Any]:
    return normalize_selection_maps(getattr(state, "ai_asset_selection", {}))


@app.post("/selected-assets")
async def post_selected_assets(body: SelectedAssetsBody) -> dict[str, Any]:
    async with state.lock:
        cur = normalize_selection_maps(state.ai_asset_selection)
        penny = bool(cur.get("penny_stock_mode"))
        if body.penny_stock_mode is not None:
            penny = bool(body.penny_stock_mode)
        state.ai_asset_selection = normalize_selection_maps(
            {
                "selected_symbols": list(body.selected_symbols),
                "auto_trade_by_symbol": dict(body.auto_trade_by_symbol),
                "penny_stock_mode": penny,
            }
        )
        _persist_state()
    return await build_public_settings()


@app.get("/penny-watchlist")
def get_penny_watchlist_route() -> dict[str, Any]:
    data = load_watchlist_json()
    if not data:
        return {"pennyWatchlist": [], "updated_at": None, "meta": None}
    return data


@app.post("/penny-watchlist/scan")
async def post_penny_watchlist_scan() -> dict[str, Any]:
    """On-demand penny scan (long-running; uses effective Alpaca mode for data keys)."""
    mode, _ = await _effective_mode()
    loop = asyncio.get_running_loop()

    def _work():
        return run_penny_scan_job(get_settings(), mode)

    result = await loop.run_in_executor(None, _work)
    snap = load_watchlist_json()
    return {
        "ok": True,
        "top_symbols": [r.symbol for r in result.rows],
        "count": len(result.rows),
        "exclusion_counts": result.exclusion_counts,
        "exclusion_samples": result.exclusion_samples,
        "watchlist": snap,
    }


@app.get("/asset-ai-snapshots")
def get_asset_ai_snapshots_route() -> dict[str, Any]:
    """Last persisted ranking from the trading loop (Supabase or memory)."""
    mode = _resolved_broker_mode()
    return {
        "items": fetch_asset_ai_snapshots(settings, state.user_id, paper_or_live=mode, limit=80),
    }


@app.get("/regime")
def get_regime(symbol: str | None = None) -> dict[str, Any]:
    sym = (symbol or state.default_symbol).strip()
    if not sym:
        raise HTTPException(status_code=400, detail="symbol required")
    mode = _resolved_broker_mode()
    df = fetch_bars_dataframe(
        sym,
        mode,
        TimeFrame(5, TimeFrameUnit.Minute),
        settings=settings,
        lookback_days=14,
    )
    if df is None or len(df) < 40:
        raise HTTPException(status_code=400, detail="Insufficient bars for regime")
    return detect_regime(df)


@app.get("/ai-learning-suggestions")
def ai_learning_suggestions_route() -> dict[str, Any]:
    uid = state.user_id
    row = fetch_latest_ai_learning_suggestion(settings, uid)
    active = _learning_for_scan()
    return {
        "latest": public_learning_summary(row),
        "runtime_nudges": active if active is not None else {},
    }


@app.get("/strategy-performance")
def get_strategy_performance() -> dict[str, Any]:
    uid = state.user_id
    learn = _learning_for_scan()
    bm = _resolved_broker_mode()
    weights = strategy_weight_map(settings, uid, learning=learn, paper_or_live=bm)
    keys = ("standard", "fibonacci", "hybrid", "combined", "AI_SCANNER", "AI_ML_HYBRID")
    strategies: list[dict[str, Any]] = []
    for key in keys:
        m = metrics_for_strategy(settings, uid, key, paper_or_live=bm)
        w = weights.get(key)
        if w is None and key == "combined":
            w = (weights.get("standard", 1.0) + weights.get("fibonacci", 1.0)) / 2
        strategies.append(
            {
                "strategy": key,
                "metrics": m,
                "optimizer_weight": w,
            }
        )
    return {"strategies": strategies, "weights": weights}


@app.post("/toggle-strategy")
async def toggle_strategy_route(body: ToggleStrategyNameBody) -> dict[str, Any]:
    raw = body.strategy.strip()
    key_map = {
        "standard": "standard",
        "fibonacci": "fibonacci",
        "hybrid": "hybrid",
        "ai_scanner": "ai_scanner",
        "ai-scanner": "ai_scanner",
        "AI_SCANNER": "ai_scanner",
        "opportunity": "ai_scanner",
    }
    sk = key_map.get(raw) or key_map.get(raw.lower()) or raw.lower()
    async with state.lock:
        if sk not in state.strategies:
            raise HTTPException(
                status_code=400,
                detail="Unknown strategy; use standard, fibonacci, hybrid, or ai_scanner",
            )
        state.strategies[sk] = body.enabled
        _persist_state()
    return await build_public_settings()


@app.post("/users/bootstrap")
def bootstrap_user() -> dict[str, str]:
    """Optional: create default user id for mobile — returns new id to store on device."""
    new_id = str(uuid.uuid4())
    return {"user_id": new_id}
