"""Trailing stop state — breakeven after 1R, trail below peak by ATR multiple."""

from __future__ import annotations

from dataclasses import dataclass, field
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
        )


def init_trail(symbol: str, entry: float, qty: float, atr: float, stop_atr_mult: float = 1.5) -> TrailState:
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
