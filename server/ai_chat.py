"""Ephemeral dashboard copilot — OpenAI chat with server-injected account / performance context."""

from __future__ import annotations

import json
from typing import Any

import httpx

from config import Settings

MAX_INCOMING_MESSAGES = 24
MAX_USER_ASSISTANT_CHARS = 8000
MAX_TRADES_IN_CONTEXT = 20
MAX_POSITIONS_IN_CONTEXT = 15


def _trim_messages(messages: list[dict[str, Any]]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for m in messages[-MAX_INCOMING_MESSAGES:]:
        role = str(m.get("role") or "")
        content = str(m.get("content") or "").strip()
        if role not in ("user", "assistant") or not content:
            continue
        out.append({"role": role, "content": content[:MAX_USER_ASSISTANT_CHARS]})
    return out


def summarize_copilot_context(raw: dict[str, Any]) -> dict[str, Any]:
    """
    Compress dashboard context before sending to the model: smaller JSON, richer aggregates,
    fewer redundant fields from positions/account.
    """
    if not raw:
        return {}
    out: dict[str, Any] = {
        "generated_at": raw.get("generated_at"),
        "effective_broker_mode": raw.get("effective_broker_mode"),
        "live_eligibility_snapshot": raw.get("live_eligibility_snapshot"),
        "settings": raw.get("settings"),
    }

    acct = raw.get("account")
    if isinstance(acct, dict):
        out["account"] = {
            k: acct.get(k)
            for k in ("status", "equity", "cash", "buying_power", "portfolio_value", "currency")
            if k in acct
        }

    positions = raw.get("open_positions")
    if isinstance(positions, list):
        slim = []
        for p in positions[:MAX_POSITIONS_IN_CONTEXT]:
            if not isinstance(p, dict):
                continue
            slim.append(
                {
                    "symbol": p.get("symbol"),
                    "qty": p.get("qty"),
                    "side": p.get("side"),
                    "market_value": p.get("market_value"),
                    "unrealized_pl": p.get("unrealized_pl"),
                }
            )
        out["open_positions"] = slim
        out["open_positions_count"] = len(positions)

    out["performance_by_strategy"] = raw.get("performance_by_strategy")

    trades = raw.get("recent_trades")
    summary: dict[str, Any] = {"by_symbol": {}, "by_side": {}, "rows_in_prompt": 0}
    pnl_sum = 0.0
    n_pnl = 0
    if isinstance(trades, list):
        kept = trades[:MAX_TRADES_IN_CONTEXT]
        out["recent_trades"] = kept
        summary["rows_in_prompt"] = len(kept)
        for t in trades:
            if not isinstance(t, dict):
                continue
            sym = str(t.get("symbol") or "?")
            summary["by_symbol"][sym] = int(summary["by_symbol"].get(sym, 0)) + 1
            side = str(t.get("side") or "?")
            summary["by_side"][side] = int(summary["by_side"].get(side, 0)) + 1
            pv = t.get("pnl")
            if pv is not None:
                try:
                    pnl_sum += float(pv)
                    n_pnl += 1
                except (TypeError, ValueError):
                    pass
        if n_pnl:
            summary["pnl_sum_recent"] = round(pnl_sum, 4)
            summary["trades_with_pnl_count"] = n_pnl
        out["recent_trades_summary"] = summary

    out["trader_loop"] = raw.get("trader_loop")
    out["portfolio_curve_1d"] = raw.get("portfolio_curve_1d")
    out["ai_learning_last"] = raw.get("ai_learning_last")
    return out


def run_dashboard_chat(
    settings: Settings,
    *,
    messages: list[dict[str, Any]],
    context: dict[str, Any],
) -> tuple[str | None, str | None]:
    """Returns (assistant_text, error_message)."""
    key = (settings.openai_api_key or "").strip()
    if not key:
        return None, "OpenAI API key not configured on server"

    model = (settings.openai_model or "gpt-4-turbo").strip() or "gpt-4-turbo"
    trimmed = _trim_messages(messages)
    if not trimmed or trimmed[-1]["role"] != "user":
        return None, "Last message must be a non-empty user message"

    compact = summarize_copilot_context(context)
    ctx_json = json.dumps(compact, default=str)
    if len(ctx_json) > 28000:
        ctx_json = ctx_json[:28000] + "…"

    system = (
        "You are Fiboflow Copilot, a concise assistant for this user's Fiboflow trading dashboard.\n"
        "You receive JSON context (account, positions, performance, recent trades, trader loop snapshot, "
        "portfolio curve sample, app settings). Infer trends and risks; give cautious, actionable ideas.\n"
        "This is not personalized financial advice. When data is missing or uncertain, say so plainly.\n"
        "Use short paragraphs or brief bullets. Do not invent symbols, positions, or PnL — only use context.\n\n"
        "--- CONTEXT (JSON) ---\n"
        f"{ctx_json}"
    )

    body_messages: list[dict[str, str]] = [{"role": "system", "content": system}]
    body_messages.extend(trimmed)

    payload: dict[str, Any] = {
        "model": model,
        "messages": body_messages,
        "temperature": 0.35,
        "max_tokens": 900,
    }
    try:
        with httpx.Client(timeout=90.0) as client:
            r = client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            r.raise_for_status()
            data = r.json()
    except httpx.HTTPStatusError as e:
        tail = ""
        try:
            tail = e.response.text[:200]
        except Exception:
            pass
        return None, f"OpenAI HTTP {e.response.status_code} {tail}".strip()
    except Exception as e:
        return None, str(e) or "Chat request failed"

    try:
        text = str(data["choices"][0]["message"]["content"] or "").strip()
    except (KeyError, IndexError, TypeError):
        return None, "Invalid OpenAI response shape"
    if not text:
        return None, "Empty model reply"
    return text, None
