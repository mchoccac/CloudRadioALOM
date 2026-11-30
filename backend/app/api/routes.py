"""REST API routes for Cloud Radio ALOM."""

import logging
import json
from typing import List, Optional, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect, UploadFile, File, BackgroundTasks
from pathlib import Path
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.schemas import (
    TrackStatus, QueueItem, QueueResponse,
    AddToQueueRequest, SetVolumeRequest, ReorderQueueRequest,
    CartPlayRequest, SeekRequest,
    SchedulerEventCreate, SchedulerEventUpdate, SchedulerEventResponse,
    SchedulerReorderRequest,
    TimeTempConfigResponse, TimeTempConfigUpdate, TTSAnnouncementResponse,
)
from app.engine.radio_engine import get_engine

from app.config import settings
from app.scheduler.scheduler import get_scheduler
from app.database import get_session
from app.services.queue_persistence import save_queue_to_db
from app.services.redis_queue import add_to_queue, remove_from_queue, reorder_queue, get_queue, queue_key
from app.models.models import SchedulerEventDB
from app.auth.deps import (
    get_current_user,
    get_current_station_id,
    require_permission,
    PERM_MANAGE_SCHEDULER,
    PERM_RUN_NOW_SCHEDULER,
    PERM_PLAYBACK_CONTROL,
    PERM_EDIT_QUEUE,
    PERM_USE_MIC,
    PERM_MANAGE_LIBRARY,
    PERM_EDIT_DSP,
    PERM_EDIT_SETTINGS,
)
from datetime import datetime

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api",
    tags=["radio"],
    dependencies=[Depends(get_current_user)],
)

public_router = APIRouter(
    prefix="/api",
    tags=["radio"],
)


@public_router.get("/status", response_model=TrackStatus)
async def get_status(station_id: int = Depends(get_current_station_id)):
    """Get current playback status."""
    engine = get_engine(station_id)
    return engine.get_status()


@router.post("/play", dependencies=[Depends(require_permission(PERM_PLAYBACK_CONTROL))])
async def play(station_id: int = Depends(get_current_station_id)):
    """Start or resume playback."""
    engine = get_engine(station_id)
    engine.play()
    return {"status": "ok", "state": engine.get_status().state.value}


@router.post("/pause", dependencies=[Depends(require_permission(PERM_PLAYBACK_CONTROL))])
async def pause(station_id: int = Depends(get_current_station_id)):
    """Pause playback."""
    engine = get_engine(station_id)
    engine.pause()
    return {"status": "ok", "state": engine.get_status().state.value}


@router.post("/stop", dependencies=[Depends(require_permission(PERM_PLAYBACK_CONTROL))])
async def stop(fade_out_ms: int = 0, station_id: int = Depends(get_current_station_id)):
    """Stop playback with optional fade out duration in ms."""
    engine = get_engine(station_id)
    engine.stop(fade_out_ms=fade_out_ms)
    return {"status": "ok", "state": engine.get_status().state.value}


@router.post("/next", dependencies=[Depends(require_permission(PERM_PLAYBACK_CONTROL))])
async def next_track(fade_out_ms: int = 0, station_id: int = Depends(get_current_station_id)):
    """Skip to next track with optional fade out."""
    engine = get_engine(station_id)
    engine.next(fade_out_ms=fade_out_ms)
    return {"status": "ok", "state": engine.get_status().state.value}


@router.post("/prev", dependencies=[Depends(require_permission(PERM_PLAYBACK_CONTROL))])
async def prev_track(station_id: int = Depends(get_current_station_id)):
    """Go back to previous track."""
    engine = get_engine(station_id)
    engine.prev()
    return {"status": "ok", "state": engine.get_status().state.value}


@router.post("/add_to_queue", response_model=QueueItem, dependencies=[Depends(require_permission(PERM_EDIT_QUEUE))])
async def add_to_queue_route(
    request: AddToQueueRequest,
    station_id: int = Depends(get_current_station_id),
    session: AsyncSession = Depends(get_session),
):
    """Add a track to the playback queue."""
    try:
        track = await add_to_queue(filename=request.filename, station_id=station_id)
        return QueueItem(
            id=track["id"],
            artist=track["artist"],
            title=track["title"],
            duration=track["duration"],
            filename=track["filename"],
            is_scheduled=track.get("is_scheduled", False)
        )
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error adding to queue: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/queue", response_model=QueueResponse)
async def get_queue_route(station_id: int = Depends(get_current_station_id)):
    """Get the current playback queue."""
    engine = get_engine(station_id)
    queue = await get_queue(station_id=station_id)
    status = engine.get_status()
    # Convert redis dict items to QueueItem objects
    queue_items = []
    for item in queue:
        queue_items.append(QueueItem(
            id=item["id"],
            filename=item["filename"],
            artist=item["artist"],
            title=item["title"],
            duration=item["duration"],
            is_scheduled=item.get("is_scheduled", False),
            voice_track_id=item.get("voice_track_id")
        ))
    
    return QueueResponse(
        queue=queue_items,
        current_index=status.queue_position
    )


