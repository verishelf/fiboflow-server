"""Per-strategy metrics from recent closed trades."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import numpy as np

from config import Settings, get_settings
from database import fetch_trades


def _compute_from_trades(rows: list[dict[str, Any]]) -> dict[str, Any]:
    pnls: list[float] = []
    for t in rows:
        p = t.get("pnl")
        if p is not None:
            pnls.append(float(p))
    last_n = pnls[:20] if len(pnls) > 20 else pnls
    if not last_n:
        return {"win_rate": 0.0, "drawdown": 0.0, "total_pnl": 0.0, "trades_count": 0}

    wins = sum(1 for x in last_n if x > 0)
    win_rate = wins / len(last_n)
    total_pnl = float(sum(last_n))

    equity_curve = np.cumsum(np.array(last_n[::-1]))
    peak = np.maximum.accumulate(equity_curve)
    dd = float(np.max((peak - equity_curve) / np.where(peak == 0, 1.0, peak))) if len(equity_curve) else 0.0

    return {
        "win_rate": win_rate,
        "drawdown": dd,
        "total_pnl": total_pnl,
        "trades_count": len(last_n),
    }


def metrics_for_strategy(
    settings: Settings,
    user_id: str,
    strategy: str,
    paper_or_live: str | None = None,
) -> dict[str, Any]:
    """
    Rolling metrics from trade rows. When ``paper_or_live`` is ``\"paper\"`` or ``\"live\"``,
    only that venue is included so live stats are never mixed with paper.
    """
    rows = fetch_trades(
        settings,
        user_id,
        strategy=strategy,
        paper_or_live=paper_or_live,
        limit=80,
    )
    m = _compute_from_trades(rows)
    m["strategy"] = strategy
    return m


def detailed_strategy_analytics(
    settings: Settings,
    user_id: str,
    paper_or_live: str | None,
    *,
    limit: int = 600,
    since_utc: datetime | None = None,
    until_utc: datetime | None = None,
) -> list[dict[str, Any]]:
    """
    Per-strategy stats from trade history: win/loss counts, averages, profit factor, optional regime buckets.
    Optional UTC window filters trades by created_at (inclusive bounds).
    """
    fetch_cap = max(50, min(2000, limit))
    if since_utc is not None or until_utc is not None:
        fetch_cap = min(2000, max(fetch_cap, 800))
    rows = fetch_trades(
        settings,
        user_id,
        None,
        paper_or_live,
        limit=fetch_cap,
        since_utc=since_utc,
        until_utc=until_utc,
    )
    by_strat: dict[str, list[dict[str, Any]]] = {}
    for t in rows:
        st = str(t.get("strategy") or "unknown")
        by_strat.setdefault(st, []).append(t)

    out: list[dict[str, Any]] = []
    for strat, trs in by_strat.items():
        pnls: list[float] = []
        for t in trs:
            p = t.get("pnl")
            if p is None:
                continue
            try:
                pnls.append(float(p))
            except (TypeError, ValueError):
                continue
        wins = [x for x in pnls if x > 0]
        losses = [x for x in pnls if x < 0]
        n = len(pnls)
        win_rate = len(wins) / n if n else 0.0
        total = float(sum(pnls))
        avg_pnl = total / n if n else 0.0
        avg_win = float(sum(wins) / len(wins)) if wins else None
        avg_loss = float(sum(losses) / len(losses)) if losses else None
        gross_profit = float(sum(wins))
        gross_loss = float(abs(sum(losses)))
        pf: float | None
        if gross_loss > 1e-9:
            pf = gross_profit / gross_loss
        elif gross_profit > 0:
            pf = None
        else:
            pf = None

        regime_map: dict[str, dict[str, float]] = {}
        for t in trs:
            reg = str(t.get("regime") or "").strip() or "—"
            p = t.get("pnl")
            try:
                pv = float(p) if p is not None else None
            except (TypeError, ValueError):
                pv = None
            bucket = regime_map.setdefault(reg, {"count": 0, "pnl_sum": 0.0})
            bucket["count"] += 1
            if pv is not None:
                bucket["pnl_sum"] += pv
        by_regime = [
            {"regime": k, "trades": int(v["count"]), "pnl_sum": round(v["pnl_sum"], 2)}
            for k, v in sorted(regime_map.items(), key=lambda x: -x[1]["count"])
        ][:10]

        out.append(
            {
                "strategy": strat,
                "sample_trades": len(trs),
                "trades_with_pnl": n,
                "wins": len(wins),
                "losses": len(losses),
                "win_rate": round(win_rate, 4),
                "total_pnl": round(total, 2),
                "avg_pnl_per_trade": round(avg_pnl, 4),
                "avg_win": round(avg_win, 4) if avg_win is not None else None,
                "avg_loss": round(avg_loss, 4) if avg_loss is not None else None,
                "profit_factor": round(pf, 3) if pf is not None else None,
                "by_regime": by_regime,
            }
        )

    out.sort(key=lambda x: int(x["sample_trades"]), reverse=True)
    return out


def aggregate_paper_eligibility(
    settings: Settings,
    user_id: str,
    strategies: list[str],
) -> tuple[bool, dict[str, Any]]:
    """True if every listed strategy meets live threshold on paper history."""
    cfg = get_settings()
    details: dict[str, Any] = {}
    ok_all = True
    for st in strategies:
        rows = fetch_trades(settings, user_id, strategy=st, paper_or_live="paper", limit=80)
        m = _compute_from_trades(rows)
        wr_ok = m["win_rate"] >= cfg.min_win_rate_live
        dd_ok = m["drawdown"] <= cfg.max_drawdown_live
        eligible = wr_ok and dd_ok and m["trades_count"] >= 5
        details[st] = {**m, "wr_ok": wr_ok, "dd_ok": dd_ok, "eligible": eligible}
        if not eligible:
            ok_all = False
    return ok_all, details
