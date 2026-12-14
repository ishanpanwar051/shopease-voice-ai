"""Shared Pytest fixtures for isolated DB, state store, and FastAPI async test client."""

import os
import tempfile
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

# Ensure isolated test environment BEFORE importing app modules
_TEST_DB_DIR = tempfile.mkdtemp(prefix="shopease_tests_")
_TEST_DB_PATH = os.path.join(_TEST_DB_DIR, "test_shopease.db")
os.environ["APP_ENV"] = "testing"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_TEST_DB_PATH}"
os.environ["REDIS_URL"] = "redis://127.0.0.1:6399/9"  # unreachable -> forces deterministic in-memory store
os.environ["ADMIN_DEFAULT_USERNAME"] = "testadmin"
os.environ["ADMIN_DEFAULT_PASSWORD"] = "TestPass123!"
os.environ["RATE_LIMIT_REQUESTS_PER_MINUTE"] = "1000"
os.environ["TWILIO_VALIDATE_SIGNATURE"] = "false"
os.environ["GEMINI_API_KEY"] = ""
os.environ["OPENAI_API_KEY"] = ""
os.environ["DEEPGRAM_API_KEY"] = ""
os.environ["ELEVENLABS_API_KEY"] = ""

from app.config import get_settings  # noqa: E402
from app.db.database import close_db, configure_database, get_session_factory, init_db  # noqa: E402
from app.db.seed import seed_initial_data  # noqa: E402
from app.main import app  # noqa: E402
from app.services.state_store import get_state_store  # noqa: E402


@pytest_asyncio.fixture(scope="function", autouse=True)
async def reset_test_environment(tmp_path):
    """Create a fresh isolated SQLite DB and memory state store for each test."""
    db_file = tmp_path / "test_case.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"
    os.environ["DATABASE_URL"] = db_url
    get_settings.cache_clear()

    await close_db()
    configure_database(db_url)
    await init_db()
    factory = get_session_factory()
    async with factory() as db:
        await seed_initial_data(db)

    store = get_state_store()
    store._memory_store.clear()
    store._redis_unavailable = True

    yield

    await close_db()


@pytest_asyncio.fixture
async def client() -> AsyncClient:
    """Provide an async HTTP test client wired to FastAPI app."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="https://test.local") as ac:
        yield ac


@pytest_asyncio.fixture
async def admin_headers(client: AsyncClient) -> dict[str, str]:
    """Log in as seeded test admin and return Bearer authorization headers."""
    resp = await client.post(
        "/auth/login",
        json={"username": "testadmin", "password": "TestPass123!"},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    client.cookies.clear()
    return {"Authorization": f"Bearer {token}"}
