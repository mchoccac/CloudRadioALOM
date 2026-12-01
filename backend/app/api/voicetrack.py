from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List, Optional
import io
import os
import uuid
import asyncio
import wave
from pathlib import Path
import av
import numpy as np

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
    overlap_ms: int = Field(default=2500, ge=0, le=10000)


async def _resolve_segue_context(queue_index: int) -> Optional[dict]:
    """Resolve segue metadata from Redis queue, falling back to live engine._queue."""
    from app.services.redis_queue import get_queue_segue

    data = await get_queue_segue(queue_index)
    if data and data.get("current_track"):
        return data

    from app.engine.radio_engine import get_engine
    engine = get_engine()
    with engine._lock:
        q = list(engine._queue)
        if not (0 <= queue_index < len(q)):
            return None
        curr_obj = q[queue_index]
        prev_obj = q[queue_index - 1] if queue_index > 0 else None
        next_obj = q[queue_index + 1] if queue_index + 1 < len(q) else None
        return {
            "queue_index": queue_index,
            "segue": getattr(curr_obj, "segue", None) or {
                "vt_id": curr_obj.voice_track_id,
                "offset_ms": 0,
                "duck_level": 0.2,
                "fade_in_ms": int((curr_obj.vt_intro_overlap or 0.3) * 1000),
                "fade_out_ms": int((curr_obj.vt_outro_overlap or 0.3) * 1000),
                "overlap_ms": 2500,
            },
            "prev_track": {"filename": prev_obj.filename, "title": prev_obj.title, "artist": prev_obj.artist} if prev_obj else None,
            "current_track": {"filename": curr_obj.filename, "title": curr_obj.title, "artist": curr_obj.artist, "voice_track_id": curr_obj.voice_track_id},
            "next_track": {"filename": next_obj.filename, "title": next_obj.title, "artist": next_obj.artist} if next_obj else None,
        }


@router.get("/segue/{queue_index}")
async def get_segue_config(
    queue_index: int,
    current_user: User = Depends(get_current_user),
):
    """Get 3-track segue timeline metadata and saved mix parameters."""
    data = await _resolve_segue_context(queue_index)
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
    segue_payload = {
        "vt_id": payload.vt_id,
        "offset_ms": payload.offset_ms,
        "duck_level": payload.duck_level,
        "fade_in_ms": payload.fade_in_ms,
        "fade_out_ms": payload.fade_out_ms,
        "overlap_ms": payload.overlap_ms,
    }
    updated = await update_queue_segue(payload.queue_index, segue_payload)
    # Keep live engine._queue in sync so Save Queue as Playlist persists segue_json
    from app.engine.radio_engine import get_engine
    engine = get_engine()
    with engine._lock:
        if 0 <= payload.queue_index < len(engine._queue):
            item = engine._queue[payload.queue_index]
            item.segue = segue_payload
            item.vt_intro_overlap = max(0.0, float(payload.fade_in_ms) / 1000.0)
            item.vt_outro_overlap = max(0.0, float(payload.fade_out_ms) / 1000.0)
            engine.save_local_queue()
        elif not updated:
            raise HTTPException(status_code=404, detail="Queue item not found")
    return {"status": "ok", "queue_index": payload.queue_index, "segue": (updated["segue"] if updated else segue_payload)}


