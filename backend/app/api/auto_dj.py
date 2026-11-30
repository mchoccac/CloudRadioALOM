import json
import logging
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, status

from fastapi.responses import FileResponse
from typing import List, Dict, Any
from pydantic import BaseModel

from app.auth.deps import get_current_user, get_current_station_id, require_permission, PERM_MANAGE_SCHEDULER
from app.services.redis_queue import (
    autodj_enabled_key,
    autodj_min_queue_key,
    autodj_clock_key,
    autodj_clock_index_key,
    autodj_sep_key,
    queue_key,
)
from app.redis_client import get_redis
from app.config import settings
from app.database import get_session
from app.models.models import TeaserDB, FormatClock, AppSetting
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auto-dj", tags=["Auto DJ"])

_AUTODJ_DEFAULTS = {
    "auto_dj_enabled": "false",
    "auto_dj_clock": "A,B,A,C",
    "auto_dj_min_queue": "3",
    "auto_dj_artist_sep_min": "30",
    "auto_dj_title_sep_min": "120",
    "auto_dj_genre_sep_min": "15",
    "auto_dj_bpm_sep_min": "0",
    "auto_dj_bpm_tolerance": "10.0",
}


async def _persist_autodj_to_db(session: AsyncSession, station_id: int, values: Dict[str, str]) -> None:
    """Persist Auto-DJ settings to PostgreSQL AppSetting table scoped by station_id."""
    for key, val in values.items():
        res = await session.execute(
            select(AppSetting).where(AppSetting.station_id == station_id, AppSetting.key == key)
        )
        row = res.scalar_one_or_none()
        if row:
            row.value = val
        else:
            session.add(AppSetting(station_id=station_id, key=key, value=val, description="Auto-DJ setting"))
    await session.commit()


async def _load_autodj_from_db(session: AsyncSession, station_id: int) -> Dict[str, str]:
    """Load Auto-DJ settings from PostgreSQL AppSetting with defaults."""
    res = await session.execute(
        select(AppSetting).where(
            AppSetting.station_id == station_id,
            AppSetting.key.in_(list(_AUTODJ_DEFAULTS.keys())),
        )
    )
    rows = {r.key: r.value for r in res.scalars().all()}
    return {k: rows.get(k, default) for k, default in _AUTODJ_DEFAULTS.items()}


async def _decode_redis(val, default: str) -> str:
    if val is None:
        return default
    if isinstance(val, (bytes, bytearray)):
        return val.decode()
    return str(val)

class AutoDJSettings(BaseModel):
    enabled: bool
    clock: List[str]
    min_queue_size: int
    min_artist_separation_min: int = 30
    min_title_separation_min: int = 120
    min_genre_separation_min: int = 15
    min_bpm_separation_min: int = 0
    bpm_tolerance: float = 10.0


class FormatClockCreate(BaseModel):
    name: str
    hour_of_day: int | None = None
    slots: List[str] = ["A", "B", "A", "C"]
    backtiming_enabled: bool = False
    enabled: bool = True


