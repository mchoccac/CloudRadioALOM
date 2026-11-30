from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List, Optional
import os
import uuid
import asyncio
from pathlib import Path
import av

from app.database import get_session
from app.models.models import VoiceTrackDB, User
from app.models.schemas import VoiceTrackResponse, VoiceTrackUpdate
from app.api.auth import get_current_user
from app.config import settings

router = APIRouter()

VOICETRACK_DIR = Path(settings.audio_dir) / "voice_tracks"

# Ensure directory exists
os.makedirs(VOICETRACK_DIR, exist_ok=True)

def normalize_audio(input_path: str, output_path: str) -> float:
    """
    Normalizes audio to WAV 44100Hz S16LE.
    Returns duration in seconds.
    """
    import av
    import logging
    from fractions import Fraction
    logger = logging.getLogger(__name__)
    try:
        input_container = av.open(input_path)
        output_container = av.open(output_path, 'w', format='wav')

        in_stream = input_container.streams.audio[0]
        out_stream = output_container.add_stream('pcm_s16le', rate=44100)
        out_stream.layout = 'stereo'

        duration = 0.0
        
        # Instantiate the resampler OUTSIDE the loop so it maintains state/buffering
        resampler = av.AudioResampler(format='s16', layout='stereo', rate=44100)

        for frame in input_container.decode(in_stream):
            # Calculate duration
            if frame.time is not None:
                duration = max(duration, frame.time)
            
            # Fix: ensure time_base is not None to avoid PyAV crash
            # 'NoneType' object has no attribute 'numerator'
            if frame.time_base is None:
                pts = int(frame.time * 44100) if frame.time is not None else 0
                frame.pts = pts
                # Use setattr to bypass PyAV's type stub which incorrectly
                # disallows assigning Fraction to time_base
                object.__setattr__(frame, 'time_base', Fraction(1, 44100))
                
            resampled_frames = resampler.resample(frame)
            for r_frame in resampled_frames:
                for packet in out_stream.encode(r_frame):
                    output_container.mux(packet)
                    
        # Flush the resampler
        for r_frame in resampler.resample(None):
            for packet in out_stream.encode(r_frame):
                output_container.mux(packet)
                
        # Flush the encoder
        for packet in out_stream.encode(None):
            output_container.mux(packet)

        output_container.close()
        input_container.close()
        
        return duration
    except Exception as e:
        logger.error(f"Error normalizing audio: {e}")
        raise

