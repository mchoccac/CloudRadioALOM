"""
Database configuration and session management for Cloud Radio ALOM.

Uses SQLAlchemy async with PostgreSQL (via asyncpg) for:
- Music Library (track metadata, tags, playcounts)
- Scheduler events persistence
- Cart wall configurations
- User accounts and settings
"""

import asyncio
import logging
import uuid
from typing import AsyncGenerator, Optional

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy import select, text

from app.config import settings

logger = logging.getLogger(__name__)


# ─── Default settings to seed on first run ───────────────────────────────

DEFAULT_SETTINGS: dict[str, tuple[str, str]] = {
    # Crossfade
    "crossfade_fade_in_ms": ("3000", "Fade in duration in milliseconds"),
    "crossfade_fade_out_ms": ("3000", "Fade out duration in milliseconds"),
    "crossfade_mix_point_ms": ("2500", "Mix point (overlap) in milliseconds"),
    "crossfade_trigger_mix_at_db": ("-14.0", "Trigger mix at dB level"),
    "crossfade_start_fade_out_on_mix": ("true", "Start fade out at same time as mix"),
    # Microphone
    "mic_ducking_level": ("0.2", "Music volume level when mic is active (0.0 to 1.0)"),
    "mic_amplifier": ("1.0", "Microphone gain multiplier"),
    "mic_push_to_talk": ("false", "Use push-to-talk instead of toggle"),
    # Silence detector
    "silence_enabled": ("false", "Enable silence detection"),
    "silence_length_sec": ("120", "Length of silence in seconds before triggering action"),
    "silence_threshold_db": ("-70.0", "Silence threshold in dB"),
    "silence_action": ("play_next_track", "Action on silence: play_next_track, repeat_playlist, load_auxiliary_playlist"),
    "silence_aux_playlist_id": ("", "Auxiliary playlist ID to load when silence detected"),
    "silence_always_load_aux_if_empty": ("false", "Always load auxiliary playlist if main playlist is empty"),
    "silence_shuffle_aux_before_insert": ("false", "Shuffle the auxiliary playlist before inserting"),
    "silence_detect_when_paused": ("false", "Detect silence also when player is paused"),
    "silence_detect_when_stopped": ("false", "Detect silence also when player is stopped"),
    # UI
    "ui_cartwall_collapsed": ("false", "Cart Wall panel collapsed state"),
    "ui_scheduler_collapsed": ("false", "Scheduler panel collapsed state"),
    # Authentication
    "auth_required": ("false", "Require authentication to access the application"),
    # Stream Archive (Recordings)
    "archive_enabled": ("true", "Enable stream recording"),
    "archive_format": ("mp3", "Recording format: mp3, aac, ogg"),
    "archive_bitrate": ("128000", "Recording bitrate in bps"),
    "archive_retention_days": ("30", "Delete recordings older than N days"),
}