@router.get("/status", response_model=Dict[str, Any], dependencies=[Depends(get_current_user)])
async def get_auto_dj_status(
    station_id: int = Depends(get_current_station_id),
    session: AsyncSession = Depends(get_session),
):
    """Get the current status and settings of the Auto-DJ (Redis + PostgreSQL fallback)."""
    redis = get_redis()
    if not redis:
        raise HTTPException(status_code=503, detail="Redis not available")

    db_vals = await _load_autodj_from_db(session, station_id)

    async def _get_or_hydrate(redis_key: str, db_key: str) -> str:
        val = await redis.get(redis_key)
        if val is not None:
            return await _decode_redis(val, db_vals[db_key])
        hydrated = db_vals[db_key]
        await redis.set(redis_key, hydrated)
        return hydrated

    enabled_raw = await redis.get(autodj_enabled_key(station_id))
    if enabled_raw is None:
        enabled_str = "1" if db_vals["auto_dj_enabled"] in ("1", "true", "True") else "0"
        await redis.set(autodj_enabled_key(station_id), enabled_str)
    else:
        enabled_str = await _decode_redis(enabled_raw, "0")
    enabled = enabled_str in ("1", "true", "True")

    clock_str = await _get_or_hydrate(autodj_clock_key(station_id), "auto_dj_clock")
    clock = [c for c in clock_str.split(",") if c] or ["A", "B", "A", "C"]

    clock_index_raw = await redis.get(autodj_clock_index_key(station_id))
    clock_index = int(await _decode_redis(clock_index_raw, "0"))

    min_queue = int(await _get_or_hydrate(autodj_min_queue_key(station_id), "auto_dj_min_queue"))
    queue_len = await redis.llen(queue_key(station_id))

    artist_sep = int(await _get_or_hydrate(autodj_sep_key(station_id, "artist_sep_min"), "auto_dj_artist_sep_min"))
    title_sep = int(await _get_or_hydrate(autodj_sep_key(station_id, "title_sep_min"), "auto_dj_title_sep_min"))
    genre_sep = int(await _get_or_hydrate(autodj_sep_key(station_id, "genre_sep_min"), "auto_dj_genre_sep_min"))
    bpm_sep = int(await _get_or_hydrate(autodj_sep_key(station_id, "bpm_sep_min"), "auto_dj_bpm_sep_min"))
    bpm_tol = float(await _get_or_hydrate(autodj_sep_key(station_id, "bpm_tolerance"), "auto_dj_bpm_tolerance"))

    return {
        "enabled": enabled,
        "clock": clock,
        "current_clock_index": clock_index,
        "current_category": clock[clock_index % max(1, len(clock))] if clock else "A",
        "min_queue_size": min_queue,
        "current_queue_len": queue_len,
        "min_artist_separation_min": artist_sep,
        "min_title_separation_min": title_sep,
        "min_genre_separation_min": genre_sep,
        "min_bpm_separation_min": bpm_sep,
        "bpm_tolerance": bpm_tol,
    }


@router.post("/toggle")
async def toggle_auto_dj(
    station_id: int = Depends(get_current_station_id),
    session: AsyncSession = Depends(get_session),
    user = Depends(require_permission(PERM_MANAGE_SCHEDULER))
):
    """Toggle Auto-DJ on or off (persisted in Redis + PostgreSQL)."""
    redis = get_redis()
    if not redis:
        raise HTTPException(status_code=503, detail="Redis not available")

    enabled = await redis.get(autodj_enabled_key(station_id))
    enabled_str = await _decode_redis(enabled, "0")
    is_enabled = enabled_str in ("1", "true", "True")

    new_state = "0" if is_enabled else "1"
    await redis.set(autodj_enabled_key(station_id), new_state)
    await _persist_autodj_to_db(session, station_id, {"auto_dj_enabled": "true" if new_state == "1" else "false"})

    logger.info(f"Auto-DJ [station={station_id}] toggled by {user.username}. New state: {'ON' if new_state == '1' else 'OFF'}")

    return {"enabled": new_state == "1"}


