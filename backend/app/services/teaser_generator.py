"""
Teaser Generator Service for Cloud Radio ALOM.

Creates a promotional mix ("Lo que viene") by:
1. Looking ahead at the next 2-3 music tracks in the Redis queue
2. Extracting a short hook (10-12s) from each via PyAV seeking
3. Applying LUFS normalization gain
4. Assembling into a single continuous PCM mix with jingles/crossfades
5. Saving as WAV and injecting at the top of the queue (LPUSH)
"""

import json
import logging
import uuid
import asyncio
from pathlib import Path
from typing import List, Optional, Dict, Any, Tuple

import numpy as np
import av

from app.config import settings
from app.redis_client import get_redis
from app.services.redis_queue import lpush_to_queue
from app.database import get_session
from app.models.models import MusicTrack, TeaserDB
from sqlalchemy import select


logger = logging.getLogger(__name__)

# Audio constants (must match RadioEngine)
SAMPLE_RATE = 44100
CHANNELS = 2
SAMPLE_WIDTH = 2  # 16-bit
TARGET_LUFS = settings.target_lufs  # -16.0 LUFS

# Default hook duration (seconds) when hook_in/hook_out are not set
DEFAULT_HOOK_DURATION = 10.0

# Crossfade duration between segments (seconds)
CROSSFADE_DURATION = 0.5  # 500ms

# Teaser directory (relative to audio_dir)
TEASER_DIR_REL = "teasers"

# Jingle/sweeper filenames (expected in TEASER_DIR)
JINGLE_INTRO = "jingle_intro.mp3"
SWEEPER = "sweeper.wav"
JINGLE_OUTRO = "jingle_outro.mp3"

# Silence duration for missing jingles (seconds)
FALLBACK_SILENCE_SEC = 2.0


def _decode_hook_sync(filepath: str, hook_in: float, hook_out: float) -> Optional[np.ndarray]:
    """
    Synchronously decode a hook segment from an audio file using PyAV.
    
    Seeks to hook_in, decodes only the frames needed for (hook_out - hook_in) seconds,
    and returns a float32 numpy array (samples, channels) normalized to [-1.0, 1.0].
    
    Returns None on failure.
    """
    container = None
    f = None
    try:
        # Use the same _open_av_safe logic from radio_engine
        from app.engine.radio_engine import _open_av_safe
        container, f = _open_av_safe(filepath)

        # Find audio stream
        audio_stream = None
        audio_stream_idx = None
        for idx, stream in enumerate(container.streams):
            if stream.type == 'audio':
                audio_stream = stream
                audio_stream_idx = idx
                break

        if audio_stream is None or audio_stream_idx is None:
            logger.warning(f"No audio stream in {filepath}")
            return None

        # Seek to hook_in
        seek_pts = int(hook_in / audio_stream.time_base)
        try:
            container.seek(seek_pts, stream=audio_stream, backward=True, any_frame=False)
        except Exception:
            container.seek(seek_pts, stream=audio_stream)

        # Create resampler for consistent output
        resampler = av.audio.resampler.AudioResampler(
            format='s16',
            layout='stereo',
            rate=SAMPLE_RATE,
        )

        # Calculate how many samples we need
        hook_duration = hook_out - hook_in
        samples_needed = int(hook_duration * SAMPLE_RATE * CHANNELS)
        accumulated = []

        codec_ctx = audio_stream.codec_context

        # Decode packets until we have enough samples
        for packet in container.demux(audio_stream):
            try:
                frames = codec_ctx.decode(packet)
            except Exception:
                continue

            for frame in frames:
                resampled_frames = resampler.resample(frame)
                for resampled in resampled_frames:
                    arr = resampled.to_ndarray()  # (channels, samples)
                    arr = arr.transpose()  # (samples, channels)
                    flat = arr.flatten()
                    accumulated.append(flat)
                    samples_needed -= len(flat)
                    if samples_needed <= 0:
                        break
                if samples_needed <= 0:
                    break
            if samples_needed <= 0:
                break

        # Flush decoder
        try:
            flushed = codec_ctx.decode(None)
            for frame in flushed:
                resampled_frames = resampler.resample(frame)
                for resampled in resampled_frames:
                    arr = resampled.to_ndarray().transpose().flatten()
                    accumulated.append(arr)
        except Exception:
            pass

        if not accumulated:
            logger.warning(f"No audio decoded from {filepath}")
            return None

        all_samples = np.concatenate(accumulated)

        # Trim to exact needed length
        exact_needed = int(hook_duration * SAMPLE_RATE * CHANNELS)
        if len(all_samples) > exact_needed:
            all_samples = all_samples[:exact_needed]
        elif len(all_samples) < exact_needed:
            # Pad with zeros if we got less than expected
            pad = np.zeros(exact_needed - len(all_samples), dtype=np.int16)
            all_samples = np.concatenate([all_samples, pad])

        # Convert to float32 in [-1.0, 1.0] range for processing
        audio_float = all_samples.astype(np.float32) / 32768.0

        return audio_float

    except Exception as e:
        logger.error(f"Error decoding hook from {filepath}: {e}")
        return None
    finally:
        if container:
            try:
                container.close()
            except Exception:
                pass
        if f:
            try:
                f.close()
            except Exception:
                pass


