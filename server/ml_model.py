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
    # News sentiment in [-1, +1] over the last 24h. Newly added — older XGB
    # artifacts only know about the first 20 columns; predict_row slices the
    # feature vector to the model's `n_features_in_` so deployments don't break
    # before the next retrain promotes a model trained with the new feature.
    "news_sentiment_24h",
    # Optional fundamentals (FUNDAMENTALS_FEATURE_ENABLED). Same backward-compat
    # contract as news_sentiment_24h: the model only sees them after the next
    # retrain. predict_row pads/slices so live inference is never blocked.
    "fund_market_cap_log",
    "fund_days_to_earnings",
    "fund_sector_tech",
    "fund_sector_finance",
    "fund_sector_other",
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
    news_sentiment_24h: float = 0.0,
    fundamentals: dict[str, float] | None = None,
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

    sent = float(news_sentiment_24h)
    if not np.isfinite(sent):
        sent = 0.0
    sent = max(-1.0, min(1.0, sent))
    fund_src = fundamentals or {}

    def _ff(key: str) -> float:
        try:
            v = float(fund_src.get(key, 0.0))
        except (TypeError, ValueError):
            return 0.0
        if not np.isfinite(v):
            return 0.0
        return float(max(-1.0, min(1.0, v)))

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
            sent,
            _ff("fund_market_cap_log"),
            _ff("fund_days_to_earnings"),
            _ff("fund_sector_tech"),
            _ff("fund_sector_finance"),
            _ff("fund_sector_other"),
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
            expected = int(getattr(self._clf, "n_features_in_", X.shape[1]))
            if X.shape[1] > expected:
                X = X[:, :expected]
            elif X.shape[1] < expected:
                pad = np.zeros((X.shape[0], expected - X.shape[1]), dtype=X.dtype)
                X = np.concatenate([X, pad], axis=1)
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
        symbol: str | None = None,
        settings: Settings | None = None,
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

        fund: dict[str, float] | None = None
        if symbol and settings is not None and bool(getattr(settings, "fundamentals_feature_enabled", False)):
            try:
                from fundamentals import fundamentals_features

                fund = fundamentals_features(symbol, settings)
            except Exception:
                fund = None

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
                fundamentals=fund,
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
    """Train one global model from multiple symbol histories with walk-forward CV + promotion gate.

    Strategy:
      1. Build per-symbol (X, y) blocks. Order is preserved per symbol so within-symbol
         time order is intact across the concatenated matrix.
      2. Run K-fold expanding-window CV with an embargo of `horizon` rows between
         train and validation to avoid forward-label leakage (purged-CV style).
      3. Compute mean OOS log-loss + Brier. If the candidate beats both:
           a) a naive 0.5 prior baseline, AND
           b) the previously promoted model's OOS log-loss (when present in xgb_meta.json)
         then we retrain on the full set and persist. Otherwise we keep the existing model.

    Returns True iff the model was promoted.
    """
    all_x: list[np.ndarray] = []
    all_y: list[np.ndarray] = []
    model = XGBoostDirectionModel(settings)
    for _sym, df in frames.items():
        X, y = model.build_training_matrix(
            df,
            horizon=horizon,
            session=session,
            symbol=_sym,
            settings=settings,
        )
        if X is not None and y is not None:
            all_x.append(X)
            all_y.append(y)
    if not all_x:
        return False
    Xtr = np.vstack(all_x)
    ytr = np.concatenate(all_y)
    if len(np.unique(ytr)) < 2:
        return False

    cv = _walkforward_cv_xgb(settings, Xtr, ytr, embargo=int(horizon))
    if cv is None:
        return False

    if not _passes_promotion_gate(settings, cv):
        try:
            path = xgb_model_path(settings)
            path.parent.mkdir(parents=True, exist_ok=True)
            (path.parent / "xgb_cv_rejected.json").write_text(
                json.dumps({"rejected_at": time.time(), **cv}), encoding="utf-8"
            )
        except Exception:
            pass
        return False

    promoted = model.train(Xtr, ytr)
    if promoted:
        try:
            from ml_drift import reset_drift_monitor

            reset_drift_monitor()
        except Exception:
            pass
        try:
            path = xgb_model_path(settings)
            meta_path = path.parent / "xgb_meta.json"
            existing: dict[str, Any] = {}
            if meta_path.is_file():
                try:
                    existing = json.loads(meta_path.read_text(encoding="utf-8"))
                except Exception:
                    existing = {}
            existing.update(
                {
                    "cv_logloss": cv["logloss"],
                    "cv_brier": cv["brier"],
                    "cv_auc": cv["auc"],
                    "cv_folds": cv["folds"],
                    "cv_horizon_embargo": int(horizon),
                    "cv_promoted_at": time.time(),
                }
            )
            meta_path.write_text(json.dumps(existing), encoding="utf-8")
        except Exception:
            pass
    return promoted


