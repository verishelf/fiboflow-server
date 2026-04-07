"""XGBoost direction classifier + optional LSTM; feature build, train, predict, persist."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from config import Settings

_xgb_mod: Any = None
_xgb_import_error: bool = False


def _get_xgboost() -> Any:
    """Lazy import so the API boots if libomp/XGBoost is missing (common on macOS)."""
    global _xgb_mod, _xgb_import_error
    if _xgb_import_error:
        return None
    if _xgb_mod is None:
        try:
            import xgboost as xgb_pkg

            _xgb_mod = xgb_pkg
        except Exception:
            _xgb_import_error = True
            return None
    return _xgb_mod


try:
    from tensorflow import keras  # noqa: F401

    _HAS_TF = True
except ImportError:
    keras = None  # type: ignore[misc, assignment]
    _HAS_TF = False


FEATURE_ORDER: tuple[str, ...] = (
    "rsi_14",
    "macd_hist",
    "ma50_dist",
    "ma200_dist",
    "trend_up",
    "trend_down",
    "fib_prox",
    "near_fib",
    "atr_pct",
    "vol_ratio",
    "ret_1",
    "ret_2",
    "ret_3",
    "ret_5",
    "regime_trend",
    "regime_volatile",
    "sess_asia",
    "sess_lon",
    "sess_ny",
    "sess_off",
)


def _artifact_dir(settings: Settings) -> Path:
    base = getattr(settings, "ml_artifacts_dir", "") or ""
    if base.strip():
        return Path(base).expanduser().resolve()
    return Path(__file__).resolve().parent / "ml_artifacts"


def xgb_model_path(settings: Settings) -> Path:
    return _artifact_dir(settings) / "xgb_direction.json"


def lstm_model_path(settings: Settings) -> Path:
    return _artifact_dir(settings) / "lstm_direction.keras"


def _session_bits(session: str) -> tuple[float, float, float, float]:
    s = (session or "").upper()
    return (
        1.0 if s == "ASIA" else 0.0,
        1.0 if s == "LONDON" else 0.0,
        1.0 if s == "NY" else 0.0,
        1.0 if s == "OFF" else 0.0,
    )


def _regime_bits(regime: str) -> tuple[float, float]:
    r = (regime or "").upper()
    return (
        1.0 if r == "TRENDING" else 0.0,
        1.0 if r == "VOLATILE" else 0.0,
    )


def macd_histogram(close: pd.Series) -> float:
    if len(close) < 35:
        return 0.0
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    macd = ema12 - ema26
    sig = macd.ewm(span=9, adjust=False).mean()
    h = float(macd.iloc[-1] - sig.iloc[-1])
    tail = float(close.iloc[-1]) if close.iloc[-1] else 1.0
    return h / max(abs(tail), 1e-9)


def build_feature_vector(
    df: pd.DataFrame,
    *,
    fib_prox: float,
    near_fib: bool,
    regime: str,
    session: str,
    ind: Any | None,
) -> np.ndarray | None:
    """Single-row feature vector aligned with FEATURE_ORDER."""
    if df is None or len(df) < 60:
        return None
    d = df.rename(columns={c: c.lower() for c in df.columns})
    c = d["close"].astype(float)
    h = d["high"].astype(float)
    lo = d["low"].astype(float)
    v = d["volume"].astype(float)

    from indicators import compute_indicators, rsi, true_range

    sub = d.iloc[-max(220, 60) :].copy()
    indu = ind or compute_indicators(sub)
    if indu is None:
        return None

    rsi_v = float(rsi(c, 14).iloc[-1])
    mhist = macd_histogram(c)

    ma50 = float(indu.ma_50)
    ma200 = float(indu.ma_200)
    last = float(c.iloc[-1])
    ma50_dist = (last / ma50 - 1.0) if ma50 else 0.0
    ma200_dist = (last / ma200 - 1.0) if ma200 else 0.0

    vma = v.rolling(20, min_periods=5).mean().iloc[-1]
    vol_ratio = float(v.iloc[-1] / vma) if vma and vma > 0 else 1.0

    tr = true_range(h, lo, c)
    atr = tr.rolling(14, min_periods=5).mean().iloc[-1]
    atr_pct = float(atr / last) if last else 0.0

    def _ret(k: int) -> float:
        if len(c) <= k:
            return 0.0
        a, b = float(c.iloc[-1]), float(c.iloc[-1 - k])
        return (a / b - 1.0) if b else 0.0

    rt, rv = _regime_bits(regime)
    sa, sl, sn, sof = _session_bits(session)

    vec = np.array(
        [
            rsi_v,
            mhist,
            ma50_dist,
            ma200_dist,
            float(indu.trend_up),
            float(indu.trend_down),
            float(fib_prox),
            float(near_fib),
            atr_pct,
            vol_ratio,
            _ret(1),
            _ret(2),
            _ret(3),
            _ret(5),
            rt,
            rv,
            sa,
            sl,
            sn,
            sof,
        ],
        dtype=np.float32,
    )
    if np.any(~np.isfinite(vec)):
        vec = np.nan_to_num(vec, nan=0.0, posinf=0.0, neginf=0.0)
    return vec.reshape(1, -1)


def _labels_forward_close(close: pd.Series, horizon: int) -> np.ndarray:
    """1 if close[t+h] > close[t]."""
    c = close.astype(float)
    fut = c.shift(-horizon)
    y = (fut > c).astype(np.int32).to_numpy()
    return y


@dataclass
class MLPredictResult:
    prob_up: float
    direction: int  # 1 up, 0 down (argmax side)
    confidence: float  # 0..100 certainty in that direction


class XGBoostDirectionModel:
    """Binary classifier: probability next horizon bar is up."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._clf: Any = None
        self._load_attempted = False
        self.feature_names: list[str] = list(FEATURE_ORDER)

    @property
    def is_available(self) -> bool:
        return _get_xgboost() is not None and self.clf is not None

    @property
    def clf(self) -> Any:
        xpkg = _get_xgboost()
        if xpkg is None:
            return None
        if self._clf is None and not self._load_attempted:
            self._load_attempted = True
            p = xgb_model_path(self.settings)
            if p.is_file():
                self._clf = xpkg.XGBClassifier()
                self._clf.load_model(str(p))
        return self._clf

    def predict_row(self, X: np.ndarray) -> MLPredictResult:
        if not self.is_available or X is None or len(X) == 0:
            return MLPredictResult(prob_up=0.5, direction=1, confidence=0.0)
        try:
            proba = np.asarray(self._clf.predict_proba(X)[0], dtype=float)
        except Exception:
            return MLPredictResult(prob_up=0.5, direction=1, confidence=0.0)
        if proba.shape[0] >= 2:
            p_up = float(proba[1])
        else:
            p_up = float(proba[0])
        direction = 1 if p_up >= 0.5 else 0
        certainty = abs(p_up - 0.5) * 2.0
        conf = float(max(0.0, min(100.0, certainty * 100.0)))
        return MLPredictResult(prob_up=p_up, direction=direction, confidence=conf)

    def train(self, X: np.ndarray, y: np.ndarray) -> bool:
        xpkg = _get_xgboost()
        if xpkg is None or X is None or len(X) < 30 or len(np.unique(y)) < 2:
            return False
        self._clf = xpkg.XGBClassifier(
            n_estimators=int(getattr(self.settings, "ml_xgb_estimators", 120)),
            max_depth=int(getattr(self.settings, "ml_xgb_max_depth", 5)),
            learning_rate=float(getattr(self.settings, "ml_xgb_learning_rate", 0.08)),
            subsample=0.85,
            colsample_bytree=0.85,
            objective="binary:logistic",
            eval_metric="logloss",
            random_state=42,
            n_jobs=2,
        )
        self._clf.fit(X, y)
        path = xgb_model_path(self.settings)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._clf.save_model(str(path))
        meta = {
            "trained_at": time.time(),
            "n_samples": int(len(X)),
            "feature_order": list(FEATURE_ORDER),
        }
        (path.parent / "xgb_meta.json").write_text(json.dumps(meta), encoding="utf-8")
        self._load_attempted = False
        self._clf = None
        invalidate_model_cache()
        return True

    def build_training_matrix(
        self,
        df: pd.DataFrame,
        *,
        horizon: int,
        session: str,
        fib_prox_default: float = 0.0,
        near_fib_default: bool = False,
    ) -> tuple[np.ndarray, np.ndarray] | tuple[None, None]:
        if df is None or len(df) < 80 + horizon:
            return None, None
        d = df.rename(columns={c: c.lower() for c in df.columns})
        c = d["close"]
        y_full = _labels_forward_close(c, horizon)
        xs: list[np.ndarray] = []
        ys: list[int] = []
        from fibonacci_engine import near_fib_zone_from_df
        from indicators import compute_indicators
        from market_regime import detect_regime

        for i in range(60, len(d) - horizon):
            sub = d.iloc[: i + 1]
            if len(sub) < 60:
                continue
            yy_raw = y_full[i]
            if not np.isfinite(yy_raw):
                continue
            yy = int(yy_raw)
            if yy not in (0, 1):
                continue
            ind = compute_indicators(sub)
            if ind is None:
                continue
            near, prox, _ = near_fib_zone_from_df(sub)
            regime = str(detect_regime(sub).get("regime", "RANGING"))
            vec = build_feature_vector(
                sub,
                fib_prox=prox if np.isfinite(prox) else fib_prox_default,
                near_fib=near,
                regime=regime,
                session=session,
                ind=ind,
            )
            if vec is None:
                continue
            xs.append(vec.reshape(-1))
            ys.append(yy)
        if len(xs) < 40:
            return None, None
        return np.stack(xs, axis=0), np.array(ys, dtype=np.int32)


