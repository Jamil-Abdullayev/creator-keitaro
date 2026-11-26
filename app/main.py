from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import campaigns, offers, streams
from app.config import Settings
from app.db import create_engine, create_session_factory
from app.errors import AppError
from app.keitaro.client import KeitaroClient
from app.services.catalog import OfferCatalog

STATIC_DIR = Path(__file__).parent / "static"

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    *,
    keitaro_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    """Build the application. ``keitaro_transport`` lets tests swap Keitaro for a fake."""
    settings = settings or Settings()
    if not settings.keitaro_api_key:
        logger.warning("KEITARO_API_KEY is empty: requests to Keitaro will be rejected")

    engine = create_engine(settings.database_url)
    keitaro = KeitaroClient(
        settings.keitaro_api_url,
        settings.keitaro_api_key,
        timeout=settings.keitaro_timeout,
        transport=keitaro_transport,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await keitaro.aclose()
        await engine.dispose()

    app = FastAPI(title="Keitaro wrapper", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine)
    app.state.keitaro = keitaro
    app.state.catalog = OfferCatalog(keitaro, ttl=settings.offers_cache_ttl)

    @app.exception_handler(AppError)
    async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    api = APIRouter(prefix="/api")
    api.include_router(campaigns.router)
    api.include_router(streams.router)
    api.include_router(offers.router)
    app.include_router(api)

    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app