DEFAULT_FILE_TYPES: list[dict] = [
    {
        "name": "Music",
        "identifier": "MUS",
        "color_hex": "#4CAF50",
        "amp_db": 0.0,
        "fade_in_ms": -1,
        "fade_out_ms": -1,
        "mix_point_ms": -1,
        "override_previous_mix": False,
        "treat_as_music": True,
        "treat_as_voice": False,
        "include_in_report": True,
        "do_not_send_title": False,
        "do_not_update_playcount": False,
    },
    {
        "name": "Commercial",
        "identifier": "COM",
        "color_hex": "#FF5722",
        "amp_db": 0.0,
        "fade_in_ms": 500,
        "fade_out_ms": 500,
        "mix_point_ms": 0,
        "override_previous_mix": True,
        "treat_as_music": False,
        "treat_as_voice": False,
        "include_in_report": True,
        "do_not_send_title": False,
        "do_not_update_playcount": False,
    },
    {
        "name": "Jingle",
        "identifier": "JIN",
        "color_hex": "#FF9800",
        "amp_db": 0.0,
        "fade_in_ms": 500,
        "fade_out_ms": 500,
        "mix_point_ms": 0,
        "override_previous_mix": True,
        "treat_as_music": False,
        "treat_as_voice": False,
        "include_in_report": True,
        "do_not_send_title": False,
        "do_not_update_playcount": False,
    },
    {
        "name": "Station ID",
        "identifier": "SID",
        "color_hex": "#9C27B0",
        "amp_db": 0.0,
        "fade_in_ms": 500,
        "fade_out_ms": 500,
        "mix_point_ms": 0,
        "override_previous_mix": True,
        "treat_as_music": False,
        "treat_as_voice": True,
        "include_in_report": True,
        "do_not_send_title": True,
        "do_not_update_playcount": True,
    },
    {
        "name": "Voice Track",
        "identifier": "VOX",
        "color_hex": "#2196F3",
        "amp_db": 0.0,
        "fade_in_ms": 500,
        "fade_out_ms": 500,
        "mix_point_ms": 0,
        "override_previous_mix": True,
        "treat_as_music": False,
        "treat_as_voice": True,
        "include_in_report": True,
        "do_not_send_title": False,
        "do_not_update_playcount": False,
    },
    {
        "name": "Bed",
        "identifier": "BED",
        "color_hex": "#00BCD4",
        "amp_db": -6.0,
        "fade_in_ms": 2000,
        "fade_out_ms": 2000,
        "mix_point_ms": 1500,
        "override_previous_mix": False,
        "treat_as_music": True,
        "treat_as_voice": False,
        "include_in_report": True,
        "do_not_send_title": False,
        "do_not_update_playcount": False,
    },
    {
        "name": "Podcast",
        "identifier": "POD",
        "color_hex": "#7B1FA2",
        "amp_db": 0.0,
        "fade_in_ms": -1,
        "fade_out_ms": -1,
        "mix_point_ms": -1,
        "override_previous_mix": False,
        "treat_as_music": True,
        "treat_as_voice": False,
        "include_in_report": True,
        "do_not_send_title": False,
        "do_not_update_playcount": False,
    },
    {
        "name": "News",
        "identifier": "NEWS",
        "color_hex": "#1A237E",
        "amp_db": 0.0,
        "fade_in_ms": -1,
        "fade_out_ms": -1,
        "mix_point_ms": -1,
        "override_previous_mix": False,
        "treat_as_music": False,
        "treat_as_voice": True,
        "include_in_report": True,
        "do_not_send_title": False,
        "do_not_update_playcount": False,
    },
]


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""
    pass


# Engine and session factory - initialized lazily
_engine = None
_async_session_maker = None
_init_lock = asyncio.Lock()


def get_database_url() -> str:
    """Build the async database URL from settings."""
    return (
        f"postgresql+asyncpg://{settings.db_user}:{settings.db_password}"
        f"@{settings.db_host}:{settings.db_port}/{settings.db_name}"
    )


