import json
import logging
from typing import List, Dict, Any
from app.redis_client import get_redis
from app.engine.radio_engine import get_audio_duration, extract_metadata_pyav
from app.config import settings
from pathlib import Path

logger = logging.getLogger(__name__)

QUEUE_KEY = "station:1:queue"


def queue_key(station_id: int = 1) -> str:
    return f"station:{station_id}:queue"


def status_channel(station_id: int = 1) -> str:
    return f"station:{station_id}:status"


def autodj_enabled_key(station_id: int = 1) -> str:
    return f"station:{station_id}:auto_dj_enabled"


def autodj_min_queue_key(station_id: int = 1) -> str:
    return f"station:{station_id}:auto_dj_min_queue"


def autodj_clock_key(station_id: int = 1) -> str:
    return f"station:{station_id}:auto_dj_clock"


def autodj_clock_index_key(station_id: int = 1) -> str:
    return f"station:{station_id}:auto_dj_clock_index"


def autodj_sep_key(station_id: int, suffix: str) -> str:
    return f"station:{station_id}:auto_dj_{suffix}"


def archive_redis_key(station_id: int, suffix: str) -> str:
    return f"station:{station_id}:archive_{suffix}"


async def migrate_legacy_redis_keys() -> None:
    """One-shot migration of legacy single-station Redis keys to station:1:*."""
    redis = get_redis()
    if not redis:
        return
    try:
        if await redis.exists("radio_queue") and not await redis.exists(queue_key(1)):
            items = await redis.lrange("radio_queue", 0, -1)
            if items:
                await redis.rpush(queue_key(1), *items)
            await redis.delete("radio_queue")
        legacy_pairs = [
            ("auto_dj_enabled", autodj_enabled_key(1)),
            ("auto_dj_min_queue", autodj_min_queue_key(1)),
            ("auto_dj_clock", autodj_clock_key(1)),
            ("auto_dj_clock_index", autodj_clock_index_key(1)),
            ("auto_dj_artist_sep_min", autodj_sep_key(1, "artist_sep_min")),
            ("auto_dj_title_sep_min", autodj_sep_key(1, "title_sep_min")),
            ("auto_dj_genre_sep_min", autodj_sep_key(1, "genre_sep_min")),
            ("auto_dj_bpm_sep_min", autodj_sep_key(1, "bpm_sep_min")),
            ("auto_dj_bpm_tolerance", autodj_sep_key(1, "bpm_tolerance")),
            ("archive_enabled", archive_redis_key(1, "enabled")),
            ("archive_format", archive_redis_key(1, "format")),
            ("archive_bitrate", archive_redis_key(1, "bitrate")),
            ("archive_retention_days", archive_redis_key(1, "retention_days")),
        ]
        for old_k, new_k in legacy_pairs:
            if await redis.exists(old_k) and not await redis.exists(new_k):
                val = await redis.get(old_k)
                if val is not None:
                    await redis.set(new_k, val)
                await redis.delete(old_k)
    except Exception as exc:
        logger.warning("Legacy Redis key migration skipped: %s", exc)


async def get_queue(station_id: int = 1) -> List[Dict[str, Any]]:
    """Get the full queue from Redis."""
    redis = get_redis()
    if not redis:
        return []
    items = await redis.lrange(queue_key(station_id), 0, -1)
    return [json.loads(item) for item in items]

