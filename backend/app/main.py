"""
Cloud Radio ALOM - Main FastAPI Application

Web-based radio automation software inspired by ALOM.
"""

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.api.routes import router as api_router
from app.api.library import router as library_router
from app.api.settings import router as settings_router
from app.api.cartwall import router as cartwall_router
from app.api.playlists import router as playlists_router
from app.api.fx import router as fx_router
from app.api.auth import router as auth_router
from app.api.users import router as users_router
from app.api.auto_dj import router as auto_dj_router
from app.api.reports import router as reports_router
from app.api.archive import router as archive_router
from app.api.voicetrack import router as voicetrack_router
from app.api.rss import router as rss_router
from app.api.ads import router as ads_router
from app.api.metadata import router as metadata_router
from app.api.metrics import router as metrics_router
from app.api.broadcast_pro import router as broadcast_pro_router
from app.api.webrtc import router as webrtc_router
from app.api.stations import router as stations_router
from app.api.websocket import websocket_endpoint, mic_websocket_endpoint, audio_websocket_endpoint

from app.scheduler.scheduler import get_scheduler
from app.redis_client import init_redis, close_redis
from app.database import get_session, get_session_sync, init_db

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan: startup and shutdown."""
    logger.info("=" * 50)
    logger.info("Cloud Radio ALOM starting up...")
    logger.info(f"Audio engine: PyAV backend")


    logger.info(f"Audio directory: {settings.audio_dir}")
    logger.info(f"WebSocket broadcast interval: {settings.ws_broadcast_interval_ms}ms")
    logger.info("=" * 50)
    
    # Auto-DJ Worker Loop (multi-station aware)
    async def auto_dj_worker_loop():
        from app.services.playlist_generator import generator
        from app.services.redis_queue import add_to_queue, queue_key, autodj_enabled_key, autodj_min_queue_key
        from app.engine.engine_registry import get_engine_registry
        from app.redis_client import get_redis
        import asyncio
        
        logger.info("Auto-DJ worker started.")
        while True:
            try:
                redis = get_redis()
                if redis:
                    for sid in get_engine_registry().list_active_station_ids():
                        enabled = await redis.get(autodj_enabled_key(sid))
                        is_enabled = enabled == "1" if enabled else False
                        if is_enabled:
                            min_queue = await redis.get(autodj_min_queue_key(sid))
                            min_queue = int(min_queue) if min_queue else 3
                            queue_len = await redis.llen(queue_key(sid))
                            if queue_len < min_queue:
                                logger.info(f"Auto-DJ [station={sid}]: Queue length ({queue_len}) < min ({min_queue}). Generating tracks...")
                                async with get_session_sync()() as session:
                                    tracks_needed = min_queue - queue_len
                                    for _ in range(tracks_needed):
                                        track = await generator.get_next_track(session)
                                        if track:
                                            await add_to_queue(
                                                track.filepath if hasattr(track, 'filepath') else f"{track.artist} - {track.title}.mp3",
                                                station_id=sid,
                                            )
                                    await session.commit()
                                    await generator.save_settings()
            except Exception as e:
                logger.error(f"Auto-DJ Worker error: {e}")
            await asyncio.sleep(2)
            
    # Initialize DB and Redis BEFORE starting background workers
    await init_db()
    await init_redis()
    from app.services.redis_queue import migrate_legacy_redis_keys
    await migrate_legacy_redis_keys()

    # Initialize EngineRegistry for all active stations
    from app.engine.engine_registry import get_engine_registry
    from app.models.models import StationDB
    from sqlalchemy import select as _select
    async with get_session_sync()() as _st_sess:
        _st_res = await _st_sess.execute(_select(StationDB).where(StationDB.is_active == True))
        _active_stations = _st_res.scalars().all()
    if not _active_stations:
        await get_engine_registry().start_station(1, slug="default")
    else:
        for _st in _active_stations:
            await get_engine_registry().start_station(_st.id, slug=_st.slug)

    import asyncio
    worker_task = asyncio.create_task(auto_dj_worker_loop())

    from app.engine.radio_engine import get_engine
    engine = get_engine()
    engine.load_local_queue()

    # Auto-start playback if there are items in the local or Redis queue.
    # This ensures that after a docker compose down/up, the engine resumes
    # playing from where it left off (including Voice Tracks).
    try:
        from app.services.redis_queue import get_queue as get_redis_queue
        redis_queue = await get_redis_queue()
        if engine.get_queue() or redis_queue:
            engine.play()
            logger.info("Auto-started playback after startup (queue has items)")
        else:
            logger.info("Queue is empty, playback not auto-started")
    except Exception as e:
        logger.warning(f"Could not auto-start playback: {e}")

    # Start the scheduler
    scheduler = get_scheduler()
    await scheduler.start()

    # We now use Redis for the queue, so no need to load from DB.
    # The active queue is in Redis.

    # Load scheduler events from database
    try:
        from app.models.models import SchedulerEventDB
        from app.models.schemas import SchedulerEvent as SchedulerEventSchema
        from sqlalchemy import select, or_
        async for session in get_session():
            # Load one-time events (with scheduled_at)
            result = await session.execute(
                select(SchedulerEventDB).where(
                    SchedulerEventDB.enabled == True,
                    SchedulerEventDB.scheduled_at.isnot(None)
                )
            )
            db_events = result.scalars().all()
            for db_event in db_events:
                scheduler.add_one_time_event(
                    name=db_event.name,
                    filename=db_event.filename or "",
                    scheduled_at=db_event.scheduled_at,
                    overlay=db_event.overlay,
                    intro_file=db_event.intro_file,
                    outro_file=db_event.outro_file,
                    end_date=db_event.end_date,
                )

            # Load recurring events (with days_of_week, no scheduled_at)
            result2 = await session.execute(
                select(SchedulerEventDB).where(
                    SchedulerEventDB.enabled == True,
                    SchedulerEventDB.scheduled_at.is_(None),
                    SchedulerEventDB.days_of_week != "0000000"
                )
            )
            recurring_events = result2.scalars().all()
            for db_event in recurring_events:
                se = SchedulerEventSchema(
                    id=db_event.id,
                    name=db_event.name,
                    action=db_event.action,
                    filename=db_event.filename,
                    hour=db_event.hour,
                    minute=db_event.minute,
                    second=db_event.second,
                    days_of_week=[i for i, c in enumerate(db_event.days_of_week) if c == '1'],
                    overlay=db_event.overlay,
                    enabled=db_event.enabled,
                    insert_position=db_event.insert_position,
                    run_immediately=db_event.run_immediately,
                    pause_playlist=db_event.pause_playlist,
                    playlist_volume=db_event.playlist_volume,
                    shuffle_before_insert=db_event.shuffle_before_insert,
                    do_not_run_if_stopped=db_event.do_not_run_if_stopped,
                    repeat_interval_min=db_event.repeat_interval_min,
                    repeat_count=db_event.repeat_count,
                    intro_file=db_event.intro_file,
                    outro_file=db_event.outro_file,
                    trigger_type=db_event.trigger_type,
                    dtmf_sequence=db_event.dtmf_sequence,
                )
                scheduler.add_event(se)

            logger.info(f"Loaded {len(db_events)} one-time + {len(recurring_events)} recurring events from database")
            # Load silence settings from database and apply to engine
            from app.api.settings import get_silence_settings, get_crossfade_settings, get_mic_settings
            from app.engine.radio_engine import get_engine
            
            engine = get_engine()
            
            silence_settings = await get_silence_settings(session)
            engine.set_silence_settings(silence_settings.model_dump())
            logger.info("Loaded silence detector settings from database into engine")
            
            crossfade_settings = await get_crossfade_settings(session, station_id=1)
            engine.set_crossfade_settings(
                fade_in_ms=crossfade_settings.fade_in_ms,
                fade_out_ms=crossfade_settings.fade_out_ms,
                mix_point_ms=crossfade_settings.mix_point_ms,
                trigger_mix_at_db=crossfade_settings.trigger_mix_at_db,
                start_fade_out_on_mix=crossfade_settings.start_fade_out_on_mix,
                enabled=crossfade_settings.enabled,
            )
            logger.info("Loaded crossfade settings from database into engine")
            
            mic_settings = await get_mic_settings(session, station_id=1)
            engine.update_mic_settings(mic_settings.model_dump())
            logger.info("Loaded microphone settings from database into engine")

            from app.api.settings import get_auto_intro_settings
            auto_intro_settings = await get_auto_intro_settings(session)
            engine.update_auto_intro_settings(auto_intro_settings.model_dump())
            logger.info("Loaded auto-intro settings from database into engine")
            
            from app.api.settings import get_icecast_settings
            icecast_settings = await get_icecast_settings(session)
            engine.icecast_client.update_settings(icecast_settings.model_dump())
            logger.info("Loaded icecast settings from database into engine")

            # Load Multi-Encoder destinations and HLS config from database
            try:
                from app.models.models import BroadcastEncoderDB, AppSetting
                from app.services.encoder_manager import get_encoder_manager
                from app.services.hls_streamer import get_hls_streamer
                import json as _json

                enc_res = await session.execute(select(BroadcastEncoderDB))
                enc_mgr = get_encoder_manager()
                for enc in enc_res.scalars().all():
                    enc_mgr.sync_encoder(enc.id, {
                        "name": enc.name,
                        "protocol": enc.protocol,
                        "host": enc.host,
                        "port": enc.port,
                        "mount": enc.mount,
                        "password": enc.password,
                        "codec": enc.codec,
                        "bitrate": enc.bitrate,
                        "metadata_template": enc.metadata_template,
                        "enabled": enc.enabled,
                    })

                hls_res = await session.execute(
                    select(AppSetting).where(AppSetting.station_id == 1, AppSetting.key == "hls_config")
                )
                hls_setting = hls_res.scalar_one_or_none()
                if hls_setting and hls_setting.value:
                    get_hls_streamer().update_settings(_json.loads(hls_setting.value))
            except Exception as e:
                logger.warning(f"Could not load multi-encoder or HLS config on startup: {e}")
            
            # Load volume from database and apply to engine
            from app.api.settings import get_volume_settings
            volume_settings = await get_volume_settings(session)
            engine.set_volume(volume_settings.volume)
            # Also persist to Redis for fast loading on engine restart
            try:
                from app.redis_client import get_redis
                redis = get_redis()
                if redis:
                    await redis.set("engine_volume", str(volume_settings.volume))
            except Exception as e:
                logger.warning(f"Could not update Redis volume on startup: {e}")
            logger.info(f"Loaded volume from database: {volume_settings.volume}")

            # Load DSP chain configuration from database
            try:
                from app.models.models import DSPConfigDB
                from app.engine.dsp_processor import get_dsp_chain
                import json as _json
                dsp_res = await session.execute(select(DSPConfigDB).limit(1))
                dsp_db = dsp_res.scalar_one_or_none()
                if dsp_db and dsp_db.config_json:
                    get_dsp_chain().from_dict(_json.loads(dsp_db.config_json))
                    logger.info("Loaded DSP FX configuration from database")
            except Exception as e:
                logger.warning(f"Could not load DSP config on startup: {e}")
            
            break
    except Exception as e:
        logger.warning(f"Could not load data from database on startup: {e}")

    # Check for missed recurring events (within last 5 minutes)
    try:
        await scheduler.check_missed_events()
    except Exception as e:
        logger.error(f"Error loading scheduler events: {e}")

    # ─── Start Stream Archiver (only if enabled in DB) ───────────
    cleanup_task = None
    try:
        from app.services.stream_archiver import get_archiver, archive_cleanup_worker
        from app.api.archive import _get_archive_enabled
        from app.database import _async_session_maker
        archive_enabled = True
        if _async_session_maker is not None:
            async with _async_session_maker() as _arch_sess:
                archive_enabled = await _get_archive_enabled(_arch_sess)
        if archive_enabled:
            archiver = get_archiver()
            archiver.start(engine)
            cleanup_task = asyncio.create_task(archive_cleanup_worker())
            logger.info("Stream Archiver and cleanup worker started")
        else:
            logger.info("Stream Archiver disabled by configuration (archive_enabled=false)")
    except Exception as e:
        logger.error(f"Failed to start Stream Archiver: {e}")
        cleanup_task = None

    # ─── Start Icecast Audience Telemetry Worker ───────────────────
    icecast_stats_task = None
    try:
        from app.services.icecast_stats import icecast_stats_worker
        icecast_stats_task = asyncio.create_task(icecast_stats_worker(interval_sec=60))
        logger.info("Icecast Audience Telemetry worker started")
    except Exception as e:
        logger.error(f"Failed to start Icecast Telemetry worker: {e}")

    # ─── Start Playback Logger ─────────────────────────────────────
    try:
        from app.services.playback_logger import get_playback_logger
        from app.database import _async_session_maker
        playback_logger = get_playback_logger()
        playback_logger._db_session_factory = _async_session_maker
        await playback_logger.start()
        logger.info("Playback Logger started")
    except Exception as e:
        logger.error(f"Failed to start Playback Logger: {e}")

    # ─── Start Royalty Logger ──────────────────────────────────────
    try:
        from app.services.royalty_logger import get_royalty_logger
        royalty_logger = get_royalty_logger()
        royalty_logger._db_session_factory = _async_session_maker
        await royalty_logger.start()
        logger.info("Royalty Logger started")
    except Exception as e:
        logger.error(f"Failed to start Royalty Logger: {e}")

    # ─── Start RSS Fetcher Worker ──────────────────────────────────
    try:
        from app.services.rss_fetcher import rss_fetcher_worker
        app.state.rss_fetcher_task = asyncio.create_task(rss_fetcher_worker())
        logger.info("RSS Fetcher worker started")
    except Exception as e:
        logger.error(f"Failed to start RSS Fetcher worker: {e}")
        app.state.rss_fetcher_task = None

    yield

    # Shutdown
    logger.info("Shutting down Cloud Radio ALOM...")
    
    # Cancel worker & telemetry tasks
    worker_task.cancel()
    if icecast_stats_task:
        icecast_stats_task.cancel()
        try:
            await icecast_stats_task
        except asyncio.CancelledError:
            pass

    # Stop WebRTC Mic peers cleanly
    try:
        from app.services.webrtc_mic import get_webrtc_mic_manager
        await get_webrtc_mic_manager().close_all()
    except Exception as e:
        logger.error(f"Error stopping WebRTC mic peers: {e}")

    # Stop Multi-Encoder and HLS workers cleanly
    try:
        from app.services.encoder_manager import get_encoder_manager
        from app.services.hls_streamer import get_hls_streamer
        get_encoder_manager().stop_all()
        get_hls_streamer().stop()
    except Exception as e:
        logger.error(f"Error stopping broadcast workers: {e}")

    # Stop Royalty Logger
    try:
        from app.services.royalty_logger import get_royalty_logger
        await get_royalty_logger().stop()
        logger.info("Royalty Logger stopped")
    except Exception as e:
        logger.error(f"Error stopping Royalty Logger: {e}")
    
    # Stop Stream Archiver
    try:
        from app.services.stream_archiver import get_archiver
        archiver = get_archiver()
        await archiver.stop()
        if cleanup_task:
            cleanup_task.cancel()
        logger.info("Stream Archiver stopped")
    except Exception as e:
        logger.error(f"Error stopping Stream Archiver: {e}")

    # Stop Playback Logger
    try:
        from app.services.playback_logger import get_playback_logger
        playback_logger = get_playback_logger()
        await playback_logger.stop()
        logger.info("Playback Logger stopped")
    except Exception as e:
        logger.error(f"Error stopping Playback Logger: {e}")

    # Stop RSS Fetcher Worker
    try:
        rss_task = getattr(app.state, "rss_fetcher_task", None)
        if rss_task is not None:
            rss_task.cancel()
            try:
                await rss_task
            except asyncio.CancelledError:
                pass
            logger.info("RSS Fetcher worker stopped")
    except Exception as e:
        logger.error(f"Error stopping RSS Fetcher worker: {e}")

    await close_redis()
    from app.engine.engine_registry import get_engine_registry
    await get_engine_registry().shutdown_all()

    logger.info("Cloud Radio ALOM shutdown complete")


app = FastAPI(
    title="Cloud Radio ALOM",
    description="Web-based radio automation software inspired by ALOM",
    version="0.1.0",
    lifespan=lifespan
)

# CORS - explicit origins via ALLOWED_ORIGINS env var
_raw_origins = os.getenv(
    "ALLOWED_ORIGINS",
    "http://localhost:3000,http://127.0.0.1:3000,http://frontend:3000",
)
_allowed_origins = [o.strip() for o in _raw_origins.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Public health endpoint (must be registered before authenticated api_router)
@app.get("/api/health")
async def api_health():
    """Health check endpoint for Docker healthcheck and monitoring."""
    return {"status": "ok", "service": "Cloud Radio ALOM"}


# Include REST API routes
from app.api.routes import public_router as public_api_router
app.include_router(public_api_router)
app.include_router(api_router)
app.include_router(broadcast_pro_router)
app.include_router(library_router)
app.include_router(fx_router)
app.include_router(settings_router)
app.include_router(cartwall_router)
app.include_router(playlists_router)
app.include_router(auth_router)
app.include_router(users_router)
app.include_router(auto_dj_router)
app.include_router(reports_router)
app.include_router(archive_router)
app.include_router(voicetrack_router, prefix="/api/voicetrack", tags=["voicetrack"])
app.include_router(rss_router)
app.include_router(ads_router)
app.include_router(metadata_router)
app.include_router(metrics_router)
app.include_router(webrtc_router)
app.include_router(stations_router)

# WebSocket endpoints
app.add_websocket_route("/ws/status", websocket_endpoint)
app.add_websocket_route("/ws/mic", mic_websocket_endpoint)
app.add_websocket_route("/ws/audio", audio_websocket_endpoint)


@app.get("/")
async def root():
    """Root endpoint with API info."""
    return {
        "name": "Cloud Radio ALOM",
        "version": "0.1.0",
        "docs": "/docs",
        "openapi": "/openapi.json",
        "websocket": "/ws/status",
        "api": {
            "status": "GET /api/status",
            "play": "POST /api/play",
            "stop": "POST /api/stop",
            "next": "POST /api/next",
            "prev": "POST /api/prev",
            "add_to_queue": "POST /api/add_to_queue",
            "queue": "GET /api/queue",
            "set_volume": "POST /api/set_volume",
            "cart_play": "POST /api/cart/play",
            "files": "GET /api/files",
            "health": "GET /api/health"
        }
    }
