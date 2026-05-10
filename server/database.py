"""Supabase PostgREST via httpx — avoids heavy native client deps.
Also keeps an in-memory trade ring buffer so /trades works without Supabase or when DB insert fails.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any

import httpx

from config import Settings
import credential_vault
from symbols import normalize_symbol

logger = logging.getLogger(__name__)

_ALPACA_CRED_COLS = (
    "alpaca_paper_key",
    "alpaca_paper_secret",
    "alpaca_live_key",
    "alpaca_live_secret",
)


def _fernet(settings: Settings):
    return credential_vault.fernet_or_none(settings.fiboflow_credentials_fernet_key)


def _hydrate_trading_settings_row(settings: Settings, row: dict[str, Any]) -> dict[str, Any]:
    if not row:
        return row
    out = dict(row)
    f = _fernet(settings)
    blob = out.get("alpaca_credentials_enc")
    if f and blob and str(blob).strip():
        out = credential_vault.merge_into_row_decrypted(out, f, str(blob).strip())
    return out


def _maybe_encrypt_trading_settings_payload(
    settings: Settings,
    user_id: str,
    row: dict[str, Any],
) -> dict[str, Any]:
    f = _fernet(settings)
    if not f:
        return row
    if not any(k in row and row.get(k) is not None for k in _ALPACA_CRED_COLS):
        return row
    base = {k: "" for k in _ALPACA_CRED_COLS}
    existing = load_settings_row(settings, user_id)
    if existing:
        for k in _ALPACA_CRED_COLS:
            base[k] = str(existing.get(k) or "")
    for k in _ALPACA_CRED_COLS:
        if k in row and row[k] is not None:
            base[k] = str(row[k] or "")
    blob = credential_vault.encrypt_credentials_blob(f, base)
    payload = {k: v for k, v in row.items() if k not in _ALPACA_CRED_COLS}
    payload["alpaca_credentials_enc"] = blob
    for k in _ALPACA_CRED_COLS:
        payload[k] = None
    return payload

_HTTPX: httpx.Client | None = None


def _http_client() -> httpx.Client:
    global _HTTPX
    if _HTTPX is None:
        _HTTPX = httpx.Client(
            timeout=15.0,
            limits=httpx.Limits(max_connections=32, max_keepalive_connections=16),
        )
    return _HTTPX

_MEMORY_TRADES: list[dict[str, Any]] = []
_MEMORY_LIMIT = 400

_MEMORY_ASSET_AI: dict[str, list[dict[str, Any]]] = {}
_MEMORY_ASSET_AI_LIMIT = 200

_MEMORY_TRADER_ACTIVITY: list[dict[str, Any]] = []
_MEMORY_TRADER_ACTIVITY_LIMIT = 2500


def parse_trade_created_at(t: dict[str, Any]) -> datetime | None:
    """Parse trade row created_at to timezone-aware UTC datetime."""
    raw = t.get("created_at")
    if raw is None:
        return None
    try:
        s = str(raw).replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _api_key(settings: Settings) -> str:
    """Prefer service_role for server writes; fallback to publishable/anon if you use open RLS."""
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
    u = settings.supabase_url.rstrip("/")
    return f"{u}/rest/v1"


def _memory_filter(
    user_id: str,
    strategy: str | None,
    paper_or_live: str | None,
    limit: int,
) -> list[dict[str, Any]]:
    rows = [t for t in _MEMORY_TRADES if str(t.get("user_id")) == str(user_id)]
    if strategy:
        rows = [t for t in rows if t.get("strategy") == strategy]
    if paper_or_live:
        rows = [t for t in rows if t.get("paper_or_live") == paper_or_live]
    return rows[:limit]


def insert_trade(
    settings: Settings,
    user_id: str,
    strategy: str,
    paper_or_live: str,
    side: str,
    symbol: str,
    qty: float,
    price: float | None,
    pnl: float | None,
    status: str,
    external_id: str | None = None,
    *,
    confidence: float | None = None,
    asset_score: float | None = None,
    regime: str | None = None,
    session: str | None = None,
    risk_used: float | None = None,
    decision: dict[str, Any] | None = None,
) -> None:
    global _MEMORY_TRADES
    created = datetime.now(timezone.utc).isoformat()
    tid = str(uuid.uuid4())
    full: dict[str, Any] = {
        "id": tid,
        "user_id": user_id,
        "strategy": strategy,
        "paper_or_live": paper_or_live,
        "side": side,
        "symbol": symbol,
        "qty": qty,
        "price": price,
        "pnl": pnl,
        "status": status,
        "external_id": external_id,
        "created_at": created,
    }
    if confidence is not None:
        full["confidence"] = confidence
    if asset_score is not None:
        full["asset_score"] = asset_score
    if regime is not None:
        full["regime"] = regime
    if session is not None:
        full["session"] = session
    if risk_used is not None:
        full["risk_used"] = risk_used
    if decision:
        full["decision_json"] = decision
    _MEMORY_TRADES.insert(0, full)
    if len(_MEMORY_TRADES) > _MEMORY_LIMIT:
        _MEMORY_TRADES = _MEMORY_TRADES[:_MEMORY_LIMIT]

    if not _supabase_ready(settings):
        return
    allowed_db = {
        "user_id",
        "strategy",
        "paper_or_live",
        "side",
        "symbol",
        "qty",
        "price",
        "pnl",
        "status",
        "external_id",
        "confidence",
        "asset_score",
        "regime",
        "session",
        "risk_used",
        "decision_json",
    }
    row = {k: v for k, v in full.items() if k in allowed_db and v is not None}
    url = f"{_base(settings)}/trades"
    try:
        r = _http_client().post(url, headers=_headers(settings), json=row)
        r.raise_for_status()
    except Exception:
        pass


def upsert_performance(
    settings: Settings,
    user_id: str,
    strategy: str,
    win_rate: float,
    drawdown: float,
    total_pnl: float,
    trades_count: int,
) -> None:
    if not _supabase_ready(settings):
        return
    payload = {
        "user_id": user_id,
        "strategy": strategy,
        "win_rate": win_rate,
        "drawdown": drawdown,
        "total_pnl": total_pnl,
        "trades_count": trades_count,
    }
    url = f"{_base(settings)}/performance_metrics"
    h = {
        **_headers(settings),
        "Prefer": "resolution=merge-duplicates",
    }
    try:
        r = _http_client().post(
            url,
            headers=h,
            json=payload,
            params={"on_conflict": "user_id,strategy"},
        )
        r.raise_for_status()
    except Exception:
        pass


def fetch_trades(
    settings: Settings,
    user_id: str,
    strategy: str | None = None,
    paper_or_live: str | None = None,
    limit: int = 100,
    *,
    since_utc: datetime | None = None,
    until_utc: datetime | None = None,
) -> list[dict[str, Any]]:
    pool = min(2000, max(limit, limit * 25 if (since_utc or until_utc) else limit * 2))
    mem = _memory_filter(user_id, strategy, paper_or_live, pool)
    db_rows: list[dict[str, Any]] = []
    if _supabase_ready(settings):
        params: dict[str, str] = {
            "user_id": f"eq.{user_id}",
            "order": "created_at.desc",
            "limit": str(pool),
        }
        if strategy:
            params["strategy"] = f"eq.{strategy}"
        if paper_or_live:
            params["paper_or_live"] = f"eq.{paper_or_live}"
        url = f"{_base(settings)}/trades"
        try:
            r = _http_client().get(url, headers=_headers(settings), params=params)
            r.raise_for_status()
            data = r.json()
            db_rows = data if isinstance(data, list) else []
        except Exception:
            db_rows = []

    merged: list[dict[str, Any]] = []
    seen: set[str] = set()

    def key_for(t: dict[str, Any]) -> str:
        ext = t.get("external_id")
        if ext is not None and str(ext).strip():
            return f"ext:{ext}"
        tid = t.get("id")
        if tid is not None and str(tid).strip():
            return f"id:{tid}"
        # Avoid collapsing distinct rows when id/external_id missing (use rich fallback).
        c = str(t.get("created_at") or "")
        sym = str(t.get("symbol") or "")
        side = str(t.get("side") or "")
        strat = str(t.get("strategy") or "")
        qty = str(t.get("qty") or "")
        pr = str(t.get("price") or "")
        pol = str(t.get("paper_or_live") or "")
        st = str(t.get("status") or "")
        pnl = str(t.get("pnl") if t.get("pnl") is not None else "")
        return f"fb:{c}|{sym}|{side}|{strat}|{qty}|{pr}|{pol}|{st}|{pnl}"

    for t in sorted(
        [*db_rows, *mem],
        key=lambda x: str(x.get("created_at") or ""),
        reverse=True,
    ):
        k = key_for(t)
        if k in seen:
            continue
        seen.add(k)
        merged.append(t)
        if len(merged) >= pool:
            break

    if since_utc or until_utc:
        filtered: list[dict[str, Any]] = []
        for t in merged:
            dt = parse_trade_created_at(t)
            if dt is None:
                continue
            if since_utc is not None and dt < since_utc:
                continue
            if until_utc is not None and dt > until_utc:
                continue
            filtered.append(t)
        merged = filtered

    return merged[:limit]


def insert_ai_learning_suggestion(
    settings: Settings,
    user_id: str,
    *,
    strategy_win_rates: dict[str, Any],
    scoring_adjustments: dict[str, Any],
    recommended_position_size: dict[str, Any],
    market_conditions: dict[str, Any],
) -> dict[str, Any] | None:
    if not _supabase_ready(settings):
        return None
    payload = {
        "user_id": user_id,
        "strategy_win_rates": strategy_win_rates,
        "scoring_adjustments": scoring_adjustments,
        "recommended_position_size": recommended_position_size,
        "market_conditions": market_conditions,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    url = f"{_base(settings)}/ai_learning_suggestions"
    h = {**_headers(settings), "Prefer": "return=representation"}
    try:
        r = _http_client().post(url, headers=h, json=payload)
        r.raise_for_status()
        data = r.json()
        if isinstance(data, list) and data:
            return data[0]
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return None


def fetch_latest_ai_learning_suggestion(
    settings: Settings,
    user_id: str,
) -> dict[str, Any] | None:
    if not _supabase_ready(settings):
        return None
    params = {
        "user_id": f"eq.{user_id}",
        "order": "created_at.desc",
        "limit": "1",
    }
    url = f"{_base(settings)}/ai_learning_suggestions"
    try:
        r = _http_client().get(url, headers=_headers(settings), params=params)
        r.raise_for_status()
        data = r.json()
        if isinstance(data, list) and data:
            return data[0]
    except Exception:
        pass
    return None


def fetch_performance_all(settings: Settings, user_id: str) -> list[dict[str, Any]]:
    if not _supabase_ready(settings):
        return []
    params = {"user_id": f"eq.{user_id}"}
    url = f"{_base(settings)}/performance_metrics"
    try:
        with httpx.Client(timeout=15.0) as client:
            r = client.get(url, headers=_headers(settings), params=params)
            r.raise_for_status()
            data = r.json()
            return data if isinstance(data, list) else []
    except Exception:
        return []


def persist_settings_row(settings: Settings, user_id: str, row: dict[str, Any]) -> None:
    if not _supabase_ready(settings):
        return
    row_e = _maybe_encrypt_trading_settings_payload(settings, str(user_id), dict(row))
    payload = {"user_id": user_id, **row_e}
    url = f"{_base(settings)}/trading_settings"
    h = {**_headers(settings), "Prefer": "resolution=merge-duplicates"}
    try:
        r = _http_client().post(url, headers=h, json=payload, params={"on_conflict": "user_id"})
        r.raise_for_status()
    except Exception:
        pass


def load_settings_row(settings: Settings, user_id: str) -> dict[str, Any] | None:
    if not _supabase_ready(settings):
        return None
    params = {"user_id": f"eq.{user_id}", "limit": "1"}
    url = f"{_base(settings)}/trading_settings"
    try:
        r = _http_client().get(url, headers=_headers(settings), params=params)
        r.raise_for_status()
        data = r.json()
        if isinstance(data, list) and data:
            return _hydrate_trading_settings_row(settings, data[0])
    except Exception:
        pass
    return None


def ensure_user_row(settings: Settings, user_id: str, email: str | None = None) -> None:
    if not _supabase_ready(settings):
        return
    payload = {
        "id": str(user_id),
        "email": (email or "").strip() or None,
    }
    url = f"{_base(settings)}/users"
    h = {**_headers(settings), "Prefer": "resolution=merge-duplicates"}
    try:
        r = _http_client().post(url, headers=h, json=payload, params={"on_conflict": "id"})
        r.raise_for_status()
    except Exception:
        pass


def upsert_asset_ai_snapshots(
    settings: Settings,
    user_id: str,
    paper_or_live: str,
    rows: list[dict[str, Any]],
) -> None:
    """Persist last AI ranking per symbol for dashboards / auditing."""
    uid = str(user_id)
    mem = []
    for r in rows:
        sym = normalize_symbol(str(r.get("symbol", "")))
        if not sym:
            continue
        row_mem = {
            "user_id": uid,
            "symbol": sym,
            "paper_or_live": paper_or_live,
            "score": r.get("score"),
            "confidence": r.get("confidence"),
            "signal": r.get("signal"),
            "regime": r.get("regime"),
            "ai_selected": bool(r.get("ai_selected")),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        mem.append(row_mem)
    _MEMORY_ASSET_AI[uid] = mem[:_MEMORY_ASSET_AI_LIMIT]

    if not _supabase_ready(settings):
        return
    url = f"{_base(settings)}/asset_ai_snapshots"
    h = {
        **_headers(settings),
        "Prefer": "resolution=merge-duplicates",
    }
    for payload in mem:
        try:
            r = _http_client().post(
                url,
                headers=h,
                json=payload,
                params={"on_conflict": "user_id,symbol,paper_or_live"},
            )
            r.raise_for_status()
        except Exception:
            pass


def fetch_asset_ai_snapshots(
    settings: Settings,
    user_id: str,
    paper_or_live: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Latest stored rankings (optional; live scores come from GET /ai-assets)."""
    uid = str(user_id)
    if uid in _MEMORY_ASSET_AI:
        rows = _MEMORY_ASSET_AI[uid]
        if paper_or_live:
            rows = [x for x in rows if x.get("paper_or_live") == paper_or_live]
        return rows[:limit]

    if not _supabase_ready(settings):
        return []
    params: dict[str, str] = {
        "user_id": f"eq.{user_id}",
        "order": "updated_at.desc",
        "limit": str(min(limit, 500)),
    }
    if paper_or_live:
        params["paper_or_live"] = f"eq.{paper_or_live}"
    url = f"{_base(settings)}/asset_ai_snapshots"
    try:
        r = _http_client().get(url, headers=_headers(settings), params=params)
        r.raise_for_status()
        data = r.json()
        return data if isinstance(data, list) else []
    except Exception:
        return []


