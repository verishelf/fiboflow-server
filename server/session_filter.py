"""Rough FX-style session buckets in UTC (crypto trades 24/7 — hints only)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

Session = Literal["ASIA", "LONDON", "NY", "OFF"]


def current_session_utc(now: datetime | None = None) -> Session:
    dt = now or datetime.now(timezone.utc)
    h = dt.hour
    if 23 <= h or h < 7:
        return "ASIA"
    if 7 <= h < 12:
        return "LONDON"
    if 12 <= h < 20:
        return "NY"
    return "OFF"


def session_prefers_breakout(session: Session) -> bool:
    return session == "NY"


def session_prefers_range(session: Session) -> bool:
    return session == "ASIA"