@router.delete("/queue/{index}", dependencies=[Depends(require_permission(PERM_EDIT_QUEUE))])
async def remove_from_queue_route(
    index: int,
    station_id: int = Depends(get_current_station_id),
    session: AsyncSession = Depends(get_session),
):
    """Remove a track from the queue by index. If it's a teaser, also delete the teaser record and file."""
    engine = get_engine(station_id)
    local_len = len(engine._queue)
    
    # 1. Identify the track being removed
    filename = None
    if index < local_len:
        with engine._lock:
            if index < len(engine._queue):
                filename = getattr(engine._queue[index], 'filename', None)
    else:
        redis_idx = index - local_len
        from app.redis_client import get_redis
        redis = get_redis()
        if redis:
            item_str = await redis.lindex(queue_key(station_id), redis_idx)
            if item_str:
                import json
                try:
                    item = json.loads(item_str)
                    filename = item.get("filename")
                except:
                    pass

    # 2. Remove from queue
    if index < local_len:
        success = engine.remove_from_queue(index)
    else:
        success = await remove_from_queue(index - local_len, station_id=station_id)
        
    if not success:
        raise HTTPException(status_code=404, detail="Invalid queue index")
        
    # 3. Check if it's a teaser and delete it if so
    if filename:
        from sqlalchemy import select
        from app.models.models import TeaserDB
        import logging
        from pathlib import Path
        
        logger = logging.getLogger(__name__)
        result = await session.execute(
            select(TeaserDB).where(TeaserDB.filename == filename)
        )
        teaser = result.scalars().first()
        if teaser:
            # Delete audio file from disk
            audio_path = Path(teaser.filename)
            if audio_path.exists():
                audio_path.unlink()
                logger.info(f"Deleted teaser audio file (removed from queue): {audio_path}")
            
            # Delete DB record
            await session.delete(teaser)
            await session.commit()
            logger.info(f"Teaser {teaser.id} deleted from DB because it was removed from PLAYLIST queue.")

    return {"status": "ok"}

@router.post("/queue/batch-add", dependencies=[Depends(require_permission(PERM_EDIT_QUEUE))])
async def batch_add_queue(body: Dict[str, Any]):
    """Add multiple tracks to the queue in a single request (replaces O(N) WS loops)."""
    filenames = body.get("filenames") or []
    is_scheduled = bool(body.get("is_scheduled", False))
    if not isinstance(filenames, list) or not filenames:
        raise HTTPException(status_code=400, detail="filenames must be a non-empty list")
    added = 0
    for fn in filenames[:200]:
        if isinstance(fn, str) and fn.strip():
            try:
                await add_to_queue(fn.strip(), is_scheduled=is_scheduled)
                added += 1
            except FileNotFoundError:
                continue
    engine = get_engine()
    if hasattr(engine, "_broadcast_status"):
        engine._broadcast_status()
    return {"status": "ok", "added": added}


@router.post("/queue/shuffle", dependencies=[Depends(require_permission(PERM_EDIT_QUEUE))])
async def shuffle_queue_route():
    """Shuffle upcoming tracks in the local + Redis queue atomically."""
    import random
    engine = get_engine()
    if hasattr(engine, "_lock") and hasattr(engine, "_queue"):
        with engine._lock:
            start_idx = max(0, engine._current_index + 1)
            if start_idx < len(engine._queue) - 1:
                upcoming = engine._queue[start_idx:]
                random.shuffle(upcoming)
                engine._queue[start_idx:] = upcoming
                if hasattr(engine, "save_local_queue"):
                    engine.save_local_queue()
                if hasattr(engine, "_broadcast_status"):
                    engine._broadcast_status()
    from app.redis_client import get_redis
    redis = get_redis()
    if redis:
        items = await redis.lrange("radio_queue", 0, -1)
        if len(items) > 1:
            random.shuffle(items)
            async with redis.pipeline(transaction=True) as pipe:
                pipe.delete("radio_queue")
                pipe.rpush("radio_queue", *items)
                await pipe.execute()
    return {"status": "ok"}


@router.post("/queue/{index}/voice_track", dependencies=[Depends(require_permission(PERM_USE_MIC))])
async def assign_vt_to_queue_route(index: int, voice_track_id: str, session: AsyncSession = Depends(get_session)):
    """Assign a voice track to a queue item. Replaces any existing VT."""
    from app.models.models import VoiceTrackDB, PlaylistTrackDB
    from sqlalchemy import select
    from pathlib import Path
    import os
    import logging
    logger = logging.getLogger(__name__)
    
    engine = get_engine()
    local_len = len(engine._queue)
    if index < local_len:
        # Local queue — snapshot track metadata before DB I/O (never hold engine._lock across await)
        with engine._lock:
            if index >= len(engine._queue):
                raise HTTPException(status_code=404, detail="Invalid queue index")
            track_snapshot = engine._queue[index]
            old_vt_id = track_snapshot.voice_track_id
            track_artist = track_snapshot.artist
            track_title = track_snapshot.title

        if old_vt_id and old_vt_id != voice_track_id:
            old_vt = await session.get(VoiceTrackDB, old_vt_id)
            if old_vt:
                from app.api.voicetrack import VOICETRACK_DIR
                old_file = VOICETRACK_DIR / old_vt.filename
                if old_file.exists():
                    os.remove(old_file)
                    logger.info(f"Deleted old VT file: {old_file}")
                await session.delete(old_vt)
                logger.info(f"Deleted old VT record: {old_vt_id}")

        vt = await session.get(VoiceTrackDB, voice_track_id)
        if vt:
            vt.assigned_artist = track_artist
            vt.assigned_title = track_title
            pt_result = await session.execute(
                select(PlaylistTrackDB).where(
                    PlaylistTrackDB.artist == track_artist,
                    PlaylistTrackDB.title == track_title,
                )
            )
            for pt in pt_result.scalars().all():
                pt.voice_track_id = vt.id
                pt.vt_filename = vt.filename
                pt.vt_intro_overlap = vt.intro_overlap
                pt.vt_outro_overlap = vt.outro_overlap
                vt.playlist_track_id = pt.id
            await session.commit()

        with engine._lock:
            if index < len(engine._queue):
                if vt:
                    track = engine._queue[index]
                    track.voice_track_id = vt.id
                    track.vt_filename = vt.filename
                    track.vt_intro_overlap = vt.intro_overlap
                    track.vt_outro_overlap = vt.outro_overlap
                engine._broadcast_status()
                engine.save_local_queue()
                success = True
            else:
                success = False
    else:
        # Redis queue
        from app.services.redis_queue import assign_vt_to_queue_item
        success = await assign_vt_to_queue_item(index - local_len, voice_track_id, session)
        
    if not success:
        raise HTTPException(status_code=404, detail="Invalid queue index")
    return {"status": "ok"}