def _load_audio_sync(filepath: str) -> Optional[np.ndarray]:
    """
    Load an entire audio file and return as float32 numpy array [-1.0, 1.0].
    Used for loading jingle/sweeper files.
    """
    if not Path(filepath).exists():
        logger.warning(f"Audio file not found: {filepath}")
        return None
    return _decode_hook_sync(filepath, 0.0, 9999.0)  # decode entire file


def _generate_silence(duration_sec: float) -> np.ndarray:
    """Generate silence as float32 numpy array."""
    num_samples = int(duration_sec * SAMPLE_RATE * CHANNELS)
    return np.zeros(num_samples, dtype=np.float32)


def _apply_crossfade(seg_a: np.ndarray, seg_b: np.ndarray, fade_duration: float) -> np.ndarray:
    """
    Apply a linear crossfade between two segments.
    Both segments are float32 arrays in (samples,) interleaved format.
    Returns the mixed result.
    """
    fade_samples = int(fade_duration * SAMPLE_RATE * CHANNELS)
    
    # Ensure we don't exceed segment lengths
    fade_samples = min(fade_samples, len(seg_a), len(seg_b))
    
    if fade_samples <= 0:
        # No crossfade possible, just concatenate
        return np.concatenate([seg_a, seg_b])
    
    # Extract the tail of seg_a and head of seg_b for crossfade
    tail_a = seg_a[-fade_samples:]
    head_b = seg_b[:fade_samples]
    
    # Create fade curves
    fade_out = np.linspace(1.0, 0.0, fade_samples, dtype=np.float32)
    fade_in = np.linspace(0.0, 1.0, fade_samples, dtype=np.float32)
    
    # Apply fades and mix
    mixed_fade = (tail_a * fade_out) + (head_b * fade_in)
    
    # Assemble: seg_a without tail + mixed_fade + seg_b without head
    result = np.concatenate([
        seg_a[:-fade_samples],
        mixed_fade,
        seg_b[fade_samples:]
    ])
    
    return result


def _apply_lufs_gain(audio: np.ndarray, integrated_lufs: Optional[float]) -> np.ndarray:
    """
    Apply EBU R128 normalization gain to the audio segment.
    Same logic as RadioEngine._play_current().
    """
    if integrated_lufs is None:
        return audio
    
    gain_db_offset = TARGET_LUFS - integrated_lufs
    # Hard limit to +/- 15 dB
    gain_db_offset = max(min(gain_db_offset, 15.0), -15.0)
    linear_gain = 10.0 ** (gain_db_offset / 20.0)
    
    if linear_gain != 1.0:
        audio = audio * linear_gain
    
    return audio


def _assemble_teaser(
    hooks: List[Tuple[np.ndarray, str, str]],  # (audio_array, artist, title)
    intro_jingle: Optional[np.ndarray],
    sweeper: Optional[np.ndarray],
    outro_jingle: Optional[np.ndarray],
) -> np.ndarray:
    """
    Assemble the final teaser mix from all components.
    
    Order:
      [Intro Jingle] → [Crossfade] → Hook 1 → [Crossfade/Sweeper] → Hook 2
      → [Crossfade/Sweeper] → Hook 3 → [Outro Jingle]
    """
    segments = []
    
    # 1. Intro jingle (or silence)
    if intro_jingle is not None:
        segments.append(("jingle", intro_jingle))
    else:
        segments.append(("silence", _generate_silence(FALLBACK_SILENCE_SEC)))
    
    # 2. Hook segments with crossfades/sweepers between them
    for i, (hook_audio, artist, title) in enumerate(hooks):
        if i > 0:
            # Insert sweeper or crossfade between hooks
            if sweeper is not None:
                segments.append(("sweeper", sweeper))
            # else: crossfade will be applied during assembly
        
        segments.append(("hook", hook_audio, artist, title))
    
    # 3. Outro jingle (or silence)
    if outro_jingle is not None:
        segments.append(("jingle", outro_jingle))
    else:
        segments.append(("silence", _generate_silence(FALLBACK_SILENCE_SEC)))
    
    # Now assemble with crossfades
    # First, collect just the audio arrays in order
    audio_parts = []
    for seg in segments:
        if seg[0] in ("jingle", "silence", "sweeper"):
            audio_parts.append(seg[1])
        elif seg[0] == "hook":
            audio_parts.append(seg[1])
    
    if not audio_parts:
        logger.error("No audio parts to assemble")
        return _generate_silence(1.0)
    
    # Apply crossfade between consecutive parts
    result = audio_parts[0]
    for next_part in audio_parts[1:]:
        result = _apply_crossfade(result, next_part, CROSSFADE_DURATION)
    
    return result