def _decode_audio_segment(
    filepath: str,
    start_sec: float,
    duration_sec: float,
    target_sr: int = 44100,
) -> np.ndarray:
    """Decode a segment [start_sec, start_sec + duration_sec] to float32 stereo (N, 2)."""
    path = Path(filepath)
    if not path.is_absolute():
        path = Path(settings.audio_dir) / filepath
    if not path.exists():
        return np.zeros((0, 2), dtype=np.float32)

    container = av.open(str(path))
    try:
        if not container.streams.audio:
            return np.zeros((0, 2), dtype=np.float32)
        stream = container.streams.audio[0]
        total_dur = 0.0
        if stream.duration and stream.time_base:
            total_dur = float(stream.duration * stream.time_base)
        elif container.duration:
            total_dur = float(container.duration) / av.TIME_BASE

        if start_sec < 0:
            actual_start = max(0.0, total_dur + start_sec) if total_dur > 0 else 0.0
        else:
            actual_start = max(0.0, start_sec)

        if actual_start > 0 and stream.time_base:
            try:
                container.seek(int(actual_start / float(stream.time_base)), stream=stream)
            except Exception:
                pass

        resampler = av.AudioResampler(format="flt", layout="stereo", rate=target_sr)
        chunks: List[np.ndarray] = []
        collected = 0
        target_samples = int(duration_sec * target_sr)

        for frame in container.decode(stream):
            t = float(frame.time) if frame.time is not None else None
            if t is not None and t + 0.25 < actual_start:
                continue
            for r_frame in resampler.resample(frame):
                arr = r_frame.to_ndarray()
                # av flt stereo can be planar (2, N) or packed (1, 2*N)
                if arr.ndim == 2 and arr.shape[0] == 2:
                    stereo = arr.T
                elif arr.ndim == 2 and arr.shape[1] == 2:
                    stereo = arr
                else:
                    stereo = arr.reshape(-1, 2)
                chunks.append(stereo.astype(np.float32, copy=False))
                collected += stereo.shape[0]
            if collected >= target_samples:
                break

        for r_frame in resampler.resample(None):
            arr = r_frame.to_ndarray()
            if arr.ndim == 2 and arr.shape[0] == 2:
                stereo = arr.T
            elif arr.ndim == 2 and arr.shape[1] == 2:
                stereo = arr
            else:
                stereo = arr.reshape(-1, 2)
            chunks.append(stereo.astype(np.float32, copy=False))

        if not chunks:
            return np.zeros((0, 2), dtype=np.float32)
        out = np.concatenate(chunks, axis=0)
        return out[:target_samples]
    finally:
        container.close()


