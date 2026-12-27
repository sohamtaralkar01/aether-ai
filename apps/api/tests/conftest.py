import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from app import database
from app.main import app
from app.services.rate_limit import reset_rate_limits


@pytest.fixture(autouse=True)
def isolated_test_db(tmp_path, monkeypatch):
    reset_rate_limits()
    test_db_url = f"sqlite+aiosqlite:///{tmp_path / 'test_aether.db'}"
    test_engine = create_async_engine(test_db_url, echo=False)
    test_session_local = async_sessionmaker(test_engine, expire_on_commit=False, class_=AsyncSession)

    monkeypatch.setattr(database, "engine", test_engine)
    monkeypatch.setattr(database, "SessionLocal", test_session_local)

    async def override_get_session():
        async with test_session_local() as session:
            yield session

    app.dependency_overrides[database.get_session] = override_get_session
    yield
    app.dependency_overrides.clear()
