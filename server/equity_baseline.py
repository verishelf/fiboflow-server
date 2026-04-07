"""Per–broker-mode start-of-day equity for kill switch and daily loss (paper vs live never mixed)."""

from __future__ import annotations

from datetime import date
from typing import Any


def key_attr(mode: str) -> str:
    return "equity_day_key_live" if mode == "live" else "equity_day_key_paper"


def start_attr(mode: str) -> str:
    return "equity_start_of_day_live" if mode == "live" else "equity_start_of_day_paper"


def read_day_start(state: Any, mode: str) -> tuple[str, float | None]:
    return str(getattr(state, key_attr(mode), "") or ""), getattr(state, start_attr(mode), None)


def set_day_start(state: Any, mode: str, dkey: str, equity: float) -> None:
    setattr(state, key_attr(mode), dkey)
    setattr(state, start_attr(mode), float(equity))


def rollover_equity_day(state: Any, equity: float, paper_or_live: str) -> None:
    d = date.today().isoformat()
    ka = key_attr(paper_or_live)
    sa = start_attr(paper_or_live)
    if getattr(state, ka, "") != d:
        setattr(state, ka, d)
        setattr(state, sa, float(equity))


def equity_start_of_day_for_mode(state: Any, paper_or_live: str) -> float | None:
    return getattr(state, start_attr(paper_or_live), None)


def ensure_equity_baseline_attrs(state: Any) -> None:
    for name, default in (
        ("equity_day_key_paper", ""),
        ("equity_day_key_live", ""),
        ("equity_start_of_day_paper", None),
        ("equity_start_of_day_live", None),
    ):
        if not hasattr(state, name):
            setattr(state, name, default)
