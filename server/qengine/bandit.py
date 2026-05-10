"""Thompson-sampling bandit over (regime × strategy_profile) arms.

Replaces the static ``maybe_explore_rank`` epsilon-greedy coin flip with a
proper Beta-Bernoulli posterior. Each scanner row contributes a Thompson
sample that perturbs the priority score; arms with a stronger live win-rate
are sampled higher more often, while under-tested arms still get exploration
mass thanks to the wide posterior.

State persists to ``ml_artifacts/bandit_state.json`` and, when Supabase is
configured, mirrors to a ``bandit_arm_state`` table so multi-instance
deployments stay in sync.

Reward signal:
  ``record_outcome`` is invoked when a position is closed. ``win`` is True iff
  the realised PnL > 0 net of fees. The bandit keeps Beta(α, β) parameters per
  arm; we apply a small daily decay so old wins/losses gradually lose weight
  and new regime behaviour can dominate.
"""

from __future__ import annotations

import json
import math
import random
import threading
import time
from pathlib import Path
from typing import Any, Iterable

from config import Settings


_DEFAULT_ALPHA = 1.0
_DEFAULT_BETA = 1.0


def _arm_key(regime: str | None, strategy: str | None) -> str:
    r = (regime or "UNKNOWN").upper()
    s = (strategy or "UNKNOWN").upper()
    return f"{r}::{s}"


def _state_path(settings: Settings) -> Path:
    base = getattr(settings, "ml_artifacts_dir", "") or ""
    p = Path(base) if base else Path(__file__).resolve().parents[1] / "ml_artifacts"
    p.mkdir(parents=True, exist_ok=True)
    return p / "bandit_state.json"


