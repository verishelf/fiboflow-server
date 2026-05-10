"""Alpaca trading — paper vs live chosen from app state."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from alpaca.trading.client import TradingClient
from alpaca.trading.enums import OrderClass, OrderSide, TimeInForce
from alpaca.trading.requests import (
    GetPortfolioHistoryRequest,
    LimitOrderRequest,
    MarketOrderRequest,
    StopLossRequest,
    TakeProfitRequest,
)

from config import Settings, get_settings
from symbols import is_crypto_symbol


@dataclass
class BrokerClients:
    paper: TradingClient | None
    live: TradingClient | None


def _make_client(key: str, secret: str, paper: bool) -> TradingClient | None:
    if not key or not secret:
        return None
    return TradingClient(key, secret, paper=paper)


def get_brokers(settings: Settings | None = None) -> BrokerClients:
    s = settings or get_settings()
    return BrokerClients(
        paper=_make_client(s.alpaca_paper_key, s.alpaca_paper_secret, paper=True),
        live=_make_client(s.alpaca_live_key, s.alpaca_live_secret, paper=False),
    )


def active_client(brokers: BrokerClients, paper_or_live: str) -> TradingClient | None:
    if paper_or_live == "live":
        return brokers.live or brokers.paper
    return brokers.paper


def _parse_money_field(x: Any) -> float:
    try:
        s = str(x or "").strip().replace(",", "")
        if not s:
            return 0.0
        v = float(s)
        return v if v == v else 0.0
    except (TypeError, ValueError):
        return 0.0


def account_equity_usd(acct: dict[str, Any]) -> float:
    """Equity for gates and sizing when Alpaca's `equity` field is zero/stale but cash/value are funded."""
    eq = _parse_money_field(acct.get("equity"))
    if eq > 1e-9:
        return eq
    pv = _parse_money_field(acct.get("portfolio_value"))
    if pv > 1e-9:
        return pv
    return _parse_money_field(acct.get("cash"))


def _trade_account_to_public_dict(acc: Any, paper_or_live: str) -> dict[str, Any]:
    """Map Alpaca TradeAccount to JSON for /account and web UI (buying-power breakdown)."""
    last_eq = getattr(acc, "last_equity", None)
    out: dict[str, Any] = {
        "equity": str(acc.equity),
        "cash": str(acc.cash),
        "portfolio_value": str(acc.portfolio_value),
        "buying_power": str(acc.buying_power),
        "status": str(acc.status),
        "paper_or_live": paper_or_live,
        "last_equity": str(last_eq) if last_eq is not None else str(acc.equity),
    }
    for key in (
        "regt_buying_power",
        "daytrading_buying_power",
        "non_marginable_buying_power",
        "options_buying_power",
        "multiplier",
    ):
        v = getattr(acc, key, None)
        if v is not None:
            out[key] = str(v)
    canon = account_equity_usd(out)
    if canon > 1e-9 and _parse_money_field(out.get("equity")) <= 1e-9:
        out["equity"] = f"{canon:.2f}"
    return out


def resolve_buying_power_for_sizing(acct: dict[str, Any]) -> float:
    """
    Dollars available for new risk / position sizing.
    Raw buying_power can be near-zero on margin math while cash or non_marginable_buying_power
    still supports spot orders — mirror web client logic.
    """

    def f(x: Any) -> float:
        try:
            v = float(x or 0)
            return v if v == v else 0.0
        except (TypeError, ValueError):
            return 0.0

    cash = f(acct.get("cash"))
    bp = f(acct.get("buying_power"))
    nm = f(acct.get("non_marginable_buying_power"))
    regt = f(acct.get("regt_buying_power"))
    mult = f(acct.get("multiplier")) if acct.get("multiplier") not in (None, "") else 1.0

    if nm > bp + 0.005:
        return nm
    if regt > bp + 0.005 and cash > bp + 0.01:
        return regt
    if mult <= 1 and cash > bp + 0.01:
        return cash
    return bp


def get_account(brokers: BrokerClients, paper_or_live: str) -> dict[str, Any]:
    client = active_client(brokers, paper_or_live)
    if client is None:
        missing = "paper" if paper_or_live == "paper" else "live"
        return {
            "equity": "0",
            "cash": "0",
            "portfolio_value": "0",
            "buying_power": "0",
            "status": "disconnected",
            "paper_or_live": paper_or_live,
            "detail": (
                f"No Alpaca {missing} API keys in server/.env "
                f"(ALPACA_{missing.upper()}_KEY and ALPACA_{missing.upper()}_SECRET)."
            ),
        }
    try:
        acc = client.get_account()
    except Exception as e:
        return {
            "equity": "0",
            "cash": "0",
            "portfolio_value": "0",
            "buying_power": "0",
            "status": "error",
            "paper_or_live": paper_or_live,
            "detail": str(e),
        }
    return _trade_account_to_public_dict(acc, paper_or_live)