async def _run_schema_migrations(conn) -> None:
    """Idempotently add new columns and multi-station schema to existing tables for PostgreSQL and SQLite."""
    is_pg = conn.dialect.name == "postgresql"

    # 1. Ensure default station (id=1, slug='default') exists before adding FKs
    if is_pg:
        await conn.execute(
            text(
                "INSERT INTO stations (id, slug, name, description, genre, logo_url, icecast_mount, hls_enabled, is_active, created_at) "
                "VALUES (1, 'default', 'Cloud Radio ALOM', 'Default Station', 'Various', '', '/live', FALSE, TRUE, NOW()) "
                "ON CONFLICT (id) DO NOTHING"
            )
        )
        await conn.execute(
            text("SELECT setval('stations_id_seq', COALESCE((SELECT MAX(id) FROM stations), 1))")
        )
    else:
        await conn.execute(
            text(
                "INSERT OR IGNORE INTO stations (id, slug, name, description, genre, logo_url, icecast_mount, hls_enabled, is_active, created_at) "
                "VALUES (1, 'default', 'Cloud Radio ALOM', 'Default Station', 'Various', '', '/live', 0, 1, CURRENT_TIMESTAMP)"
            )
        )

    migrations = [
        ("music_tracks", "cue_in_ms", "INTEGER DEFAULT 0"),
        ("music_tracks", "intro_ms", "INTEGER DEFAULT 0"),
        ("music_tracks", "mix_out_ms", "INTEGER DEFAULT -1"),
        ("music_tracks", "cue_out_ms", "INTEGER DEFAULT -1"),
        ("music_tracks", "weight", "INTEGER DEFAULT 100"),
        ("music_tracks", "rotation_tier", "VARCHAR(16) DEFAULT 'standard'"),
        ("music_tracks", "file_hash", "VARCHAR(64)"),
        ("music_tracks", "isrc", "VARCHAR(32) DEFAULT ''"),
        ("playlists", "is_smart", "BOOLEAN DEFAULT FALSE"),
        ("playlists", "rules_json", "TEXT"),
        ("playlist_tracks", "segue_json", "TEXT"),
        ("scheduler_events", "sort_order", "INTEGER DEFAULT 0"),
    ]
    station_scoped_tables = [
        "music_tracks",
        "format_clocks",
        "scheduler_events",
        "cart_wall_configs",
        "queue_items",
        "playlists",
        "playback_logs",
        "voice_tracks",
        "teasers",
        "dsp_config",
        "time_temp_config",
        "rss_feeds",
        "listener_snapshots",
        "broadcast_encoders",
        "song_requests",
        "audit_logs",
        "ad_campaigns",
        "ad_schedule_slots",
        "royalty_logs",
    ]
    for tbl in station_scoped_tables:
        migrations.append((tbl, "station_id", "INTEGER NOT NULL DEFAULT 1"))

    for table, col, col_type in migrations:
        if is_pg:
            await conn.execute(
                text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {col_type}")
            )
        else:
            res = await conn.execute(text(f"PRAGMA table_info({table})"))
            existing_cols = {row[1] for row in res.fetchall()}
            if col not in existing_cols:
                await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {col_type}"))

    # 2. Migrate app_settings from PK(key) to PK(id) + Unique(station_id, key)
    if is_pg:
        col_check = await conn.execute(
            text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'app_settings' AND column_name = 'id'"
            )
        )
        if col_check.first() is None:
            await conn.execute(text("ALTER TABLE app_settings DROP CONSTRAINT IF EXISTS app_settings_pkey"))
            await conn.execute(text("ALTER TABLE app_settings ADD COLUMN id SERIAL PRIMARY KEY"))
            await conn.execute(text("ALTER TABLE app_settings ADD COLUMN IF NOT EXISTS station_id INTEGER NOT NULL DEFAULT 1"))
            await conn.execute(
                text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_app_settings_station_key "
                    "ON app_settings (station_id, key)"
                )
            )
        await conn.execute(text("ALTER TABLE music_tracks DROP CONSTRAINT IF EXISTS music_tracks_filepath_key"))
        await conn.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_music_tracks_station_filepath "
                "ON music_tracks (station_id, filepath)"
            )
        )
    else:
        res = await conn.execute(text("PRAGMA table_info(app_settings)"))
        cols = {row[1] for row in res.fetchall()}
        if "id" not in cols:
            await conn.execute(
                text(
                    "CREATE TABLE app_settings_new ("
                    "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                    "station_id INTEGER NOT NULL DEFAULT 1, "
                    "key VARCHAR(128) NOT NULL, "
                    "value TEXT DEFAULT '', "
                    "description VARCHAR(512) DEFAULT '', "
                    "updated_at DATETIME)"
                )
            )
            await conn.execute(
                text(
                    "INSERT INTO app_settings_new (station_id, key, value, description, updated_at) "
                    "SELECT 1, key, value, description, updated_at FROM app_settings"
                )
            )
            await conn.execute(text("DROP TABLE app_settings"))
            await conn.execute(text("ALTER TABLE app_settings_new RENAME TO app_settings"))
            await conn.execute(
                text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_app_settings_station_key "
                    "ON app_settings (station_id, key)"
                )
            )

    # Ensure composite index for Auto-DJ separation queries exists on upgraded DBs
    await conn.execute(
        text(
            "CREATE INDEX IF NOT EXISTS idx_playback_logs_separation "
            "ON playback_logs (played_at DESC, artist, title)"
        )
    )


