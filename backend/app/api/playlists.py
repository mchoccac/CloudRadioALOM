"""
REST API routes for saved playlists (PostgreSQL).

Provides CRUD operations for persistent playlists
that can be saved and loaded into the playback queue.
"""

import logging
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.services import playlist_service
from app.engine.radio_engine import get_engine
from app.services.redis_queue import get_queue as get_redis_queue
from app.auth.deps import get_current_user, get_current_station_id, require_permission, PERM_MANAGE_PLAYLISTS, PERM_EDIT_QUEUE

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/playlists",
    tags=["playlists"],
    dependencies=[Depends(get_current_user)],
)


# ─── Playlist CRUD ───────────────────────────────────────────────────────

class SmartPlaylistRules(BaseModel):
    genres: List[str] = []
    categories: List[str] = []
    rotation_tiers: List[str] = []
    bpm_min: Optional[float] = None
    bpm_max: Optional[float] = None
    rating_min: Optional[int] = None
    not_played_hours: Optional[int] = None
    limit: int = 50
    order_by: str = "coldest"  # coldest | random | rating | bpm


class SmartPlaylistCreate(BaseModel):
    name: str
    description: str = ""
    rules: SmartPlaylistRules


async def evaluate_smart_rules(session: AsyncSession, rules: dict) -> list:
    """Evaluate dynamic Smart Playlist filter rules against MusicTrack."""
    import random
    from datetime import datetime, timedelta
    from sqlalchemy import select, or_
    from app.models.models import MusicTrack

    q = select(MusicTrack).where(MusicTrack.disabled == False)

    genres = [g.strip() for g in (rules.get("genres") or []) if g and g.strip()]
    if genres:
        q = q.where(or_(*[MusicTrack.genre.ilike(f"%{g}%") for g in genres]))

    categories = [c.strip() for c in (rules.get("categories") or []) if c and c.strip()]
    if categories:
        q = q.where(MusicTrack.category.in_(categories))

    tiers = [t.strip().lower() for t in (rules.get("rotation_tiers") or []) if t and t.strip()]
    if tiers:
        q = q.where(MusicTrack.rotation_tier.in_(tiers))

    if rules.get("bpm_min") is not None:
        q = q.where(MusicTrack.bpm >= float(rules["bpm_min"]))
    if rules.get("bpm_max") is not None:
        q = q.where(MusicTrack.bpm <= float(rules["bpm_max"]))
    if rules.get("rating_min") is not None:
        q = q.where(MusicTrack.rating >= int(rules["rating_min"]))
    if rules.get("not_played_hours") is not None and int(rules["not_played_hours"]) > 0:
        cutoff = datetime.utcnow() - timedelta(hours=int(rules["not_played_hours"]))
        q = q.where((MusicTrack.last_played.is_(None)) | (MusicTrack.last_played < cutoff))

    order_by = rules.get("order_by", "coldest")
    if order_by == "rating":
        q = q.order_by(MusicTrack.rating.desc())
    elif order_by == "bpm":
        q = q.order_by(MusicTrack.bpm.asc())
    else:
        q = q.order_by(MusicTrack.last_played.asc().nullsfirst())

    limit = max(1, min(500, int(rules.get("limit", 50) or 50)))
    res = await session.execute(q.limit(limit * 2 if order_by == "random" else limit))
    tracks = list(res.scalars().all())
    if order_by == "random":
        random.shuffle(tracks)
        tracks = tracks[:limit]
    return tracks


@router.post("/smart", status_code=201, dependencies=[Depends(require_permission(PERM_MANAGE_PLAYLISTS))])
async def create_smart_playlist(
    payload: SmartPlaylistCreate,
    session: AsyncSession = Depends(get_session),
):
    """Create a dynamic rule-based Smart Playlist."""
    import json
    import uuid
    from app.models.models import PlaylistDB

    pl = PlaylistDB(
        id=str(uuid.uuid4()),
        name=payload.name,
        description=payload.description,
        is_smart=True,
        rules_json=json.dumps(payload.rules.model_dump()),
    )
    session.add(pl)
    await session.commit()
    await session.refresh(pl)
    return playlist_service._playlist_to_dict(pl)


