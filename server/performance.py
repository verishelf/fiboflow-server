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


# Aligned with scripts/report_strategy_edge.py — used by GET /settings for in-app culling hints.
STRATEGY_EDGE_KEYS = (
    "standard",
    "fibonacci",
    "hybrid",
    "combined",
    "AI_SCANNER",
    "AI_ML_HYBRID",
    "STRATEGY_ENGINE",
)


def strategy_edge_snapshot(
    settings: Settings,
    user_id: str,
    *,
    paper_or_live: str,
) -> dict[str, Any]:
    """Rolling per-strategy PnL stats with ``consider_disabling`` when sample is large enough and PnL < 0."""
    rows_out: list[dict[str, Any]] = []
    for st in STRATEGY_EDGE_KEYS:
        m = metrics_for_strategy(settings, user_id, st, paper_or_live=paper_or_live)
        n = int(m.get("trades_count") or 0)
        total = float(m.get("total_pnl") or 0.0)
        flag = ""
        if n >= 8 and total < 0:
            flag = "consider_disabling"
        elif n < 5:
            flag = "insufficient_sample"
        rows_out.append(
            {
                "strategy": st,
                "trades_count": n,
                "win_rate": round(float(m.get("win_rate") or 0.0), 4),
                "drawdown": round(float(m.get("drawdown") or 0.0), 4),
                "total_pnl": round(total, 4),
                "note": flag,
            }
        )
    consider = [r for r in rows_out if r.get("note") == "consider_disabling"]
    return {
        "paper_or_live": paper_or_live,
        "strategies": rows_out,
        "consider_disabling": consider,
        "doc": "server/docs/oos-strategy-culling.md",
    }