async def add_to_queue(
    filename: str,
    is_scheduled: bool = False,
    voice_track_id: str = None,
    station_id: int = 1,
) -> Dict[str, Any]:
    """Add a track to the end of the Redis queue."""
    redis = get_redis()
    if not redis:
        raise Exception("Redis not connected")
        
    audio_path = Path(settings.audio_dir) / filename
    if not audio_path.exists():
        raise FileNotFoundError(f"File not found: {filename}")
        
    import asyncio
    
    # Run blocking file I/O and PyAV operations in a thread pool
    duration = await asyncio.to_thread(get_audio_duration, str(audio_path))
    meta = await asyncio.to_thread(extract_metadata_pyav, str(audio_path))
    artist = meta.get("artist", "Unknown Artist")
    title = meta.get("title", "Unknown Title")
    album = meta.get("album", "")
    isrc = meta.get("isrc", "")
    composer = meta.get("composer", "")
    publisher = meta.get("publisher", "")
    
    import uuid
    
    vt_filename = None
    vt_intro_overlap = 0.0
    vt_outro_overlap = 0.0
    track_meta: Dict[str, Any] = {}

    from app.database import get_session_sync
    from app.models.models import VoiceTrackDB, MusicTrack, FileType
    from sqlalchemy import select, or_

    if get_session_sync() is not None:
        async with get_session_sync()() as session:
            if voice_track_id:
                vt = await session.get(VoiceTrackDB, voice_track_id)
                if vt:
                    vt_filename = vt.filename
                    vt_intro_overlap = vt.intro_overlap
                    vt_outro_overlap = vt.outro_overlap

            mt_res = await session.execute(
                select(MusicTrack, FileType)
                .outerjoin(FileType, MusicTrack.file_type_id == FileType.id)
                .where(or_(MusicTrack.filepath == str(audio_path), MusicTrack.filepath == filename))
                .limit(1)
            )
            row = mt_res.first()
            if row:
                mt, ft = row
                track_meta = {
                    "integrated_lufs": mt.integrated_lufs,
                    "cue_in_ms": mt.cue_in_ms or 0,
                    "intro_ms": mt.intro_ms or 0,
                    "mix_out_ms": mt.mix_out_ms if mt.mix_out_ms is not None else -1,
                    "cue_out_ms": mt.cue_out_ms if mt.cue_out_ms is not None else -1,
                    "playback_level": mt.playback_level if mt.playback_level is not None else 1.0,
                    "isrc": getattr(mt, "isrc", "") or isrc,
                    "file_type": ft.name if ft else "Music",
                    "color_hex": ft.color_hex if ft else "#FFFFFF",
                    "amp_db": ft.amp_db if ft else 0.0,
                    "fade_in_ms": ft.fade_in_ms if ft else -1,
                    "fade_out_ms": ft.fade_out_ms if ft else -1,
                    "mix_point_ms": ft.mix_point_ms if ft else -1,
                    "do_not_send_title": bool(ft.do_not_send_title) if ft else False,
                    "do_not_update_playcount": bool(ft.do_not_update_playcount) if ft else False,
                    "treat_as_voice": bool(ft.treat_as_voice) if ft else False,
                }
            
    track = {
        "id": str(uuid.uuid4()),
        "filename": filename,
        "artist": artist,
        "title": title,
        "album": album,
        "isrc": track_meta.get("isrc", isrc),
        "composer": composer,
        "publisher": publisher,
        "duration": duration,
        "is_scheduled": is_scheduled,
        "voice_track_id": voice_track_id,
        "vt_filename": vt_filename,
        "vt_intro_overlap": vt_intro_overlap,
        "vt_outro_overlap": vt_outro_overlap,
        "integrated_lufs": track_meta.get("integrated_lufs"),
        "cue_in_ms": track_meta.get("cue_in_ms", 0),
        "intro_ms": track_meta.get("intro_ms", 0),
        "mix_out_ms": track_meta.get("mix_out_ms", -1),
        "cue_out_ms": track_meta.get("cue_out_ms", -1),
        "playback_level": track_meta.get("playback_level", 1.0),
        "file_type": track_meta.get("file_type", "Music"),
        "color_hex": track_meta.get("color_hex", "#FFFFFF"),
        "amp_db": track_meta.get("amp_db", 0.0),
        "fade_in_ms": track_meta.get("fade_in_ms", -1),
        "fade_out_ms": track_meta.get("fade_out_ms", -1),
        "mix_point_ms": track_meta.get("mix_point_ms", -1),
        "do_not_send_title": track_meta.get("do_not_send_title", False),
        "do_not_update_playcount": track_meta.get("do_not_update_playcount", False),
        "treat_as_voice": track_meta.get("treat_as_voice", False),
    }
    
    await redis.rpush(queue_key(station_id), json.dumps(track))
    logger.info(f"Added to Redis queue: {title} by {artist}")
    return track

async def update_queue_segue(index: int, segue_params: Dict[str, Any], station_id: int = 1) -> Dict[str, Any] | None:
    """Update segue mixing parameters on a specific Redis queue item."""
    redis = get_redis()
    if not redis:
        raise Exception("Redis not connected")
    items = await get_queue(station_id=station_id)
    if not items:
        return None
    target_idx = index if 0 <= index < len(items) else len(items) - 1
    item = items[target_idx]
    item["segue"] = segue_params
    if segue_params.get("vt_id"):
        item["voice_track_id"] = segue_params["vt_id"]
    item["vt_intro_overlap"] = max(0.0, float(segue_params.get("fade_in_ms", 300)) / 1000.0)
    item["vt_outro_overlap"] = max(0.0, float(segue_params.get("fade_out_ms", 300)) / 1000.0)
    await redis.lset(queue_key(station_id), target_idx, json.dumps(item))
    return item