class ThompsonBandit:
    """Process-wide singleton; safe under FastAPI's single-event-loop model."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._lock = threading.Lock()
        self._arms: dict[str, dict[str, float]] = {}
        self._rng = random.Random()
        self._path = _state_path(settings)
        self._decay = float(getattr(settings, "bandit_decay_per_day", 0.005) or 0.005)
        self._enabled = bool(getattr(settings, "bandit_enabled", True))
        self._explore_weight = float(getattr(settings, "bandit_explore_weight", 0.25) or 0.25)
        self._load_state()

    # ----------------------------------------------------------- persistence
    def _load_state(self) -> None:
        try:
            if not self._path.is_file():
                return
            data = json.loads(self._path.read_text(encoding="utf-8"))
            arms = data.get("arms") or {}
            for k, v in arms.items():
                self._arms[k] = {
                    "alpha": float(v.get("alpha", _DEFAULT_ALPHA)),
                    "beta": float(v.get("beta", _DEFAULT_BETA)),
                    "wins": float(v.get("wins", 0.0)),
                    "losses": float(v.get("losses", 0.0)),
                    "last_update": float(v.get("last_update", time.time())),
                }
        except Exception:
            pass

    def _persist(self) -> None:
        try:
            payload = {
                "saved_at": time.time(),
                "arms": self._arms,
            }
            self._path.write_text(json.dumps(payload), encoding="utf-8")
        except Exception:
            pass
        # Supabase mirror is best-effort; never raise.
        try:
            from data_manager import upsert_bandit_arm_state

            upsert_bandit_arm_state(self.settings, self._arms)
        except Exception:
            pass

    # ----------------------------------------------------------- math helpers
    def _decayed(self, arm: dict[str, float]) -> tuple[float, float]:
        if self._decay <= 0:
            return float(arm["alpha"]), float(arm["beta"])
        days = max(0.0, (time.time() - float(arm["last_update"])) / 86400.0)
        if days <= 0:
            return float(arm["alpha"]), float(arm["beta"])
        factor = math.exp(-self._decay * days)
        a = max(_DEFAULT_ALPHA, float(arm["alpha"]) * factor + (1.0 - factor) * _DEFAULT_ALPHA)
        b = max(_DEFAULT_BETA, float(arm["beta"]) * factor + (1.0 - factor) * _DEFAULT_BETA)
        return a, b

    def _ensure(self, key: str) -> dict[str, float]:
        if key not in self._arms:
            self._arms[key] = {
                "alpha": _DEFAULT_ALPHA,
                "beta": _DEFAULT_BETA,
                "wins": 0.0,
                "losses": 0.0,
                "last_update": time.time(),
            }
        return self._arms[key]

    # ---------------------------------------------------------------- public
    def sample(self, regime: str | None, strategy: str | None) -> float:
        """Thompson sample in [0, 1] for the (regime, strategy) arm."""
        if not self._enabled:
            return 0.5
        key = _arm_key(regime, strategy)
        with self._lock:
            arm = self._ensure(key)
            a, b = self._decayed(arm)
            return self._rng.betavariate(max(0.5, a), max(0.5, b))

    def adjust_priority(self, base_score: float, regime: str | None, strategy: str | None) -> float:
        """Multiplicative perturbation: keeps priority order for confident winners,
        nudges under-explored arms upward via wide posteriors."""
        if not self._enabled:
            return float(base_score)
        sample = self.sample(regime, strategy)
        weight = max(0.0, min(1.0, self._explore_weight))
        return float(base_score) * (1.0 - weight + weight * (0.5 + sample))

    def record_outcome(self, regime: str | None, strategy: str | None, *, win: bool) -> None:
        if not self._enabled:
            return
        key = _arm_key(regime, strategy)
        with self._lock:
            arm = self._ensure(key)
            if win:
                arm["alpha"] = float(arm["alpha"]) + 1.0
                arm["wins"] = float(arm["wins"]) + 1.0
            else:
                arm["beta"] = float(arm["beta"]) + 1.0
                arm["losses"] = float(arm["losses"]) + 1.0
            arm["last_update"] = time.time()
            self._persist()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            arms_view: dict[str, Any] = {}
            for key, arm in self._arms.items():
                a, b = self._decayed(arm)
                mean = a / (a + b) if (a + b) > 0 else 0.5
                arms_view[key] = {
                    "alpha": round(a, 3),
                    "beta": round(b, 3),
                    "wins": int(arm["wins"]),
                    "losses": int(arm["losses"]),
                    "expected_winrate": round(mean, 4),
                    "samples": int(arm["wins"]) + int(arm["losses"]),
                    "last_update": arm["last_update"],
                }
            return {
                "enabled": self._enabled,
                "decay_per_day": self._decay,
                "explore_weight": self._explore_weight,
                "arms": arms_view,
            }


_lock = threading.Lock()
_singleton: ThompsonBandit | None = None


def get_bandit(settings: Settings) -> ThompsonBandit:
    global _singleton
    with _lock:
        if _singleton is None:
            _singleton = ThompsonBandit(settings)
        return _singleton


def reset_bandit() -> None:
    global _singleton
    with _lock:
        _singleton = None


def apply_bandit_priority(rows: Iterable[dict[str, Any]], settings: Settings) -> None:
    """Re-score BUY rows with a Thompson-sampling perturbation. In-place."""
    bandit = get_bandit(settings)
    if not bandit._enabled:
        return
    for row in rows:
        if str(row.get("signal") or "").upper() != "BUY":
            continue
        base = float(row.get("ai_profit_score") or row.get("hybrid_rank_score") or 0.0)
        regime = row.get("regime") or row.get("regime_tag")
        strategy = (
            row.get("strategy_profile")
            or row.get("strategy_label")
            or row.get("source")
            or "UNKNOWN"
        )
        sampled = bandit.sample(regime, strategy)
        row["bandit_sample"] = round(float(sampled), 4)
        row["bandit_arm"] = _arm_key(regime, strategy)
        row["ai_profit_score"] = round(bandit.adjust_priority(base, regime, strategy), 4)