@router.get("/{playlist_id}/evaluate")
async def evaluate_smart_playlist(
    playlist_id: str,
    session: AsyncSession = Depends(get_session),
):
    """Evaluate a Smart Playlist and return its matching tracks."""
    import json
    from sqlalchemy import select
    from app.models.models import PlaylistDB

    res = await session.execute(select(PlaylistDB).where(PlaylistDB.id == playlist_id))
    pl = res.scalar_one_or_none()
    if not pl:
        raise HTTPException(status_code=404, detail="Playlist not found")
    if not getattr(pl, "is_smart", False):
        raise HTTPException(status_code=400, detail="Playlist is not a smart playlist")

    rules = json.loads(pl.rules_json) if pl.rules_json else {}
    tracks = await evaluate_smart_rules(session, rules)
    return {
        "playlist_id": pl.id,
        "name": pl.name,
        "total": len(tracks),
        "tracks": [
            {
                "id": t.id,
                "filename": t.filepath,
                "artist": t.artist,
                "title": t.title,
                "genre": t.genre,
                "bpm": t.bpm,
                "category": t.category,
                "rotation_tier": t.rotation_tier,
                "duration": t.duration,
            }
            for t in tracks
        ],
    }


@router.post("", dependencies=[Depends(require_permission(PERM_MANAGE_PLAYLISTS))])
async def create_playlist(
    name: str,
    description: str = "",
    is_favorite: bool = False,
    station_id: int = Depends(get_current_station_id),
    session: AsyncSession = Depends(get_session),
):
    """Create a new empty playlist."""
    try:
        playlist = await playlist_service.create_playlist(
            session, name=name, description=description, is_favorite=is_favorite, station_id=station_id
        )
        return playlist
    except Exception as e:
        logger.error(f"Error creating playlist: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("")
async def list_playlists(
    station_id: int = Depends(get_current_station_id),
    session: AsyncSession = Depends(get_session),
):
    """List all saved playlists."""
    try:
        playlists = await playlist_service.list_playlists(session, station_id=station_id)
        return {"playlists": playlists, "total": len(playlists)}
    except Exception as e:
        logger.error(f"Error listing playlists: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{playlist_id}")
async def get_playlist(
    playlist_id: str,
    session: AsyncSession = Depends(get_session),
):
    """Get a single playlist by ID."""
    playlist = await playlist_service.get_playlist(session, playlist_id)
    if not playlist:
        raise HTTPException(status_code=404, detail="Playlist not found")
    return playlist


@router.put("/{playlist_id}", dependencies=[Depends(require_permission(PERM_MANAGE_PLAYLISTS))])
async def update_playlist(
    playlist_id: str,
    name: Optional[str] = None,
    description: Optional[str] = None,
    is_favorite: Optional[bool] = None,
    session: AsyncSession = Depends(get_session),
):
    """Update playlist metadata."""
    playlist = await playlist_service.update_playlist(
        session, playlist_id, name=name, description=description, is_favorite=is_favorite
    )
    if not playlist:
        raise HTTPException(status_code=404, detail="Playlist not found")
    return playlist


@router.delete("/{playlist_id}", dependencies=[Depends(require_permission(PERM_MANAGE_PLAYLISTS))])
async def delete_playlist(
    playlist_id: str,
    session: AsyncSession = Depends(get_session),
):
    """Delete a playlist and all its tracks."""
    success = await playlist_service.delete_playlist(session, playlist_id)
    if not success:
        raise HTTPException(status_code=404, detail="Playlist not found")
    return {"status": "ok", "deleted_id": playlist_id}


# ─── Playlist Tracks ────────────────────────────────────────────────────

@router.get("/{playlist_id}/tracks")
async def get_playlist_tracks(
    playlist_id: str,
    check_files: bool = False,
    session: AsyncSession = Depends(get_session),
):
    """Get all tracks in a playlist.
    
    If check_files=True, also checks if each track's audio file exists on disk.
    """
    tracks = await playlist_service.get_playlist_tracks(session, playlist_id, check_files=check_files)
    return {"tracks": tracks, "total": len(tracks)}


@router.post("/{playlist_id}/tracks", dependencies=[Depends(require_permission(PERM_MANAGE_PLAYLISTS))])
async def add_track_to_playlist(
    playlist_id: str,
    filename: str,
    artist: str = "Unknown Artist",
    title: str = "Unknown Title",
    duration: float = 0.0,
    voice_track_id: Optional[str] = None,
    session: AsyncSession = Depends(get_session),
):
    """Add a track to a playlist."""
    track = await playlist_service.add_track_to_playlist(
        session, playlist_id, filename=filename,
        artist=artist, title=title, duration=duration,
        voice_track_id=voice_track_id,
    )
    if not track:
        raise HTTPException(status_code=404, detail="Playlist not found")
    return track


@router.delete("/{playlist_id}/tracks/{track_id}", dependencies=[Depends(require_permission(PERM_MANAGE_PLAYLISTS))])
async def remove_track_from_playlist(
    playlist_id: str,
    track_id: str,
    session: AsyncSession = Depends(get_session),
):
    """Remove a track from a playlist."""
    success = await playlist_service.remove_track_from_playlist(
        session, playlist_id, track_id
    )
    if not success:
        raise HTTPException(status_code=404, detail="Track or playlist not found")
    return {"status": "ok", "removed_id": track_id}


@router.post("/{playlist_id}/reorder", dependencies=[Depends(require_permission(PERM_MANAGE_PLAYLISTS))])
async def reorder_playlist_tracks(
    playlist_id: str,
    track_ids: List[str],
    session: AsyncSession = Depends(get_session),
):
    """Reorder tracks in a playlist."""
    success = await playlist_service.reorder_playlist_tracks(
        session, playlist_id, track_ids
    )
    if not success:
        raise HTTPException(status_code=404, detail="Playlist not found")
    return {"status": "ok"}


# ─── Helper: get combined queue (local engine + Redis) ──────────────────

async def _get_combined_queue():
    """Get queue from engine local + Redis (combine both)."""
    engine = get_engine()
    queue = engine.get_queue()
    combined = []
    local_filenames = set()

    # Add local queue items (from engine)
    if queue:
        for t in queue:
            local_filenames.add(t.filename)
            item = {
                "filename": t.filename,
                "artist": t.artist,
                "title": t.title,
                "duration": t.duration,
                "voice_track_id": t.voice_track_id,
                "vt_filename": t.vt_filename,
                "vt_intro_overlap": t.vt_intro_overlap,
                "vt_outro_overlap": t.vt_outro_overlap,
                "segue": getattr(t, "segue", None),
            }
            combined.append(item)

    # Append Redis items that aren't already in local queue
    redis_items = await get_redis_queue()
    if redis_items:
        for item in redis_items:
            if item.get("filename") not in local_filenames:
                combined.append({
                    "filename": item.get("filename", ""),
                    "artist": item.get("artist", "Unknown Artist"),
                    "title": item.get("title", "Unknown Title"),
                    "duration": item.get("duration", 0.0),
                    "voice_track_id": item.get("voice_track_id"),
                    "vt_filename": item.get("vt_filename"),
                    "vt_intro_overlap": item.get("vt_intro_overlap", 0.0),
                    "vt_outro_overlap": item.get("vt_outro_overlap", 0.0),
                    "segue": item.get("segue"),
                })

    return combined


# ─── Queue Operations ───────────────────────────────────────────────────

@router.post("/{playlist_id}/load-to-queue", dependencies=[Depends(require_permission(PERM_EDIT_QUEUE))])
async def load_playlist_to_queue(
    playlist_id: str,
    clear_existing: bool = True,
    session: AsyncSession = Depends(get_session),
):
    """Load all tracks from a saved or smart playlist into the playback queue."""
    try:
        import json
        from sqlalchemy import select
        from app.models.models import PlaylistDB
        from app.services.redis_queue import clear_queue as redis_clear_queue, add_to_queue as redis_add_to_queue

        pl_res = await session.execute(select(PlaylistDB).where(PlaylistDB.id == playlist_id))
        pl_obj = pl_res.scalar_one_or_none()
        if pl_obj and getattr(pl_obj, "is_smart", False):
            rules = json.loads(pl_obj.rules_json) if pl_obj.rules_json else {}
            matched = await evaluate_smart_rules(session, rules)
            if clear_existing:
                await redis_clear_queue()
            added_list = []
            for t in matched:
                await redis_add_to_queue(t.filepath)
                added_list.append({"filename": t.filepath, "artist": t.artist, "title": t.title})
            result = {
                "loaded_count": len(added_list),
                "failed_count": 0,
                "total": len(added_list),
                "failed": [],
                "added": added_list,
            }
        else:
            result = await playlist_service.load_playlist_to_queue(
                session, playlist_id, clear_existing=clear_existing
            )
        # If queue was empty, start playing
        if result.get("loaded_count", 0) > 0:
            engine = get_engine()
            if not engine.get_status().is_playing:
                engine.play()
            if clear_existing:
                from app.redis_client import get_redis
                redis = get_redis()
                if redis:
                    await redis.set("active_playlist_id", playlist_id)
        return {
            "status": "ok",
            "loaded": result.get("loaded_count", 0),
            "failed": result.get("failed_count", 0),
            "total": result.get("total", 0),
            "failed_tracks": result.get("failed", []),
            "tracks": result.get("added", []),
        }
    except Exception as e:
        logger.error(f"Error loading playlist to queue: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/{playlist_id}/append-queue", dependencies=[Depends(require_permission(PERM_MANAGE_PLAYLISTS))])
async def append_queue_to_playlist(
    playlist_id: str,
    session: AsyncSession = Depends(get_session),
):
    """Append the current playback queue to an existing playlist."""
    try:
        tracks = await _get_combined_queue()
        playlist = await playlist_service.append_queue_to_playlist(
            session, playlist_id=playlist_id, tracks=tracks
        )
        if not playlist:
            raise HTTPException(status_code=404, detail="Playlist not found")
        from app.redis_client import get_redis
        redis = get_redis()
        if redis:
            await redis.set("active_playlist_id", playlist_id)
        return playlist
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error appending queue to playlist: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/{playlist_id}/replace-with-queue", dependencies=[Depends(require_permission(PERM_MANAGE_PLAYLISTS))])
async def replace_queue_in_playlist(
    playlist_id: str,
    session: AsyncSession = Depends(get_session),
):
    """Replace all tracks in a playlist with the current playback queue."""
    try:
        tracks = await _get_combined_queue()
        playlist = await playlist_service.replace_queue_in_playlist(
            session, playlist_id=playlist_id, tracks=tracks
        )
        if not playlist:
            raise HTTPException(status_code=404, detail="Playlist not found")
        from app.redis_client import get_redis
        redis = get_redis()
        if redis:
            await redis.set("active_playlist_id", playlist_id)
        return playlist
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error replacing playlist with queue: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/save-queue", dependencies=[Depends(require_permission(PERM_MANAGE_PLAYLISTS))])
async def save_queue_as_playlist(
    name: str,
    description: str = "",
    session: AsyncSession = Depends(get_session),
):
    """Save the current playback queue as a new playlist."""
    try:
        tracks = await _get_combined_queue()
        playlist = await playlist_service.save_current_queue_as_playlist(
            session, name=name, description=description, tracks=tracks
        )
        from app.redis_client import get_redis
        redis = get_redis()
        if redis and playlist:
            await redis.set("active_playlist_id", playlist["id"] if isinstance(playlist, dict) else playlist.id)
        return playlist
    except Exception as e:
        logger.error(f"Error saving queue as playlist: {e}")
        raise HTTPException(status_code=500, detail=str(e))