async def get_queue_segue(index: int, station_id: int = 1) -> Dict[str, Any] | None:
    """Get segue parameters and neighboring track metadata for a queue item."""
    items = await get_queue(station_id=station_id)
    if not items:
        return None
    target_idx = index if 0 <= index < len(items) else len(items) - 1
    current = items[target_idx]
    prev_track = items[target_idx - 1] if target_idx > 0 else None
    next_track = items[target_idx + 1] if target_idx + 1 < len(items) else None
    segue = current.get("segue") or {
        "vt_id": current.get("voice_track_id"),
        "offset_ms": 0,
        "duck_level": 0.2,
        "fade_in_ms": int((current.get("vt_intro_overlap") or 0.3) * 1000),
        "fade_out_ms": int((current.get("vt_outro_overlap") or 0.3) * 1000),
        "overlap_ms": 2500,
    }
    if "overlap_ms" not in segue:
        segue["overlap_ms"] = 2500
    return {
        "queue_index": index,
        "segue": segue,
        "prev_track": prev_track,
        "current_track": current,
        "next_track": next_track,
    }


async def pop_next_track(station_id: int = 1) -> Dict[str, Any]:
    """Pop the next track from the front of the queue."""
    redis = get_redis()
    if not redis:
        return None
    item = await redis.lpop(queue_key(station_id))
    if item:
        return json.loads(item)
    return None

_LUA_REMOVE_AT = """
local key = KEYS[1]
local idx = tonumber(ARGV[1]) + 1
local len = redis.call('LLEN', key)
if idx < 1 or idx > len then
    return 0
end
local items = redis.call('LRANGE', key, 0, -1)
table.remove(items, idx)
redis.call('DEL', key)
if #items > 0 then
    redis.call('RPUSH', key, unpack(items))
end
return 1
"""

_LUA_REORDER = """
local key = KEYS[1]
local from_idx = tonumber(ARGV[1]) + 1
local to_idx = tonumber(ARGV[2]) + 1
local len = redis.call('LLEN', key)
if from_idx < 1 or from_idx > len then
    return 0
end
if to_idx < 1 then to_idx = 1 end
if to_idx > len then to_idx = len end
local items = redis.call('LRANGE', key, 0, -1)
local item = table.remove(items, from_idx)
table.insert(items, to_idx, item)
redis.call('DEL', key)
if #items > 0 then
    redis.call('RPUSH', key, unpack(items))
end
return 1
"""


async def remove_from_queue(index: int, station_id: int = 1) -> bool:
    """Atomically remove a track at a specific index via Redis Lua script."""
    redis = get_redis()
    if not redis or index < 0:
        return False

    res = await redis.eval(_LUA_REMOVE_AT, 1, queue_key(station_id), str(index))
    return bool(res)

async def lpush_to_queue(item: Dict[str, Any], station_id: int = 1) -> Dict[str, Any]:
    """Prepend a track to the front of the Redis queue (LPUSH)."""
    redis = get_redis()
    if not redis:
        raise Exception("Redis not connected")
    
    import uuid
    if "id" not in item:
        item["id"] = str(uuid.uuid4())
    
    await redis.lpush(queue_key(station_id), json.dumps(item))
    logger.info(f"LPUSH to Redis queue: {item.get('title', 'unknown')} by {item.get('artist', 'unknown')}")
    return item


async def clear_queue(station_id: int = 1) -> bool:
    """Clear the entire Redis queue."""
    redis = get_redis()
    if not redis:
        return False
    await redis.delete(queue_key(station_id))
    logger.info("Redis queue cleared")
    return True


async def reorder_queue(from_index: int, to_index: int, station_id: int = 1) -> bool:
    """Atomically reorder queue by moving item from_index to to_index via Redis Lua script."""
    redis = get_redis()
    if not redis or from_index < 0:
        return False

    res = await redis.eval(_LUA_REORDER, 1, queue_key(station_id), str(from_index), str(to_index))
    return bool(res)


