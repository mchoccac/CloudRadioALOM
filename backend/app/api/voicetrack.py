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

    file_path = VOICETRACK_DIR / vt.filename
    if file_path.exists():
        os.remove(file_path)

    await db.delete(vt)
    await db.commit()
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
