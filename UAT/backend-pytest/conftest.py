"""
Conftest — Fixtures base para la suite de pruebas de Cloud Radio ALOM.
"""

import asyncio
import logging
import os
import uuid
from pathlib import Path
from typing import AsyncGenerator, Optional
from unittest.mock import MagicMock

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

logging.disable(logging.CRITICAL)

# ─── Limpiar variables del .env raíz ────────────────────────────────
_ENV_VARS_TO_CLEAR = [
    "NODE_ENV", "TZ", "POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB",
    "NEXT_PUBLIC_API_URL", "NEXT_PUBLIC_WS_URL", "WATCHPACK_POLLING",
    "ICECAST_PORT", "ICECAST_PASSWORD",
    "ICECAST_MAX_CLIENTS", "ICECAST_MAX_SOURCES", "ICECAST_ADMIN_USERNAME",
    "TTS_VOICE",
]
for _var in _ENV_VARS_TO_CLEAR:
    os.environ.pop(_var, None)

# ─── Directorios temporales ─────────────────────────────────────────
_test_dir = Path(__file__).parent
_test_audio_dir = _test_dir / "test_audio"
_test_archive_dir = _test_dir / "test_archive"
_test_audio_dir.mkdir(parents=True, exist_ok=True)
_test_archive_dir.mkdir(parents=True, exist_ok=True)
os.environ["AUDIO_DIR"] = str(_test_audio_dir)
os.environ["ARCHIVE_DIR"] = str(_test_archive_dir)

# ─── Patch Redis ────────────────────────────────────────────────────
import fakeredis.aioredis
_fake_redis: Optional["fakeredis.aioredis.FakeRedis"] = None

def _get_fake_redis():
    global _fake_redis
    if _fake_redis is None:
        _fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    return _fake_redis

async def _async_init_redis(): pass
async def _async_close_redis(): pass

import app.redis_client as redis_mod
redis_mod.init_redis = _async_init_redis
redis_mod.close_redis = _async_close_redis
redis_mod.get_redis = _get_fake_redis

# ─── Config DB → SQLite ─────────────────────────────────────────────
_test_db_path = _test_dir / "test.db"
import app.config as cfg
cfg.settings.db_host = "localhost"
cfg.settings.db_port = 0
cfg.settings.db_user = ""
cfg.settings.db_password = ""
cfg.settings.db_name = str(_test_db_path)

# ─── Patch database → SQLite ────────────────────────────────────────
import app.database as db_mod
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy import Text as SA_Text

def _sqlite_url() -> str:
    return f"sqlite+aiosqlite:///{_test_db_path}"

db_mod.get_database_url = _sqlite_url

async def _sqlite_init_db():
    db_mod._engine = create_async_engine(_sqlite_url(), echo=cfg.settings.db_echo)
    db_mod._async_session_maker = async_sessionmaker(
        db_mod._engine, class_=AsyncSession, expire_on_commit=False,
    )
    import app.models.models as models_mod
    models_mod.MusicTrack.__table__.columns["waveform_peaks"].type = SA_Text()
    async with db_mod._engine.begin() as conn:
        import app.models  # noqa
        await conn.run_sync(db_mod.Base.metadata.create_all)
    await db_mod.seed_default_settings()

db_mod.init_db = _sqlite_init_db


# ═════════════════════════════════════════════════════════════════════
#  FIXTURES
# ═════════════════════════════════════════════════════════════════════

@pytest_asyncio.fixture(scope="session", autouse=True)
async def setup_test_db():
    await db_mod.init_db()
    yield
    await db_mod.close_db()
    if _test_db_path.exists():
        _test_db_path.unlink()

@pytest_asyncio.fixture(scope="session")
def event_loop():
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()

@pytest_asyncio.fixture(scope="session")
async def app():
    """App FastAPI con engine mockeado."""
    from app.models.schemas import PlaybackState
    from app.main import app as _app
    import app.engine.radio_engine as engine_mod
    import threading

    class _MockEngine:
        def __init__(self):
            self._queue: list = []
            self._lock = threading.Lock()
            self._current_index = -1
        def get_status(self):
            from app.models.schemas import TrackStatus
            return TrackStatus(
                track_name="", artist="", title="", duration=0.0,
                position=0.0, volume=0.8, is_playing=False, is_paused=False,
                state=PlaybackState.stopped, vu_level=-60.0,
                queue_position=0, queue_length=len(self._queue),
                current_index=self._current_index, next_track="",
                mic_active=False, queue=[],
            )
        def play(self): pass
        def pause(self): pass
        def stop(self, **kw): pass
        def next(self, **kw): pass
        def prev(self): pass
        def set_volume(self, v): pass
        def clear_queue(self): self._queue.clear()
        def remove_from_queue(self, i):
            with self._lock:
                if 0 <= i < len(self._queue):
                    self._queue.pop(i); return True
            return False
        def get_queue(self): return list(self._queue)
        def load_local_queue(self): pass
        def set_silence_settings(self, *a, **kw): pass
        def set_crossfade_settings(self, *a, **kw): pass
        def update_mic_settings(self, *a, **kw): pass
        def cleanup(self): pass
        @property
        def icecast_client(self): return MagicMock()

    _mock_engine = _MockEngine()
    _get_mock_engine = lambda station_id=1: _mock_engine
    engine_mod.get_engine = _get_mock_engine
    import app.api.routes as routes_mod
    import app.api.websocket as ws_mod
    import app.api.stations as stations_mod
    routes_mod.get_engine = _get_mock_engine
    ws_mod.get_engine = _get_mock_engine
    stations_mod.get_engine = _get_mock_engine
    return _app

@pytest_asyncio.fixture(scope="session")
async def async_client(app) -> AsyncGenerator[AsyncClient, None]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c

@pytest_asyncio.fixture(scope="session")
async def admin_credentials() -> dict:
    return {"username": "admin", "password": "admin"}

@pytest_asyncio.fixture(scope="session")
async def admin_token(async_client: AsyncClient, admin_credentials: dict) -> str:
    r = await async_client.post("/api/auth/login", json=admin_credentials)
    assert r.status_code == 200
    return r.json()["access_token"]

@pytest_asyncio.fixture(scope="session")
async def admin_headers(admin_token: str) -> dict:
    return {"Authorization": f"Bearer {admin_token}"}

@pytest_asyncio.fixture(scope="session")
async def normal_user_credentials(async_client: AsyncClient, admin_headers: dict) -> dict:
    from app.database import _async_session_maker
    from app.models.models import User
    from app.auth.password import hash_password
    username = f"test_{uuid.uuid4().hex[:8]}"
    password = "pass123"
    async with _async_session_maker() as session:
        u = User(username=username, password_hash=hash_password(password),
                 is_admin=False, full_access=False, is_active=True,
                 playback_control=True, edit_queue=True)
        session.add(u)
        await session.commit()
    return {"username": username, "password": password}

@pytest_asyncio.fixture(scope="session")
async def normal_user_token(async_client: AsyncClient, normal_user_credentials: dict) -> str:
    r = await async_client.post("/api/auth/login", json=normal_user_credentials)
    assert r.status_code == 200
    return r.json()["access_token"]

@pytest_asyncio.fixture(scope="session")
async def normal_user_headers(normal_user_token: str) -> dict:
    return {"Authorization": f"Bearer {normal_user_token}"}