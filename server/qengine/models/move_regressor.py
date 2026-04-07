"""XGBoost regression: expected forward log-return (bps scale) — complements direction classifier."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from config import Settings
from fibonacci_engine import near_fib_zone_from_df
from indicators import compute_indicators
from market_regime import detect_regime
from ml_model import FEATURE_ORDER, build_feature_vector, _get_xgboost, xgb_model_path

_model_singleton: Any | None = None
_model_mtime: float = 0.0


def move_model_path(settings: Settings) -> Path:
    return xgb_model_path(settings).parent / "xgb_move.json"


class XGBMoveModel:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._reg: Any = None
        self._load_attempted = False

    @property
    def is_available(self) -> bool:
        return _get_xgboost() is not None and self.reg is not None

    @property
    def reg(self) -> Any:
        xpkg = _get_xgboost()
        if xpkg is None:
            return None
        if self._reg is None and not self._load_attempted:
            self._load_attempted = True
            p = move_model_path(self.settings)
            if p.is_file():
                self._reg = xpkg.XGBRegressor()
                self._reg.load_model(str(p))
        return self._reg

    def predict_row(self, X: np.ndarray) -> float | None:
        if not self.is_available or X is None or len(X) == 0:
            return None
        try:
            y = self._reg.predict(X)
            return float(np.asarray(y).reshape(-1)[0])
        except Exception:
            return None

    def train(self, X: np.ndarray, y: np.ndarray) -> bool:
        xpkg = _get_xgboost()
        if xpkg is None or X is None or len(X) < 40:
            return False
        if y is None or len(y) != len(X):
            return False
        self._reg = xpkg.XGBRegressor(
            n_estimators=int(getattr(self.settings, "ml_xgb_estimators", 120)),
            max_depth=max(3, int(getattr(self.settings, "ml_xgb_max_depth", 5)) - 1),
            learning_rate=float(getattr(self.settings, "ml_xgb_learning_rate", 0.08)),
            subsample=0.85,
            colsample_bytree=0.85,
            objective="reg:squarederror",
            random_state=42,
            n_jobs=2,
        )
        self._reg.fit(X, y)
        path = move_model_path(self.settings)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._reg.save_model(str(path))
        meta = {"trained_at": time.time(), "n_samples": int(len(X)), "target": "forward_log_ret_bps", "feature_order": list(FEATURE_ORDER)}
        (path.parent / "xgb_move_meta.json").write_text(json.dumps(meta), encoding="utf-8")
        self._load_attempted = False
        self._reg = None
        invalidate_move_cache()
        return True

    def build_training_matrix(
        self,
        df: pd.DataFrame,
        *,
        horizon: int,
        session: str,
    ) -> tuple[np.ndarray, np.ndarray] | tuple[None, None]:
        if df is None or len(df) < 80 + horizon:
            return None, None
        d = df.rename(columns={c: c.lower() for c in df.columns})
        cl = d["close"].astype(float)
        xs: list[np.ndarray] = []
        ys: list[float] = []
        for i in range(60, len(d) - horizon):
            sub = d.iloc[: i + 1]
            ind = compute_indicators(sub)
            if ind is None:
                continue
            near, prox, _ = near_fib_zone_from_df(sub)
            regime = str(detect_regime(sub).get("regime", "RANGING"))
            vec = build_feature_vector(
                sub,
                fib_prox=prox if np.isfinite(prox) else 0.0,
                near_fib=near,
                regime=regime,
                session=session,
                ind=ind,
            )
            if vec is None:
                continue
            a, b = float(cl.iloc[i]), float(cl.iloc[i + horizon])
            if a <= 0 or b <= 0:
                continue
            target_bps = float(np.log(b / a) * 10000.0)
            if not np.isfinite(target_bps):
                continue
            xs.append(vec.reshape(-1))
            ys.append(target_bps)
        if len(xs) < 40:
            return None, None
        return np.stack(xs, axis=0), np.array(ys, dtype=np.float32)


def train_move_on_dataframes(
    settings: Settings,
    frames: dict[str, pd.DataFrame],
    *,
    horizon: int,
    session: str,
) -> bool:
    m = XGBMoveModel(settings)
    all_x: list[np.ndarray] = []
    all_y: list[np.ndarray] = []
    for _sym, df in frames.items():
        X, y = m.build_training_matrix(df, horizon=horizon, session=session)
        if X is not None and y is not None:
            all_x.append(X)
            all_y.append(y)
    if not all_x:
        return False
    return m.train(np.vstack(all_x), np.concatenate(all_y))


def get_move_model(settings: Settings) -> XGBMoveModel:
    global _model_singleton, _model_mtime
    p = move_model_path(settings)
    mt = p.stat().st_mtime if p.is_file() else 0.0
    if _model_singleton is None or mt > _model_mtime:
        _model_singleton = XGBMoveModel(settings)
        _model_mtime = mt
    return _model_singleton


def invalidate_move_cache() -> None:
    global _model_singleton, _model_mtime
    _model_singleton = None
    _model_mtime = 0.0
