"""PennyStockMode: restrict trading universe to the daily Alpaca penny watchlist."""

from __future__ import annotations

from penny_scanner import load_watchsymbol_strings
from symbols import normalize_symbol

STRATEGY_ID = "penny_stock"


class PennyStockMode:
    """Server-side filter used by AI execution and asset resolution."""

    @staticmethod
    def symbols_allowlist() -> set[str]:
        return {normalize_symbol(s) for s in load_watchsymbol_strings() if s}

    @staticmethod
    def filter_symbols(symbols: list[str]) -> list[str]:
        allow = PennyStockMode.symbols_allowlist()
        if not allow:
            return []
        out: list[str] = []
        seen: set[str] = set()
        for raw in symbols:
            ns = normalize_symbol(str(raw).strip())
            if not ns or ns not in allow or ns in seen:
                continue
            seen.add(ns)
            out.append(ns)
        return out

    @staticmethod
    def is_allowed(symbol: str) -> bool:
        allow = PennyStockMode.symbols_allowlist()
        if not allow:
            return False
        return normalize_symbol(symbol) in allow