@router.put("/settings")
async def update_auto_dj_settings(
    settings: AutoDJSettings,
    station_id: int = Depends(get_current_station_id),
    session: AsyncSession = Depends(get_session),
    user = Depends(require_permission(PERM_MANAGE_SCHEDULER))
):
    """Update Auto-DJ settings (Clock format, Min queue size, separation) in Redis + PostgreSQL."""
    redis = get_redis()
    if not redis:
        raise HTTPException(status_code=503, detail="Redis not available")

    if not settings.clock:
        raise HTTPException(status_code=400, detail="Clock cannot be empty")

    clock_csv = ",".join(settings.clock)
    await redis.set(autodj_enabled_key(station_id), "1" if settings.enabled else "0")
    await redis.set(autodj_clock_key(station_id), clock_csv)
    await redis.set(autodj_min_queue_key(station_id), str(settings.min_queue_size))
    await redis.set(autodj_sep_key(station_id, "artist_sep_min"), str(settings.min_artist_separation_min))
    await redis.set(autodj_sep_key(station_id, "title_sep_min"), str(settings.min_title_separation_min))
    await redis.set(autodj_sep_key(station_id, "genre_sep_min"), str(settings.min_genre_separation_min))
    await redis.set(autodj_sep_key(station_id, "bpm_sep_min"), str(settings.min_bpm_separation_min))
    await redis.set(autodj_sep_key(station_id, "bpm_tolerance"), str(settings.bpm_tolerance))

    # Reset index if out of bounds
    clock_index = await redis.get(autodj_clock_index_key(station_id))
    if clock_index and int(clock_index) >= len(settings.clock):
        await redis.set(autodj_clock_index_key(station_id), "0")

    await _persist_autodj_to_db(session, station_id, {
        "auto_dj_enabled": "true" if settings.enabled else "false",
        "auto_dj_clock": clock_csv,
        "auto_dj_min_queue": str(settings.min_queue_size),
        "auto_dj_artist_sep_min": str(settings.min_artist_separation_min),
        "auto_dj_title_sep_min": str(settings.min_title_separation_min),
        "auto_dj_genre_sep_min": str(settings.min_genre_separation_min),
        "auto_dj_bpm_sep_min": str(settings.min_bpm_separation_min),
        "auto_dj_bpm_tolerance": str(settings.bpm_tolerance),
    })

    logger.info(f"Auto-DJ settings [station={station_id}] updated by {user.username}")

    return {"status": "ok"}


@router.get("/clocks")
async def list_format_clocks(
    session: AsyncSession = Depends(get_session),
    user = Depends(get_current_user),
):
    """List all hourly Format Clocks."""
    res = await session.execute(select(FormatClock).order_by(FormatClock.hour_of_day.asc().nullsfirst()))
    clocks = res.scalars().all()
    return {
        "clocks": [
            {
                "id": c.id,
                "name": c.name,
                "hour_of_day": c.hour_of_day,
                "slots": json.loads(c.slots_json) if c.slots_json else [],
                "backtiming_enabled": c.backtiming_enabled,
                "enabled": c.enabled,
            }
            for c in clocks
        ]
    }


@router.post("/clocks", status_code=201)
async def create_format_clock(
    payload: FormatClockCreate,
    session: AsyncSession = Depends(get_session),
    user = Depends(require_permission(PERM_MANAGE_SCHEDULER)),
):
    """Create a new Format Clock."""
    import uuid
    clock = FormatClock(
        id=str(uuid.uuid4()),
        name=payload.name.strip(),
        hour_of_day=payload.hour_of_day,
        slots_json=json.dumps([s.strip().upper() for s in payload.slots if s.strip()]),
        backtiming_enabled=payload.backtiming_enabled,
        enabled=payload.enabled,
    )
    session.add(clock)
    await session.commit()
    await session.refresh(clock)
    return {
        "id": clock.id,
        "name": clock.name,
        "hour_of_day": clock.hour_of_day,
        "slots": json.loads(clock.slots_json),
        "backtiming_enabled": clock.backtiming_enabled,
        "enabled": clock.enabled,
    }


@router.delete("/clocks/{clock_id}")
async def delete_format_clock(
    clock_id: str,
    session: AsyncSession = Depends(get_session),
    user = Depends(require_permission(PERM_MANAGE_SCHEDULER)),
):
    """Delete a Format Clock."""
    clock = await session.get(FormatClock, clock_id)
    if not clock:
        raise HTTPException(status_code=404, detail="Format clock not found")
    await session.delete(clock)
    await session.commit()
    return {"status": "deleted", "id": clock_id}


