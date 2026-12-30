from collections.abc import AsyncIterator, Iterator

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.config import settings
from app.db import get_session
from app.main import app

TOKEN = "test-token"  # noqa: S105
START_DB = "docker compose --profile test up -d --wait db_test"


@pytest.fixture(autouse=True)
def _api_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "api_token", TOKEN)


@pytest.fixture(scope="session")
def test_db_url() -> str:
    url = settings.test_database_url
    if not (make_url(url).database or "").endswith("_test"):
        pytest.exit(f"Refusing to run: TEST_DATABASE_URL database must end with '_test': {url}")
    return url


@pytest.fixture(scope="session")
def _migrated_db(test_db_url: str) -> Iterator[None]:
    """Build the schema from the real migrations (down to base and back up: tests both ways)."""
    previous = settings.database_url
    settings.database_url = test_db_url  # migrations/env.py reads it
    try:
        config = Config("alembic.ini")
        try:
            command.downgrade(config, "base")
            command.upgrade(config, "head")
        except OSError as exc:
            pytest.exit(f"Test database is not reachable ({exc}). Start it: {START_DB}")
        yield
    finally:
        settings.database_url = previous


@pytest.fixture
async def engine(test_db_url: str, _migrated_db: None) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(test_db_url, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.execute(
            text("TRUNCATE songs, sources, playlists, playlist_items RESTART IDENTITY CASCADE")
        )
    yield engine
    await engine.dispose()


@pytest.fixture
async def client(engine: AsyncEngine) -> AsyncIterator[httpx.AsyncClient]:
    maker = async_sessionmaker(engine, expire_on_commit=False)

    async def override() -> AsyncIterator[AsyncSession]:
        async with maker() as session:
            yield session

    app.dependency_overrides[get_session] = override
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test", headers={"Authorization": f"Bearer {TOKEN}"}
    ) as c:
        yield c
    app.dependency_overrides.clear()
