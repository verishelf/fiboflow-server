"""Lightweight ML drift monitor.

Tracks live ``prob_up`` predictions vs. realized forward-bar outcomes and
auto-disables the model in the live blend when either of two conditions trips:

  1. Rolling Brier score exceeds ``ml_drift_max_brier`` (default 0.27).
  2. Two-sample Kolmogorov-Smirnov statistic between the live prob_up
     distribution and the baseline (saved by ``backfill_ml_labels.py``)
     exceeds ``ml_drift_max_ks`` (default 0.25).

State is held in process plus persisted to ``ml_drift_state.json`` next to the
XGBoost artifacts so a restart doesn't reset the rolling window. We never raise
on errors here — drift detection that crashes the trading loop is worse than
running blind, so failure modes are silent.

Wiring in ``ml_scanner.compute_hybrid_rows``:

    monitor = get_drift_monitor(settings)
    monitor.observe_bar(sym, ts, close)         # before scoring
    if monitor.is_drifting():
        ai_w = 1.0  # zero-out ML
    ...
    monitor.record_prediction(sym, ts, prob_up, close)  # after scoring
"""

from __future__ import annotations

import json
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import numpy as np

from config import Settings
from ml_model import xgb_model_path


@dataclass
class _Pending:
    sym: str
    ts: float
    prob_up: float
    close_at_score: float