async def init_db() -> None:
    """Initialize the database engine and create all tables."""
    global _engine, _async_session_maker

    database_url = get_database_url()
    logger.info(f"Connecting to database: {settings.db_host}:{settings.db_port}/{settings.db_name}")

    _engine = create_async_engine(
        database_url,
        echo=settings.db_echo,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_pre_ping=True,
    )

    _async_session_maker = async_sessionmaker(
        _engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    # Create all tables and apply idempotent column migrations
    async with _engine.begin() as conn:
        import app.models  # noqa: F401 - ensure all models are imported for create_all
        logger.info("Starting Base.metadata.create_all")
        await conn.run_sync(Base.metadata.create_all)
        await _run_schema_migrations(conn)
        # Enable pg_trgm and GIN trigram indexes on PostgreSQL for fast library search
        if conn.dialect.name == "postgresql":
            try:
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
                for idx_name, expr in (
                    ("idx_music_tracks_title_trgm", "lower(coalesce(title, ''))"),
                    ("idx_music_tracks_artist_trgm", "lower(coalesce(artist, ''))"),
                    ("idx_music_tracks_filename_trgm", "lower(coalesce(filename, ''))"),
                    ("idx_music_tracks_album_trgm", "lower(coalesce(album, ''))"),
                ):
                    await conn.execute(
                        text(
                            f"CREATE INDEX IF NOT EXISTS {idx_name} "
                            f"ON music_tracks USING gin ({expr} gin_trgm_ops)"
                        )
                    )
                logger.info("PostgreSQL pg_trgm extension and GIN indexes verified")
            except Exception as e:
                logger.warning(f"Could not create pg_trgm indexes: {e}")
        logger.info("Finished Base.metadata.create_all")

    logger.info("Database tables created/verified successfully")

    # Seed default settings and file types on first run
    await seed_default_settings()


async def seed_station_settings(session: AsyncSession, station_id: int) -> int:
    """Seed missing DEFAULT_SETTINGS for a given station_id."""
    from app.models.models import AppSetting

    seeded_count = 0
    for key, (value, description) in DEFAULT_SETTINGS.items():
        result = await session.execute(
            select(AppSetting).where(AppSetting.station_id == station_id, AppSetting.key == key)
        )
        if result.scalar_one_or_none() is None:
            session.add(
                AppSetting(station_id=station_id, key=key, value=value, description=description)
            )
            seeded_count += 1
    return seeded_count


async def seed_default_settings() -> None:
    """Insert default station, settings, file types, and default admin user if missing."""
    from app.models.models import AppSetting, FileType, StationDB, User
    from app.auth.password import hash_password

    if _async_session_maker is None:
        logger.warning("Database not initialized, skipping seed")
        return

    async with _async_session_maker() as session:
        try:
            # ── Ensure default station (id=1, slug='default') exists ──
            st_res = await session.execute(select(StationDB).where(StationDB.id == 1))
            if st_res.scalar_one_or_none() is None:
                session.add(
                    StationDB(
                        id=1,
                        slug="default",
                        name="Cloud Radio ALOM",
                        description="Default Station",
                        genre="Various",
                        icecast_mount="/live",
                        hls_enabled=False,
                        is_active=True,
                    )
                )
                await session.commit()

            # ── Seed app_settings for station_id=1 ──
            seeded_count = await seed_station_settings(session, station_id=1)

            if seeded_count > 0:
                await session.commit()
                logger.info(f"Seeded {seeded_count} missing default app_settings")
            else:
                logger.debug("All default app_settings already exist")

            # ── Seed file_types (only if table is empty) ──
            result = await session.execute(select(FileType).limit(1))
            existing_ft = result.scalar_one_or_none()

            if existing_ft is None:
                logger.info("Seeding default file_types...")
                for ft_data in DEFAULT_FILE_TYPES:
                    ft = FileType(
                        id=str(uuid.uuid4()),
                        **ft_data,
                    )
                    session.add(ft)
                await session.commit()
                logger.info(f"Seeded {len(DEFAULT_FILE_TYPES)} default file types")
            else:
                logger.debug("file_types already populated, skipping seed")

            # ── Seed default admin user (ID=1, only if users table is empty) ──
            result = await session.execute(select(User).limit(1))
            existing_user = result.scalar_one_or_none()

            if existing_user is None:
                logger.info("Seeding default admin user (ID=1)...")
                admin = User(
                    id=1,
                    username="admin",
                    password_hash=hash_password("admin"),
                    pin_hash=hash_password("1234"),
                    is_admin=True,
                    full_access=True,
                    is_default=True,
                    is_active=True,
                    manage_users=True,
                    edit_settings=True,
                    edit_dsp=True,
                    manage_library=True,
                    manage_playlists=True,
                    manage_cartwall=True,
                    manage_scheduler=True,
                    playback_control=True,
                    edit_queue=True,
                    use_mic=True,
                    run_now_scheduler=True,
                )
                session.add(admin)
                await session.commit()

                # Sync the sequence so new users don't conflict with id=1
                await session.execute(
                    text("SELECT setval('users_id_seq', (SELECT MAX(id) FROM users))")
                )
                await session.commit()

                logger.info("Default admin user created (username='admin', password='admin')")
            else:
                logger.debug("Users already exist, skipping admin seed")

        except Exception as e:
            await session.rollback()
            logger.warning(f"Could not seed default data: {e}")
        finally:
            await session.close()


async def close_db() -> None:
    """Close the database engine."""
    global _engine
    if _engine:
        await _engine.dispose()
        _engine = None
        logger.info("Database connection closed")


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """Get an async database session (for FastAPI dependency injection)."""
    if _async_session_maker is None:
        async with _init_lock:
            if _async_session_maker is None:
                await init_db()

    async with _async_session_maker() as session:
        try:
            yield session
            if session.new or session.dirty or session.deleted:
                await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


def get_session_sync() -> async_sessionmaker[AsyncSession]:
    """Get the session maker for direct use (outside of FastAPI)."""
    if _async_session_maker is None:
        raise RuntimeError("Database not initialized. Call init_db() first.")
    return _async_session_maker
