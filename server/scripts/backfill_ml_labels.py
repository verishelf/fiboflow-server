#!/usr/bin/env python3
"""Backfill ML training labels by pulling a large historical window per symbol
and re-training the direction classifier + qengine move regressor with full
walk-forward CV.

Why this exists:
  The default retrain only looks back ~21 days, which starves the model when the
  scanner universe rotates or when bar history is sparse. This script widens the
  window, optionally merges in custom symbol lists (e.g. ``--watchlist`` for the
  penny scanner), and persists a snapshot of the trained label distribution so
  drift detection has a baseline to compare against.

Run from repo:
    cd server && python scripts/backfill_ml_labels.py --days 120

Schedule once a day with the bundled wrapper (``backfill_ml_labels.sh``) or
LaunchAgent so the model never goes more than 24h without fresh, longer-window
training data.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

from config import get_settings
from market_bars import fetch_bars_dataframes_batch
from ml_model import (
    XGBoostDirectionModel,
    train_xgb_on_dataframes,
    xgb_model_path,
)
from qengine.models.move_regressor import train_move_on_dataframes
from session_filter import current_session_utc


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Backfill historical ML labels and retrain models with walk-forward CV.",
    )
    p.add_argument(
        "--symbols",
        type=str,
        default="",
        help="Comma-separated symbols. Defaults to SCAN_ASSETS + dashboard universe.",
    )
    p.add_argument(
        "--days",
        type=int,
        default=120,
        help="Calendar days of 5m bar history per symbol (default 120). Capped at 365 by data feed.",
    )
    p.add_argument(
        "--include-watchlist",
        action="store_true",
        help="Include the persistent penny watchlist so micro-cap models stay fresh too.",
    )
    p.add_argument(
        "--mode",
        type=str,
        default="paper",
        choices=("paper", "live"),
        help="Which Alpaca data feed to authenticate against (default paper).",
    )
    return p.parse_args()


def _resolve_symbols(args: argparse.Namespace, settings) -> list[str]:
    syms: list[str] = []
    if str(args.symbols or "").strip():
        syms.extend(x.strip() for x in str(args.symbols).split(",") if x.strip())
    else:
        try:
            syms.extend(settings.scan_assets_list())
        except Exception:
            pass
        try:
            from ai_asset_selector import resolve_dashboard_universe

            extra = resolve_dashboard_universe(settings)
            if extra:
                syms.extend(extra)
        except Exception:
            pass
    if args.include_watchlist:
        try:
            from penny_scanner import load_watchsymbol_strings

            wl = load_watchsymbol_strings(settings)
            if wl:
                syms.extend(wl)
        except Exception:
            pass
    seen: set[str] = set()
    out: list[str] = []
    for s in syms:
        k = (s or "").strip().upper()
        if not k or k in seen:
            continue
        seen.add(k)
        out.append(k)
    return out


def _persist_label_snapshot(settings, frames: dict, horizon: int, sess: str) -> None:
    """Snapshot the label histogram per symbol so drift detection has a baseline."""
    model = XGBoostDirectionModel(settings)
    by_symbol: dict[str, dict] = {}
    pooled_y: list[int] = []
    for sym, df in frames.items():
        try:
            X, y = model.build_training_matrix(
                df,
                horizon=horizon,
                session=sess,
                symbol=sym,
                settings=settings,
            )
        except Exception:
            X, y = (None, None)
        if X is None or y is None:
            by_symbol[sym] = {"n_samples": 0, "p_up": None}
            continue
        by_symbol[sym] = {
            "n_samples": int(len(y)),
            "p_up": float(np.mean(y == 1)) if len(y) else None,
        }
        pooled_y.extend(int(v) for v in y.tolist())
    snap = {
        "saved_at": time.time(),
        "horizon": int(horizon),
        "session": sess,
        "n_pooled": len(pooled_y),
        "p_up_pooled": float(np.mean(pooled_y == np.int32(1))) if pooled_y else None,
        "by_symbol": by_symbol,
    }
    out_path = xgb_model_path(settings).parent / "label_backfill.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(snap, indent=2), encoding="utf-8")
    print(f"label snapshot -> {out_path} (pooled n={len(pooled_y)})")


def main() -> None:
    args = _parse_args()
    settings = get_settings()
    syms = _resolve_symbols(args, settings)
    if not syms:
        print("no symbols resolved; aborting", file=sys.stderr)
        sys.exit(2)
    days = max(14, min(int(args.days), 365))
    print(f"backfilling {len(syms)} symbols, {days}d of 5m bars, mode={args.mode}")

    tf = TimeFrame(5, TimeFrameUnit.Minute)
    frames = fetch_bars_dataframes_batch(
        syms,
        args.mode,
        tf,
        settings=settings,
        lookback_days=days,
        copy_cached=False,
    )
    frames = {sym: df for sym, df in frames.items() if df is not None and not getattr(df, "empty", True)}
    if not frames:
        print("no bars returned; aborting", file=sys.stderr)
        sys.exit(3)

    horizon = int(getattr(settings, "ml_label_horizon", 3) or 3)
    sess = current_session_utc()

    _persist_label_snapshot(settings, frames, horizon, sess)

    print("training direction classifier with walk-forward CV...")
    promoted_cls = train_xgb_on_dataframes(settings, frames, horizon=horizon, session=sess)
    print("direction promoted:", promoted_cls)

    print("training qengine move regressor...")
    promoted_mv = train_move_on_dataframes(settings, frames, horizon=horizon, session=sess)
    print("move regressor ok:", promoted_mv)

    print("done")


if __name__ == "__main__":
    main()
