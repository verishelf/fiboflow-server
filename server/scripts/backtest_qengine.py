#!/usr/bin/env python3
"""Run simple benchmark backtest on SCAN_ASSETS[0] (OHLCV from Alpaca).

cd server && python scripts/backtest_qengine.py
"""

from __future__ import annotations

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


def main() -> None:
    s = get_settings()
    sym = s.scan_assets_list()[0]
    mode = "paper"
    df = fetch_bars_dataframes_batch(
        [sym],
        mode,
        TimeFrame(5, TimeFrameUnit.Minute),
        settings=s,
        lookback_days=30,
        copy_cached=False,
    ).get(sym)
    out = simple_long_only_backtest(df, horizon=int(getattr(s, "ml_label_horizon", 3)))
    print(json.dumps({**out, "symbol": sym}, indent=2, default=str))


if __name__ == "__main__":
    main()
