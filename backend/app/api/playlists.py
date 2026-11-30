"""
REST API routes for saved playlists (PostgreSQL).

Provides CRUD operations for persistent playlists
that can be saved and loaded into the playback queue.
"""

import logging
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.services import playlist_service
from app.engine.radio_engine import get_engine
from app.services.redis_queue import get_queue as get_redis_queue
from app.auth.deps import get_current_user, require_permission, PERM_MANAGE_PLAYLISTS, PERM_EDIT_QUEUE

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/playlists",
    tags=["playlists"],
    dependencies=[Depends(get_current_user)],
)


# ─── Playlist CRUD ───────────────────────────────────────────────────────

@router.post("", dependencies=[Depends(require_permission(PERM_MANAGE_PLAYLISTS))])
async def create_playlist(
    name: str,
    description: str = "",
    is_favorite: bool = False,
    session: AsyncSession = Depends(get_session),
):
    """Create a new empty playlist."""
    try:
        playlist = await playlist_service.create_playlist(
            session, name=name, description=description, is_favorite=is_favorite
        )
        return playlist
    except Exception as e:
        logger.error(f"Error creating playlist: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("")
async def list_playlists(session: AsyncSession = Depends(get_session)):
    """List all saved playlists."""
    try:
        playlists = await playlist_service.list_playlists(session)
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
                })

    return combined


# ─── Queue Operations ───────────────────────────────────────────────────

@router.post("/{playlist_id}/load-to-queue", dependencies=[Depends(require_permission(PERM_EDIT_QUEUE))])
async def load_playlist_to_queue(
    playlist_id: str,
    clear_existing: bool = True,
    session: AsyncSession = Depends(get_session),
):
    """Load all tracks from a playlist into the playback queue."""
    try:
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
