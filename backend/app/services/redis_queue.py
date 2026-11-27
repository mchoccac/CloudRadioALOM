import json
import logging
from typing import List, Dict, Any
from app.redis_client import get_redis
from app.engine.radio_engine import get_audio_duration, extract_metadata_pyav
from app.config import settings
from pathlib import Path

logger = logging.getLogger(__name__)

QUEUE_KEY = "radio_queue"

async def get_queue() -> List[Dict[str, Any]]:
    """Get the full queue from Redis."""
    redis = get_redis()
    if not redis:
        return []
    items = await redis.lrange(QUEUE_KEY, 0, -1)
    return [json.loads(item) for item in items]

async def add_to_queue(filename: str, is_scheduled: bool = False, voice_track_id: str = None) -> Dict[str, Any]:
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
    
    if voice_track_id:
        from app.database import get_session_sync
        from app.models.models import VoiceTrackDB
        async with get_session_sync()() as session:
            vt = await session.get(VoiceTrackDB, voice_track_id)
            if vt:
                vt_filename = vt.filename
                vt_intro_overlap = vt.intro_overlap
                vt_outro_overlap = vt.outro_overlap
            
    track = {
        "id": str(uuid.uuid4()),
        "filename": filename,
        "artist": artist,
        "title": title,
        "album": album,
        "isrc": isrc,
        "composer": composer,
        "publisher": publisher,
        "duration": duration,
        "is_scheduled": is_scheduled,
        "voice_track_id": voice_track_id,
        "vt_filename": vt_filename,
        "vt_intro_overlap": vt_intro_overlap,
        "vt_outro_overlap": vt_outro_overlap
    }
    
    await redis.rpush(QUEUE_KEY, json.dumps(track))
    logger.info(f"Added to Redis queue: {title} by {artist}")
    return track

async def pop_next_track() -> Dict[str, Any]:
    """Pop the next track from the front of the queue."""
    redis = get_redis()
    if not redis:
        return None
    item = await redis.lpop(QUEUE_KEY)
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


async def remove_from_queue(index: int) -> bool:
    """Atomically remove a track at a specific index via Redis Lua script."""
    redis = get_redis()
    if not redis or index < 0:
        return False

    res = await redis.eval(_LUA_REMOVE_AT, 1, QUEUE_KEY, str(index))
    return bool(res)

async def lpush_to_queue(item: Dict[str, Any]) -> Dict[str, Any]:
    """Prepend a track to the front of the Redis queue (LPUSH)."""
    redis = get_redis()
    if not redis:
        raise Exception("Redis not connected")
    
    import uuid
    if "id" not in item:
        item["id"] = str(uuid.uuid4())
    
    await redis.lpush(QUEUE_KEY, json.dumps(item))
    logger.info(f"LPUSH to Redis queue: {item.get('title', 'unknown')} by {item.get('artist', 'unknown')}")
    return item


async def clear_queue() -> bool:
    """Clear the entire Redis queue."""
    redis = get_redis()
    if not redis:
        return False
    await redis.delete(QUEUE_KEY)
    logger.info("Redis queue cleared")
    return True


async def reorder_queue(from_index: int, to_index: int) -> bool:
    """Atomically reorder queue by moving item from_index to to_index via Redis Lua script."""
    redis = get_redis()
    if not redis or from_index < 0:
        return False

    res = await redis.eval(_LUA_REORDER, 1, QUEUE_KEY, str(from_index), str(to_index))
    return bool(res)


async def cross_boundary_reorder(engine, from_idx: int, to_idx: int) -> bool:
    """Handle drag & drop between the engine's local queue and the Redis queue."""
    redis = get_redis()
    if not redis:
        return False
        
    local_len = len(engine._queue)
    import json
    
    if from_idx >= local_len and to_idx < local_len:
        # Redis -> Local
        redis_idx = from_idx - local_len
        items = await redis.lrange(QUEUE_KEY, 0, -1)
        if redis_idx < 0 or redis_idx >= len(items):
            return False
            
        item_json = items.pop(redis_idx)
        
        async with redis.pipeline(transaction=True) as pipe:
            pipe.delete(QUEUE_KEY)
            if items:
                pipe.rpush(QUEUE_KEY, *items)
            await pipe.execute()
            
        data = json.loads(item_json)
        from app.engine.radio_engine import TrackData
        track = TrackData(**data)
        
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
        items = await redis.lrange(QUEUE_KEY, 0, -1)
        redis_idx = max(0, min(redis_idx, len(items)))
        items.insert(redis_idx, item_json)
        
        async with redis.pipeline(transaction=True) as pipe:
            pipe.delete(QUEUE_KEY)
            if items:
                pipe.rpush(QUEUE_KEY, *items)
            await pipe.execute()
            
        # Broadcast status again since redis queue updated
        with engine._lock:
            engine._broadcast_status()
            
        return True
        
    return False

async def assign_vt_to_queue_item(redis_idx: int, voice_track_id: str, session) -> bool:
    """Assign a voice track to a queue item in Redis."""
    redis = get_redis()
    if not redis:
        return False
        
    items = await redis.lrange(QUEUE_KEY, 0, -1)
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
        pipe.delete(QUEUE_KEY)
        if items:
            pipe.rpush(QUEUE_KEY, *items)
        await pipe.execute()
        
    from app.engine.radio_engine import get_engine
    engine = get_engine()
    with engine._lock:
        engine._broadcast_status()
        
    return True


async def remove_vt_from_queue_item(redis_idx: int) -> bool:
    """Remove a voice track assignment from a queue item in Redis."""
    redis = get_redis()
    if not redis:
        return False
        
    items = await redis.lrange(QUEUE_KEY, 0, -1)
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
        pipe.delete(QUEUE_KEY)
        if items:
            pipe.rpush(QUEUE_KEY, *items)
        await pipe.execute()
        
    from app.engine.radio_engine import get_engine
    engine = get_engine()
    with engine._lock:
        engine._broadcast_status()
        
    return True