async def cross_boundary_reorder(engine, from_idx: int, to_idx: int, station_id: int = 1) -> bool:
    """Handle drag & drop between the engine's local queue and the Redis queue."""
    redis = get_redis()
    if not redis:
        return False
        
    local_len = len(engine._queue)
    import json
    
    if from_idx >= local_len and to_idx < local_len:
        # Redis -> Local
        redis_idx = from_idx - local_len
        items = await redis.lrange(queue_key(station_id), 0, -1)
        if redis_idx < 0 or redis_idx >= len(items):
            return False
            
        item_json = items.pop(redis_idx)
        
        async with redis.pipeline(transaction=True) as pipe:
            pipe.delete(queue_key(station_id))
            if items:
                pipe.rpush(queue_key(station_id), *items)
            await pipe.execute()
            
        data = json.loads(item_json)
        from dataclasses import fields as _dc_fields
        from app.engine.radio_engine import TrackData
        valid_keys = {f.name for f in _dc_fields(TrackData)}
        track = TrackData(**{k: v for k, v in data.items() if k in valid_keys})
        
        with engine._lock:
            engine._queue.insert(to_idx, track)
            if to_idx <= engine._current_index:
                engine._current_index += 1
            engine._broadcast_status()
        return True
        
    elif from_idx < local_len and to_idx >= local_len:
        # Local -> Redis
        with engine._lock:
            if from_idx < 0 or from_idx >= len(engine._queue):
                return False
                
            track = engine._queue.pop(from_idx)
            if from_idx < engine._current_index:
                engine._current_index -= 1
            elif from_idx == engine._current_index:
                engine._current_index = max(-1, engine._current_index - 1)
                
            engine._broadcast_status()
            
        from dataclasses import asdict
        track_dict = asdict(track)
        item_json = json.dumps(track_dict)
        
        redis_idx = to_idx - (local_len - 1)
        items = await redis.lrange(queue_key(station_id), 0, -1)
        redis_idx = max(0, min(redis_idx, len(items)))
        items.insert(redis_idx, item_json)
        
        async with redis.pipeline(transaction=True) as pipe:
            pipe.delete(queue_key(station_id))
            if items:
                pipe.rpush(queue_key(station_id), *items)
            await pipe.execute()
            
        # Broadcast status again since redis queue updated
        with engine._lock:
            engine._broadcast_status()
            
        return True
        
    return False

async def assign_vt_to_queue_item(redis_idx: int, voice_track_id: str, session, station_id: int = 1) -> bool:
    """Assign a voice track to a queue item in Redis."""
    redis = get_redis()
    if not redis:
        return False
        
    items = await redis.lrange(queue_key(station_id), 0, -1)
    if redis_idx < 0 or redis_idx >= len(items):
        return False
        
    from app.models.models import VoiceTrackDB
    vt = await session.get(VoiceTrackDB, voice_track_id)
    if not vt:
        return False

    item_json = items[redis_idx]
    import json
    data = json.loads(item_json)
    
    data["voice_track_id"] = vt.id
    data["vt_filename"] = vt.filename
    data["vt_intro_overlap"] = vt.intro_overlap
    data["vt_outro_overlap"] = vt.outro_overlap
    
    items[redis_idx] = json.dumps(data)
    
    async with redis.pipeline(transaction=True) as pipe:
        pipe.delete(queue_key(station_id))
        if items:
            pipe.rpush(queue_key(station_id), *items)
        await pipe.execute()
        
    from app.engine.radio_engine import get_engine
    engine = get_engine()
    lock = getattr(engine, "_lock", None)
    if lock is not None:
        with lock:
            if hasattr(engine, "_broadcast_status"):
                engine._broadcast_status()
        
    return True


async def remove_vt_from_queue_item(redis_idx: int, station_id: int = 1) -> bool:
    """Remove a voice track assignment from a queue item in Redis."""
    redis = get_redis()
    if not redis:
        return False
        
    items = await redis.lrange(queue_key(station_id), 0, -1)
    if redis_idx < 0 or redis_idx >= len(items):
        return False

    import json
    item_json = items[redis_idx]
    data = json.loads(item_json)
    
    data["voice_track_id"] = None
    data["vt_filename"] = None
    data["vt_intro_overlap"] = 0.0
    data["vt_outro_overlap"] = 0.0
    
    items[redis_idx] = json.dumps(data)
    
    async with redis.pipeline(transaction=True) as pipe:
        pipe.delete(queue_key(station_id))
        if items:
            pipe.rpush(queue_key(station_id), *items)
        await pipe.execute()
        
    from app.engine.radio_engine import get_engine
    engine = get_engine()
    lock = getattr(engine, "_lock", None)
    if lock is not None:
        with lock:
            if hasattr(engine, "_broadcast_status"):
                engine._broadcast_status()
        
    return True
