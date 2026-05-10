#!/usr/bin/env python3
"""Run simple benchmark backtest on SCAN_ASSETS[0] (OHLCV from Alpaca).

cd server && python scripts/backtest_qengine.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

from config import get_settings  # noqa: E402
from market_bars import fetch_bars_dataframes_batch  # noqa: E402
from qengine.backtesting.simple import simple_long_only_backtest  # noqa: E402


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Simple long-only benchmark on Alpaca bars.")
    p.add_argument(
        "--symbol",
        type=str,
        default="",
        help="Single symbol to test. Ignored if --all is set.",
    )
    p.add_argument(
        "--all",
        action="store_true",
        help="Backtest every symbol in SCAN_ASSETS.",
    )
    return p.parse_args()


def main() -> None:
    args = _parse_args()
    s = get_settings()
    assets = s.scan_assets_list()
    if args.symbol.strip():
        assets = [args.symbol.strip()]
    elif not args.all and assets:
        assets = [assets[0]]

    mode = "paper"
    tf = TimeFrame(5, TimeFrameUnit.Minute)
    hz = int(getattr(s, "ml_label_horizon", 3))
    batch = fetch_bars_dataframes_batch(
        assets,
        mode,
        tf,
        settings=s,
        lookback_days=30,
        copy_cached=False,
    )
    results: list[dict] = []
    for sym in assets:
        df = batch.get(sym)
        out = simple_long_only_backtest(df, horizon=hz)
        results.append({**out, "symbol": sym})

    if len(results) == 1:
        print(json.dumps(results[0], indent=2, default=str))
    else:
        print(json.dumps({"backtests": results}, indent=2, default=str))


if __name__ == "__main__":
    main()
