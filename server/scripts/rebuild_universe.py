#!/usr/bin/env python3
"""Rebuild the dynamic trading universe by ranking candidates on liquidity + volatility.

Why this exists:
  Hard-coding a watchlist in ``SCAN_ASSETS`` means we never adapt to the names
  that are *currently* worth scanning. Cheap stocks dry up, breakout names drop
  off; the static list silently rots. This script pulls a candidate seed list
  (Alpaca tradable equities by default, or ``DYNAMIC_UNIVERSE_SEED`` for a
  manual seed), measures 30d ADV (avg daily $ volume) and 14d ATR%, drops
  symbols outside the configured liquidity / volatility band, and writes the
  top-N by composite score to ``DYNAMIC_UNIVERSE_PATH``.

Run from repo:
    cd server && python scripts/rebuild_universe.py

Then enable ``DYNAMIC_UNIVERSE_ENABLED=1`` in ``.env`` so ``Settings.scan_assets_list``
merges the rebuilt symbols into the live scanner. Crypto symbols are skipped
because Alpaca crypto liquidity numbers are unreliable for ranking.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd  # noqa: F401  (downstream type hints)
from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

from alpaca_universe import fetch_tradable_universe_symbols
from config import get_settings
from market_bars import fetch_bars_dataframes_batch
from symbols import is_crypto_symbol


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Rebuild the dynamic trading universe (ADV + ATR scoring).",
    )
    p.add_argument(
        "--max-candidates",
        type=int,
        default=400,
        help="Hard cap on candidate seed list size (default 400 to bound API usage).",
    )
    p.add_argument(
        "--days",
        type=int,
        default=30,
        help="Lookback window for ADV and ATR (default 30 daily bars).",
    )
    p.add_argument(
        "--mode",
        choices=("paper", "live"),
        default="paper",
        help="Alpaca data mode (paper or live).",
    )
    p.add_argument(
        "--out",
        type=str,
        default="",
        help="Override output path. Defaults to settings.dynamic_universe_path.",
    )
    p.add_argument(
        "--include-current-scan",
        action="store_true",
        help="Always keep the symbols already in SCAN_ASSETS even if they fail filters.",
    )
    return p.parse_args()


def _resolve_seed(args: argparse.Namespace) -> list[str]:
    s = get_settings()
    seed_raw = (getattr(s, "dynamic_universe_seed", "") or "").strip()
    if seed_raw:
        seed = [
            tok.strip().upper()
            for tok in seed_raw.replace(";", ",").split(",")
            if tok.strip()
        ]
    else:
        seed = list(fetch_tradable_universe_symbols(s, args.mode))
    out: list[str] = []
    seen: set[str] = set()
    for sym in seed:
        if not sym or is_crypto_symbol(sym):
            continue
        u = sym.upper()
        if u in seen:
            continue
        seen.add(u)
        out.append(u)
        if len(out) >= max(1, int(args.max_candidates)):
            break
    return out


def _atr_pct(df: pd.DataFrame, period: int = 14) -> float | None:
    if df is None or df.empty or len(df) < period + 1:
        return None
    high = df["high"].astype(float).to_numpy()
    low = df["low"].astype(float).to_numpy()
    close = df["close"].astype(float).to_numpy()
    prev_close = np.concatenate([[close[0]], close[:-1]])
    tr = np.maximum(
        high - low,
        np.maximum(np.abs(high - prev_close), np.abs(low - prev_close)),
    )
    if tr.size < period:
        return None
    atr = float(np.mean(tr[-period:]))
    last = float(close[-1])
    if last <= 0 or not np.isfinite(atr):
        return None
    return atr / last


def _adv_usd(df: pd.DataFrame, period: int = 30) -> float | None:
    if df is None or df.empty:
        return None
    closes = df["close"].astype(float).tail(period).to_numpy()
    vols = df["volume"].astype(float).tail(period).to_numpy() if "volume" in df.columns else None
    if vols is None or vols.size == 0 or closes.size == 0:
        return None
    n = min(closes.size, vols.size)
    if n == 0:
        return None
    dollar_vol = closes[-n:] * vols[-n:]
    val = float(np.mean(dollar_vol))
    if not np.isfinite(val):
        return None
    return val


def _score(adv_usd: float, atr_pct: float, atr_lo: float, atr_hi: float) -> float:
    """Composite rank: log-liquidity × volatility-fit × inverse-distance to band center.

    Why log: $ volume spans many decades; raw values would let SPY swamp every
    other name. Volatility-fit penalises symbols that crawl (ATR < lo) or
    explode (ATR > hi) so the universe stays in the sweet spot for our fixed
    risk-per-trade sizing.
    """
    liq = float(np.log10(max(adv_usd, 1.0)))
    if atr_pct < atr_lo or atr_pct > atr_hi:
        fit = 0.5
    else:
        center = 0.5 * (atr_lo + atr_hi)
        spread = max(1e-9, atr_hi - atr_lo)
        fit = 1.0 - (abs(atr_pct - center) / (0.5 * spread))
        fit = max(0.5, min(1.0, fit))
    return round(liq * fit, 4)


def main() -> int:
    args = _parse_args()
    s = get_settings()

    candidates = _resolve_seed(args)
    if args.include_current_scan:
        for sym in s.scan_assets_list():
            su = sym.upper()
            if su not in candidates and not is_crypto_symbol(su):
                candidates.append(su)

    if not candidates:
        print("No candidate symbols resolved; check Alpaca credentials or DYNAMIC_UNIVERSE_SEED.")
        return 1

    print(f"Scoring {len(candidates)} candidates over {args.days} days …")
    started = time.monotonic()
    tf = TimeFrame(1, TimeFrameUnit.Day)

    BATCH = 80
    rows: list[dict] = []
    min_adv = float(getattr(s, "dynamic_universe_min_adv_usd", 20_000_000.0))
    atr_lo = float(getattr(s, "dynamic_universe_min_atr_pct", 0.012))
    atr_hi = float(getattr(s, "dynamic_universe_max_atr_pct", 0.08))
    keep_anyway = (
        {sym.upper() for sym in s.scan_assets_list()} if args.include_current_scan else set()
    )

    for i in range(0, len(candidates), BATCH):
        chunk = candidates[i : i + BATCH]
        try:
            frames = fetch_bars_dataframes_batch(
                chunk,
                args.mode,
                tf,
                settings=s,
                lookback_days=int(args.days),
                use_cache=False,
            )
        except Exception as ex:
            print(f"  batch {i}: fetch failed: {ex}")
            continue
        for sym in chunk:
            df = frames.get(sym)
            adv = _adv_usd(df, period=int(args.days))
            atr = _atr_pct(df, period=14)
            if adv is None or atr is None:
                continue
            keeper = sym in keep_anyway
            if not keeper and adv < min_adv:
                continue
            if not keeper and (atr < atr_lo or atr > atr_hi):
                continue
            rows.append(
                {
                    "symbol": sym,
                    "adv_usd": round(adv, 2),
                    "atr_pct": round(atr, 5),
                    "score": _score(adv, atr, atr_lo, atr_hi),
                    "keeper": keeper,
                }
            )

    rows.sort(key=lambda r: (-int(bool(r.get("keeper"))), -float(r["score"])))
    target = int(getattr(s, "dynamic_universe_size", 80))
    top = rows[: max(5, target)]

    out_path = Path(args.out) if args.out else Path(s.dynamic_universe_path)
    if not out_path.is_absolute():
        out_path = ROOT / out_path
    payload = {
        "rebuilt_at": datetime.now(timezone.utc).isoformat(),
        "candidates_evaluated": len(candidates),
        "filters": {
            "min_adv_usd": min_adv,
            "atr_pct_band": [atr_lo, atr_hi],
            "size": target,
        },
        "symbols": [
            {k: v for k, v in row.items() if k != "keeper"} for row in top
        ],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    elapsed = time.monotonic() - started
    print(
        f"Wrote {len(top)} symbols → {out_path} "
        f"(from {len(rows)} survivors, {elapsed:.1f}s elapsed)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
