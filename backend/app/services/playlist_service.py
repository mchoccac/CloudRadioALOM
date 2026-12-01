"""
Playlist service - CRUD operations for saved playlists in PostgreSQL.

Allows users to create, save, load, and manage named playlists
(persistent, unlike the ephemeral Redis queue).
"""

import json
import logging
import uuid
from datetime import datetime
from typing import List, Dict, Any, Optional

from sqlalchemy import select, delete, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import PlaylistDB, PlaylistTrackDB
from app.engine.radio_engine import get_audio_duration, extract_metadata_pyav
from app.config import settings
from pathlib import Path

logger = logging.getLogger(__name__)


# ─── Playlist CRUD ───────────────────────────────────────────────────────

async def create_playlist(
    session: AsyncSession,
    name: str,
    description: str = "",
    is_favorite: bool = False,
    station_id: int = 1,
) -> Dict[str, Any]:
    """Create a new empty playlist."""
    playlist = PlaylistDB(
        id=str(uuid.uuid4()),
        station_id=station_id,
        name=name,
        description=description,
        is_favorite=is_favorite,
    )
    session.add(playlist)
    await session.commit()
    await session.refresh(playlist)
    logger.info(f"Playlist created: '{name}' ({playlist.id})")
    return _playlist_to_dict(playlist)


async def list_playlists(session: AsyncSession, station_id: int = 1) -> List[Dict[str, Any]]:
    """List all saved playlists with track count and total duration."""
    result = await session.execute(
        select(PlaylistDB)
        .where(PlaylistDB.station_id == station_id)
        .order_by(PlaylistDB.updated_at.desc())
    )
    playlists = result.scalars().all()

    output = []
    for pl in playlists:
        pl_dict = _playlist_to_dict(pl)
        # Get track count and total duration
        tracks_result = await session.execute(
            select(PlaylistTrackDB).where(
                PlaylistTrackDB.playlist_id == pl.id
            ).order_by(PlaylistTrackDB.position)
        )
        tracks = tracks_result.scalars().all()
        pl_dict["track_count"] = len(tracks)
        pl_dict["total_duration"] = sum(t.duration for t in tracks)
        output.append(pl_dict)

    return output


async def get_playlist(
    session: AsyncSession,
    playlist_id: str,
) -> Optional[Dict[str, Any]]:
    """Get a single playlist by ID."""
    result = await session.execute(
        select(PlaylistDB).where(PlaylistDB.id == playlist_id)
    )
    playlist = result.scalar_one_or_none()
    if not playlist:
        return None
    return _playlist_to_dict(playlist)


async def update_playlist(
    session: AsyncSession,
    playlist_id: str,
    name: Optional[str] = None,
    description: Optional[str] = None,
    is_favorite: Optional[bool] = None,
) -> Optional[Dict[str, Any]]:
    """Update playlist metadata."""
    result = await session.execute(
        select(PlaylistDB).where(PlaylistDB.id == playlist_id)
    )
    playlist = result.scalar_one_or_none()
    if not playlist:
        return None

    if name is not None:
        playlist.name = name
    if description is not None:
        playlist.description = description
    if is_favorite is not None:
        playlist.is_favorite = is_favorite
    playlist.updated_at = datetime.utcnow()

    await session.commit()
    await session.refresh(playlist)
    logger.info(f"Playlist updated: '{playlist.name}' ({playlist_id})")
    return _playlist_to_dict(playlist)


async def delete_playlist(
    session: AsyncSession,
    playlist_id: str,
) -> bool:
    """Delete a playlist and all its tracks."""
    result = await session.execute(
        select(PlaylistDB).where(PlaylistDB.id == playlist_id)
    )
    playlist = result.scalar_one_or_none()
    if not playlist:
        return False

    # Delete all tracks in the playlist first
    await session.execute(
        delete(PlaylistTrackDB).where(PlaylistTrackDB.playlist_id == playlist_id)
    )
    # Delete the playlist itself
    await session.delete(playlist)
    await session.commit()
    logger.info(f"Playlist deleted: '{playlist.name}' ({playlist_id})")
    return True