def insert_trader_activity_event(
    settings: Settings,
    user_id: str,
    paper_or_live: str,
    payload: dict[str, Any],
) -> None:
    """Append one trading-loop sample for durable dashboards (Supabase + in-process fallback)."""
    global _MEMORY_TRADER_ACTIVITY
    pol = paper_or_live if paper_or_live in ("paper", "live") else "paper"
    created = datetime.now(timezone.utc).isoformat()
    mem_row = {
        "user_id": str(user_id),
        "paper_or_live": pol,
        "payload": dict(payload),
        "created_at": created,
    }
    _MEMORY_TRADER_ACTIVITY.insert(0, mem_row)
    if len(_MEMORY_TRADER_ACTIVITY) > _MEMORY_TRADER_ACTIVITY_LIMIT:
        _MEMORY_TRADER_ACTIVITY = _MEMORY_TRADER_ACTIVITY[:_MEMORY_TRADER_ACTIVITY_LIMIT]

    if not _supabase_ready(settings):
        return
    url = f"{_base(settings)}/trader_activity_events"
    body = {
        "user_id": str(user_id),
        "paper_or_live": pol,
        "payload": payload,
    }
    try:
        r = _http_client().post(url, headers=_headers(settings), json=body)
        r.raise_for_status()
    except httpx.HTTPStatusError as e:
        hint = ""
        if e.response.status_code == 401:
            hint = (
                " Fix: set SUPABASE_SERVICE_ROLE_KEY to this project's service_role secret "
                "(Dashboard → Project Settings → API), matching SUPABASE_URL; 401 means the JWT was rejected."
            )
        logger.warning(
            "trader_activity_events Supabase insert failed (history will lag until fixed): %s.%s",
            e,
            hint,
        )
    except Exception as e:
        logger.warning(
            "trader_activity_events Supabase insert failed (history will lag until fixed): %s",
            e,
        )


