#!/usr/bin/env python3
"""Train q-engine move regressor (XGBoost) alongside existing direction classifier.

Run from repo:  cd server && python scripts/train_qengine_models.py

Uses SCAN_ASSETS / same bar fetch as ML retrain. Requires XGBoost + Alpaca keys for live fetch.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

from config import get_settings
from market_bars import fetch_bars_dataframes_batch
from ml_model import train_xgb_on_dataframes
from qengine.models.move_regressor import train_move_on_dataframes
from session_filter import current_session_utc


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Train direction classifier + qengine move regressor on bar history.")
    p.add_argument(
        "--symbols",
        type=str,
        default="",
        help="Comma-separated symbols (Alpaca format). If omitted, uses SCAN_ASSETS from settings.",
    )
    return p.parse_args()


def main() -> None:
    args = _parse_args()
    s = get_settings()
    if str(args.symbols or "").strip():
        syms = [x.strip() for x in str(args.symbols).split(",") if x.strip()]
    else:
        syms = s.scan_assets_list()
    mode = "paper"
    ltf_tf = TimeFrame(5, TimeFrameUnit.Minute)
    frames = fetch_bars_dataframes_batch(
        syms,
        mode,
        ltf_tf,
        settings=s,
        lookback_days=21,
        copy_cached=False,
    )
    hz = int(getattr(s, "ml_label_horizon", 3))
    sess = current_session_utc()
    print("Training direction classifier (existing)...")
    ok_cls = train_xgb_on_dataframes(s, frames, horizon=hz, session=sess)
    print("direction ok:", ok_cls)
    print("Training move regressor (qengine)...")
    ok_mv = train_move_on_dataframes(s, frames, horizon=hz, session=sess)
    print("move reg ok:", ok_mv)


if __name__ == "__main__":
    main()
