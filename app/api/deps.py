from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.keitaro.client import KeitaroClient
from app.services.catalog import OfferCatalog


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_keitaro(request: Request) -> KeitaroClient:
    return request.app.state.keitaro


def get_catalog(request: Request) -> OfferCatalog:
    return request.app.state.catalog


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    # Services commit explicitly; anything left uncommitted is rolled back on close.
    async with request.app.state.session_factory() as session:
        yield session


SettingsDep = Annotated[Settings, Depends(get_settings)]
KeitaroDep = Annotated[KeitaroClient, Depends(get_keitaro)]
CatalogDep = Annotated[OfferCatalog, Depends(get_catalog)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]
