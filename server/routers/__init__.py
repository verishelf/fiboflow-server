"""HTTP route groups split out from `main` for maintainability. Handlers use lazy `import main` to access app singletons and helpers (avoids import cycles)."""

from __future__ import annotations

from fastapi import FastAPI

from . import ai_routes_get, health, market_data, scanner_routes, user_routes


def register_all_routers(app: FastAPI) -> None:
    app.include_router(health.router, tags=["system"])
    app.include_router(market_data.router, tags=["market-data"])
    app.include_router(scanner_routes.router, tags=["scanner"])
    app.include_router(ai_routes_get.router, tags=["ai-assets"])
    app.include_router(user_routes.router, tags=["users"])