def paper_live_parity_snapshot(
    settings: Settings,
    *,
    ui_paper_or_live: str,
    risk_pct: float,
) -> dict[str, Any]:
    """Static checklist slice for paper vs live parity (see docs/paper-live-parity.md)."""
    from database import _supabase_ready

    feed = (settings.alpaca_stock_feed or "iex").strip().lower()
    assets = settings.scan_assets_list()
    lk = bool(
        str(getattr(settings, "alpaca_live_key", "") or "").strip()
        and str(getattr(settings, "alpaca_live_secret", "") or "").strip()
    )
    notes: list[str] = []
    if feed == "iex":
        notes.append(
            "ALPACA_STOCK_FEED=iex: fine for dev; for production equity automation consider "
            "sip or delayed_sip with a matching Alpaca data subscription."
        )
    rp = float(risk_pct)
    checks: list[dict[str, Any]] = [
        {
            "id": "supabase",
            "label": "Supabase configured (persistent trades & loop history)",
            "pass": _supabase_ready(settings),
        },
        {
            "id": "live_keys_when_live",
            "label": "Live API keys configured when UI is in live mode",
            "pass": ui_paper_or_live != "live" or lk,
        },
        {
            "id": "risk_sane",
            "label": "Runtime risk_pct between 0.5% and 20%",
            "pass": 0.005 <= rp <= 0.20,
        },
    ]
    return {
        "ui_paper_or_live": ui_paper_or_live,
        "risk_pct": round(rp, 4),
        "alpaca_stock_feed": feed,
        "live_keys_configured": lk,
        "scan_assets": assets[:16],
        "scan_asset_count": len(assets),
        "checks": checks,
        "notes": notes,
        "all_checks_pass": all(c["pass"] for c in checks),
        "doc": "server/docs/paper-live-parity.md",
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


def pnl_attribution_by_exit_reason(
    settings: Settings,
    user_id: str,
    paper_or_live: str | None,
    *,
    limit: int = 600,
    since_utc: datetime | None = None,
    until_utc: datetime | None = None,
) -> dict[str, Any]:
    """Aggregate closed (PnL-bearing) trades by structured `exit_reason`.

    Used by the Dashboard PnL-attribution donut so the user can see "trail_stop
    earned $X across N trades, kill_switch saved -$Y, counter_signal contributed
    +$Z" instead of staring at a single blended P&L line.

    Reads `decision_json.exit_reason` first (new schema). Falls back to
    `trade_attribution.normalize_decision` for legacy rows so historical exits
    written before the structured payload landed still group correctly.
    """
    from trade_attribution import EXIT_REASONS, normalize_decision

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

    by_reason: dict[str, dict[str, Any]] = {}
    total_closed = 0
    total_pnl = 0.0
    for t in rows:
        side = str(t.get("side") or "").upper()
        if side != "SELL":
            continue
        pnl = t.get("pnl")
        if pnl is None:
            continue
        try:
            pv = float(pnl)
        except (TypeError, ValueError):
            continue

        dec_raw = t.get("decision_json") or {}
        if not isinstance(dec_raw, dict):
            dec_raw = {}
        dec = normalize_decision(dec_raw)
        reason = str(dec.get("exit_reason") or "").strip()
        if reason not in EXIT_REASONS:
            reason = "unknown"

        bucket = by_reason.setdefault(
            reason,
            {"reason": reason, "trades": 0, "wins": 0, "losses": 0, "pnl_sum": 0.0},
        )
        bucket["trades"] += 1
        bucket["pnl_sum"] += pv
        if pv > 0:
            bucket["wins"] += 1
        elif pv < 0:
            bucket["losses"] += 1
        total_closed += 1
        total_pnl += pv

    items = [
        {
            "reason": v["reason"],
            "trades": int(v["trades"]),
            "wins": int(v["wins"]),
            "losses": int(v["losses"]),
            "pnl_sum": round(float(v["pnl_sum"]), 2),
            "pnl_share": (
                round(float(v["pnl_sum"]) / total_pnl, 4)
                if abs(total_pnl) > 1e-9
                else 0.0
            ),
            "win_rate": (
                round(int(v["wins"]) / int(v["trades"]), 4) if v["trades"] else 0.0
            ),
        }
        for v in by_reason.values()
    ]
    items.sort(key=lambda x: -abs(x["pnl_sum"]))
    return {
        "total_closed_trades": total_closed,
        "total_pnl": round(total_pnl, 2),
        "by_exit_reason": items,
    }


def slippage_summary(
    settings: Settings,
    user_id: str,
    paper_or_live: str | None,
    *,
    days: int = 7,
    limit: int = 800,
) -> dict[str, Any]:
    """Realized fill quality versus the decision-time reference price.

    Slippage (bps) per trade = (fill_price - reference_price) / reference_price * 10000,
    sign-flipped for SELLs so positive bps always means "we paid the spread".
    Reference price = ``trade.price`` (snapshotted at decision time); fill price
    comes from ``decision_json.fill_price`` written by ``broker.smart_buy``.
    Trades without both fields are skipped instead of polluting the average.
    Buckets the result by ``execution_path`` so the limit-first lift is visible.
    """
    from datetime import timedelta, timezone

    fetch_cap = max(50, min(2000, limit))
    since_utc = datetime.now(timezone.utc) - timedelta(days=max(1, int(days)))
    rows = fetch_trades(
        settings,
        user_id,
        None,
        paper_or_live,
        limit=fetch_cap,
        since_utc=since_utc,
    )

    by_path: dict[str, dict[str, float]] = {}
    bps_all: list[float] = []
    matched = 0
    for t in rows:
        side = str(t.get("side") or "").upper()
        ref = t.get("price")
        dec_raw = t.get("decision_json") or {}
        if not isinstance(dec_raw, dict):
            continue
        fill = dec_raw.get("fill_price")
        path = str(dec_raw.get("execution_path") or "market")
        if ref is None or fill is None:
            continue
        try:
            ref_v = float(ref)
            fill_v = float(fill)
        except (TypeError, ValueError):
            continue
        if ref_v <= 0:
            continue
        raw_bps = (fill_v - ref_v) / ref_v * 10_000.0
        bps = raw_bps if side == "BUY" else -raw_bps
        bps_all.append(bps)
        bucket = by_path.setdefault(path, {"n": 0.0, "sum_bps": 0.0})
        bucket["n"] += 1.0
        bucket["sum_bps"] += bps
        matched += 1

    avg_bps = float(np.mean(bps_all)) if bps_all else 0.0
    median_bps = float(np.median(bps_all)) if bps_all else 0.0
    items = [
        {
            "execution_path": p,
            "trades": int(v["n"]),
            "avg_slippage_bps": round(v["sum_bps"] / v["n"], 3) if v["n"] else 0.0,
        }
        for p, v in sorted(by_path.items(), key=lambda x: -x[1]["n"])
    ]
    return {
        "window_days": int(days),
        "trades_with_fill": matched,
        "avg_slippage_bps": round(avg_bps, 3),
        "median_slippage_bps": round(median_bps, 3),
        "by_execution_path": items,
    }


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


def paper_scale_readiness(settings: Settings, user_id: str) -> dict[str, Any]:
    """
    Combined paper PnL rows (all strategies) vs LIVE_SCALE_* env thresholds.
    Advisory only for UI / discipline — does not enforce routing or sizing.
    """
    cfg = get_settings()
    cap = max(50, min(2000, int(cfg.live_scale_lookback_trades)))
    rows = fetch_trades(
        settings,
        user_id,
        strategy=None,
        paper_or_live="paper",
        limit=cap,
    )
    pnls_nf: list[float] = []
    for t in rows:
        p = t.get("pnl")
        if p is None:
            continue
        try:
            pnls_nf.append(float(p))
        except (TypeError, ValueError):
            continue

    n = len(pnls_nf)
    if n == 0:
        metrics = {"win_rate": 0.0, "drawdown": 0.0, "total_pnl": 0.0, "trades_count": 0}
    else:
        wins = sum(1 for x in pnls_nf if x > 0)
        win_rate = wins / n
        total_pnl = float(sum(pnls_nf))
        chron = list(reversed(pnls_nf))
        equity_curve = np.cumsum(np.array(chron, dtype=float))
        peak = np.maximum.accumulate(equity_curve)
        dd = (
            float(np.max((peak - equity_curve) / np.where(peak == 0, 1.0, peak)))
            if len(equity_curve)
            else 0.0
        )
        metrics = {
            "win_rate": win_rate,
            "drawdown": dd,
            "total_pnl": total_pnl,
            "trades_count": n,
        }

    min_n = int(cfg.live_scale_min_paper_trades)
    min_wr = float(cfg.live_scale_min_win_rate)
    max_dd = float(cfg.live_scale_max_rolling_drawdown)

    checks = [
        {
            "id": "min_trades",
            "label": f"At least {min_n} paper outcomes in last {cap} rows",
            "pass": n >= min_n,
            "value": n,
        },
        {
            "id": "min_win_rate",
            "label": f"Win rate ≥ {min_wr:.0%} (same window)",
            "pass": n > 0 and metrics["win_rate"] >= min_wr,
            "value": metrics["win_rate"],
        },
        {
            "id": "max_drawdown",
            "label": f"Rolling drawdown ≤ {max_dd:.0%}",
            "pass": n > 0 and metrics["drawdown"] <= max_dd,
            "value": metrics["drawdown"],
        },
    ]
    all_pass = all(c["pass"] for c in checks)
    return {
        "advisory": True,
        "lookback_cap": cap,
        "metrics": metrics,
        "thresholds": {
            "min_paper_trades": min_n,
            "min_win_rate": min_wr,
            "max_rolling_drawdown": max_dd,
        },
        "checks": checks,
        "all_checks_pass": all_pass,
        "doc": "server/docs/live-scale-rules.md",
    }
