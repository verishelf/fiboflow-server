"""Trailing stop state — breakeven after 1R, trail below peak by ATR multiple."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any


@dataclass
class TrailState:
    symbol: str
    entry_price: float
    qty: float
    peak_price: float
    stop_price: float
    breakeven_done: bool = False
    one_r_distance: float = 0.0
    atr: float = 0.0
    # Unix epoch seconds when the trail was created (BUY fill time). 0 = unknown
    # (legacy persisted state created before this field existed); time-based exits
    # are skipped in that case to avoid retroactively flushing healthy positions.
    entry_ts: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "entry_price": self.entry_price,
            "qty": self.qty,
            "peak_price": self.peak_price,
            "stop_price": self.stop_price,
            "breakeven_done": self.breakeven_done,
            "one_r_distance": self.one_r_distance,
            "atr": self.atr,
            "entry_ts": self.entry_ts,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "TrailState":
        return cls(
            symbol=str(d["symbol"]),
            entry_price=float(d["entry_price"]),
            qty=float(d["qty"]),
            peak_price=float(d["peak_price"]),
            stop_price=float(d["stop_price"]),
            breakeven_done=bool(d.get("breakeven_done", False)),
            one_r_distance=float(d.get("one_r_distance", 0)),
            atr=float(d.get("atr", 0)),
            entry_ts=float(d.get("entry_ts", 0) or 0),
        )


def init_trail(
    symbol: str,
    entry: float,
    qty: float,
    atr: float,
    stop_atr_mult: float = 1.5,
    entry_ts: float | None = None,
) -> TrailState:
    one_r = max(entry * 0.012, atr * stop_atr_mult)
    initial_stop = entry - one_r
    return TrailState(
        symbol=symbol,
        entry_price=entry,
        qty=qty,
        peak_price=entry,
        stop_price=initial_stop,
        breakeven_done=False,
        one_r_distance=one_r,
        atr=atr,
        entry_ts=float(entry_ts if entry_ts is not None else time.time()),
    )


def update_trail(state: TrailState, last_price: float, trail_atr_mult: float = 1.0) -> TrailState:
    if last_price > state.peak_price:
        state.peak_price = last_price
    if not state.breakeven_done and last_price >= state.entry_price + state.one_r_distance:
        state.breakeven_done = True
        state.stop_price = max(state.stop_price, state.entry_price)
    trail_line = state.peak_price - trail_atr_mult * max(state.atr, state.entry_price * 0.005)
    state.stop_price = max(state.stop_price, trail_line)
    return state


def should_exit_long(last_price: float, state: TrailState) -> bool:
    return last_price <= state.stop_price


def hold_time_exceeded(state: TrailState, now_ts: float, max_hold_sec: float) -> bool:
    """Time-based stop: flush a stale position even if price hasn't tripped the trail.

    Returns False when `max_hold_sec` is non-positive or when the trail has no
    entry timestamp (`entry_ts == 0`, i.e. legacy persisted state) — never time-stop
    a position we don't know the entry time of.
    """
    if max_hold_sec is None or max_hold_sec <= 0:
        return False
    if state.entry_ts <= 0:
        return False
    return (now_ts - state.entry_ts) >= max_hold_sec
