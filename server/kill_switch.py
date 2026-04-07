"""Halt trading on large daily drawdown or consecutive losing closes."""

from __future__ import annotations

def consecutive_losses_from_trades(rows: list[dict], max_lookback: int = 20) -> int:
    streak = 0
    for t in rows[:max_lookback]:
        side = str(t.get("side") or "").upper()
        if side != "SELL":
            continue
        pnl = t.get("pnl")
        if pnl is None:
            continue
        try:
            v = float(pnl)
        except (TypeError, ValueError):
            continue
        if v < 0:
            streak += 1
        else:
            break
    return streak


def check_kill_switch(
    *,
    equity_baseline: float | None,
    equity_now: float,
    consecutive_losses: int,
    max_daily_dd: float = 0.25,
    max_loss_streak: int = 5,
    skip_daily_dd_under_usd: float | None = None,
) -> tuple[bool, str]:
    """
    If skip_daily_dd_under_usd > 0: do not apply the daily % drawdown halt when
    max(current equity, start-of-day equity) is at or below that USD level (micro accounts).
    """
    apply_daily_dd = True
    if skip_daily_dd_under_usd is not None and skip_daily_dd_under_usd > 0:
        bl = float(equity_baseline or 0.0)
        peak_ref = max(float(equity_now), bl)
        if peak_ref <= skip_daily_dd_under_usd:
            apply_daily_dd = False
    if apply_daily_dd and equity_baseline is not None and equity_baseline > 0:
        dd = (equity_now - equity_baseline) / equity_baseline
        if dd <= -max_daily_dd:
            return True, f"daily_dd {dd:.1%} (limit −{max_daily_dd:.0%} vs start-of-day ${equity_baseline:,.2f})"
    if consecutive_losses >= max_loss_streak:
        return True, f"loss_streak>={max_loss_streak}"
    return False, ""
