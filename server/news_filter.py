"""Block trading around scheduled high-impact windows (UTC). Extend with calendar API."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable


# (month, day, hour_start_utc, hour_end_utc) — inclusive start, exclusive end in hour
_ANNUAL_BLOCKS: list[tuple[int, int, int, int]] = [
    # Example placeholders — replace with real CPI/FOMC dates
]

# Optional hour ranges (UTC) applied every day when non-empty — e.g. [(18, 21)]
_INTRADAY_HOUR_BLOCKS: list[tuple[int, int]] = []


def is_news_blocked(now: datetime | None = None) -> bool:
    dt = now or datetime.now(timezone.utc)
    for m, d, hs, he in _ANNUAL_BLOCKS:
        if dt.month == m and dt.day == d and hs <= dt.hour < he:
            return True
    for hs, he in _INTRADAY_HOUR_BLOCKS:
        if hs <= dt.hour < he:
            return True
    return False


def set_annual_blocks(blocks: Iterable[tuple[int, int, int, int]]) -> None:
    global _ANNUAL_BLOCKS
    _ANNUAL_BLOCKS = list(blocks)