async def generate_teaser(session=None, start_index: int = None) -> Dict[str, Any]:
    """
    Main entry point: generate a teaser from upcoming tracks and inject into queue.
    
    Returns a dict with status information.
    """
    redis = get_redis()
    if not redis:
        return {"status": "error", "message": "Redis not connected"}
    
    # We'll manage our own session if one wasn't provided
    own_session = session is None
    if own_session:
        async for sess in get_session():
            session = sess
            break
    
    try:
        selected_tracks = []
        
        # ─── 1. Look-Ahead: inspect engine's local queue (radio_local_queue) first ────────────────
        try:
            local_queue_str = await redis.get("radio_local_queue")
            if local_queue_str:
                local_data = json.loads(local_queue_str)
                local_items = local_data.get("queue", [])
                current_idx = local_data.get("current_index", 0)
                logger.info(f"radio_local_queue: {len(local_items)} items, current_index={current_idx}")
                
                # Start after current_index (currently playing) or from start_index
                if start_index is not None and start_index >= 0:
                    start = start_index
                elif current_idx >= 0:
                    start = current_idx + 1
                else:
                    start = 1  # Skip first item, nothing is playing yet
                
                for i in range(start, len(local_items)):
                    if len(selected_tracks) >= 3:
                        break
                    
                    item = local_items[i]
                    filename = item.get("filename", "")
                    if not filename:
                        continue
                    if item.get("file_type") == "Teaser":
                        continue
                    
                    # Try DB lookup
                    result = await session.execute(
                        select(MusicTrack).where(MusicTrack.filepath == filename)
                    )
                    track = result.scalars().first()
                    
                    if track is None:
                        result = await session.execute(
                            select(MusicTrack).where(MusicTrack.filename == filename)
                        )
                        track = result.scalars().first()
                    
                    if track is None:
                        duration = item.get("duration", 0.0)
                        hook_in = duration / 3.0 if duration > 0 else 30.0
                        hook_out = min(hook_in + DEFAULT_HOOK_DURATION, duration) if duration > 0 else hook_in + DEFAULT_HOOK_DURATION
                        selected_tracks.append({
                            "filename": filename,
                            "artist": item.get("artist", "Unknown"),
                            "title": item.get("title", "Unknown"),
                            "duration": duration,
                            "hook_in": hook_in,
                            "hook_out": hook_out,
                            "integrated_lufs": None,
                            "is_db_track": False,
                        })
                    else:
                        selected_tracks.append({
                            "filename": track.filepath,
                            "artist": track.artist,
                            "title": track.title,
                            "duration": track.duration,
                            "hook_in": track.hook_in,
                            "hook_out": track.hook_out,
                            "integrated_lufs": track.integrated_lufs,
                            "is_db_track": True,
                        })
        except Exception as e:
            logger.error(f"Error reading radio_local_queue: {e}")

        # If we still need tracks, try reading the Redis queue (radio_queue)
        if len(selected_tracks) < 3:
            logger.info("radio_local_queue didn't have enough tracks - trying radio_queue")
            items_raw = await redis.lrange("radio_queue", 0, 5)
            if items_raw:
                for item_str in items_raw:
                    if len(selected_tracks) >= 3:
                        break
                    try:
                        item = json.loads(item_str)
                    except json.JSONDecodeError:
                        continue
                    
                    filename = item.get("filename", "")
                    if not filename:
                        continue
                    if item.get("file_type") == "Teaser":
                        continue
                        
                    # Skip if already in selected_tracks
                    if any(t["filename"] == filename for t in selected_tracks):
                        continue
                        
                    # Try DB lookup
                    result = await session.execute(
                        select(MusicTrack).where(MusicTrack.filepath == filename)
                    )
                    track = result.scalars().first()
                    
                    if track is None:
                        result = await session.execute(
                            select(MusicTrack).where(MusicTrack.filename == filename)
                        )
                        track = result.scalars().first()
                        
                    if track is None:
                        duration = item.get("duration", 0.0)
                        hook_in = duration / 3.0 if duration > 0 else 30.0
                        hook_out = min(hook_in + DEFAULT_HOOK_DURATION, duration) if duration > 0 else hook_in + DEFAULT_HOOK_DURATION
                        selected_tracks.append({
                            "filename": filename,
                            "artist": item.get("artist", "Unknown"),
                            "title": item.get("title", "Unknown"),
                            "duration": duration,
                            "hook_in": hook_in,
                            "hook_out": hook_out,
                            "integrated_lufs": None,
                            "is_db_track": False,
                        })
                    else:
                        selected_tracks.append({
                            "filename": track.filepath,
                            "artist": track.artist,
                            "title": track.title,
                            "duration": track.duration,
                            "hook_in": track.hook_in,
                            "hook_out": track.hook_out,
                            "integrated_lufs": track.integrated_lufs,
                            "is_db_track": True,
                        })
        
        # If still no tracks found, fallback to DB
        if not selected_tracks:
            logger.info("All queues empty - falling back to DB tracks")
            result = await session.execute(
                select(MusicTrack).order_by(MusicTrack.last_played.asc().nullsfirst()).limit(3)
            )
            db_tracks = result.scalars().all()
            if not db_tracks:
                return {"status": "error", "message": "No music tracks found in library"}
            for track in db_tracks:
                selected_tracks.append({
                    "filename": track.filepath,
                    "artist": track.artist,
                    "title": track.title,
                    "duration": track.duration,
                    "hook_in": track.hook_in,
                    "hook_out": track.hook_out,
                    "integrated_lufs": track.integrated_lufs,
                    "is_db_track": True,
                })



        
        # ─── 2. Decode hooks from each selected track ────────────────────
        hooks_info = []  # (audio_array, artist, title)
        
        for track_info in selected_tracks:
            filepath = track_info["filename"]
            
            # Determine hook_in / hook_out
            hook_in = track_info.get("hook_in")
            hook_out = track_info.get("hook_out")
            
            if hook_in is None or hook_out is None or hook_in <= 0 or hook_out <= 0:
                # Default: first third of the song, 10 seconds
                duration = track_info.get("duration", 0.0)
                if duration <= 0:
                    logger.warning(f"Cannot determine duration for {filepath}, skipping")
                    continue
                
                hook_in = duration / 3.0
                hook_out = hook_in + DEFAULT_HOOK_DURATION
                # Clamp to duration
                if hook_out > duration:
                    hook_out = duration
                    hook_in = max(0.0, hook_out - DEFAULT_HOOK_DURATION)
            
            logger.info(f"Decoding hook: {track_info['artist']} - {track_info['title']} "
                        f"[{hook_in:.1f}s → {hook_out:.1f}s]")
            
            # Decode in thread pool (PyAV is blocking)
            audio_hook = await asyncio.to_thread(
                _decode_hook_sync, filepath, hook_in, hook_out
            )
            
            if audio_hook is None:
                logger.warning(f"Failed to decode hook for {filepath}, skipping")
                continue
            
            # Apply LUFS normalization gain
            audio_hook = _apply_lufs_gain(audio_hook, track_info.get("integrated_lufs"))
            
            hooks_info.append((audio_hook, track_info["artist"], track_info["title"]))

        
        if not hooks_info:
            return {"status": "error", "message": "Failed to decode any hooks"}
        
        # ─── 3. Load jingles/sweepers ────────────────────────────────────
        teaser_dir = Path(settings.audio_dir) / TEASER_DIR_REL
        teaser_dir.mkdir(parents=True, exist_ok=True)
        
        intro_jingle = await asyncio.to_thread(
            _load_audio_sync, str(teaser_dir / JINGLE_INTRO)
        ) if (teaser_dir / JINGLE_INTRO).exists() else None
        
        sweeper = await asyncio.to_thread(
            _load_audio_sync, str(teaser_dir / SWEEPER)
        ) if (teaser_dir / SWEEPER).exists() else None
        
        outro_jingle = await asyncio.to_thread(
            _load_audio_sync, str(teaser_dir / JINGLE_OUTRO)
        ) if (teaser_dir / JINGLE_OUTRO).exists() else None
        
        # ─── 4. Assemble the teaser mix ──────────────────────────────────
        teaser_float = _assemble_teaser(hooks_info, intro_jingle, sweeper, outro_jingle)
        
        # Clip to [-1.0, 1.0] and convert to int16
        teaser_float = np.clip(teaser_float, -1.0, 1.0)
        teaser_int16 = (teaser_float * 32767.0).astype(np.int16)
        
        # ─── 5. Save as WAV file ─────────────────────────────────────────
        import time
        teaser_filename = f"teaser_{int(time.time())}_{uuid.uuid4().hex[:6]}.wav"
        wav_path = teaser_dir / teaser_filename
        
        # Write WAV using standard library (no extra deps needed)
        import struct
        num_samples = len(teaser_int16)
        num_frames = num_samples // CHANNELS
        data_bytes = teaser_int16.tobytes()
        
        with open(wav_path, 'wb') as wf:
            # RIFF header
            wf.write(b'RIFF')
            wf.write(struct.pack('<I', 36 + len(data_bytes)))
            wf.write(b'WAVE')
            # fmt chunk
            wf.write(b'fmt ')
            wf.write(struct.pack('<I', 16))  # chunk size
            wf.write(struct.pack('<H', 1))   # PCM format
            wf.write(struct.pack('<H', CHANNELS))
            wf.write(struct.pack('<I', SAMPLE_RATE))
            byte_rate = SAMPLE_RATE * CHANNELS * SAMPLE_WIDTH
            wf.write(struct.pack('<I', byte_rate))
            block_align = CHANNELS * SAMPLE_WIDTH
            wf.write(struct.pack('<H', block_align))
            wf.write(struct.pack('<H', SAMPLE_WIDTH * 8))  # bits per sample
            # data chunk
            wf.write(b'data')
            wf.write(struct.pack('<I', len(data_bytes)))
            wf.write(data_bytes)
        
        teaser_duration = num_frames / SAMPLE_RATE
        logger.info(f"Teaser saved: {wav_path} ({teaser_duration:.1f}s, {len(data_bytes)} bytes)")
        
        # ─── 6. Inject into engine queue (after current track) ───────────
        # Build track names for the title
        track_names = " + ".join([f"{a} - {t}" for _, a, t in hooks_info])
        
        from app.engine.radio_engine import get_engine
        engine = get_engine()
        
        # Use engine.insert_track with position="queue_after_current" so the teaser
        # plays immediately after the currently playing track, not at the end of Redis.
        teaser_filepath = str(Path(settings.audio_dir) / TEASER_DIR_REL / teaser_filename)
        engine.insert_track(
            filename=teaser_filepath,
            position="queue_after_current",
            run_immediately=False,
        )
        
        # Update the inserted track's metadata (insert_track creates a TrackData with defaults)
        with engine._lock:
            # Find the teaser we just inserted (it's at current_index + 1)
            insert_idx = engine._current_index + 1
            if 0 <= insert_idx < len(engine._queue):
                engine._queue[insert_idx].artist = "ALOM"
                engine._queue[insert_idx].title = f"🎵 Coming up... {track_names}"
                engine._queue[insert_idx].duration = teaser_duration
                # Mark as teaser so it can be identified later
                engine._queue[insert_idx].is_scheduled = True
            engine.save_local_queue()
            engine._broadcast_status()
        
        # ─── 7. Persist in DB ────────────────────────────────────────────
        teaser_db = TeaserDB(
            filename=str(wav_path),
            duration=teaser_duration,
            track_count=len(hooks_info),
            tracks_json=json.dumps([{"artist": a, "title": t} for _, a, t in hooks_info]),
        )
        session.add(teaser_db)
        await session.commit()
        
        logger.info(f"Teaser injected at top of queue: {track_names}")
        
        return {
            "status": "ok",
            "message": f"Teaser generated from {len(hooks_info)} tracks",
            "tracks": [{"artist": a, "title": t} for _, a, t in hooks_info],
            "duration": teaser_duration,
            "filename": str(wav_path),
            "id": teaser_db.id,
        }
    
    finally:
        if own_session:
            await session.close()



# Singleton instance
teaser_generator = type('TeaserGenerator', (), {'generate_teaser': staticmethod(generate_teaser)})()