def _event_sort_ts(ev: dict[str, Any]) -> float:
    """Prefer durable insert time, then loop tick ``t``, for stable ordering."""
    for key in ("stored_at", "t"):
        raw = ev.get(key)
        if raw is None:
            continue
        try:
            s = str(raw).replace("Z", "+00:00")
            return datetime.fromisoformat(s).timestamp()
        except (TypeError, ValueError, OSError):
            continue
    return 0.0


def fetch_trader_activity_events(
    settings: Settings,
    user_id: str,
    paper_or_live: str | None,
    limit: int,
) -> tuple[list[dict[str, Any]], str]:
    """Return newest-first loop samples merged from Supabase + memory; adds ``stored_at`` when known."""
    lim = max(1, min(500, int(limit)))
    pol = paper_or_live if paper_or_live in ("paper", "live") else None

    mem = [r for r in _MEMORY_TRADER_ACTIVITY if str(r.get("user_id")) == str(user_id)]
    if pol:
        mem = [r for r in mem if r.get("paper_or_live") == pol]

    db_rows: list[dict[str, Any]] = []
    if _supabase_ready(settings):
        params: dict[str, str] = {
            "user_id": f"eq.{user_id}",
            "order": "created_at.desc",
            "limit": str(min(lim * 2, 500)),
            "select": "payload,created_at",
        }
        if pol:
            params["paper_or_live"] = f"eq.{pol}"
        url = f"{_base(settings)}/trader_activity_events"
        try:
            r = _http_client().get(url, headers=_headers(settings), params=params)
            r.raise_for_status()
            data = r.json()
            db_rows = data if isinstance(data, list) else []
        except Exception:
            db_rows = []

    def _row_to_event(row: dict[str, Any], *, from_db: bool) -> dict[str, Any]:
        payload = row.get("payload")
        if not isinstance(payload, dict):
            payload = {}
        out = dict(payload)
        ca = row.get("created_at")
        if ca:
            out["stored_at"] = str(ca)
        out["_source"] = "supabase" if from_db else "memory"
        return out

    events_acc: list[dict[str, Any]] = []
    seen_eid: set[str] = set()
    seen_t: set[str] = set()

    for row in db_rows:
        pl = row.get("payload")
        if not isinstance(pl, dict):
            continue
        ev = _row_to_event(row, from_db=True)
        eid = str(ev.get("event_id") or "").strip()
        t_loop = str(ev.get("t") or "").strip()
        if eid:
            seen_eid.add(eid)
        if t_loop:
            seen_t.add(t_loop)
        events_acc.append(ev)

    for row in mem:
        pl = row.get("payload")
        if not isinstance(pl, dict):
            continue
        ev = _row_to_event(row, from_db=False)
        eid = str(ev.get("event_id") or "").strip()
        if eid and eid in seen_eid:
            continue
        t_loop = str(ev.get("t") or "").strip()
        if t_loop and t_loop in seen_t:
            continue
        if eid:
            seen_eid.add(eid)
        if t_loop:
            seen_t.add(t_loop)
        events_acc.append(ev)

    events_acc.sort(key=_event_sort_ts, reverse=True)
    events = events_acc[:lim]

    if db_rows and mem:
        src = "supabase+memory"
    elif db_rows:
        src = "supabase"
    else:
        src = "memory"
    return events, src
