"""Daily penny stock scanner: Alpaca snapshots + filters, scored watchlist for FiboFlow."""

from __future__ import annotations

import json
import logging
import math
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest, StockSnapshotRequest
from alpaca.data.timeframe import TimeFrame
from alpaca.trading.client import TradingClient
from alpaca.trading.enums import AssetClass, AssetExchange, AssetStatus
from alpaca.trading.requests import GetAssetsRequest

from config import Settings
from market_bars import stock_feed_for_settings

_LOG = logging.getLogger(__name__)

VOLUME_WEIGHT = 0.4
MOMENTUM_WEIGHT = 0.4
VOLATILITY_WEIGHT = 0.2

_ALLOWED_EXCHANGES = frozenset({AssetExchange.NASDAQ, AssetExchange.NYSE})


@dataclass
class PennyWatchlistRow:
    symbol: str
    price: float
    volume: float
    change_percent: float
    score: float
    avg_volume_sma20: float | None = None
    spread_pct: float | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "symbol": self.symbol,
            "price": round(self.price, 6),
            "volume": round(self.volume, 2),
            "changePercent": round(self.change_percent, 4),
            "score": round(self.score, 6),
        }
        if self.avg_volume_sma20 is not None:
            d["avgVolumeSma20"] = round(self.avg_volume_sma20, 2)
        if self.spread_pct is not None:
            d["spreadPct"] = round(self.spread_pct, 6)
        return d


@dataclass
class PennyScanResult:
    rows: list[PennyWatchlistRow]
    symbols_considered: int
    symbols_snapshotted: int
    exclusion_counts: dict[str, int]
    exclusion_samples: dict[str, list[str]]
    raw_log_path: str | None = None


def _penny_data_dir() -> Path:
    return Path(__file__).resolve().parent / "data"


def penny_watchlist_path() -> Path:
    return _penny_data_dir() / "penny_watchlist.json"


def _credentials(settings: Settings, paper_or_live: str) -> tuple[str, str]:
    if paper_or_live == "live":
        return settings.alpaca_live_key, settings.alpaca_live_secret
    return settings.alpaca_paper_key, settings.alpaca_paper_secret


def _trading_client(settings: Settings, paper_or_live: str) -> TradingClient | None:
    key, secret = _credentials(settings, paper_or_live)
    if not key or not secret:
        return None
    paper = paper_or_live != "live"
    return TradingClient(key.strip(), secret.strip(), paper=paper)


def _stock_hist(settings: Settings, paper_or_live: str) -> StockHistoricalDataClient | None:
    key, secret = _credentials(settings, paper_or_live)
    if not key or not secret:
        return None
    return StockHistoricalDataClient(key.strip(), secret.strip())


def fetch_nyse_nasdaq_symbols(settings: Settings, paper_or_live: str) -> list[tuple[str, AssetExchange]]:
    """(symbol, exchange) for tradable US equities on NYSE or NASDAQ only."""
    client = _trading_client(settings, paper_or_live)
    if client is None:
        return []
    req = GetAssetsRequest(status=AssetStatus.ACTIVE, asset_class=AssetClass.US_EQUITY)
    out: list[tuple[str, AssetExchange]] = []
    try:
        for a in client.get_all_assets(req):
            if not getattr(a, "tradable", False):
                continue
            ex = getattr(a, "exchange", None)
            if ex not in _ALLOWED_EXCHANGES:
                continue
            sym = (a.symbol or "").strip().upper()
            if not sym or "." in sym:
                continue
            out.append((sym, ex))
    except Exception as e:
        _LOG.warning("penny scan: asset list failed: %s", e)
        return []
    return out