def _walkforward_cv_xgb(
    settings: Settings,
    X: np.ndarray,
    y: np.ndarray,
    *,
    embargo: int,
    folds: int = 5,
) -> dict[str, float] | None:
    """Expanding-window walk-forward CV with `embargo` rows purged between train/val."""
    xpkg = _get_xgboost()
    if xpkg is None:
        return None
    n = int(len(X))
    if n < 200:
        return None
    folds = max(3, min(folds, 6))
    fold_size = n // (folds + 1)
    if fold_size < 30:
        return None

    log_losses: list[float] = []
    briers: list[float] = []
    aucs: list[float] = []
    eps = 1e-6
    embargo = max(0, int(embargo))

    for k in range(1, folds + 1):
        train_end = fold_size * k
        val_start = train_end + embargo
        val_end = val_start + fold_size
        if val_end > n or train_end <= 0:
            continue
        Xtr = X[:train_end]
        ytr = y[:train_end]
        Xva = X[val_start:val_end]
        yva = y[val_start:val_end]
        if len(np.unique(ytr)) < 2 or len(np.unique(yva)) < 2:
            continue
        try:
            clf = xpkg.XGBClassifier(
                n_estimators=int(getattr(settings, "ml_xgb_estimators", 120)),
                max_depth=int(getattr(settings, "ml_xgb_max_depth", 5)),
                learning_rate=float(getattr(settings, "ml_xgb_learning_rate", 0.08)),
                subsample=0.85,
                colsample_bytree=0.85,
                objective="binary:logistic",
                eval_metric="logloss",
                random_state=42,
                n_jobs=2,
            )
            clf.fit(Xtr, ytr)
            proba = np.asarray(clf.predict_proba(Xva), dtype=float)
            p_up = proba[:, 1] if proba.shape[1] >= 2 else proba[:, 0]
            p_clip = np.clip(p_up, eps, 1.0 - eps)
            ll = float(-np.mean(yva * np.log(p_clip) + (1 - yva) * np.log(1 - p_clip)))
            br = float(np.mean((p_up - yva) ** 2))
            log_losses.append(ll)
            briers.append(br)
            aucs.append(_simple_auc(yva.astype(int), p_up))
        except Exception:
            continue

    if not log_losses:
        return None
    return {
        "logloss": float(np.mean(log_losses)),
        "brier": float(np.mean(briers)),
        "auc": float(np.mean(aucs)) if aucs else 0.5,
        "folds": int(len(log_losses)),
    }


def _simple_auc(y_true: np.ndarray, scores: np.ndarray) -> float:
    """Mann-Whitney-U based AUC; avoids scikit-learn dependency."""
    pos = scores[y_true == 1]
    neg = scores[y_true == 0]
    if pos.size == 0 or neg.size == 0:
        return 0.5
    order = np.argsort(np.concatenate([pos, neg]))
    ranks = np.empty(order.size, dtype=float)
    ranks[order] = np.arange(1, order.size + 1, dtype=float)
    rank_sum_pos = ranks[: pos.size].sum()
    auc = (rank_sum_pos - pos.size * (pos.size + 1) / 2.0) / (pos.size * neg.size)
    return float(max(0.0, min(1.0, auc)))


def _passes_promotion_gate(settings: Settings, cv: dict[str, float]) -> bool:
    """Reject the candidate unless it beats baseline + the currently deployed model."""
    baseline_ll = float(-np.log(0.5))  # 0.6931 — naive prior on a balanced binary.
    margin = float(getattr(settings, "ml_promotion_margin", 0.005) or 0.005)
    if cv["logloss"] >= baseline_ll - margin:
        return False
    if cv["auc"] < float(getattr(settings, "ml_promotion_min_auc", 0.52) or 0.52):
        return False
    try:
        meta_path = xgb_model_path(settings).parent / "xgb_meta.json"
        if meta_path.is_file():
            prev = json.loads(meta_path.read_text(encoding="utf-8"))
            prev_ll = prev.get("cv_logloss")
            if prev_ll is not None and cv["logloss"] >= float(prev_ll) - margin:
                return False
    except Exception:
        pass
    return True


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
