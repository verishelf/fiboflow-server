"""Lightweight regime × strategy counters for future Thompson / UCB weighting (persist JSON in ml_artifacts)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from config import Settings

from ml_model import xgb_model_path


class RegimeBanditState:
    """Counts exploratory outcomes per (regime, arm). Arms e.g. momentum | meanrev."""

    def __init__(self, settings: Settings) -> None:
        self.path = xgb_model_path(settings).parent / "regime_bandit.json"
        self.state: dict[str, Any] = {"arms": {}}
        if self.path.is_file():
            try:
                self.state = json.loads(self.path.read_text(encoding="utf-8"))
            except Exception:
                pass

    def record(self, regime: str, arm: str, reward: float) -> None:
        key = f"{regime}|{arm}"
        arms: dict[str, Any] = self.state.setdefault("arms", {})
        cur = arms.setdefault(key, {"n": 0, "sum_r": 0.0})
        cur["n"] = int(cur["n"]) + 1
        cur["sum_r"] = float(cur["sum_r"]) + float(reward)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.state), encoding="utf-8")

    def mean_reward(self, regime: str, arm: str) -> float | None:
        key = f"{regime}|{arm}"
        cur = self.state.get("arms", {}).get(key)
        if not cur or int(cur.get("n", 0)) <= 0:
            return None
        return float(cur["sum_r"]) / float(cur["n"])


# NOTE: PPO (Proximal Policy Optimization) can replace / augment this by training on
# (state features, action=rank bucket, reward=forward Sharpe delta). Add stable-baselines3
# + Gymnasium env when you are ready for full RL training loops.