def _snapshot_price_volume(
    snap: Any,
) -> tuple[float | None, float | None, float | None, float | None, float | None]:
    """Returns price, day_volume, prev_close, prev_volume, intraday_range_frac."""
    price = None
    day_vol = None
    prev_close = None
    prev_vol = None
    hi = lo = None
    if getattr(snap, "latest_trade", None):
        try:
            price = float(snap.latest_trade.price)
        except (TypeError, ValueError):
            pass
    db = getattr(snap, "daily_bar", None)
    if db is not None:
        try:
            if price is None:
                price = float(db.close)
            day_vol = float(db.volume) if db.volume is not None else day_vol
            hi = float(db.high)
            lo = float(db.low)
        except (TypeError, ValueError):
            pass
    pdb = getattr(snap, "previous_daily_bar", None)
    if pdb is not None:
        try:
            prev_close = float(pdb.close)
            prev_vol = float(pdb.volume) if pdb.volume is not None else None
        except (TypeError, ValueError):
            pass
    rng_frac = None
    if price and hi and lo and prev_close and prev_close > 0:
        rng_frac = (hi - lo) / prev_close
    return price, day_vol, prev_close, prev_vol, rng_frac


def _spread_pct(snap: Any) -> float | None:
    q = getattr(snap, "latest_quote", None)
    if q is None:
        return None
    try:
        bid = float(q.bid_price)
        ask = float(q.ask_price)
    except (TypeError, ValueError):
        return None
    if bid <= 0 or ask <= 0:
        return None
    mid = (bid + ask) / 2.0
    if mid <= 0:
        return None
    return (ask - bid) / mid


def _mean_daily_volume(bars: list[Any]) -> float | None:
    if not bars:
        return None
    vols: list[float] = []
    for b in bars[-22:]:
        try:
            vols.append(float(b.volume))
        except (TypeError, ValueError):
            continue
    if not vols:
        return None
    return sum(vols) / len(vols)


def _fetch_sma20_batch(
    client: StockHistoricalDataClient,
    symbols: list[str],
    settings: Settings,
) -> dict[str, float]:
    if not symbols:
        return {}
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=45)
    feed = stock_feed_for_settings(settings)
    out: dict[str, float] = {}
    chunk = max(5, int(getattr(settings, "penny_bars_chunk", 40)))
    for i in range(0, len(symbols), chunk):
        part = symbols[i : i + chunk]
        try:
            req = StockBarsRequest(
                symbol_or_symbols=part,
                timeframe=TimeFrame.Day,
                start=start,
                end=end,
                feed=feed,
            )
            res = client.get_stock_bars(req)
        except Exception as e:
            _LOG.debug("penny sma batch fail %s: %s", part[:3], e)
            continue
        if isinstance(res, dict):
            raw = res.get("data") or res
        else:
            raw = getattr(res, "data", None) or {}
        for sym, blist in raw.items():
            m = _mean_daily_volume(list(blist))
            if m is not None:
                out[str(sym).upper()] = m
        time.sleep(float(getattr(settings, "penny_request_pause_sec", 0.15)))
    return out