def _render_segue_preview_wav(
    prev_filepath: Optional[str],
    curr_filepath: Optional[str],
    vt_filepath: Optional[str],
    offset_ms: int,
    duck_level: float,
    fade_in_ms: int,
    fade_out_ms: int,
    overlap_ms: int = 2500,
    sr: int = 44100,
) -> bytes:
    """Mix outgoing tail + optional voice track (with ducking) + incoming head into WAV bytes."""
    seg_sec = 12.0
    crossfade_sec = max(0.0, min(10.0, float(overlap_ms) / 1000.0))

    prev_arr = _decode_audio_segment(prev_filepath, -seg_sec, seg_sec, sr) if prev_filepath else np.zeros((0, 2), dtype=np.float32)
    curr_arr = _decode_audio_segment(curr_filepath, 0.0, seg_sec, sr) if curr_filepath else np.zeros((0, 2), dtype=np.float32)
    vt_arr = _decode_audio_segment(vt_filepath, 0.0, 15.0, sr) if vt_filepath else np.zeros((0, 2), dtype=np.float32)

    overlap_samples = int(crossfade_sec * sr)
    prev_len = prev_arr.shape[0]
    curr_len = curr_arr.shape[0]

    if prev_len > 0 and curr_len > 0:
        curr_start = max(0, prev_len - min(overlap_samples, prev_len, curr_len))
    elif prev_len > 0:
        curr_start = prev_len
    else:
        curr_start = 0

    total_len = max(prev_len, curr_start + curr_len)
    if vt_arr.shape[0] > 0:
        vt_center = curr_start if prev_len > 0 else 0
        vt_start = max(0, vt_center - vt_arr.shape[0] // 2 + int((offset_ms / 1000.0) * sr))
        total_len = max(total_len, vt_start + vt_arr.shape[0])
    else:
        vt_start = 0

    if total_len == 0:
        total_len = sr  # 1s silence fallback

    music_mix = np.zeros((total_len, 2), dtype=np.float32)

    if prev_len > 0:
        p = prev_arr.copy()
        fo_samples = min(prev_len, int((fade_out_ms / 1000.0) * sr))
        if fo_samples > 0:
            ramp = np.linspace(1.0, 0.0, fo_samples, dtype=np.float32)[:, None]
            p[-fo_samples:] *= ramp
        music_mix[:prev_len] += p

    if curr_len > 0:
        c = curr_arr.copy()
        fi_samples = min(curr_len, int((fade_in_ms / 1000.0) * sr))
        if fi_samples > 0:
            ramp = np.linspace(0.0, 1.0, fi_samples, dtype=np.float32)[:, None]
            c[:fi_samples] *= ramp
        music_mix[curr_start : curr_start + curr_len] += c

    if vt_arr.shape[0] > 0:
        vt_end = vt_start + vt_arr.shape[0]
        duck = np.ones((total_len, 1), dtype=np.float32)
        duck[vt_start:vt_end] = float(duck_level)
        ramp_len = min(int(0.2 * sr), max(1, vt_arr.shape[0] // 4))
        if vt_start + ramp_len <= vt_end:
            duck[vt_start : vt_start + ramp_len] = np.linspace(1.0, float(duck_level), ramp_len, dtype=np.float32)[:, None]
            duck[vt_end - ramp_len : vt_end] = np.linspace(float(duck_level), 1.0, ramp_len, dtype=np.float32)[:, None]
        music_mix *= duck
        music_mix[vt_start:vt_end] += vt_arr

    pcm = np.clip(music_mix, -1.0, 1.0)
    pcm_s16 = (pcm * 32767.0).astype(np.int16)

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm_s16.tobytes())
    return buf.getvalue()


def _compute_segment_peaks(
    filepath: Optional[str],
    start_sec: float,
    duration_sec: float,
    bars: int = 96,
    sr: int = 44100,
) -> tuple[List[float], float]:
    """Decode a transition segment and return normalized [0..1] peak bars and actual duration."""
    if not filepath:
        return [], 0.0
    try:
        arr = _decode_audio_segment(filepath, start_sec, duration_sec, sr)
    except Exception:
        return [], 0.0
    if arr.shape[0] == 0:
        return [], 0.0
    mono = np.max(np.abs(arr), axis=1)
    actual_dur = float(arr.shape[0]) / float(sr)
    if len(mono) < bars:
        peaks = [round(float(v), 3) for v in mono]
        return peaks, round(actual_dur, 2)
    chunk_size = len(mono) // bars
    trimmed = mono[: chunk_size * bars].reshape(bars, chunk_size)
    raw_peaks = np.max(trimmed, axis=1)
    max_val = float(np.max(raw_peaks)) if raw_peaks.size > 0 else 1.0
    if max_val > 0:
        raw_peaks = raw_peaks / max_val
    return [round(float(v), 3) for v in raw_peaks], round(actual_dur, 2)


@router.get("/segue/{queue_index}/waveforms")
async def get_segue_waveforms(
    queue_index: int,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Return normalized waveform peaks for outgoing tail, optional voice track, and incoming head."""
    data = await _resolve_segue_context(queue_index)
    if not data:
        raise HTTPException(status_code=404, detail="Queue item not found")

    prev_track = data.get("prev_track")
    curr_track = data.get("current_track")
    segue = data.get("segue") or {}
    vt_id = segue.get("vt_id") or (curr_track.get("voice_track_id") if curr_track else None)

    vt_filepath: Optional[str] = None
    if vt_id:
        vt = await db.get(VoiceTrackDB, vt_id)
        if vt:
            vt_filepath = str(VOICETRACK_DIR / vt.filename)

    def _compute_all():
        prev_peaks, prev_dur = _compute_segment_peaks(
            prev_track.get("filename") if prev_track else None, -12.0, 12.0
        )
        vt_peaks, vt_dur = _compute_segment_peaks(vt_filepath, 0.0, 15.0)
        curr_peaks, curr_dur = _compute_segment_peaks(
            curr_track.get("filename") if curr_track else None, 0.0, 12.0
        )
        return {
            "prev_peaks": prev_peaks,
            "prev_duration_sec": prev_dur,
            "vt_peaks": vt_peaks,
            "vt_duration_sec": vt_dur,
            "curr_peaks": curr_peaks,
            "curr_duration_sec": curr_dur,
        }

    return await asyncio.to_thread(_compute_all)


@router.post("/segue/preview")
async def preview_segue_mix(
    payload: SegueConfigRequest,
    db: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Render a short 3-track segue mix preview WAV using the provided slider parameters."""
    data = await _resolve_segue_context(payload.queue_index)
    if not data:
        raise HTTPException(status_code=404, detail="Queue item not found")

    prev_track = data.get("prev_track")
    curr_track = data.get("current_track")
    if not curr_track:
        raise HTTPException(status_code=404, detail="Queue item not found")

    vt_filepath: Optional[str] = None
    effective_vt_id = payload.vt_id or curr_track.get("voice_track_id")
    if effective_vt_id:
        vt = await db.get(VoiceTrackDB, effective_vt_id)
        if vt:
            vt_filepath = str(VOICETRACK_DIR / vt.filename)

    wav_bytes = await asyncio.to_thread(
        _render_segue_preview_wav,
        prev_track.get("filename") if prev_track else None,
        curr_track.get("filename"),
        vt_filepath,
        payload.offset_ms,
        payload.duck_level,
        payload.fade_in_ms,
        payload.fade_out_ms,
        payload.overlap_ms,
    )
    return Response(content=wav_bytes, media_type="audio/wav")
