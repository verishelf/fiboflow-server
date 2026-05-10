"""Auth: static bearer, Supabase JWT, or open LAN when both unset."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

import jwt
from jwt import PyJWTError
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from config import Settings, get_settings

_UNAUTH = JSONResponse({"detail": "Unauthorized"}, status_code=401)


def _public_path(path: str) -> bool:
    if path in ("/health", "/docs", "/redoc", "/openapi.json"):
        return True
    if path.startswith("/docs") or path.startswith("/redoc"):
        return True
    return False


def _verify_supabase_jwt(secret: str, token: str) -> dict | None:
    secret = (secret or "").strip()
    if not secret:
        return None
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            audience="authenticated",
            options={"verify_aud": True},
        )
        return payload if isinstance(payload, dict) else None
    except PyJWTError:
        try:
            return jwt.decode(
                token,
                secret,
                algorithms=["HS256"],
                options={"verify_aud": False},
            )
        except PyJWTError:
            return None


class FiboflowSecurityMiddleware(BaseHTTPMiddleware):
    """Validates ``Authorization: Bearer`` (shared secret and/or Supabase user JWT)."""

    def __init__(
        self,
        app,  # type: ignore[no-untyped-def]
        *,
        static_token: str,
        supabase_jwt_secret: str,
        default_user_id: str,
    ) -> None:
        super().__init__(app)
        self._static = (static_token or "").strip()
        self._jwt_secret = (supabase_jwt_secret or "").strip()
        self._default_uid = (default_user_id or "").strip() or "00000000-0000-0000-0000-000000000001"

    def _settings(self) -> Settings:
        return get_settings()

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        path = request.url.path
        if _public_path(path):
            return await call_next(request)

        cfg = self._settings()
        open_lan = not self._static and not self._jwt_secret
        if open_lan:
            uid_open = (getattr(cfg, "default_user_id", None) or self._default_uid).strip()
            request.state.billing_user_id = uid_open
            return await call_next(request)

        auth = (request.headers.get("authorization") or "").strip()
        if not auth.startswith("Bearer "):
            return _UNAUTH
        token = auth[7:].strip()
        billing_uid: str | None = None

        if self._static and token == self._static:
            billing_uid = self._default_uid
        elif self._jwt_secret:
            payload = _verify_supabase_jwt(self._jwt_secret, token)
            if payload and payload.get("sub"):
                billing_uid = str(payload["sub"])

        if billing_uid is None and self._static and self._jwt_secret:
            payload = _verify_supabase_jwt(self._jwt_secret, token)
            if payload and payload.get("sub"):
                billing_uid = str(payload["sub"])

        if billing_uid is None:
            return _UNAUTH

        request.state.billing_user_id = billing_uid

        return await call_next(request)