def get_portfolio_history(
    brokers: BrokerClients,
    paper_or_live: str,
    period: str = "1M",
    timeframe: str | None = None,
) -> dict[str, Any]:
    """Equity curve from Alpaca (same source as the Alpaca web dashboard chart)."""
    client = active_client(brokers, paper_or_live)
    if client is None:
        missing = "paper" if paper_or_live == "paper" else "live"
        return {
            "status": "disconnected",
            "paper_or_live": paper_or_live,
            "detail": f"No Alpaca {missing} API keys in server/.env",
            "timestamps": [],
            "equity": [],
            "profit_loss": [],
            "profit_loss_pct": [],
        }
    kwargs: dict[str, Any] = {"period": period}
    if period == "1D":
        # Intraday bars ending at now so the chart reflects "today" / latest session, not a stale 1D summary.
        tf_use = timeframe if timeframe and timeframe != "1D" else None
        kwargs["timeframe"] = tf_use or "5Min"
        kwargs["intraday_reporting"] = "continuous"
        kwargs["end"] = datetime.now(timezone.utc)
    elif timeframe:
        kwargs["timeframe"] = timeframe
    req = GetPortfolioHistoryRequest(**kwargs)
    try:
        h = client.get_portfolio_history(req)
    except Exception as e:
        return {
            "status": "error",
            "paper_or_live": paper_or_live,
            "detail": str(e),
            "timestamps": [],
            "equity": [],
            "profit_loss": [],
            "profit_loss_pct": [],
        }

    def _ts_to_iso(t: int) -> str:
        from datetime import datetime, timezone

        tf = float(t)
        if tf > 1e12:
            tf = tf / 1000.0
        elif tf > 1e11:
            tf = tf / 1000.0
        dt = datetime.fromtimestamp(tf, tz=timezone.utc)
        return dt.isoformat()

    ts_iso = [_ts_to_iso(int(x)) for x in h.timestamp]
    pl_pct = h.profit_loss_pct or []
    return {
        "status": "ok",
        "paper_or_live": paper_or_live,
        "period": period,
        "timeframe": h.timeframe,
        "timestamps": ts_iso,
        "equity": [float(x) for x in h.equity],
        "profit_loss": [float(x) for x in h.profit_loss],
        "profit_loss_pct": [float(x) if x is not None else None for x in pl_pct],
    }


def get_positions(brokers: BrokerClients, paper_or_live: str) -> list[dict[str, Any]]:
    client = active_client(brokers, paper_or_live)
    if client is None:
        return []
    out: list[dict[str, Any]] = []
    for p in client.get_all_positions():
        out.append(
            {
                "symbol": p.symbol,
                "qty": str(p.qty),
                "avg_entry_price": str(p.avg_entry_price),
                "market_value": str(p.market_value),
                "unrealized_pl": str(p.unrealized_pl),
            }
        )
    return out


def poll_order_fill(
    brokers: BrokerClients,
    paper_or_live: str,
    order_id: str,
    *,
    timeout_sec: float = 25.0,
    poll_interval_sec: float = 0.35,
) -> dict[str, Any]:
    """Poll Alpaca until the order reaches a terminal status or timeout.

    Used after market submits (e.g. manual trade) so we can persist ``price`` /
    ``qty`` in ``trades`` once ``filled_avg_price`` / ``filled_qty`` are available.
    """
    client = active_client(brokers, paper_or_live)
    if client is None:
        return {"status": "unknown", "filled_avg_price": None, "filled_qty": None}
    oid = str(order_id or "").strip()
    if not oid:
        return {"status": "unknown", "filled_avg_price": None, "filled_qty": None}
    deadline = time.time() + max(1.0, float(timeout_sec))
    last_status = "unknown"
    filled_avg: float | None = None
    filled_qty: float | None = None
    terminal = frozenset({"filled", "canceled", "expired", "rejected", "done_for_day"})
    while time.time() < deadline:
        try:
            cur = client.get_order_by_id(oid)
        except Exception:
            time.sleep(poll_interval_sec)
            continue
        last_status = str(cur.status).lower()
        try:
            fq = getattr(cur, "filled_qty", None)
            if fq is not None and str(fq).strip():
                filled_qty = float(fq)
        except Exception:
            pass
        fap = getattr(cur, "filled_avg_price", None)
        if fap is not None and str(fap).strip():
            try:
                fa = float(fap)
                if fa > 0:
                    filled_avg = fa
            except Exception:
                pass
        if last_status in terminal:
            break
        time.sleep(poll_interval_sec)
    return {
        "status": last_status,
        "filled_avg_price": filled_avg,
        "filled_qty": filled_qty,
    }