@router.post("/generate-teaser")
async def generate_teaser_endpoint(
    start_index: int = None,
    user = Depends(require_permission(PERM_MANAGE_SCHEDULER))
):
    """
    Generate a teaser ("Lo que viene") from the next 2-3 music tracks in the queue.
    
    Extracts hooks, mixes them with jingles/crossfades, and injects the result
    at the top of the Redis queue.
    """
    from app.services.teaser_generator import generate_teaser
    
    result = await generate_teaser(start_index=start_index)
    
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("message", "Unknown error"))
    
    logger.info(f"Teaser generated by {user.username}: {result.get('message', '')}")
    
    return result


@router.get("/teasers/{teaser_id}/audio")
async def get_teaser_audio(
    teaser_id: str,
    user = Depends(require_permission(PERM_MANAGE_SCHEDULER)),
    session: AsyncSession = Depends(get_session)
):
    """
    Serve the audio file for a specific teaser.
    """
    from sqlalchemy import select
    from app.models.models import TeaserDB
    
    result = await session.execute(select(TeaserDB).where(TeaserDB.id == teaser_id))
    teaser = result.scalars().first()
    
    if not teaser:
        raise HTTPException(status_code=404, detail="Teaser not found")
        
    teaser_path = Path(teaser.filename)
    
    if not teaser_path.exists():
        raise HTTPException(status_code=404, detail="Audio file not found on disk")
    
    return FileResponse(
        path=str(teaser_path),
        media_type="audio/wav",
        filename=teaser_path.name
    )


@router.get("/teasers")
async def list_teasers(
    user = Depends(require_permission(PERM_MANAGE_SCHEDULER))
):
    """
    List all persisted teasers, ordered by creation date (newest first).
    """
    async for session in get_session():
        result = await session.execute(
            select(TeaserDB).order_by(TeaserDB.created_at.desc())
        )
        teasers = result.scalars().all()
        return [
            {
                "id": t.id,
                "filename": t.filename,
                "duration": t.duration,
                "track_count": t.track_count,
                "tracks": json.loads(t.tracks_json) if t.tracks_json else [],
                "created_at": t.created_at.isoformat() if t.created_at else None,
            }
            for t in teasers
        ]


@router.delete("/teasers/{teaser_id}")
async def delete_teaser(
    teaser_id: str,
    user = Depends(require_permission(PERM_MANAGE_SCHEDULER))
):
    """
    Delete a persisted teaser: removes DB record and audio file from disk.
    Also removes it from the Redis queue if it's still there.
    """
    async for session in get_session():
        result = await session.execute(
            select(TeaserDB).where(TeaserDB.id == teaser_id)
        )
        teaser = result.scalars().first()
        
        if not teaser:
            raise HTTPException(status_code=404, detail="Teaser not found")
        
        # 1. Delete audio file from disk
        audio_path = Path(teaser.filename)
        if audio_path.exists():
            audio_path.unlink()
            logger.info(f"Deleted teaser audio file: {audio_path}")
        
        # 2. Remove from Redis queue if present
        redis = get_redis()
        if redis:
            queue_len = await redis.llen("radio_queue")
            for i in range(queue_len):
                item_str = await redis.lindex("radio_queue", i)
                if item_str:
                    try:
                        item = json.loads(item_str)
                        if item.get("filename", "") == str(audio_path.absolute()):
                            await redis.lrem("radio_queue", 1, item_str)
                            logger.info(f"Removed teaser from Redis queue at index {i}")
                            break
                    except json.JSONDecodeError:
                        continue
        
        # 3. Remove from engine's active PLAYLIST queue
        from app.engine.radio_engine import get_engine
        engine = get_engine()
        if engine:
            with engine._lock:
                indices_to_remove = [
                    i for i, track in enumerate(engine._queue)
                    if getattr(track, 'filename', '') == str(audio_path.absolute())
                ]
            for i in reversed(indices_to_remove):
                engine.remove_from_queue(i)
                logger.info(f"Removed teaser from engine PLAYLIST queue at index {i}")
        
        # 4. Delete DB record
        await session.delete(teaser)
        await session.commit()
        
        logger.info(f"Teaser {teaser_id} deleted by {user.username}")
        
        return {"status": "ok", "message": "Teaser deleted"}