_model_singleton: XGBoostDirectionModel | None = None
_model_mtime: float = 0.0


def get_xgb_model(settings: Settings) -> XGBoostDirectionModel:
    global _model_singleton, _model_mtime
    p = xgb_model_path(settings)
    mt = p.stat().st_mtime if p.is_file() else 0.0
    if _model_singleton is None or mt > _model_mtime:
        _model_singleton = XGBoostDirectionModel(settings)
        _model_mtime = mt
    return _model_singleton


def invalidate_model_cache() -> None:
    global _model_singleton, _model_mtime
    _model_singleton = None
    _model_mtime = 0.0


class LSTMDirectionModel:
    """Optional sequence model; disabled if TensorFlow not installed."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.seq_len = int(getattr(settings, "ml_lstm_seq_len", 20))
        self._model = None

    @property
    def is_available(self) -> bool:
        return bool(_HAS_TF and lstm_model_path(self.settings).is_file())

    def predict_row(self, df: pd.DataFrame) -> MLPredictResult | None:
        if not _HAS_TF or df is None or len(df) < self.seq_len + 5:
            return None
        path = lstm_model_path(self.settings)
        if not path.is_file():
            return None
        if self._model is None:
            self._model = keras.models.load_model(str(path))
        d = df.rename(columns={c: c.lower() for c in df.columns})
        c = d["close"].astype(float)
        v = d["volume"].astype(float) if "volume" in d.columns else pd.Series(0.0, index=c.index)
        r = c.pct_change().fillna(0.0).iloc[-self.seq_len :].to_numpy(dtype=np.float32)
        voln = (v / (v.rolling(20).mean() + 1e-9)).fillna(1.0).iloc[-self.seq_len :].to_numpy(dtype=np.float32)
        X = np.stack([r, voln], axis=-1)[np.newaxis, ...]
        pr = float(self._model.predict(X, verbose=0)[0, 0])
        direction = 1 if pr >= 0.5 else 0
        certainty = abs(pr - 0.5) * 2.0
        conf = float(max(0.0, min(100.0, certainty * 100.0)))
        return MLPredictResult(prob_up=pr, direction=direction, confidence=conf)

    def train(self, sequences: np.ndarray, y: np.ndarray) -> bool:
        if not _HAS_TF or sequences is None or len(sequences) < 64:
            return False
        path = lstm_model_path(self.settings)
        path.parent.mkdir(parents=True, exist_ok=True)
        inp = keras.Input(shape=(sequences.shape[1], sequences.shape[2]))
        x = keras.layers.LSTM(32, return_sequences=False)(inp)
        x = keras.layers.Dense(16, activation="relu")(x)
        out = keras.layers.Dense(1, activation="sigmoid")(x)
        m = keras.Model(inp, out)
        m.compile(optimizer="adam", loss="binary_crossentropy", metrics=["accuracy"])
        m.fit(sequences, y, epochs=int(getattr(self.settings, "ml_lstm_epochs", 8)), batch_size=32, verbose=0)
        m.save(str(path))
        self._model = m
        return True

    def build_sequences_from_df(self, df: pd.DataFrame, horizon: int) -> tuple[np.ndarray, np.ndarray] | tuple[None, None]:
        if not _HAS_TF or df is None or len(df) < self.seq_len + horizon + 5:
            return None, None
        d = df.rename(columns={c: c.lower() for c in df.columns})
        c = d["close"].astype(float)
        v = d["volume"].astype(float) if "volume" in d.columns else pd.Series(0.0, index=c.index)
        rets = c.pct_change().fillna(0.0)
        voln = (v / (v.rolling(20).mean() + 1e-9)).fillna(1.0)
        Xs: list[np.ndarray] = []
        ys: list[int] = []
        arr_r = rets.to_numpy()
        arr_v = voln.to_numpy()
        cl = c.to_numpy()
        for i in range(self.seq_len, len(d) - horizon):
            window_r = arr_r[i - self.seq_len : i]
            window_v = arr_v[i - self.seq_len : i]
            feat = np.stack([window_r, window_v], axis=-1).astype(np.float32)
            y = 1 if cl[i + horizon] > cl[i] else 0
            Xs.append(feat)
            ys.append(y)
        if len(Xs) < 64:
            return None, None
        return np.stack(Xs, axis=0), np.array(ys, dtype=np.float32)


def train_xgb_on_dataframes(
    settings: Settings,
    frames: dict[str, pd.DataFrame],
    *,
    horizon: int,
    session: str,
) -> bool:
    """Train one global model from multiple symbol histories (walk-forward labels)."""
    all_x: list[np.ndarray] = []
    all_y: list[np.ndarray] = []
    model = XGBoostDirectionModel(settings)
    for _sym, df in frames.items():
        X, y = model.build_training_matrix(df, horizon=horizon, session=session)
        if X is not None and y is not None:
            all_x.append(X)
            all_y.append(y)
    if not all_x:
        return False
    Xtr = np.vstack(all_x)
    ytr = np.concatenate(all_y)
    return model.train(Xtr, ytr)


def train_lstm_on_dataframes(settings: Settings, frames: dict[str, pd.DataFrame], horizon: int) -> bool:
    lstm = LSTMDirectionModel(settings)
    if not _HAS_TF:
        return False
    xs: list[np.ndarray] = []
    ys: list[np.ndarray] = []
    for _sym, df in frames.items():
        X, y = lstm.build_sequences_from_df(df, horizon)
        if X is not None:
            xs.append(X)
            ys.append(y)
    if not xs:
        return False
    return lstm.train(np.vstack(xs), np.concatenate(ys))