@router.delete("/queue/{index}/voice_track", dependencies=[Depends(require_permission(PERM_USE_MIC))])
async def remove_vt_from_queue_route(index: int, session: AsyncSession = Depends(get_session)):
    """Remove a voice track assignment from a queue item and purge it across DB/Redis/Playlist."""
    engine = get_engine()
    local_len = len(engine._queue)
    vt_id: Optional[str] = None

    if index < local_len:
        with engine._lock:
            if index < len(engine._queue):
                track = engine._queue[index]
                vt_id = getattr(track, "voice_track_id", None)
                track.voice_track_id = None
                track.vt_filename = None
                track.vt_intro_overlap = 0.0
                track.vt_outro_overlap = 0.0
                engine._broadcast_status()
                success = True
            else:
                success = False
    else:
        from app.services.redis_queue import get_queue, remove_vt_from_queue_item
        items = await get_queue()
        redis_idx = index - local_len
        if 0 <= redis_idx < len(items):
            vt_id = items[redis_idx].get("voice_track_id")
        success = await remove_vt_from_queue_item(redis_idx)

    if not success:
        raise HTTPException(status_code=404, detail="Invalid queue index")

    if vt_id:
        from app.api.voicetrack import purge_voice_track
        await purge_voice_track(vt_id, session)

    return {"status": "ok"}


@router.post("/queue/reorder", dependencies=[Depends(require_permission(PERM_EDIT_QUEUE))])
async def reorder_queue_route(
    request: ReorderQueueRequest,
    station_id: int = Depends(get_current_station_id),
    session: AsyncSession = Depends(get_session),
):
    """Reorder the queue (for drag & drop)."""
    engine = get_engine(station_id)
    local_len = len(engine._queue)
    from_idx = request.from_index
    to_idx = request.to_index
    
    if from_idx >= local_len and to_idx >= local_len:
        success = await reorder_queue(from_idx - local_len, to_idx - local_len, station_id=station_id)
    elif from_idx < local_len and to_idx < local_len:
        success = engine.reorder_queue(from_idx, to_idx)
    else:
        from app.services.redis_queue import cross_boundary_reorder
        success = await cross_boundary_reorder(engine, from_idx, to_idx, station_id=station_id)
        
    if not success:
        raise HTTPException(status_code=400, detail="Invalid indices or cross-boundary reorder failed")
    return {"status": "ok"}


@router.post("/queue/clear", dependencies=[Depends(require_permission(PERM_EDIT_QUEUE))])
async def clear_queue(
    station_id: int = Depends(get_current_station_id),
    session: AsyncSession = Depends(get_session),
):
    """Clear the entire queue."""
    # 1. Clear Redis queue
    from app.redis_client import get_redis
    redis = get_redis()
    if redis:
        await redis.delete(queue_key(station_id))
        await redis.delete("active_playlist_id")
        
    # 2. Clear engine's future local queue
    engine = get_engine(station_id)
    engine.clear_queue()
    
    # NOTE: We do NOT clear assigned_artist/assigned_title from VoiceTrackDB here.
    # Doing so would permanently orphan the VT metadata, preventing the VoiceTrackManager
    # panel from showing assigned VTs after a reload. The VT assignments persist in the
    # playlist_tracks table and are restored when the playlist is loaded again.
    
    return {"status": "ok"}


@router.post("/seek", dependencies=[Depends(require_permission(PERM_PLAYBACK_CONTROL))])
async def seek(request: SeekRequest):
    """Seek to a specific position in the current track (in seconds)."""
    engine = get_engine()
    success = engine.seek(request.position)
    if not success:
        raise HTTPException(status_code=400, detail="Seek failed - check position and playback state")
    return {"status": "ok", "position": request.position}


@router.post("/set_volume", dependencies=[Depends(require_permission(PERM_PLAYBACK_CONTROL))])
async def set_volume(request: SetVolumeRequest):
    """Set playback volume (0.0 to 1.0)."""
    engine = get_engine()
    engine.set_volume(request.volume)
    return {"status": "ok", "volume": request.volume}


@router.get("/volume")
async def get_volume():
    """Get current volume."""
    engine = get_engine()
    return {"volume": engine.get_volume()}


@router.post("/cart/play", dependencies=[Depends(require_permission(PERM_PLAYBACK_CONTROL))])
async def play_cart(request: CartPlayRequest):
    """Play a cart/jingle item on top of current playback."""
    engine = get_engine()
    success = engine.play_cart(filename=request.filename)

    if not success:
        raise HTTPException(status_code=404, detail="Cart file not found or playback failed")
    return {"status": "ok"}