# ─── Playlist Tracks CRUD ───────────────────────────────────────────────

async def get_playlist_tracks(
    session: AsyncSession,
    playlist_id: str,
    check_files: bool = False,
) -> List[Dict[str, Any]]:
    """Get all tracks in a playlist, ordered by position.
    
    If check_files is True, also checks if each track's audio file exists on disk
    and adds a 'file_exists' field to each track dict.
    """
    result = await session.execute(
        select(PlaylistTrackDB).where(
            PlaylistTrackDB.playlist_id == playlist_id
        ).order_by(PlaylistTrackDB.position)
    )
    tracks = result.scalars().all()
    track_dicts = [_track_to_dict(t) for t in tracks]
    
    if check_files:
        for t in track_dicts:
            path = Path(t["filename"])
            if not path.is_absolute():
                path = Path(settings.audio_dir) / t["filename"]
            t["file_exists"] = path.exists()
    
    return track_dicts


async def add_track_to_playlist(
    session: AsyncSession,
    playlist_id: str,
    filename: str,
    artist: str = "Unknown Artist",
    title: str = "Unknown Title",
    duration: float = 0.0,
    voice_track_id: Optional[str] = None,
    vt_filename: Optional[str] = None,
    vt_intro_overlap: float = 0.0,
    vt_outro_overlap: float = 0.0,
    segue: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Add a track to a playlist. Appends to the end."""
    # Verify playlist exists
    result = await session.execute(
        select(PlaylistDB).where(PlaylistDB.id == playlist_id)
    )
    playlist = result.scalar_one_or_none()
    if not playlist:
        return None

    # Get next position
    count_result = await session.execute(
        select(PlaylistTrackDB).where(
            PlaylistTrackDB.playlist_id == playlist_id
        )
    )
    existing = count_result.scalars().all()
    next_pos = len(existing)

    # If duration is 0, try to extract it
    if duration <= 0:
        audio_path = Path(settings.audio_dir) / filename
        if audio_path.exists():
            duration = get_audio_duration(str(audio_path))

    # If artist/title are defaults, try to extract metadata
    if artist == "Unknown Artist" and title == "Unknown Title":
        audio_path = Path(settings.audio_dir) / filename
        if audio_path.exists():
            meta = extract_metadata_pyav(str(audio_path)) or {}
            extracted_artist = meta.get("artist", "Unknown Artist")
            extracted_title = meta.get("title", "Unknown Title")
            if extracted_artist and extracted_artist != "Unknown Artist":
                artist = extracted_artist
            if extracted_title and extracted_title != "Unknown Title":
                title = extracted_title
            elif title == "Unknown Title":
                title = audio_path.stem

    track = PlaylistTrackDB(
        id=str(uuid.uuid4()),
        playlist_id=playlist_id,
        position=next_pos,
        filename=filename,
        artist=artist,
        title=title,
        duration=duration,
        voice_track_id=voice_track_id,
        vt_filename=vt_filename,
        vt_intro_overlap=vt_intro_overlap,
        vt_outro_overlap=vt_outro_overlap,
        segue_json=_serialize_segue(segue),
    )
    session.add(track)

    # Update playlist timestamp
    playlist.updated_at = datetime.utcnow()

    await session.commit()
    await session.refresh(track)
    logger.info(f"Track added to playlist '{playlist.name}': {title} by {artist}")
    return _track_to_dict(track)


async def remove_track_from_playlist(
    session: AsyncSession,
    playlist_id: str,
    track_id: str,
) -> bool:
    """Remove a track from a playlist by its ID."""
    result = await session.execute(
        select(PlaylistTrackDB).where(
            PlaylistTrackDB.id == track_id,
            PlaylistTrackDB.playlist_id == playlist_id,
        )
    )
    track = result.scalar_one_or_none()
    if not track:
        return False

    await session.delete(track)

    # Re-order remaining tracks
    remaining = await session.execute(
        select(PlaylistTrackDB).where(
            PlaylistTrackDB.playlist_id == playlist_id
        ).order_by(PlaylistTrackDB.position)
    )
    for i, t in enumerate(remaining.scalars().all()):
        t.position = i

    # Update playlist timestamp
    pl_result = await session.execute(
        select(PlaylistDB).where(PlaylistDB.id == playlist_id)
    )
    playlist = pl_result.scalar_one_or_none()
    if playlist:
        playlist.updated_at = datetime.utcnow()

    await session.commit()
    logger.info(f"Track removed from playlist ({playlist_id})")
    return True


async def reorder_playlist_tracks(
    session: AsyncSession,
    playlist_id: str,
    track_ids: List[str],
) -> bool:
    """Reorder tracks in a playlist. track_ids is the new order."""
    result = await session.execute(
        select(PlaylistDB).where(PlaylistDB.id == playlist_id)
    )
    playlist = result.scalar_one_or_none()
    if not playlist:
        return False

    for position, track_id in enumerate(track_ids):
        await session.execute(
            update(PlaylistTrackDB)
            .where(
                PlaylistTrackDB.id == track_id,
                PlaylistTrackDB.playlist_id == playlist_id,
            )
            .values(position=position)
        )

    playlist.updated_at = datetime.utcnow()
    await session.commit()
    logger.info(f"Playlist tracks reordered ({playlist_id})")
    return True


# ─── Queue ↔ Playlist Operations ────────────────────────────────────────

async def _enrich_track_with_vt_data(session: AsyncSession, track: Dict[str, Any]) -> Dict[str, Any]:
    """If a track has voice_track_id but no vt_filename, look up the VT data from DB."""
    vt_id = track.get("voice_track_id")
    if vt_id and not track.get("vt_filename"):
        from app.models.models import VoiceTrackDB
        vt = await session.get(VoiceTrackDB, vt_id)
        if vt:
            track["vt_filename"] = vt.filename
            track["vt_intro_overlap"] = vt.intro_overlap
            track["vt_outro_overlap"] = vt.outro_overlap
    return track


async def save_current_queue_as_playlist(
    session: AsyncSession,
    name: str,
    description: str = "",
    tracks: Optional[List[Dict[str, Any]]] = None,
) -> Optional[Dict[str, Any]]:
    """Save a list of tracks as a new playlist."""
    playlist = await create_playlist(session, name, description)

    if tracks:
        for track in tracks:
            track = await _enrich_track_with_vt_data(session, track)
            await add_track_to_playlist(
                session,
                playlist["id"],
                filename=track.get("filename", ""),
                artist=track.get("artist", "Unknown Artist"),
                title=track.get("title", "Unknown Title"),
                duration=track.get("duration", 0.0),
                voice_track_id=track.get("voice_track_id"),
                vt_filename=track.get("vt_filename"),
                vt_intro_overlap=track.get("vt_intro_overlap", 0.0),
                vt_outro_overlap=track.get("vt_outro_overlap", 0.0),
                segue=track.get("segue"),
            )

    return playlist


async def append_queue_to_playlist(
    session: AsyncSession,
    playlist_id: str,
    tracks: Optional[List[Dict[str, Any]]] = None,
) -> Optional[Dict[str, Any]]:
    """Append a list of tracks to an existing playlist."""
    # Verify playlist exists
    result = await session.execute(
        select(PlaylistDB).where(PlaylistDB.id == playlist_id)
    )
    playlist = result.scalar_one_or_none()
    if not playlist:
        return None

    if tracks:
        for track in tracks:
            track = await _enrich_track_with_vt_data(session, track)
            await add_track_to_playlist(
                session,
                playlist_id,
                filename=track.get("filename", ""),
                artist=track.get("artist", "Unknown Artist"),
                title=track.get("title", "Unknown Title"),
                duration=track.get("duration", 0.0),
                voice_track_id=track.get("voice_track_id"),
                vt_filename=track.get("vt_filename"),
                vt_intro_overlap=track.get("vt_intro_overlap", 0.0),
                vt_outro_overlap=track.get("vt_outro_overlap", 0.0),
                segue=track.get("segue"),
            )

    return _playlist_to_dict(playlist)


async def replace_queue_in_playlist(
    session: AsyncSession,
    playlist_id: str,
    tracks: Optional[List[Dict[str, Any]]] = None,
) -> Optional[Dict[str, Any]]:
    """Replace all tracks in a playlist with the given list of tracks."""
    # Verify playlist exists
    result = await session.execute(
        select(PlaylistDB).where(PlaylistDB.id == playlist_id)
    )
    playlist = result.scalar_one_or_none()
    if not playlist:
        return None

    # Delete all existing tracks
    await session.execute(
        delete(PlaylistTrackDB).where(PlaylistTrackDB.playlist_id == playlist_id)
    )
    await session.flush()  # Ensure delete is visible before adding new tracks

    # Add new tracks
    if tracks:
        for track in tracks:
            track = await _enrich_track_with_vt_data(session, track)
            await add_track_to_playlist(
                session,
                playlist_id,
                filename=track.get("filename", ""),
                artist=track.get("artist", "Unknown Artist"),
                title=track.get("title", "Unknown Title"),
                duration=track.get("duration", 0.0),
                voice_track_id=track.get("voice_track_id"),
                vt_filename=track.get("vt_filename"),
                vt_intro_overlap=track.get("vt_intro_overlap", 0.0),
                vt_outro_overlap=track.get("vt_outro_overlap", 0.0),
                segue=track.get("segue"),
            )

    return _playlist_to_dict(playlist)


async def load_playlist_to_queue(
    session: AsyncSession,
    playlist_id: str,
    clear_existing: bool = True,
) -> Dict[str, Any]:

    """Load all tracks from a playlist into the engine queue (local + Redis)."""
    from app.engine.radio_engine import get_engine

    tracks = await get_playlist_tracks(session, playlist_id)
    if not tracks:
        return {"added": [], "failed": [], "total": 0, "loaded_count": 0, "failed_count": 0}

    engine = get_engine()

    if clear_existing:
        engine.clear_queue()

    # ─── FASE 1: Restaurar VTs desde DB ───
    # Los playlist_tracks ya tienen voice_track_id y vt_filename guardados.
    # Pero si vt_filename está vacío (por ejemplo, datos viejos), lo restauramos desde VoiceTrackDB.
    from app.models.models import VoiceTrackDB
    for track in tracks:
        vt_id = track.get("voice_track_id")
        if vt_id:
            vt = await session.get(VoiceTrackDB, vt_id)
            if vt:
                # Asegurar que assigned_artist/title estén actualizados
                vt.assigned_artist = track.get("artist", "")
                vt.assigned_title = track.get("title", "")
                # Si el track no tiene vt_filename (ej: datos legacy), restaurarlo desde el VT
                if not track.get("vt_filename"):
                    track["vt_filename"] = vt.filename
                    track["vt_intro_overlap"] = vt.intro_overlap
                    track["vt_outro_overlap"] = vt.outro_overlap
                # Si el VT no tiene playlist_track_id, establecerlo ahora
                if not vt.playlist_track_id:
                    vt.playlist_track_id = track.get("id")  # track["id"] = playlist_track.id
    # Un solo commit batch para TODOS los VTs
    await session.commit()

    # ─── FASE 2: Hidratar cue points desde MusicTrack y agregar al engine ───
    from app.models.models import MusicTrack as _MusicTrack
    cue_map_by_path: Dict[str, tuple] = {}
    cue_map_by_name: Dict[str, tuple] = {}
    filenames = [t.get("filename", "") for t in tracks if t.get("filename")]
    if filenames:
        basenames = list({Path(f).name for f in filenames})
        mt_res = await session.execute(
            select(
                _MusicTrack.filepath,
                _MusicTrack.filename,
                _MusicTrack.cue_in_ms,
                _MusicTrack.intro_ms,
                _MusicTrack.mix_out_ms,
                _MusicTrack.cue_out_ms,
            ).where(
                (_MusicTrack.filepath.in_(filenames)) | (_MusicTrack.filename.in_(basenames))
            )
        )
        for fp, fn, ci, intr, mo, co in mt_res.all():
            cues = (ci or 0, intr or 0, mo if mo is not None else -1, co if co is not None else -1)
            if fp:
                cue_map_by_path[fp] = cues
            if fn:
                cue_map_by_name[fn] = cues

    added = []
    failed = []
    for track in tracks:
        try:
            fn = track["filename"]
            ci, intr, mo, co = (
                cue_map_by_path.get(fn)
                or cue_map_by_name.get(Path(fn).name)
                or (0, 0, -1, -1)
            )
            # Use engine.add_to_queue which updates both local queue and Redis
            engine.add_to_queue(
                filename=fn,
                artist=track.get("artist"),
                title=track.get("title"),
                voice_track_id=track.get("voice_track_id"),
                vt_filename=track.get("vt_filename"),
                vt_intro_overlap=track.get("vt_intro_overlap", 0.0),
                vt_outro_overlap=track.get("vt_outro_overlap", 0.0),
                cue_in_ms=ci,
                intro_ms=intr,
                mix_out_ms=mo,
                cue_out_ms=co,
                segue=track.get("segue"),
            )
            added.append(track)
        except FileNotFoundError as e:
            logger.warning(f"Could not add track to queue: {track['filename']}: {e}")
            failed.append({"filename": track.get("filename", ""), "title": track.get("title", ""), "reason": "File not found on disk"})
        except Exception as e:
            logger.warning(f"Could not add track to queue: {track['filename']}: {e}")
            failed.append({"filename": track.get("filename", ""), "title": track.get("title", ""), "reason": str(e)})

    logger.info(f"Loaded {len(added)} tracks from playlist '{playlist_id}' into queue ({len(failed)} failed)")
    return {"added": added, "failed": failed, "total": len(tracks), "loaded_count": len(added), "failed_count": len(failed)}


# ─── Helpers ─────────────────────────────────────────────────────────────

def _playlist_to_dict(playlist: PlaylistDB) -> Dict[str, Any]:
    """Convert a PlaylistDB ORM object to a dict."""
    rules = None
    if getattr(playlist, "rules_json", None):
        try:
            rules = json.loads(playlist.rules_json)
        except Exception:
            rules = None
    return {
        "id": playlist.id,
        "name": playlist.name,
        "description": playlist.description,
        "is_favorite": playlist.is_favorite,
        "is_smart": bool(getattr(playlist, "is_smart", False)),
        "rules": rules,
        "created_at": playlist.created_at.isoformat() if playlist.created_at else "",
        "updated_at": playlist.updated_at.isoformat() if playlist.updated_at else "",
    }


def _serialize_segue(segue: Optional[Dict[str, Any]]) -> Optional[str]:
    if not segue:
        return None
    try:
        return json.dumps(segue)
    except Exception:
        return None


def _deserialize_segue(segue_json: Optional[str]) -> Optional[Dict[str, Any]]:
    if not segue_json:
        return None
    try:
        return json.loads(segue_json)
    except Exception:
        return None


def _track_to_dict(track: PlaylistTrackDB) -> Dict[str, Any]:
    """Convert a PlaylistTrackDB ORM object to a dict."""
    return {
        "id": track.id,
        "playlist_id": track.playlist_id,
        "position": track.position,
        "filename": track.filename,
        "artist": track.artist,
        "title": track.title,
        "duration": track.duration,
        "voice_track_id": track.voice_track_id,
        "vt_filename": track.vt_filename,
        "vt_intro_overlap": track.vt_intro_overlap,
        "vt_outro_overlap": track.vt_outro_overlap,
        "segue": _deserialize_segue(getattr(track, "segue_json", None)),
    }
