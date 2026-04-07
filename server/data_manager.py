"""Persist ML feature rows to Supabase (and memory) for auditing and retraining."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

import numpy as np

from config import Settings
from market_bars import fetch_bars_dataframes_batch
from session_filter import current_session_utc
from symbols import normalize_symbol

_MEMORY_ML: list[dict[str, Any]] = []
_MEMORY_ML_LIMIT = 2000


def _api_key(settings: Settings) -> str:
    return (settings.supabase_service_role or settings.supabase_publishable_key or "").strip()


def _supabase_ready(settings: Settings) -> bool:
    return bool(settings.supabase_url.strip() and _api_key(settings))


def _headers(settings: Settings) -> dict[str, str]:
    key = _api_key(settings)
    return {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }


def _base(settings: Settings) -> str:
    return f"{settings.supabase_url.rstrip('/')}/rest/v1"


def insert_ml_training_sample(
    settings: Settings,
    *,
    user_id: str,
    symbol: str,
    paper_or_live: str,
    features: dict[str, Any],
    label: int | None = None,
    horizon: int = 3,
    meta: dict[str, Any] | None = None,
) -> str | None:
    """Store one feature snapshot; label=None until outcome is known."""
    tid = str(uuid.uuid4())
    created = datetime.now(timezone.utc).isoformat()
    row: dict[str, Any] = {
        "id": tid,
        "user_id": user_id,
        "symbol": normalize_symbol(symbol),
        "paper_or_live": paper_or_live,
        "features": features,
        "label": label,
        "horizon": horizon,
        "meta": meta or {},
        "created_at": created,
    }
    _MEMORY_ML.insert(0, row)
    if len(_MEMORY_ML) > _MEMORY_ML_LIMIT:
        del _MEMORY_ML[_MEMORY_ML_LIMIT:]

    if not _supabase_ready(settings):
        return tid
    payload = {
        "user_id": user_id,
        "symbol": normalize_symbol(symbol),
        "paper_or_live": paper_or_live,
        "features": features,
        "label": label,
        "horizon": horizon,
        "meta": meta or {},
    }
    url = f"{_base(settings)}/ml_training_samples"
    try:
        from database import _http_client

        r = _http_client().post(url, headers=_headers(settings), json=payload)
        r.raise_for_status()
    except Exception:
        pass
    return tid


def fetch_ml_training_samples(
    settings: Settings,
    user_id: str,
    *,
    labeled_only: bool = False,
    limit: int = 5000,
) -> list[dict[str, Any]]:
    mem = [r for r in _MEMORY_ML if str(r.get("user_id")) == str(user_id)]
    if labeled_only:
        mem = [r for r in mem if r.get("label") is not None]

    db_rows: list[dict[str, Any]] = []
    if _supabase_ready(settings):
        from database import _http_client

        params: dict[str, str] = {
            "user_id": f"eq.{user_id}",
            "order": "created_at.desc",
            "limit": str(min(limit, 5000)),
        }
        if labeled_only:
            params["label"] = "not.is.null"
        try:
            r = _http_client().get(
                f"{_base(settings)}/ml_training_samples",
                headers=_headers(settings),
                params=params,
            )
            r.raise_for_status()
            data = r.json()
            db_rows = data if isinstance(data, list) else []
        except Exception:
            db_rows = []

    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for t in sorted([*db_rows, *mem], key=lambda x: str(x.get("created_at") or ""), reverse=True):
        i = str(t.get("id", uuid.uuid4()))
        if i in seen:
            continue
        seen.add(i)
        out.append(t)
        if len(out) >= limit:
            break
    return out


def samples_to_xy(
    samples: list[dict[str, Any]],
    feature_order: tuple[str, ...],
) -> tuple[np.ndarray, np.ndarray] | tuple[None, None]:
    """Build numpy arrays from labeled Supabase/memory rows."""
    xs: list[list[float]] = []
    ys: list[int] = []
    for row in samples:
        lab = row.get("label")
        if lab is None:
            continue
        feat = row.get("features")
        if not isinstance(feat, dict):
            continue
        vec = [float(feat.get(k, 0.0) or 0.0) for k in feature_order]
        xs.append(vec)
        ys.append(int(lab))
    if len(xs) < 40:
        return None, None
    return np.asarray(xs, dtype=np.float32), np.asarray(ys, dtype=np.int32)


def run_ml_retrain(
    settings: Settings,
    *,
    paper_or_live: str = "paper",
    train_lstm: bool = False,
    user_id: str | None = None,
) -> dict[str, Any]:
    """
    Refetch scan-universe bars, merge labeled DB samples, train XGBoost; optional LSTM.
    """
    from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

    from ml_model import FEATURE_ORDER, XGBoostDirectionModel, train_lstm_on_dataframes

    uid = user_id or settings.default_user_id
    syms = settings.scan_assets_list()
    if not syms:
        return {"ok": False, "error": "no_symbols"}

    session = str(current_session_utc())
    tf = TimeFrame(5, TimeFrameUnit.Minute)
    frames = fetch_bars_dataframes_batch(
        syms,
        paper_or_live,
        tf,
        settings=settings,
        lookback_days=21,
        copy_cached=True,
    )
    frames = {k: v for k, v in frames.items() if v is not None and len(v) > 100}
    if not frames:
        return {"ok": False, "error": "no_bars"}

    h = int(getattr(settings, "ml_label_horizon", 3))
    model = XGBoostDirectionModel(settings)
    parts_x: list[np.ndarray] = []
    parts_y: list[np.ndarray] = []

    for _sym, df in frames.items():
        X, y = model.build_training_matrix(df, horizon=h, session=session)
        if X is not None and y is not None:
            parts_x.append(X)
            parts_y.append(y)

    sX, sY = samples_to_xy(
        fetch_ml_training_samples(settings, uid, labeled_only=True, limit=8000),
        FEATURE_ORDER,
    )
    if sX is not None and sY is not None:
        parts_x.append(sX)
        parts_y.append(sY)

    if not parts_x:
        return {"ok": False, "error": "no_training_rows"}

    Xtr = np.vstack(parts_x)
    ytr = np.concatenate(parts_y)
    xgb_ok = model.train(Xtr, ytr)

    lstm_ok = False
    if train_lstm and getattr(settings, "ml_use_lstm", False):
        lstm_ok = train_lstm_on_dataframes(settings, frames, horizon=h)

    try:
        from ml_model import invalidate_model_cache

        invalidate_model_cache()
    except Exception:
        pass

    return {
        "ok": bool(xgb_ok),
        "xgb_ok": xgb_ok,
        "lstm_ok": lstm_ok,
        "n_rows": int(len(Xtr)),
        "symbols": list(frames.keys()),
    }