@router.post("/cart/stop_all", dependencies=[Depends(require_permission(PERM_PLAYBACK_CONTROL))])
async def stop_all_carts():
    """Stop all currently playing cart/jingle items."""
    engine = get_engine()
    engine.stop_all_carts()
    return {"status": "ok"}


@router.get("/files")
async def list_audio_files():
    """List available audio files in the audio directory."""
    audio_dir = Path(settings.audio_dir)
    if not audio_dir.exists():
        return {"files": []}

    supported_extensions = {'.mp3', '.wav', '.flac', '.ogg', '.m4a', '.aac', '.wma'}
    files = []
    for f in sorted(audio_dir.iterdir()):
        if f.suffix.lower() in supported_extensions and f.is_file():
            files.append({
                "filename": str(f),
                "name": f.stem,
                "extension": f.suffix,
                "size": f.stat().st_size
            })

    return {"files": files, "directory": str(audio_dir)}


@router.post("/upload", dependencies=[Depends(require_permission(PERM_MANAGE_LIBRARY))])
async def upload_audio_file(file: UploadFile = File(...)):
    """Upload an audio file to the audio directory."""
    audio_dir = Path(settings.audio_dir)
    if not audio_dir.exists():
        audio_dir.mkdir(parents=True, exist_ok=True)

    # Validate extension
    supported_extensions = {'.mp3', '.wav', '.flac', '.ogg', '.m4a', '.aac', '.wma', '.opus'}
    ext = Path(file.filename).suffix.lower() if file.filename else ''
    if ext not in supported_extensions:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file extension: {ext}. Supported: {', '.join(sorted(supported_extensions))}"
        )

    # Save file via bounded chunked streaming (max 250 MB)
    max_upload_bytes = 250 * 1024 * 1024
    dest_path = audio_dir / Path(file.filename).name
    total_written = 0
    try:
        with open(dest_path, 'wb') as f:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total_written += len(chunk)
                if total_written > max_upload_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"File exceeds maximum upload size of {max_upload_bytes // (1024 * 1024)} MB",
                    )
                f.write(chunk)
        logger.info(f"File uploaded: {dest_path} ({total_written} bytes)")
    except HTTPException:
        if dest_path.exists():
            dest_path.unlink(missing_ok=True)
        raise
    except Exception as e:
        if dest_path.exists():
            dest_path.unlink(missing_ok=True)
        logger.error(f"Error saving uploaded file: {e}")
        raise HTTPException(status_code=500, detail=f"Error saving file: {str(e)}")
    finally:
        await file.close()

    return {
        "status": "ok",
        "filename": str(dest_path),
        "name": dest_path.stem,
        "extension": ext,
        "size": dest_path.stat().st_size
    }


@router.get("/health")
async def health_check():
    """Health check endpoint."""
    engine = get_engine()
    status = engine.get_status()
    return {
        "status": "healthy",
        "engine": "pyav",

        "queue_length": status.queue_length,
        "state": status.state.value
    }



# ─── Library / Metadata Endpoints ────────────────────────────────────────

@router.get("/waveform")
async def get_waveform(filename: str, session: AsyncSession = Depends(get_session)):
    """Fetch waveform peaks for a specific track by filename."""
    from sqlalchemy import select
    from app.models.models import MusicTrack
    
    result = await session.execute(
        select(MusicTrack).where(MusicTrack.filepath == filename)
    )
    track = result.scalars().first()
    
    if track and track.waveform_peaks:
        if len(track.waveform_peaks) == 100 and all(p == 0.0 for p in track.waveform_peaks):
            import asyncio
            from app.utils.waveform import generate_waveform_peaks
            logger.info(f"Generating waveform on-demand for: {track.filepath}")
            peaks = await asyncio.to_thread(generate_waveform_peaks, track.filepath)
            if not peaks or len(peaks) == 0:
                peaks = [0.0] * 100
            track.waveform_peaks = peaks
            await session.commit()
            return {"peaks": peaks}
            
        return {"peaks": track.waveform_peaks}
        
    return {"peaks": []}


# ─── Scheduler (Ad) Endpoints ──────────────────────────────────────────

def _parse_scheduled_at(scheduled_at: Optional[str]) -> Optional[datetime]:
    """Parse "YYYYMMDD HHMMSS" string to datetime."""
    if not scheduled_at:
        return None
    try:
        return datetime.strptime(scheduled_at, "%Y%m%d %H%M%S")
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid scheduled_at format: {scheduled_at}. Use YYYYMMDD HHMMSS")


def _parse_end_date(end_date: Optional[str]) -> Optional[datetime]:
    """Parse "YYYYMMDD" string to datetime."""
    if not end_date:
        return None
    try:
        return datetime.strptime(end_date, "%Y%m%d")
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid end_date format: {end_date}. Use YYYYMMDD")


