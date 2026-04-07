"""
Self-improving strategy layer built on existing Fiboflow ML (XGB/LSTM).

Adds: execution confidence (0–1), no-trade gates, optional move regression,
epsilon-greedy rank exploration, extended features, simple backtests, analytics.

Does not replace `ml_model` / `ml_scanner` — it finalizes ranked rows after them.
"""

from qengine.pipeline import finalize_scan_rows

__all__ = ["finalize_scan_rows"]