def place_market_order(
    brokers: BrokerClients,
    paper_or_live: str,
    symbol: str,
    side: str,
    qty: float,
) -> dict[str, Any]:
    client = active_client(brokers, paper_or_live)
    if client is None:
        raise RuntimeError("Alpaca client not configured for this mode")
    oside = OrderSide.BUY if side.upper() == "BUY" else OrderSide.SELL
    # Crypto orders require GTC; equities typically use DAY.
    tif = TimeInForce.GTC if is_crypto_symbol(symbol) else TimeInForce.DAY
    req = MarketOrderRequest(
        symbol=symbol,
        qty=qty,
        side=oside,
        time_in_force=tif,
    )
    order = client.submit_order(req)
    return {
        "id": str(order.id),
        "symbol": order.symbol,
        "side": str(order.side),
        "qty": str(order.qty),
        "status": str(order.status),
    }


def place_limit_then_market(
    brokers: BrokerClients,
    paper_or_live: str,
    symbol: str,
    side: str,
    qty: float,
    *,
    reference_price: float,
    timeout_sec: float = 30.0,
    limit_offset_bps: float = 5.0,
) -> dict[str, Any]:
    """Submit a marketable limit order; if it doesn't fill in ``timeout_sec`` cancel and fall back to market.

    Why: market orders pay full spread + impact; a limit at ref_price ± a small
    buffer fills cheaper most of the time without leaving us hanging on a
    missed entry. The fallback guarantees we still get filled when the price
    walks away faster than our limit can chase.

    Crypto is rejected — Alpaca crypto execution is taker-only with implicit
    spread and the savings disappear; use ``place_market_order`` for those.
    """
    if is_crypto_symbol(symbol):
        raise ValueError("Limit-first execution is for equities only.")
    client = active_client(brokers, paper_or_live)
    if client is None:
        raise RuntimeError("Alpaca client not configured for this mode")
    if reference_price <= 0:
        return place_market_order(brokers, paper_or_live, symbol, side, qty)
    side_u = side.upper()
    oside = OrderSide.BUY if side_u == "BUY" else OrderSide.SELL
    offset = float(reference_price) * (float(limit_offset_bps) / 10_000.0)
    if side_u == "BUY":
        limit_price = round(reference_price + offset, 4)
    else:
        limit_price = round(max(0.01, reference_price - offset), 4)
    req = LimitOrderRequest(
        symbol=symbol,
        qty=qty,
        side=oside,
        time_in_force=TimeInForce.DAY,
        limit_price=limit_price,
    )
    order = client.submit_order(req)
    order_id = str(order.id)

    deadline = time.time() + max(1.0, float(timeout_sec))
    final_status = str(order.status)
    last_filled_qty = float(getattr(order, "filled_qty", 0) or 0)
    last_filled_avg = (
        float(getattr(order, "filled_avg_price", 0) or 0) if getattr(order, "filled_avg_price", None) else None
    )
    while time.time() < deadline:
        time.sleep(0.5)
        try:
            cur = client.get_order_by_id(order_id)
        except Exception:
            continue
        final_status = str(cur.status).lower()
        last_filled_qty = float(getattr(cur, "filled_qty", 0) or 0)
        if getattr(cur, "filled_avg_price", None):
            last_filled_avg = float(cur.filled_avg_price)
        if final_status in ("filled", "canceled", "expired", "rejected"):
            break

    if final_status == "filled":
        return {
            "id": order_id,
            "symbol": symbol,
            "side": str(oside),
            "qty": str(qty),
            "status": final_status,
            "execution_path": "limit",
            "limit_price": limit_price,
            "filled_avg_price": last_filled_avg,
        }

    # Cancel any remaining open quantity, then market for the unfilled balance.
    try:
        client.cancel_order_by_id(order_id)
    except Exception:
        pass
    remaining = max(0.0, float(qty) - last_filled_qty)
    if remaining <= 0:
        return {
            "id": order_id,
            "symbol": symbol,
            "side": str(oside),
            "qty": str(qty),
            "status": "filled",
            "execution_path": "limit_partial",
            "limit_price": limit_price,
            "filled_avg_price": last_filled_avg,
        }
    market = place_market_order(brokers, paper_or_live, symbol, side, remaining)
    market["execution_path"] = "limit_then_market"
    market["limit_price"] = limit_price
    market["limit_filled_qty"] = last_filled_qty
    return market