def scan_penny_stocks(
    settings: Settings,
    paper_or_live: str,
    *,
    log: logging.Logger | None = None,
) -> PennyScanResult:
    """
    Full market scan: NYSE/NASDAQ only, price $0.30–$5, liquidity & momentum rules, top 10 by score.
    """
    lg = log or _LOG
    ex_counts: dict[str, int] = {}
    ex_samples: dict[str, list[str]] = {}

    def ex(reason: str, sym: str) -> None:
        ex_counts[reason] = ex_counts.get(reason, 0) + 1
        if reason not in ex_samples:
            ex_samples[reason] = []
        if len(ex_samples[reason]) < 8:
            ex_samples[reason].append(sym)

    hist = _stock_hist(settings, paper_or_live)
    if hist is None:
        lg.warning("Penny scan: no Alpaca market data credentials")
        return PennyScanResult([], 0, 0, ex_counts, ex_samples)

    assets = fetch_nyse_nasdaq_symbols(settings, paper_or_live)
    max_uni = int(getattr(settings, "penny_max_universe_symbols", 5000))
    if len(assets) > max_uni:
        assets = assets[:max_uni]

    sym_ex = {s: ex for s, ex in assets}
    symbols = [s for s, _ in assets]
    lg.info("Penny scan: %s NYSE/NASDAQ symbols (capped=%s)", len(symbols), max_uni)

    chunk = max(10, int(getattr(settings, "penny_snapshot_chunk", 80)))
    pause = float(getattr(settings, "penny_request_pause_sec", 0.15))
    feed = stock_feed_for_settings(settings)

    min_p = float(getattr(settings, "penny_min_price", 0.30))
    max_p = float(getattr(settings, "penny_max_price", 5.0))
    min_avg_v = float(getattr(settings, "penny_min_avg_volume", 1_000_000))
    max_spread = float(getattr(settings, "penny_max_spread_pct", 0.025))
    mom_pct = float(getattr(settings, "penny_momentum_pct", 0.03))
    vol_spike = float(getattr(settings, "penny_volume_spike_ratio", 1.5))

    candidates: list[dict[str, Any]] = []
    snapshotted = 0

    for i in range(0, len(symbols), chunk):
        part = symbols[i : i + chunk]
        try:
            req = StockSnapshotRequest(symbol_or_symbols=part, feed=feed)
            snaps = hist.get_stock_snapshot(req)
        except Exception as e:
            lg.warning("penny snapshot chunk error: %s", e)
            time.sleep(pause)
            continue
        if not isinstance(snaps, dict):
            time.sleep(pause)
            continue
        for sym in part:
            su = sym.upper()
            snap = snaps.get(sym) or snaps.get(su)
            if snap is None:
                ex("no_snapshot", su)
                continue
            snapshotted += 1
            price, day_vol, prev_close, prev_vol, rng_frac = _snapshot_price_volume(snap)
            if price is None or price <= 0:
                ex("no_price", su)
                continue
            if price < min_p or price > max_p:
                ex("price_range", su)
                continue
            if prev_close is None or prev_close <= 0:
                ex("no_prev_close", su)
                continue
            chg = (price - prev_close) / prev_close
            sp = _spread_pct(snap)
            if sp is not None and sp > max_spread:
                ex("wide_spread", su)
                continue
            mom_ok = chg >= mom_pct
            vs_ok = False
            if (
                day_vol is not None
                and prev_vol is not None
                and prev_vol > 0
                and day_vol > vol_spike * prev_vol
            ):
                vs_ok = True
            if not mom_ok and not vs_ok:
                ex("momentum_volume", su)
                continue

            vol_for_row = float(day_vol or 0.0)
            candidates.append(
                {
                    "symbol": su,
                    "price": price,
                    "volume": vol_for_row,
                    "change_percent": chg * 100.0,
                    "spread_pct": sp,
                    "prev_vol": float(prev_vol or 0.0),
                    "rng_frac": float(rng_frac or abs(chg)),
                }
            )
        time.sleep(pause)

    if not candidates:
        lg.info("No valid penny stocks found today")
        return PennyScanResult([], len(symbols), snapshotted, ex_counts, ex_samples)

    # SMA20 average volume (min liquidity)
    c_sym = [c["symbol"] for c in candidates]
    sma_map = _fetch_sma20_batch(hist, c_sym, settings)
    passed: list[dict[str, Any]] = []
    for c in candidates:
        su = c["symbol"]
        sma = sma_map.get(su)
        if sma is None:
            pv = c.get("prev_vol") or 0.0
            sma = float(pv) if pv >= min_avg_v else None
        if sma is None or sma < min_avg_v:
            ex("avg_volume", su)
            continue
        c["avg_volume_sma20"] = sma
        passed.append(c)

    if not passed:
        lg.info("No valid penny stocks found today")
        return PennyScanResult([], len(symbols), snapshotted, ex_counts, ex_samples)

    vmax = max(p["volume"] or 0.0 for p in passed) or 1.0
    mmax = max(abs(p["change_percent"]) for p in passed) or 1.0
    rmax = max(float(p["rng_frac"] or 0.0) for p in passed) or 1.0

    rows: list[PennyWatchlistRow] = []
    for p in passed:
        nv = math.log1p(max(0.0, p["volume"])) / math.log1p(vmax)
        nm = min(abs(p["change_percent"]) / mmax, 1.0)
        nr = min(float(p["rng_frac"] or 0.0) / rmax, 1.0)
        sc = VOLUME_WEIGHT * nv + MOMENTUM_WEIGHT * nm + VOLATILITY_WEIGHT * nr
        rows.append(
            PennyWatchlistRow(
                symbol=p["symbol"],
                price=float(p["price"]),
                volume=float(p["volume"]),
                change_percent=float(p["change_percent"]),
                score=sc,
                avg_volume_sma20=float(p["avg_volume_sma20"]),
                spread_pct=p.get("spread_pct"),
            )
        )

    rows.sort(key=lambda r: r.score, reverse=True)
    top_n = max(1, int(getattr(settings, "penny_top_n", 10)))
    top = rows[:top_n]

    lg.info(
        "Penny scan complete: considered=%s snapshotted=%s passed=%s top=%s exclusions=%s",
        len(symbols),
        snapshotted,
        len(passed),
        [r.symbol for r in top],
        dict(ex_counts),
    )
    return PennyScanResult(top, len(symbols), snapshotted, ex_counts, ex_samples)