@router.post("/upload", response_model=VoiceTrackResponse)
async def upload_voice_track(
    file: UploadFile = File(...),
    intro_overlap: float = Form(0.0),
    outro_overlap: float = Form(0.0),
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """
    Upload and normalize a voice track recorded from the browser.
    """
    if not current_user.use_mic and not current_user.full_access:
        raise HTTPException(status_code=403, detail="Not authorized to use mic/voice tracks")

    # Save uploaded temp file safely (strip directory components and limit size)
    safe_name = Path(file.filename or "upload.bin").name
    temp_filename = f"temp_{uuid.uuid4()}_{safe_name}"
    temp_path = VOICETRACK_DIR / temp_filename

    max_bytes = 50 * 1024 * 1024  # 50 MB limit
    content = await file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise HTTPException(status_code=413, detail="Uploaded voice track exceeds 50 MB limit")

    with open(temp_path, "wb") as f:
        f.write(content)

    final_filename = f"vt_{uuid.uuid4()}.wav"
    final_path = VOICETRACK_DIR / final_filename

    try:
        # Run normalization in thread pool to not block asyncio
        duration = await asyncio.to_thread(normalize_audio, str(temp_path), str(final_path))
        
        # Create DB record
        vt = VoiceTrackDB(
            filename=final_filename,
            duration=duration,
            intro_overlap=intro_overlap,
            outro_overlap=outro_overlap,
            created_by=current_user.id
        )
        db.add(vt)
        await db.commit()
        await db.refresh(vt)
        
        return vt
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to process audio: {str(e)}")
    finally:
        # Clean up temp file
        if temp_path.exists():
            os.remove(temp_path)

@router.get("/", response_model=List[VoiceTrackResponse])
async def list_voice_tracks(
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    result = await db.execute(select(VoiceTrackDB).order_by(VoiceTrackDB.created_at.desc()))
    return result.scalars().all()

async def purge_voice_track(vt_id: str, db: AsyncSession) -> bool:
    """
    Completely remove a Voice Track across all layers:
    1. RadioEngine._queue (in-memory)
    2. Redis radio_queue
    3. PostgreSQL playlist_tracks & queue_items
    4. Disk .wav file & VoiceTrackDB row
    5. Persist current queue and auto-overwrite active Saved Playlist if any
    """
    import json
    from sqlalchemy import update
    from app.engine.radio_engine import get_engine
    from app.models.models import PlaylistTrackDB, QueueItemDB
    from app.redis_client import get_redis
    from app.services.queue_persistence import save_queue_to_db

    vt = await db.get(VoiceTrackDB, vt_id)

    # 1. Clear from RadioEngine in-memory queue
    engine = get_engine()
    lock = getattr(engine, "_lock", None)
    if lock is not None:
        with lock:
            for t in getattr(engine, "_queue", []):
                if getattr(t, "voice_track_id", None) == vt_id:
                    t.voice_track_id = None
                    t.vt_filename = None
                    t.vt_intro_overlap = 0.0
                    t.vt_outro_overlap = 0.0
            if hasattr(engine, "_broadcast_status"):
                engine._broadcast_status()
            if hasattr(engine, "save_local_queue"):
                engine.save_local_queue()

    # 2. Clear from Redis queue
    from app.services.redis_queue import queue_key
    qkey = queue_key(getattr(vt, "station_id", 1) or 1)
    redis = get_redis()
    if redis:
        raw_items = await redis.lrange(qkey, 0, -1)
        if raw_items:
            updated_items = []
            changed = False
            for raw in raw_items:
                data = json.loads(raw)
                if data.get("voice_track_id") == vt_id:
                    data["voice_track_id"] = None
                    data["vt_filename"] = None
                    data["vt_intro_overlap"] = 0.0
                    data["vt_outro_overlap"] = 0.0
                    if isinstance(data.get("segue"), dict) and data["segue"].get("vt_id") == vt_id:
                        data["segue"]["vt_id"] = None
                    changed = True
                updated_items.append(json.dumps(data))
            if changed:
                async with redis.pipeline(transaction=True) as pipe:
                    pipe.delete(qkey)
                    if updated_items:
                        pipe.rpush(qkey, *updated_items)
                    await pipe.execute()

    # 3. Clear references in PostgreSQL playlist_tracks & queue_items
    await db.execute(
        update(PlaylistTrackDB)
        .where(PlaylistTrackDB.voice_track_id == vt_id)
        .values(voice_track_id=None, vt_filename=None)
    )
    await db.execute(
        update(QueueItemDB)
        .where(QueueItemDB.voice_track_id == vt_id)
        .values(voice_track_id=None)
    )

    # 4. Delete .wav file and VoiceTrackDB row
    if vt:
        file_path = VOICETRACK_DIR / vt.filename
        if file_path.exists():
            os.remove(file_path)
        await db.delete(vt)

    # 5. Persist current queue & commit
    try:
        await save_queue_to_db(db, engine)
    except Exception:
        pass
    await db.commit()

    # 6. Auto-overwrite active Saved Playlist if one is currently loaded
    if redis:
        active_id = await redis.get("active_playlist_id")
        if isinstance(active_id, (bytes, bytearray)):
            active_id = active_id.decode()
        if active_id:
            try:
                from app.api.playlists import _get_combined_queue
                from app.services import playlist_service
                tracks = await _get_combined_queue()
                await playlist_service.replace_queue_in_playlist(
                    db, playlist_id=active_id, tracks=tracks
                )
            except Exception:
                pass

    return vt is not None


@router.delete("/{vt_id}")
async def delete_voice_track(
    vt_id: str,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    if not current_user.use_mic and not current_user.full_access:
        raise HTTPException(status_code=403, detail="Not authorized")

    vt = await db.get(VoiceTrackDB, vt_id)
    if not vt:
        raise HTTPException(status_code=404, detail="Voice track not found")

    await purge_voice_track(vt_id, db)
    return {"message": "Voice track deleted"}


@router.get("/{vt_id}/audio")
async def get_voice_track_audio(
    vt_id: str,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Serve the audio file for a voice track (for preview playback)."""
    vt = await db.get(VoiceTrackDB, vt_id)
    if not vt:
        raise HTTPException(status_code=404, detail="Voice track not found")
    
    file_path = VOICETRACK_DIR / vt.filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Audio file not found on disk")
    
    return FileResponse(
        path=str(file_path),
        media_type="audio/wav",
        filename=vt.filename
    )


@router.put("/{vt_id}", response_model=VoiceTrackResponse)
async def update_voice_track(
    vt_id: str,
    update: VoiceTrackUpdate,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user)
):
    """Update voice track metadata (intro_overlap, outro_overlap)."""
    if not current_user.use_mic and not current_user.full_access:
        raise HTTPException(status_code=403, detail="Not authorized")
    
    vt = await db.get(VoiceTrackDB, vt_id)
    if not vt:
        raise HTTPException(status_code=404, detail="Voice track not found")
    
    if update.intro_overlap is not None:
        vt.intro_overlap = update.intro_overlap
    if update.outro_overlap is not None:
        vt.outro_overlap = update.outro_overlap
    
    await db.commit()
    await db.refresh(vt)
    return vt


from pydantic import BaseModel, Field


class SegueConfigRequest(BaseModel):
    queue_index: int = Field(ge=0)
    vt_id: Optional[str] = None
    offset_ms: int = Field(default=0, ge=-10000, le=10000)
    duck_level: float = Field(default=0.2, ge=0.0, le=1.0)
    fade_in_ms: int = Field(default=300, ge=0, le=5000)
    fade_out_ms: int = Field(default=300, ge=0, le=5000)


@router.get("/segue/{queue_index}")
async def get_segue_config(
    queue_index: int,
    current_user: User = Depends(get_current_user),
):
    """Get 3-track segue timeline metadata and saved mix parameters."""
    from app.services.redis_queue import get_queue_segue
    data = await get_queue_segue(queue_index)
    if not data:
        raise HTTPException(status_code=404, detail="Queue item not found")
    return data


@router.post("/segue")
async def save_segue_config(
    payload: SegueConfigRequest,
    current_user: User = Depends(get_current_user),
):
    """Persist visual Segue Editor offsets and ducking envelope into Redis queue."""
    if not current_user.use_mic and not current_user.full_access:
        raise HTTPException(status_code=403, detail="Not authorized")
    from app.services.redis_queue import update_queue_segue
    updated = await update_queue_segue(
        payload.queue_index,
        {
            "vt_id": payload.vt_id,
            "offset_ms": payload.offset_ms,
            "duck_level": payload.duck_level,
            "fade_in_ms": payload.fade_in_ms,
            "fade_out_ms": payload.fade_out_ms,
        },
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Queue item not found")
    return {"status": "ok", "queue_index": payload.queue_index, "segue": updated["segue"]}