@router.post("/scheduler", response_model=SchedulerEventResponse, dependencies=[Depends(require_permission(PERM_MANAGE_SCHEDULER))])
async def create_scheduler_event(request: SchedulerEventCreate, session: AsyncSession = Depends(get_session)):
    """Create a new scheduler event (ad, jingle, etc.)."""
    from sqlalchemy import func, select
    try:
        max_order_res = await session.execute(select(func.coalesce(func.max(SchedulerEventDB.sort_order), -1)))
        next_order = (max_order_res.scalar() or -1) + 1

        event = SchedulerEventDB(
            name=request.name or "Scheduled Event",
            group_name=request.group_name,
            action=request.action,
            filename=request.filename,
            command_params=request.command_params,
            hour=request.hour,
            minute=request.minute,
            second=request.second,
            days_of_week=request.days_of_week,
            scheduled_at=_parse_scheduled_at(request.scheduled_at),
            end_date=_parse_end_date(request.end_date),
            intro_file=request.intro_file,
            outro_file=request.outro_file,
            repeat_interval_min=request.repeat_interval_min,
            repeat_count=request.repeat_count,
            enabled=request.enabled,
            overlay=request.overlay,
            insert_position=request.insert_position,
            run_immediately=request.run_immediately,
            pause_playlist=request.pause_playlist,
            playlist_volume=request.playlist_volume,
            shuffle_before_insert=request.shuffle_before_insert,
            do_not_run_if_stopped=request.do_not_run_if_stopped,
            expiration_date=request.expiration_date,
            expiration_action=request.expiration_action,
            dtmf_enabled=request.dtmf_enabled,
            dtmf_sequence=request.dtmf_sequence,
            dtmf_only=request.dtmf_only,
            sort_order=next_order,
        )
        session.add(event)
        await session.commit()
        await session.refresh(event)
        logger.info(f"Scheduler event created: {event.name} (scheduled_at={request.scheduled_at})")

        # Also register in the in-memory scheduler so it runs automatically
        scheduler = get_scheduler()
        if event.scheduled_at:
            scheduler.add_one_time_event(
                name=event.name,
                filename=event.filename or "",
                scheduled_at=event.scheduled_at,
                overlay=event.overlay,
                intro_file=event.intro_file,
                outro_file=event.outro_file,
                end_date=event.end_date,
                event_id=event.id,
            )
        elif event.days_of_week and event.days_of_week != "0000000":
            # Recurring event
            from app.models.schemas import SchedulerEvent as SchedulerEventSchema
            se = SchedulerEventSchema(
                id=event.id,
                name=event.name,
                action=event.action,
                filename=event.filename,
                hour=event.hour,
                minute=event.minute,
                second=event.second,
                days_of_week=[i for i, c in enumerate(event.days_of_week) if c == '1'],
                overlay=event.overlay,
                enabled=event.enabled,
                insert_position=event.insert_position,
                run_immediately=event.run_immediately,
                pause_playlist=event.pause_playlist,
                playlist_volume=event.playlist_volume,
                shuffle_before_insert=event.shuffle_before_insert,
                do_not_run_if_stopped=event.do_not_run_if_stopped,
                repeat_interval_min=event.repeat_interval_min,
                repeat_count=event.repeat_count,
                intro_file=event.intro_file,
                outro_file=event.outro_file,
                trigger_type=event.trigger_type,
                dtmf_sequence=event.dtmf_sequence,
            )
            scheduler.add_event(se)

        return event
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error creating scheduler event: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/scheduler")
async def list_scheduler_events(session: AsyncSession = Depends(get_session)):
    """List all scheduler events."""
    from sqlalchemy import select
    try:
        result = await session.execute(
            select(SchedulerEventDB).order_by(
                SchedulerEventDB.sort_order.asc(),
                SchedulerEventDB.scheduled_at.asc().nullslast(),
                SchedulerEventDB.created_at.asc(),
            )
        )
        events = result.scalars().all()
        # Build response with a computed trigger_time for convenience
        event_list = []
        for ev in events:
            ev_dict = {
                "id": ev.id,
                "name": ev.name,
                "group_name": ev.group_name,
                "action": ev.action,
                "action_type": ev.action,  # alias for frontend compatibility
                "filename": ev.filename,
                "command_params": ev.command_params,
                "hour": ev.hour,
                "minute": ev.minute,
                "second": ev.second,
                "days_of_week": ev.days_of_week,
                "scheduled_at": ev.scheduled_at.isoformat() if ev.scheduled_at else None,
                "trigger_time": ev.scheduled_at.isoformat() if ev.scheduled_at else f"{ev.hour:02d}:{ev.minute:02d}:{ev.second:02d}",
                "end_date": ev.end_date.isoformat() if ev.end_date else None,
                "intro_file": ev.intro_file,
                "outro_file": ev.outro_file,
                "repeat_interval_min": ev.repeat_interval_min,
                "repeat_count": ev.repeat_count,
                "enabled": ev.enabled,
                "overlay": ev.overlay,
                "insert_position": ev.insert_position,
                "run_immediately": ev.run_immediately,
                "pause_playlist": ev.pause_playlist,
                "playlist_volume": ev.playlist_volume,
                "shuffle_before_insert": ev.shuffle_before_insert,
                "do_not_run_if_stopped": ev.do_not_run_if_stopped,
                "expiration_date": ev.expiration_date.isoformat() if ev.expiration_date else None,
                "expiration_action": ev.expiration_action,
                "dtmf_enabled": ev.dtmf_enabled,
                "dtmf_sequence": ev.dtmf_sequence,
                "dtmf_only": ev.dtmf_only,
                "sort_order": ev.sort_order,
                "created_at": ev.created_at.isoformat() if ev.created_at else None,
                "updated_at": ev.updated_at.isoformat() if ev.updated_at else None,
            }
            event_list.append(ev_dict)
        return {"events": event_list, "total": len(event_list)}
    except Exception as e:
        logger.error(f"Error listing scheduler events: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/scheduler/reorder")