def persist_watchlist(result: PennyScanResult, *, log: logging.Logger | None = None) -> Path:
    lg = log or _LOG
    path = penny_watchlist_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "pennyWatchlist": [r.to_dict() for r in result.rows],
        "meta": {
            "symbols_considered": result.symbols_considered,
            "symbols_snapshotted": result.symbols_snapshotted,
            "valid_count": len(result.rows),
            "exclusion_counts": result.exclusion_counts,
            "exclusion_samples": result.exclusion_samples,
        },
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    lg.info("Penny watchlist written: %s (%s symbols)", path, len(result.rows))
    return path


def load_watchlist_json() -> dict[str, Any] | None:
    path = penny_watchlist_path()
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def load_watchsymbol_strings() -> list[str]:
    data = load_watchlist_json()
    if not data:
        return []
    raw = data.get("pennyWatchlist") or data.get("penny_watchlist") or []
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for item in raw:
        if isinstance(item, dict) and item.get("symbol"):
            out.append(str(item["symbol"]).strip().upper())
        elif isinstance(item, str):
            out.append(item.strip().upper())
    return [s for s in out if s]


_lock = threading.Lock()
_last_run_day: str | None = None


def run_penny_scan_job(settings: Settings, paper_or_live: str) -> PennyScanResult:
    """Thread-safe entry: scan + persist."""
    result = scan_penny_stocks(settings, paper_or_live, log=_LOG)
    persist_watchlist(result, log=_LOG)
    return result


def maybe_run_scheduled_penny_scan(settings: Settings, paper_or_live: str) -> None:
    """Call from asyncio loop: once per NYSE weekday at configured open time."""
    global _last_run_day
    if not getattr(settings, "penny_scan_scheduler_enabled", False):
        return
    try:
        import zoneinfo

        tz = zoneinfo.ZoneInfo("America/New_York")
    except Exception:
        return
    now = datetime.now(tz)
    if now.weekday() >= 5:
        return
    h = int(getattr(settings, "penny_scan_hour_et", 9))
    m = int(getattr(settings, "penny_scan_minute_et", 30))
    if now.hour != h or not (m <= now.minute < m + 3):
        return
    day_key = now.strftime("%Y-%m-%d")
    with _lock:
        if _last_run_day == day_key:
            return
        _last_run_day = day_key
    try:
        run_penny_scan_job(settings, paper_or_live)
    except Exception as e:
        _LOG.exception("Scheduled penny scan failed: %s", e)
        with _lock:
            _last_run_day = None
