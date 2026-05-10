"""Encrypt Alpaca API keys at rest when ``FIBOFLOW_CREDENTIALS_FERNET_KEY`` is set."""

from __future__ import annotations

import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken


def fernet_or_none(key: str) -> Fernet | None:
    raw = (key or "").strip()
    if not raw:
        return None
    return Fernet(raw.encode("utf-8") if isinstance(raw, str) else raw)


def encrypt_credentials_blob(fernet: Fernet, creds: dict[str, str]) -> str:
    payload = json.dumps(creds, separators=(",", ":"))
    return fernet.encrypt(payload.encode("utf-8")).decode("ascii")


def decrypt_credentials_blob(fernet: Fernet, blob: str) -> dict[str, str]:
    raw = fernet.decrypt(blob.encode("ascii"))
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        return {}
    out: dict[str, str] = {}
    for k in ("alpaca_paper_key", "alpaca_paper_secret", "alpaca_live_key", "alpaca_live_secret"):
        v = data.get(k)
        out[k] = str(v) if v is not None else ""
    return out


def pack_from_row(row: dict[str, Any]) -> dict[str, str]:
    return {
        "alpaca_paper_key": str(row.get("alpaca_paper_key") or ""),
        "alpaca_paper_secret": str(row.get("alpaca_paper_secret") or ""),
        "alpaca_live_key": str(row.get("alpaca_live_key") or ""),
        "alpaca_live_secret": str(row.get("alpaca_live_secret") or ""),
    }


def merge_into_row_decrypted(row: dict[str, Any], fernet: Fernet, blob: str) -> dict[str, Any]:
    try:
        creds = decrypt_credentials_blob(fernet, blob)
    except (InvalidToken, json.JSONDecodeError, ValueError):
        return row
    merged = {**row, **creds}
    return merged