async def reorder_scheduler_events(
    request: SchedulerReorderRequest,
    session: AsyncSession = Depends(get_session),
    user=Depends(require_permission(PERM_MANAGE_SCHEDULER)),
):
    """Persist custom sort_order for scheduler events."""
    from sqlalchemy import select
    try:
        res = await session.execute(select(SchedulerEventDB))
        events_by_id = {ev.id: ev for ev in res.scalars().all()}
        for idx, event_id in enumerate(request.event_ids):
            ev = events_by_id.get(event_id)
            if ev is not None:
                ev.sort_order = idx
        await session.commit()
        return {"status": "ok", "count": len(request.event_ids)}
    except Exception as e:
        await session.rollback()
        logger.error(f"Error reordering scheduler events: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/scheduler/{event_id}", response_model=SchedulerEventResponse, dependencies=[Depends(require_permission(PERM_MANAGE_SCHEDULER))])
async def update_scheduler_event(event_id: str, request: SchedulerEventUpdate, session: AsyncSession = Depends(get_session)):
    """Update a scheduler event by ID."""
    from sqlalchemy import select
    try:
        result = await session.execute(
            select(SchedulerEventDB).where(SchedulerEventDB.id == event_id)
        )
        event = result.scalar_one_or_none()
        if not event:
            raise HTTPException(status_code=404, detail="Event not found")

        # Update only provided fields
        update_data = request.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            if field == "scheduled_at":
                setattr(event, field, _parse_scheduled_at(value))
            elif field == "end_date":
                setattr(event, field, _parse_end_date(value))
            else:
                setattr(event, field, value)

        await session.commit()
        await session.refresh(event)
        logger.info(f"Scheduler event updated: {event.name} ({event_id})")

        # Re-register in the in-memory scheduler (remove old, add updated)
        scheduler = get_scheduler()
        scheduler.remove_event(event_id)
        if event.scheduled_at:
            scheduler.add_one_time_event(
                name=event.name,
                filename=event.filename or "",
                scheduled_at=event.scheduled_at,
                overlay=event.overlay,
                intro_file=event.intro_file,
                outro_file=event.outro_file,
                end_date=event.end_date,
                event_id=event.id,
            )
        elif event.days_of_week and event.days_of_week != "0000000":
            # Recurring event - add via schema
            from app.models.schemas import SchedulerEvent as SchedulerEventSchema
            se = SchedulerEventSchema(
                id=event.id,
                name=event.name,
                action=event.action,
                filename=event.filename,
                hour=event.hour,
                minute=event.minute,
                second=event.second,
                days_of_week=[i for i, c in enumerate(event.days_of_week) if c == '1'],
                overlay=event.overlay,
                enabled=event.enabled,
            )
            scheduler.add_event(se)

        return event
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating scheduler event: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/scheduler/{event_id}/play-now", dependencies=[Depends(require_permission(PERM_RUN_NOW_SCHEDULER))])
async def play_scheduler_event_now(event_id: str, session: AsyncSession = Depends(get_session)):
    """Execute a scheduler event immediately (Play Now).
    
    Supports all action types: play, say_time_temp, stop, fadeout, setvol, next, pause.
    """
    from sqlalchemy import select
    try:
        result = await session.execute(
            select(SchedulerEventDB).where(SchedulerEventDB.id == event_id)
        )
        event = result.scalar_one_or_none()
        if not event:
            raise HTTPException(status_code=404, detail="Event not found")

        engine = get_engine()
        logger.info(f"Play Now: {event.name} (action={event.action})")

        if event.action == "say_time_temp":
            # ── Time & Temp TTS Announcement ──
            from app.services.tts_announcer import get_tts_announcement
            wav_path, metadata, tts_config = await get_tts_announcement(session)
            if wav_path:
                engine.play_tts_announcement(wav_path, config=tts_config)
                logger.info(f"Time & Temp announcement played: {metadata}")
            else:
                raise HTTPException(status_code=500, detail="Failed to generate TTS announcement")

        elif event.action == "stop":
            engine.stop()

        elif event.action == "fadeout":
            engine.stop(fade_out_ms=3000)

        elif event.action == "setvol":
            if event.playlist_volume is not None:
                engine.set_volume(event.playlist_volume)
            else:
                raise HTTPException(status_code=400, detail="setvol action requires playlist_volume")

        elif event.action == "next":
            engine.next()

        elif event.action == "pause":
            engine.pause()

        elif event.action == "play" and event.filename:
            # ── Play audio file ──
            # Play intro first if specified
            if event.intro_file:
                logger.info(f"Playing intro: {event.intro_file}")
                engine.play_cart(event.intro_file)

            if event.overlay:
                # Play as overlay (cart) - mixes over current audio
                logger.info(f"Playing overlay: {event.filename}")
                engine.play_cart(
                    event.filename,
                    duck_volume=event.playlist_volume,
                    pause_playlist=event.pause_playlist
                )
            else:
                # Add to queue and play
                await add_to_queue(event.filename, is_scheduled=True)
                if not engine.get_status().is_playing:
                    engine.play()

            # Play outro after a short delay if specified
            if event.outro_file:
                import asyncio
                async def _play_outro():
                    await asyncio.sleep(2)
                    engine.play_cart(event.outro_file)
                asyncio.create_task(_play_outro())

        else:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported action '{event.action}' or missing filename for play action"
            )

        return {"status": "ok", "event_id": event_id, "name": event.name, "action": event.action}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error playing scheduler event now: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/scheduler/{event_id}", dependencies=[Depends(require_permission(PERM_MANAGE_SCHEDULER))])