class MLDriftMonitor:
    """Single global instance shared across loop iterations."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.window = int(getattr(settings, "ml_drift_window", 200) or 200)
        self.horizon_sec = float(
            getattr(settings, "ml_drift_horizon_sec", 5 * 60 * 3) or 900.0
        )  # 3x 5m bars
        self.max_brier = float(getattr(settings, "ml_drift_max_brier", 0.27) or 0.27)
        self.max_ks = float(getattr(settings, "ml_drift_max_ks", 0.25) or 0.25)
        self.warmup = max(40, int(getattr(settings, "ml_drift_min_samples", 60) or 60))

        self._lock = threading.Lock()
        self._pending: dict[tuple[str, float], _Pending] = {}
        self._latest_close: dict[str, tuple[float, float]] = {}
        self._brier_pairs: deque[tuple[float, int]] = deque(maxlen=self.window)
        self._prob_recent: deque[float] = deque(maxlen=self.window)
        self._drift_active: bool = False
        self._last_reason: str | None = None
        self._last_eval_ts: float = 0.0
        self._state_path = xgb_model_path(settings).parent / "ml_drift_state.json"
        self._baseline = self._load_baseline()
        self._load_state()

    # ------------------------------------------------------------------ I/O
    def _load_baseline(self) -> np.ndarray | None:
        try:
            p = xgb_model_path(self.settings).parent / "label_backfill.json"
            if not p.is_file():
                return None
            data = json.loads(p.read_text(encoding="utf-8"))
            p_up = data.get("p_up_pooled")
            if p_up is None:
                return None
            n = max(200, int(data.get("n_pooled") or 0))
            n = min(n, 5000)
            sample = np.random.RandomState(42).binomial(1, float(p_up), size=n).astype(float)
            return sample
        except Exception:
            return None

    def _load_state(self) -> None:
        try:
            if not self._state_path.is_file():
                return
            data = json.loads(self._state_path.read_text(encoding="utf-8"))
            for p in data.get("brier_pairs", []):
                if isinstance(p, (list, tuple)) and len(p) == 2:
                    self._brier_pairs.append((float(p[0]), int(p[1])))
            for v in data.get("prob_recent", []):
                self._prob_recent.append(float(v))
            self._drift_active = bool(data.get("drift_active", False))
            self._last_reason = data.get("last_reason")
        except Exception:
            pass

    def _persist_state(self) -> None:
        try:
            self._state_path.parent.mkdir(parents=True, exist_ok=True)
            self._state_path.write_text(
                json.dumps(
                    {
                        "saved_at": time.time(),
                        "brier_pairs": list(self._brier_pairs),
                        "prob_recent": list(self._prob_recent),
                        "drift_active": self._drift_active,
                        "last_reason": self._last_reason,
                    }
                ),
                encoding="utf-8",
            )
        except Exception:
            pass

    # -------------------------------------------------------------- ingest
    def observe_bar(self, sym: str, ts: float, close: float) -> None:
        if sym is None or not np.isfinite(close):
            return
        with self._lock:
            self._latest_close[sym] = (float(ts), float(close))
            self._resolve_due_locked(now_ts=float(ts))

    def record_prediction(self, sym: str, ts: float, prob_up: float, close_now: float) -> None:
        if not np.isfinite(prob_up):
            return
        prob_up = float(max(0.0, min(1.0, prob_up)))
        with self._lock:
            self._prob_recent.append(prob_up)
            self._pending[(sym, float(ts))] = _Pending(
                sym=sym, ts=float(ts), prob_up=prob_up, close_at_score=float(close_now)
            )
            self._resolve_due_locked(now_ts=float(ts))
            self._evaluate_locked()
            self._persist_state()

    # ---------------------------------------------------- internal helpers
    def _resolve_due_locked(self, now_ts: float) -> None:
        if not self._pending:
            return
        due_keys: list[tuple[str, float]] = []
        for key, p in list(self._pending.items()):
            if now_ts - p.ts < self.horizon_sec:
                continue
            latest = self._latest_close.get(p.sym)
            if not latest:
                continue
            latest_ts, latest_close = latest
            if latest_ts < p.ts + self.horizon_sec:
                continue
            y = 1 if latest_close > p.close_at_score else 0
            self._brier_pairs.append((p.prob_up, y))
            due_keys.append(key)
        for k in due_keys:
            self._pending.pop(k, None)

    def _evaluate_locked(self) -> bool:
        now = time.time()
        if now - self._last_eval_ts < 5.0:
            return self._drift_active
        self._last_eval_ts = now
        n_pairs = len(self._brier_pairs)
        if n_pairs < self.warmup:
            self._drift_active = False
            self._last_reason = None
            return False
        ps = np.fromiter((p for p, _ in self._brier_pairs), dtype=float, count=n_pairs)
        ys = np.fromiter((y for _, y in self._brier_pairs), dtype=float, count=n_pairs)
        brier = float(np.mean((ps - ys) ** 2))

        ks_stat = 0.0
        if self._baseline is not None and len(self._prob_recent) >= self.warmup:
            recent = np.fromiter(self._prob_recent, dtype=float, count=len(self._prob_recent))
            ks_stat = _two_sample_ks(recent, self._baseline)

        drift = False
        reason: str | None = None
        if brier > self.max_brier:
            drift = True
            reason = f"brier_{brier:.3f}>{self.max_brier:.3f}"
        elif ks_stat > self.max_ks:
            drift = True
            reason = f"ks_{ks_stat:.3f}>{self.max_ks:.3f}"
        self._drift_active = drift
        self._last_reason = reason
        return drift

    # --------------------------------------------------------- public API
    def is_drifting(self) -> bool:
        with self._lock:
            self._evaluate_locked()
            return self._drift_active

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            n_pairs = len(self._brier_pairs)
            ps = np.fromiter((p for p, _ in self._brier_pairs), dtype=float, count=n_pairs)
            ys = np.fromiter((y for _, y in self._brier_pairs), dtype=float, count=n_pairs)
            brier = float(np.mean((ps - ys) ** 2)) if n_pairs else None
            ks_stat = 0.0
            if self._baseline is not None and len(self._prob_recent) >= self.warmup:
                recent = np.fromiter(
                    self._prob_recent, dtype=float, count=len(self._prob_recent)
                )
                ks_stat = _two_sample_ks(recent, self._baseline)
            return {
                "n_pairs": n_pairs,
                "n_recent": len(self._prob_recent),
                "brier": brier,
                "ks": float(ks_stat),
                "max_brier": self.max_brier,
                "max_ks": self.max_ks,
                "warmup": self.warmup,
                "drift_active": bool(self._drift_active),
                "last_reason": self._last_reason,
                "baseline_loaded": self._baseline is not None,
            }


_singleton_lock = threading.Lock()
_singleton: MLDriftMonitor | None = None


def get_drift_monitor(settings: Settings) -> MLDriftMonitor:
    global _singleton
    with _singleton_lock:
        if _singleton is None:
            _singleton = MLDriftMonitor(settings)
        return _singleton


def reset_drift_monitor() -> None:
    """Clear the singleton (used after a model retrain so the new model gets a clean slate)."""
    global _singleton
    with _singleton_lock:
        _singleton = None


def _two_sample_ks(a: Iterable[float], b: Iterable[float]) -> float:
    """Return the Kolmogorov-Smirnov D statistic without scipy."""
    a_arr = np.sort(np.asarray(list(a), dtype=float))
    b_arr = np.sort(np.asarray(list(b), dtype=float))
    if a_arr.size == 0 or b_arr.size == 0:
        return 0.0
    pooled = np.concatenate([a_arr, b_arr])
    cdf_a = np.searchsorted(a_arr, pooled, side="right") / a_arr.size
    cdf_b = np.searchsorted(b_arr, pooled, side="right") / b_arr.size
    return float(np.max(np.abs(cdf_a - cdf_b)))


def effective_ai_weight(settings: Settings, base_weight: float) -> tuple[float, dict[str, Any]]:
    """Return (weight, snapshot). When drifting we force AI weight to 1.0 (ML zeroed)."""
    monitor = get_drift_monitor(settings)
    snap = monitor.snapshot()
    if snap["drift_active"]:
        return 1.0, snap
    return float(base_weight), snap
