"""Alpaca trading — paper vs live chosen from app state."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from alpaca.trading.client import TradingClient
from alpaca.trading.enums import OrderClass, OrderSide, TimeInForce
from alpaca.trading.requests import (
    GetPortfolioHistoryRequest,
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