async def delete_scheduler_event(event_id: str, session: AsyncSession = Depends(get_session)):
    """Delete a scheduler event by ID."""
    from sqlalchemy import select
    try:
        result = await session.execute(
            select(SchedulerEventDB).where(SchedulerEventDB.id == event_id)
        )
        event = result.scalar_one_or_none()
        if not event:
            raise HTTPException(status_code=404, detail="Event not found")
        await session.delete(event)
        await session.commit()
        logger.info(f"Scheduler event deleted: {event.name} ({event_id})")

        # Also remove from in-memory scheduler
        scheduler = get_scheduler()
        scheduler.remove_event(event_id)

        return {"status": "ok", "deleted_id": event_id}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting scheduler event: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ─── DSP Configuration ──────────────────────────────────────────────

@router.get("/dsp")
async def get_dsp_config(session: AsyncSession = Depends(get_session)):
    """Get the current DSP configuration from the database."""
    from app.models.models import DSPConfigDB
    from app.engine.dsp_processor import get_dsp_chain
    from sqlalchemy import select
    import json

    result = await session.execute(select(DSPConfigDB).limit(1))
    config = result.scalar_one_or_none()

    if config:
        items = json.loads(config.config_json)
        if not any(i.get("name") == "multiband_compressor" for i in items):
            from app.engine.dsp_processor import MultibandCompressorEffect
            mb = MultibandCompressorEffect()
            items.append({
                "name": mb.name,
                "display_name": mb.display_name,
                "enabled": mb.enabled,
                "params": mb.get_params(),
            })
        return items

    # No config in DB yet - return defaults from DSPChain
    dsp_chain = get_dsp_chain()
    default_config = dsp_chain.to_dict()

    # Save defaults to DB
    db_config = DSPConfigDB(
        config_json=json.dumps(default_config)
    )
    session.add(db_config)
    await session.commit()

    return default_config


@router.put("/dsp", dependencies=[Depends(require_permission(PERM_EDIT_DSP))])
async def update_dsp_config(
    config: List[Dict[str, Any]],
    session: AsyncSession = Depends(get_session),
):
    """Update DSP configuration and apply it in real-time."""
    from app.models.models import DSPConfigDB
    from app.engine.dsp_processor import get_dsp_chain
    from sqlalchemy import select
    import json

    # Update in-memory DSP chain
    dsp_chain = get_dsp_chain()
    dsp_chain.from_dict(config)

    # Persist to DB
    result = await session.execute(select(DSPConfigDB).limit(1))
    db_config = result.scalar_one_or_none()

    if db_config:
        db_config.config_json = json.dumps(config)
        db_config.updated_at = datetime.utcnow()
    else:
        db_config = DSPConfigDB(config_json=json.dumps(config))
        session.add(db_config)

    await session.commit()

    return {"status": "ok"}


# ─── Time & Temperature TTS Endpoints ───────────────────────────────

@router.get("/tts/config", response_model=TimeTempConfigResponse)
async def get_tts_config(session: AsyncSession = Depends(get_session)):
    """Get the Time & Temp TTS configuration (auto-creates with defaults if empty)."""
    from app.services.tts_announcer import load_tts_config
    from app.models.models import TimeTempConfig
    from sqlalchemy import select
    
    config_dict = await load_tts_config(session)
    
    # Fetch the ORM record to get id and timestamps
    result = await session.execute(select(TimeTempConfig).limit(1))
    record = result.scalar_one_or_none()
    
    if record:
        return TimeTempConfigResponse(
            id=record.id,
            openweather_api_key=record.openweather_api_key,
            city_name=record.city_name,
            lat=record.lat,
            lon=record.lon,
            units=record.units,
            lang=record.lang,
            enabled=record.enabled,
            template=record.template,
            template_translation=record.template_translation,
            tts_voice=record.tts_voice,
            tts_speed=record.tts_speed,
            tts_noise_scale=record.tts_noise_scale,
            tts_noise_w=record.tts_noise_w,
            tts_length_scale=record.tts_length_scale,
            bed_filepath=record.bed_filepath,
            bed_volume=record.bed_volume,
            ducking_level=record.ducking_level,
            fade_duration_ms=record.fade_duration_ms,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )
    
    raise HTTPException(status_code=404, detail="TTS config not found")


@router.put("/tts/config", response_model=TimeTempConfigResponse, dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])

async def update_tts_config(
    request: TimeTempConfigUpdate,
    session: AsyncSession = Depends(get_session),
):
    """Update the Time & Temp TTS configuration."""
    from app.models.models import TimeTempConfig
    from sqlalchemy import select
    
    result = await session.execute(select(TimeTempConfig).limit(1))
    record = result.scalar_one_or_none()
    
    if not record:
        raise HTTPException(status_code=404, detail="TTS config not found. Create it via GET /api/tts/config first.")
    
    # Update only provided fields
    update_data = request.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(record, field, value)
    
    await session.commit()
    await session.refresh(record)
    
    logger.info(f"TTS config updated: {record.city_name}, voice={record.tts_voice}")
    
    return TimeTempConfigResponse(
        id=record.id,
        openweather_api_key=record.openweather_api_key,
        city_name=record.city_name,
        lat=record.lat,
        lon=record.lon,
        units=record.units,
        lang=record.lang,
            enabled=record.enabled,
            template=record.template,
            template_translation=record.template_translation,
            tts_voice=record.tts_voice,
            tts_speed=record.tts_speed,
            tts_noise_scale=record.tts_noise_scale,
            tts_noise_w=record.tts_noise_w,
            tts_length_scale=record.tts_length_scale,
            bed_filepath=record.bed_filepath,
            bed_volume=record.bed_volume,
            ducking_level=record.ducking_level,
            fade_duration_ms=record.fade_duration_ms,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )


@router.post("/tts/bulletin/preview")
async def preview_dynamic_bulletin(session: AsyncSession = Depends(get_session)):
    """Preview a dynamic TTS news + weather bulletin script."""
    from app.services.tts_announcer import build_dynamic_bulletin_script
    script = await build_dynamic_bulletin_script(session)
    return {"script": script}


@router.post("/tts/bulletin/trigger", dependencies=[Depends(require_permission(PERM_RUN_NOW_SCHEDULER))])
async def trigger_dynamic_bulletin(session: AsyncSession = Depends(get_session)):
    """Generate, synthesize, and play a dynamic TTS news + weather bulletin."""
    from app.services.tts_announcer import build_dynamic_bulletin_script, load_tts_config, synthesize_tts
    config = await load_tts_config(session)
    script = await build_dynamic_bulletin_script(session)
    wav_path = await synthesize_tts(script, config)
    played = False
    if wav_path:
        engine = get_engine()
        played = engine.play_tts_announcement(wav_path, config=config)
    return {
        "status": "ok" if (wav_path and played) else ("synthesized" if wav_path else "script_only"),
        "played": played,
        "script": script,
        "wav_path": wav_path,
    }


@router.get("/tts/voices")

async def list_tts_voices():
    """
    List all available Piper TTS voices.
    
    Fetches the official Piper voice catalog from HuggingFace dynamically.
    
    Returns two lists:
    - installed: voices that have been downloaded and are ready to use
    - available: voices that can be downloaded from HuggingFace
    
    Each voice includes: voice name, language, speaker, quality, size_mb.
    """
    from app.services.piper_voices import get_voices
    return await get_voices()


@router.post("/tts/voices/install", dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def install_tts_voice(voice: str):
    """
    Download and install a Piper TTS voice model from HuggingFace.
    
    The model is downloaded to /usr/share/piper/voices/ (persistent volume).
    Once installed, it can be selected via PUT /api/tts/config.
    
    Args:
        voice: Voice name, e.g. "es_ES-davefx-medium"
    """
    from app.services.piper_voices import install_voice, fetch_voice_catalog
    
    # Verify the voice exists in the catalog
    catalog = await fetch_voice_catalog()
    info = next((v for v in catalog if v["voice"] == voice), None)
    if not info:
        raise HTTPException(
            status_code=404,
            detail=f"Voice '{voice}' not found in catalog. Available voices: GET /api/tts/voices"
        )
    
    logger.info(f"Installing Piper voice: {voice} ({info['language']} - {info['speaker']})")
    
    # Run installation in a thread to avoid blocking
    import asyncio
    success = await asyncio.to_thread(install_voice, voice)
    
    if success:
        logger.info(f"Piper voice installed successfully: {voice}")
        return {
            "status": "ok",
            "voice": voice,
            "message": f"Voz '{voice}' instalada correctamente",
        }
    else:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to install voice '{voice}'. Check logs for details."
        )


@router.delete("/tts/voices/{voice}", dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def delete_tts_voice(voice: str):
    """
    Delete an installed Piper TTS voice model from disk.
    
    Args:
        voice: Voice name, e.g. "es_ES-davefx-medium"
    """
    from app.services.piper_voices import delete_voice
    
    success = delete_voice(voice)
    
    if success:
        logger.info(f"Piper voice deleted: {voice}")
        return {
            "status": "ok",
            "voice": voice,
            "message": f"Voz '{voice}' eliminada",
        }
    else:
        raise HTTPException(
            status_code=404,
            detail=f"Voice '{voice}' not found on disk"
        )


@router.post("/tts/trigger", response_model=TTSAnnouncementResponse, dependencies=[Depends(require_permission(PERM_RUN_NOW_SCHEDULER))])
async def trigger_tts_announcement(
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
):
    """
    Trigger a Time & Temp TTS announcement.
    
    Generates the TTS audio file and queues it for playback via the RadioEngine.
    The announcement will:
    1. Duck the main track volume
    2. Play the bed music (if configured)
    3. Superimpose the TTS voice
    4. Restore volume after completion
    """
    from app.services.tts_announcer import get_tts_announcement
    
    wav_path, metadata, tts_config = await get_tts_announcement(session)
    
    if not wav_path:
        return TTSAnnouncementResponse(
            success=False,
            message="Failed to generate TTS announcement. Check logs for details."
        )
    
    # Queue the TTS audio for playback via the engine
    engine = get_engine()
    engine.play_tts_announcement(wav_path, config=tts_config)
    
    logger.info(f"TTS announcement triggered: {metadata}")
    
    return TTSAnnouncementResponse(
        success=True,
        wav_filepath=wav_path,
        metadata=metadata,
        message="TTS announcement generated and queued for playback"
    )


# ─── NLP Manager Endpoints (DEPRECATED - removed in favor of template-based phrases) ───