def smart_buy(
    brokers: BrokerClients,
    paper_or_live: str,
    symbol: str,
    qty: float,
    *,
    reference_price: float,
    equity: float,
    settings: Settings,
) -> dict[str, Any]:
    """High-level BUY entry: optional notional split + limit-first execution.

    - Crypto bypasses limit-first (Alpaca crypto = taker only) and runs
      straight through ``place_market_order``.
    - For equities, splits the order into ``execution_split_children`` child
      orders when notional exceeds ``execution_split_threshold_pct`` of equity,
      then routes each child through limit-then-market when enabled.

    Returns a single order-shape dict for the first child (back-compat) plus
    aggregate metadata: ``children`` list and ``aggregate_qty`` for callers
    that want full attribution (e.g. slippage logging).
    """
    if qty <= 0:
        raise ValueError("qty must be positive")
    if is_crypto_symbol(symbol):
        order = place_market_order(brokers, paper_or_live, symbol, "BUY", qty)
        order["execution_path"] = order.get("execution_path") or "market"
        order["aggregate_qty"] = qty
        return order

    use_limit = bool(getattr(settings, "execution_limit_first_enabled", True))
    timeout = float(getattr(settings, "execution_limit_timeout_sec", 30.0))
    offset_bps = float(getattr(settings, "execution_limit_offset_bps", 5.0))
    split_on = bool(getattr(settings, "execution_split_enabled", True))
    split_thr = float(getattr(settings, "execution_split_threshold_pct", 0.05))
    split_n = int(getattr(settings, "execution_split_children", 3))
    split_n = max(2, min(5, split_n))

    notional = float(qty) * float(max(reference_price, 0.0))
    children_qtys: list[float]
    if (
        split_on
        and equity > 0
        and notional > equity * split_thr
        and qty >= split_n  # need at least 1 share per child for non-fractional safety
    ):
        # Even slices; remainder pushed onto last child.
        base = qty / split_n
        children_qtys = [round(base, 6) for _ in range(split_n - 1)]
        children_qtys.append(round(qty - sum(children_qtys), 6))
    else:
        children_qtys = [qty]

    submitted: list[dict[str, Any]] = []
    aggregate_qty = 0.0
    for cq in children_qtys:
        if cq <= 0:
            continue
        if use_limit and reference_price > 0:
            res = place_limit_then_market(
                brokers,
                paper_or_live,
                symbol,
                "BUY",
                cq,
                reference_price=reference_price,
                timeout_sec=timeout,
                limit_offset_bps=offset_bps,
            )
        else:
            res = place_market_order(brokers, paper_or_live, symbol, "BUY", cq)
            res["execution_path"] = "market"
        submitted.append(res)
        try:
            aggregate_qty += float(res.get("qty", cq))
        except Exception:
            aggregate_qty += float(cq)

    head = dict(submitted[0]) if submitted else {
        "id": "",
        "symbol": symbol,
        "side": "BUY",
        "qty": str(qty),
        "status": "rejected",
        "execution_path": "noop",
    }
    head["children"] = submitted
    head["aggregate_qty"] = aggregate_qty
    head["children_count"] = len(submitted)
    return head


def place_bracket_market_order(
    brokers: BrokerClients,
    paper_or_live: str,
    symbol: str,
    side: str,
    qty: float,
    *,
    take_profit_limit: float,
    stop_loss_stop: float,
    stop_loss_limit: float | None = None,
) -> dict[str, Any]:
    """
    Bracket: parent market order + take-profit (limit) + stop-loss. US equities only (Alpaca).
    Crypto is rejected — use trailing or flat risk caps for 24/7 symbols.
    """
    if is_crypto_symbol(symbol):
        raise ValueError("Bracket orders are not supported for crypto; use equities (e.g. AAPL, SPY).")
    client = active_client(brokers, paper_or_live)
    if client is None:
        raise RuntimeError("Alpaca client not configured for this mode")
    oside = OrderSide.BUY if side.upper() == "BUY" else OrderSide.SELL
    tp = TakeProfitRequest(limit_price=float(take_profit_limit))
    if stop_loss_limit is not None and float(stop_loss_limit) > 0:
        sl = StopLossRequest(stop_price=float(stop_loss_stop), limit_price=float(stop_loss_limit))
    else:
        sl = StopLossRequest(stop_price=float(stop_loss_stop))
    req = MarketOrderRequest(
        symbol=symbol,
        qty=qty,
        side=oside,
        time_in_force=TimeInForce.DAY,
        order_class=OrderClass.BRACKET,
        take_profit=tp,
        stop_loss=sl,
    )
    order = client.submit_order(req)
    return {
        "id": str(order.id),
        "symbol": order.symbol,
        "side": str(order.side),
        "qty": str(order.qty),
        "status": str(order.status),
        "order_class": "bracket",
    }


def close_position(brokers: BrokerClients, paper_or_live: str, symbol: str) -> dict[str, Any] | None:
    client = active_client(brokers, paper_or_live)
    if client is None:
        return None
    try:
        order = client.close_position(symbol)
        return {
            "id": str(order.id),
            "symbol": order.symbol,
            "side": str(order.side),
            "qty": str(order.qty),
            "status": str(order.status),
        }
    except Exception:
        return None
