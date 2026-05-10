"""Dynamic risk between 0.5% and 20% from win rate and drawdown."""

from __future__ import annotations


def adjusted_risk_pct(base: float, win_rate: float | None, max_drawdown: float | None) -> float:
    """
    base: user-selected risk anchor (e.g. 0.01)
    win_rate: 0..1
    max_drawdown: 0..1 positive fraction (e.g. 0.05 = 5%)
    """
    r = base
    if win_rate is not None:
        if win_rate >= 0.62:
            r *= 1.15
        elif win_rate <= 0.45:
            r *= 0.75
    if max_drawdown is not None and max_drawdown > 0.04:
        r *= 0.8
    if max_drawdown is not None and max_drawdown > 0.08:
        r *= 0.7
    return max(0.005, min(0.20, r))


def equity_for_position_sizing(equity: float, buying_power: float | None) -> float:
    """
    Alpaca equity can exceed same-day buying power (margin, unsettled funds).
    Size new BUYs off min(equity, buying_power) when BP is known.
    """
    try:
        bp = float(buying_power) if buying_power is not None else 0.0
    except (TypeError, ValueError):
        bp = 0.0
    if bp > 0:
        return min(float(equity), bp)
    return float(equity)


# ATR-based stop distance: clamp atr_pct to a sane range so calm names don't
# get oversized (atr=0.001 → 1200-share orders) and storms don't undersize
# (atr=0.20 → 0 shares). Bounds match Track B in the FiboFlow speed-and-profit
# plan: floor 0.4% / ceiling 4%.
ATR_STOP_FLOOR = 0.004
ATR_STOP_CEIL = 0.04


def shares_for_risk(
    equity: float,
    risk_pct: float,
    price: float,
    stop_pct: float = 0.012,
    atr_pct: float | None = None,
) -> float:
    """Position size: risk dollars / (price * stop distance).

    When `atr_pct` (decimal, e.g. 0.018 for 1.8%) is supplied the stop distance
    becomes max(stop_pct, clamp(atr_pct, [0.4%, 4%])). This way a high-volatility
    name like BTC sizes down (wider stop -> fewer shares) and a calm large-cap
    sizes up gracefully without ever exceeding the risk budget per trade.
    """
    if price <= 0 or equity <= 0 or stop_pct <= 0:
        return 0.0
    eff_stop = float(stop_pct)
    if atr_pct is not None:
        try:
            ap = float(atr_pct)
        except (TypeError, ValueError):
            ap = 0.0
        if ap > 0:
            ap = max(ATR_STOP_FLOOR, min(ATR_STOP_CEIL, ap))
            eff_stop = max(eff_stop, ap)
    risk_dollars = equity * risk_pct
    per_share = price * eff_stop
    if per_share <= 0:
        return 0.0
    q = risk_dollars / per_share
    return max(0.0, float(q))


def clamp_buy_qty_for_equity(
    qty: float,
    price: float,
    *,
    equity: float,
    existing_notional_for_symbol: float,
    max_asset_pct: float,
    max_equity_spend_frac: float = 0.92,
    min_notional_usd: float = 1.0,
    buying_power_cap: float | None = None,
) -> float:
    """
    Cap BUY qty so we do not exceed per-symbol exposure or most of equity, and (when possible)
    notional is at least min_notional_usd (Alpaca fractional minimum ~$1).

    Without this, shares_for_risk often targets notional far above max_asset_exposure_pct;
    the execution layer then skips every BUY with concentration — common on ~$25 accounts.
    """
    from math import floor

    if price <= 0 or equity <= 0:
        return 0.0
    q0 = max(0.0, float(qty))
    if q0 <= 0:
        return 0.0
    spend_cap = max(0.0, float(equity) * max(0.0, min(1.0, float(max_equity_spend_frac))))
    if buying_power_cap is not None:
        try:
            bp = float(buying_power_cap)
        except (TypeError, ValueError):
            bp = 0.0
        if bp > 0:
            spend_cap = min(spend_cap, bp)
    cap_pct = max(0.0, min(1.0, float(max_asset_pct)))
    room = max(
        0.0,
        float(equity) * cap_pct - max(0.0, float(existing_notional_for_symbol)),
    )
    max_notional = min(spend_cap, room)
    if max_notional <= 0:
        return 0.0
    # Do not bail when max_notional < min_order (e.g. $0.80 deployable): still size to max_notional
    # and let Alpaca accept or reject; previously we returned 0 and blocked all small-BP cases.
    q_eff = min(q0, max_notional / price)
    n = q_eff * price
    mn = float(min_notional_usd) if min_notional_usd and min_notional_usd > 0 else 0.0
    if mn > 0 and n + 1e-9 < mn:
        need_q = mn / price
        if need_q * price <= max_notional + 1e-9:
            q_eff = need_q
        else:
            q_eff = max_notional / price
    q_out = max(0.0, floor(q_eff * 1_000_000) / 1_000_000)
    # Micro qty (e.g. BTC): 6-decimal floor can wipe real notional; use finer precision as fallback.
    if q_out <= 0 and q_eff > 0 and max_notional > 1e-6:
        q_cap = max_notional / price
        for prec in (8, 6):
            m = 10**prec
            q_try = max(0.0, floor(min(q_eff, q_cap) * m) / m)
            if q_try > 0:
                q_out = q_try
                break
        if q_out <= 0:
            q_out = float(f"{min(q_eff, q_cap):.8f}")
    return max(0.0, q_out)
