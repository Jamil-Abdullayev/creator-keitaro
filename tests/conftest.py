from collections.abc import AsyncIterator

import httpx
import pytest

from app.config import Settings
from app.main import create_app
from app.models import Base
from tests.fake_keitaro import FakeKeitaro


@pytest.fixture
def keitaro() -> FakeKeitaro:
    return FakeKeitaro()


@pytest.fixture
async def client(keitaro: FakeKeitaro) -> AsyncIterator[httpx.AsyncClient]:
    settings = Settings(
        _env_file=None,
        keitaro_url="https://keitaro.test",
        keitaro_api_key="test-key",
        database_url="sqlite+aiosqlite://",
    )
    app = create_app(settings, keitaro_transport=keitaro)
    async with app.state.engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://wrapper.test") as http:
        yield http

    await app.state.keitaro.aclose()
    await app.state.engine.dispose()
