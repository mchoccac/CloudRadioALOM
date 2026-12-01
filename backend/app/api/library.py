"""
REST API endpoints for the Music Library.

Provides CRUD operations for music tracks, search, scanning,
and library statistics - inspired by ALOM Music Library.
"""

import asyncio
import logging
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models.schemas import (
    FileTypeCreate,
    FileTypeResponse,
    LibraryScanRequest,
    LibraryScanResponse,
    MusicTrackCreate,
    MusicTrackListResponse,
    MusicTrackResponse,
    MusicTrackUpdate,
)
from app.models.models import FileType, MusicTrack, TrackTag, AppSetting
from app.services.library_scanner import LibraryScanner, VIDEO_AUDIO_EXTENSIONS
from app.services.scan_state import (
    SCAN_BPM_STATE_KEY,
    SCAN_LIBRARY_STATE_KEY,
    SCAN_LUFS_STATE_KEY,
    get_scan_state,
    mark_scan_completed,
    mark_scan_started,
    mark_scan_stopped,
)
from app.utils.waveform import generate_waveform_peaks
from app.api.settings import _set_setting
from app.auth.deps import get_current_user, get_current_station_id, require_permission, PERM_MANAGE_LIBRARY

_scan_in_progress = False
_scan_task: Optional[asyncio.Task] = None
_library_scanner_instance: Optional[LibraryScanner] = None
_library_progress = {"total": 0, "scanned": 0, "added": 0, "updated": 0, "errors": 0}

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/library",
    tags=["Music Library"],
    dependencies=[Depends(get_current_user)],
)


# ─── Track CRUD ────────────────────────────────────────────────────────

class BatchUpdateRequest(BaseModel):
    track_ids: List[str]
    category: Optional[str] = None
    genre: Optional[str] = None
    disabled: Optional[bool] = None
    weight: Optional[int] = None
    rotation_tier: Optional[str] = None


class BatchAnalyzeRequest(BaseModel):
    track_ids: List[str]
    threshold_db: float = -45.0


@router.post("/batch-update", dependencies=[Depends(require_permission(PERM_MANAGE_LIBRARY))])
async def batch_update_tracks(
    payload: BatchUpdateRequest,
    db: AsyncSession = Depends(get_session),
):
    """Bulk update category, genre, disabled, weight, or rotation_tier for multiple tracks."""
    from sqlalchemy import select
    if not payload.track_ids:
        return {"updated": 0}
    if payload.rotation_tier is not None and payload.rotation_tier.lower() not in ("power", "recurrent", "gold", "standard"):
        raise HTTPException(status_code=400, detail="Invalid rotation_tier")
    res = await db.execute(select(MusicTrack).where(MusicTrack.id.in_(payload.track_ids)))
    tracks = res.scalars().all()
    for t in tracks:
        if payload.category is not None:
            t.category = payload.category
        if payload.genre is not None:
            t.genre = payload.genre
        if payload.disabled is not None:
            t.disabled = payload.disabled
        if payload.weight is not None:
            t.weight = payload.weight
        if payload.rotation_tier is not None:
            t.rotation_tier = payload.rotation_tier.lower()
    await db.commit()
    return {"updated": len(tracks)}


@router.post("/batch-analyze", dependencies=[Depends(require_permission(PERM_MANAGE_LIBRARY))])
async def batch_analyze_tracks(
    payload: BatchAnalyzeRequest,
    db: AsyncSession = Depends(get_session),
):
    """Run Auto-Trim cue point detection across a batch of tracks off the event loop."""
    from sqlalchemy import select
    from app.services.library_scanner import detect_cue_points

    if not payload.track_ids:
        return {"analyzed": 0}

    res = await db.execute(select(MusicTrack).where(MusicTrack.id.in_(payload.track_ids)))
    tracks = res.scalars().all()
    analyzed = 0
    for t in tracks:
        if Path(t.filepath).is_file():
            cue_in_ms, cue_out_ms = await asyncio.to_thread(
                detect_cue_points, t.filepath, payload.threshold_db
            )
            t.cue_in_ms = cue_in_ms
            t.cue_out_ms = cue_out_ms
            t.silence_trimmed = True
            analyzed += 1
    await db.commit()
    return {"analyzed": analyzed}


@router.get("/filters")
async def get_library_filters(
    limit: int = Query(200, ge=1, le=1000),
    station_id: int = Depends(get_current_station_id),
    db: AsyncSession = Depends(get_session),
):
    """Return global distinct artists and genres for filter dropdowns, ordered by track count."""
    from sqlalchemy import select, func

    artists_res = await db.execute(
        select(MusicTrack.artist, func.count(MusicTrack.id).label("cnt"))
        .where(
            MusicTrack.station_id == station_id,
            MusicTrack.artist.isnot(None),
            MusicTrack.artist != "",
            MusicTrack.artist != "Unknown Artist",
        )
        .group_by(MusicTrack.artist)
        .order_by(func.count(MusicTrack.id).desc(), MusicTrack.artist.asc())
        .limit(limit)
    )
    genres_res = await db.execute(
        select(MusicTrack.genre, func.count(MusicTrack.id).label("cnt"))
        .where(
            MusicTrack.station_id == station_id,
            MusicTrack.genre.isnot(None),
            MusicTrack.genre != "",
        )
        .group_by(MusicTrack.genre)
        .order_by(func.count(MusicTrack.id).desc(), MusicTrack.genre.asc())
        .limit(limit)
    )

    return {
        "artists": [row[0] for row in artists_res.all() if row[0]],
        "genres": [row[0] for row in genres_res.all() if row[0]],
    }


@router.get("/tracks", response_model=MusicTrackListResponse)
async def list_tracks(
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(50, ge=1, le=200, description="Items per page"),
    query: Optional[str] = Query(None, description="Search query"),
    artist: Optional[str] = Query(None, description="Filter by artist"),
    genre: Optional[str] = Query(None, description="Filter by genre"),
    tags: Optional[str] = Query(None, description="Comma-separated tag names"),
    station_id: int = Depends(get_current_station_id),
    db: AsyncSession = Depends(get_session),
):
    """List/search tracks in the music library with pagination."""
    scanner = LibraryScanner(db)
    tag_list = tags.split(",") if tags else None

    tracks, total = await scanner.search_tracks(
        query=query or "",
        artist=artist,
        genre=genre,
        tags=tag_list,
        page=page,
        page_size=page_size,
        station_id=station_id,
    )

    return MusicTrackListResponse(
        tracks=[MusicTrackResponse.model_validate(t) for t in tracks],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/tracks/by-path", response_model=MusicTrackResponse)
async def get_track_by_path(
    filepath: str = Query(..., description="Absolute filepath or filename of the track"),
    station_id: int = Depends(get_current_station_id),
    db: AsyncSession = Depends(get_session),
):
    """Look up a single music library track by its filepath or filename."""
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload
    from app.config import settings

    raw_path = filepath.strip()
    if not raw_path:
        raise HTTPException(status_code=400, detail="filepath is required")

    candidates = [raw_path]
    resolved_audio_path = str(Path(settings.audio_dir) / raw_path)
    if resolved_audio_path not in candidates:
        candidates.append(resolved_audio_path)

    track = None
    for candidate in candidates:
        res = await db.execute(
            select(MusicTrack)
            .options(selectinload(MusicTrack.tags))
            .where(MusicTrack.station_id == station_id, MusicTrack.filepath == candidate)
            .limit(1)
        )
        track = res.scalar_one_or_none()
        if track:
            break

    if not track:
        basename = Path(raw_path).name
        if basename:
            res = await db.execute(
                select(MusicTrack)
                .options(selectinload(MusicTrack.tags))
                .where(MusicTrack.station_id == station_id, MusicTrack.filename == basename)
                .limit(1)
            )
            track = res.scalar_one_or_none()

    if not track:
        raise HTTPException(status_code=404, detail="Track not found in library")

    return MusicTrackResponse.model_validate(track)


@router.get("/tracks/{track_id}", response_model=MusicTrackResponse)
async def get_track(track_id: str, db: AsyncSession = Depends(get_session)):
    """Get a single track by its ID."""
    scanner = LibraryScanner(db)
    track = await scanner.get_track_by_id(track_id)
    if not track:
        raise HTTPException(status_code=404, detail="Track not found")
    return MusicTrackResponse.model_validate(track)


@router.put("/tracks/{track_id}", response_model=MusicTrackResponse, dependencies=[Depends(require_permission(PERM_MANAGE_LIBRARY))])
async def update_track(
    track_id: str,
    update: MusicTrackUpdate,
    db: AsyncSession = Depends(get_session),
):
    """Update track metadata."""
    scanner = LibraryScanner(db)
    track = await scanner.get_track_by_id(track_id)
    if not track:
        raise HTTPException(status_code=404, detail="Track not found")

    update_data = update.model_dump(exclude_unset=True)

    # Handle tags separately
    tags_to_set = update_data.pop("tags", None)

    for key, value in update_data.items():
        setattr(track, key, value)

    # Update tags if provided
    if tags_to_set is not None:
        # Remove existing tags
        for tag in track.tags[:]:
            await db.delete(tag)
        # Add new tags
        for tag_name in tags_to_set:
            if tag_name.strip():
                new_tag = TrackTag(track_id=track.id, name=tag_name.strip())
                db.add(new_tag)

    await db.commit()
    await db.refresh(track)

    if any(k in update_data for k in ("cue_in_ms", "intro_ms", "mix_out_ms", "cue_out_ms")):
        try:
            from app.engine.radio_engine import get_engine
            engine = get_engine(track.station_id)
            engine.sync_track_cue_points(
                track_id=track.id,
                filepath=track.filepath,
                cue_in_ms=track.cue_in_ms or 0,
                intro_ms=track.intro_ms or 0,
                mix_out_ms=track.mix_out_ms if track.mix_out_ms is not None else -1,
                cue_out_ms=track.cue_out_ms if track.cue_out_ms is not None else -1,
            )
        except Exception as e:
            logger.warning(f"Failed to sync cue points to live queue: {e}")

    return MusicTrackResponse.model_validate(track)


@router.delete("/tracks/{track_id}", status_code=204, dependencies=[Depends(require_permission(PERM_MANAGE_LIBRARY))])
async def delete_track(track_id: str, db: AsyncSession = Depends(get_session)):
    """Delete a track from the library."""
    scanner = LibraryScanner(db)
    track = await scanner.get_track_by_id(track_id)
    if not track:
        raise HTTPException(status_code=404, detail="Track not found")
    await db.delete(track)
    await db.commit()


PFL_TRANSCODE_EXTENSIONS = {".wma"} | VIDEO_AUDIO_EXTENSIONS


async def _stream_transcoded_mp3(filepath: Path):
    """Transcode non-browser-native audio (e.g. .wma) to MP3 on-the-fly for PFL."""
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg",
        "-v", "error",
        "-i", str(filepath),
        "-vn",
        "-acodec", "libmp3lame",
        "-b:a", "192k",
        "-f", "mp3",
        "pipe:1",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        assert proc.stdout is not None
        while True:
            chunk = await proc.stdout.read(65536)
            if not chunk:
                break
            yield chunk
        await proc.wait()
        if proc.returncode not in (0, None) and proc.stderr is not None:
            err = (await proc.stderr.read()).decode("utf-8", errors="ignore").strip()
            if err:
                logger.warning(f"PFL ffmpeg transcode warning for {filepath.name}: {err}")
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


@router.get("/tracks/{track_id}/pfl")
async def stream_pfl_audio(track_id: str, db: AsyncSession = Depends(get_session)):
    """Stream local track audio for browser Pre-Fade Listen (PFL) without going on-air."""
    scanner = LibraryScanner(db)
    track = await scanner.get_track_by_id(track_id)
    if not track:
        raise HTTPException(status_code=404, detail="Track not found")

    filepath = Path(track.filepath).resolve()
    if not filepath.is_file():
        raise HTTPException(status_code=404, detail="Audio file not found on disk")

    if filepath.suffix.lower() in PFL_TRANSCODE_EXTENSIONS:
        return StreamingResponse(
            _stream_transcoded_mp3(filepath),
            media_type="audio/mpeg",
            headers={"Content-Disposition": f'inline; filename="{filepath.stem}.mp3"'},
        )

    return FileResponse(str(filepath), filename=filepath.name)


@router.post("/tracks/{track_id}/auto-trim", response_model=MusicTrackResponse, dependencies=[Depends(require_permission(PERM_MANAGE_LIBRARY))])
async def auto_trim_track(
    track_id: str,
    threshold_db: float = Query(-45.0, ge=-80.0, le=-10.0),
    db: AsyncSession = Depends(get_session),
):
    """Detect cue_in_ms and cue_out_ms (silence trim) for a track off the event loop."""
    from app.services.library_scanner import detect_cue_points

    scanner = LibraryScanner(db)
    track = await scanner.get_track_by_id(track_id)
    if not track:
        raise HTTPException(status_code=404, detail="Track not found")

    if not Path(track.filepath).is_file():
        raise HTTPException(status_code=404, detail="Audio file not found on disk")

    cue_in_ms, cue_out_ms = await asyncio.to_thread(
        detect_cue_points, track.filepath, threshold_db
    )
    track.cue_in_ms = cue_in_ms
    track.cue_out_ms = cue_out_ms
    track.silence_trimmed = True
    await db.commit()
    await db.refresh(track)

    try:
        from app.engine.radio_engine import get_engine
        engine = get_engine(track.station_id)
        engine.sync_track_cue_points(
            track_id=track.id,
            filepath=track.filepath,
            cue_in_ms=track.cue_in_ms or 0,
            intro_ms=track.intro_ms or 0,
            mix_out_ms=track.mix_out_ms if track.mix_out_ms is not None else -1,
            cue_out_ms=track.cue_out_ms if track.cue_out_ms is not None else -1,
        )
    except Exception as e:
        logger.warning(f"Failed to sync cue points to live queue: {e}")

    return MusicTrackResponse.model_validate(track)


# ─── Library Scanning ──────────────────────────────────────────────────

@router.get("/scan/status")
async def get_scan_status(
    station_id: int = Depends(get_current_station_id),
    db: AsyncSession = Depends(get_session),
):
    """Get the current scan status, progress, last run timestamps, and configured paths."""
    from sqlalchemy import select
    from app.database import get_session_sync
    result = await db.execute(
        select(AppSetting).where(AppSetting.station_id == station_id, AppSetting.key == "library_scan_paths")
    )
    setting = result.scalar_one_or_none()
    scan_paths = setting.value if setting else "/audio, /musica"

    state = await get_scan_state(get_session_sync(), SCAN_LIBRARY_STATE_KEY, station_id=station_id)
    scanner = _library_scanner_instance
    total = scanner._total if (_scan_in_progress and scanner) else _library_progress["total"]
    scanned = scanner._scanned if (_scan_in_progress and scanner) else _library_progress["scanned"]
    added = scanner._added if (_scan_in_progress and scanner) else _library_progress["added"]
    updated = scanner._updated if (_scan_in_progress and scanner) else _library_progress["updated"]

    return {
        "is_scanning": _scan_in_progress,
        "scan_paths": scan_paths,
        "total": total,
        "scanned": scanned,
        "added": added,
        "updated": updated,
        "last_started_at": state.get("last_started_at"),
        "last_completed_at": state.get("last_completed_at"),
    }


class ScanPathsRequest(BaseModel):
    paths: str

@router.post("/scan/paths", dependencies=[Depends(require_permission(PERM_MANAGE_LIBRARY))])
async def save_scan_paths(
    request: ScanPathsRequest,
    station_id: int = Depends(get_current_station_id),
    db: AsyncSession = Depends(get_session),
):
    """Save the comma separated list of scan paths."""
    from sqlalchemy import select
    result = await db.execute(
        select(AppSetting).where(AppSetting.station_id == station_id, AppSetting.key == "library_scan_paths")
    )
    setting = result.scalar_one_or_none()
    if setting:
        setting.value = request.paths
    else:
        setting = AppSetting(
            station_id=station_id,
            key="library_scan_paths",
            value=request.paths,
            description="Comma separated library scan paths",
        )
        db.add(setting)
    await db.commit()
    return {"status": "ok"}

def _parse_scan_paths(raw_path: str) -> List[str]:
    return [p.strip() for p in (raw_path or "").split(",") if p.strip()]


async def _run_library_scan_task(
    paths: List[str],
    recursive: bool = True,
    file_types: Optional[List[str]] = None,
):
    global _scan_in_progress, _library_scanner_instance, _library_progress
    from app.database import get_session_sync

    session_factory = get_session_sync()
    total_scanned = 0
    total_added = 0
    total_updated = 0
    total_errors = 0
    completed_normally = False

    try:
        for path in paths:
            logger.info(f"=== FULL LIBRARY SCAN STARTED === Path: {path}")
            async with session_factory() as scan_db:
                scanner = LibraryScanner(scan_db)
                _library_scanner_instance = scanner
                result = await scanner.scan_directory(
                    path=path,
                    recursive=recursive,
                    file_types=file_types,
                )
                total_scanned += result.get("scanned", 0)
                total_added += result.get("added", 0)
                total_updated += result.get("updated", 0)
                total_errors += result.get("errors", 0)
                _library_progress = {
                    "total": scanner._total,
                    "scanned": total_scanned,
                    "added": total_added,
                    "updated": total_updated,
                    "errors": total_errors,
                }
                logger.info(
                    f"=== FULL LIBRARY SCAN FINISHED === Path: {path}, "
                    f"Scanned: {result.get('scanned')}, Added: {result.get('added')}, "
                    f"Updated: {result.get('updated')}, Errors: {result.get('errors')}"
                )
        completed_normally = True
    except asyncio.CancelledError:
        logger.info("Full library scan task cancelled; state kept active for auto-resume")
        raise
    finally:
        _scan_in_progress = False
        _library_scanner_instance = None
        if completed_normally:
            await mark_scan_completed(session_factory, SCAN_LIBRARY_STATE_KEY)


async def _launch_library_scan(
    paths: List[str],
    recursive: bool = True,
    file_types: Optional[List[str]] = None,
    *,
    is_resume: bool = False,
):
    global _scan_in_progress, _scan_task, _library_progress
    from app.database import get_session_sync

    if _scan_in_progress:
        return

    _scan_in_progress = True
    _library_progress = {"total": 0, "scanned": 0, "added": 0, "updated": 0, "errors": 0}
    await mark_scan_started(
        get_session_sync(),
        SCAN_LIBRARY_STATE_KEY,
        {"paths": paths, "recursive": recursive, "file_types": file_types},
        preserve_started_at=is_resume,
    )
    _scan_task = asyncio.create_task(_run_library_scan_task(paths, recursive, file_types))


@router.post("/scan", response_model=LibraryScanResponse, dependencies=[Depends(require_permission(PERM_MANAGE_LIBRARY))])
async def scan_library(
    request: LibraryScanRequest,
    db: AsyncSession = Depends(get_session),
):
    """Scan a directory (or comma-separated directories) and add/update tracks in the library."""
    global _scan_in_progress
    if _scan_in_progress:
        raise HTTPException(status_code=400, detail="A scan is already in progress.")

    paths = _parse_scan_paths(request.path) or [request.path]
    if request.background:
        await _launch_library_scan(
            paths=paths,
            recursive=request.recursive,
            file_types=request.file_types,
        )
        return LibraryScanResponse(status="accepted")

    from app.database import get_session_sync
    session_factory = get_session_sync()
    _scan_in_progress = True
    await mark_scan_started(
        session_factory,
        SCAN_LIBRARY_STATE_KEY,
        {"paths": paths, "recursive": request.recursive, "file_types": request.file_types},
    )
    completed_normally = False
    try:
        logger.info(f"=== FULL LIBRARY SCAN STARTED === Path: {request.path}")
        scanner = LibraryScanner(db)
        result = await scanner.scan_directory(
            path=request.path,
            recursive=request.recursive,
            file_types=request.file_types,
        )
        logger.info(f"=== FULL LIBRARY SCAN FINISHED === Scanned: {result.get('scanned')}, Added: {result.get('added')}, Updated: {result.get('updated')}, Errors: {result.get('errors')}")
        completed_normally = True
        return LibraryScanResponse(**result)
    finally:
        _scan_in_progress = False
        if completed_normally:
            await mark_scan_completed(session_factory, SCAN_LIBRARY_STATE_KEY)


@router.get("/statistics")
async def get_library_statistics(db: AsyncSession = Depends(get_session)):
    """Get library statistics (total tracks, duration, genre distribution)."""
    scanner = LibraryScanner(db)
    return await scanner.get_statistics()


# ─── File Types ────────────────────────────────────────────────────────

@router.get("/file-types", response_model=List[FileTypeResponse])
async def list_file_types(db: AsyncSession = Depends(get_session)):
    """List all file types."""
    from sqlalchemy import select
    result = await db.execute(select(FileType))
    file_types = result.scalars().all()
    return [FileTypeResponse.model_validate(ft) for ft in file_types]


@router.post("/file-types", response_model=FileTypeResponse, status_code=201, dependencies=[Depends(require_permission(PERM_MANAGE_LIBRARY))])
async def create_file_type(
    ft: FileTypeCreate,
    db: AsyncSession = Depends(get_session),
):
    """Create a new file type."""
    new_ft = FileType(**ft.model_dump())
    db.add(new_ft)
    await db.commit()
    await db.refresh(new_ft)
    return FileTypeResponse.model_validate(new_ft)


@router.delete("/file-types/{file_type_id}", status_code=204, dependencies=[Depends(require_permission(PERM_MANAGE_LIBRARY))])
async def delete_file_type(file_type_id: str, db: AsyncSession = Depends(get_session)):
    """Delete a file type."""
    from sqlalchemy import select
    result = await db.execute(select(FileType).where(FileType.id == file_type_id))
    ft = result.scalar_one_or_none()
    if not ft:
        raise HTTPException(status_code=404, detail="File type not found")
    await db.delete(ft)
    await db.commit()


# ─── Waveform Generation ──────────────────────────────────────────────

@router.post("/tracks/{track_id}/waveform", dependencies=[Depends(require_permission(PERM_MANAGE_LIBRARY))])
async def generate_track_waveform(
    track_id: str,
    db: AsyncSession = Depends(get_session),
):
    """
    Generate and store waveform peaks for a specific track.
    
    Waveform generation decodes the audio file to produce a visual
    envelope. This is done on-demand (not during mass scan) to avoid
    slowdowns when scanning large libraries.
    
    Once generated, the waveform is stored in the database permanently.
    """
    from sqlalchemy import select
    result = await db.execute(
        select(MusicTrack).where(MusicTrack.id == track_id)
    )
    track = result.scalar_one_or_none()
    if not track:
        raise HTTPException(status_code=404, detail="Track not found")

    # Generate waveform peaks
    import asyncio
    logger.info(f"Generating waveform for track: {track.filepath}")
    peaks = await asyncio.to_thread(generate_waveform_peaks, track.filepath)
    
    if not peaks or len(peaks) == 0:
        peaks = [0.0] * 100

    # Store in database
    track.waveform_peaks = peaks
    await db.commit()
    await db.refresh(track)

    return {
        "track_id": track.id,
        "waveform_peaks": peaks,
        "num_peaks": len(peaks),
    }


# ─── LUFS Normalization Scanner ────────────────────────────────────────

_lufs_scan_in_progress = False
_lufs_scanner_instance = None
_lufs_scan_task: Optional[asyncio.Task] = None


class LufsScanRequest(BaseModel):
    max_workers: int = 4


def _get_lufs_scanner():
    """Lazy singleton for LUFSScanner."""
    global _lufs_scanner_instance
    if _lufs_scanner_instance is None:
        from app.services.lufs_scanner import LUFSScanner
        from app.database import get_session_sync
        _lufs_scanner_instance = LUFSScanner(get_session_sync())
    return _lufs_scanner_instance


async def _run_lufs_scan_task(max_workers: int):
    global _lufs_scan_in_progress
    from app.database import get_session_sync

    scanner = _get_lufs_scanner()
    scanner._max_workers = max_workers
    scan_result = None
    try:
        scan_result = await scanner.scan_all(max_workers=max_workers)
    except asyncio.CancelledError:
        logger.info("LUFS scan task cancelled; state kept active for auto-resume")
        raise
    finally:
        _lufs_scan_in_progress = False
        if scan_result is not None:
            if scan_result.get("status") == "completed":
                await mark_scan_completed(get_session_sync(), SCAN_LUFS_STATE_KEY)
            else:
                await mark_scan_stopped(get_session_sync(), SCAN_LUFS_STATE_KEY)


async def _launch_lufs_scan(max_workers: int, *, is_resume: bool = False):
    global _lufs_scan_in_progress, _lufs_scan_task
    from app.database import get_session_sync

    if _lufs_scan_in_progress:
        return

    _lufs_scan_in_progress = True
    scanner = _get_lufs_scanner()
    scanner._max_workers = max_workers
    await mark_scan_started(
        get_session_sync(),
        SCAN_LUFS_STATE_KEY,
        {"max_workers": max_workers},
        preserve_started_at=is_resume,
    )
    _lufs_scan_task = asyncio.create_task(_run_lufs_scan_task(max_workers))


@router.post("/scan-lufs", dependencies=[Depends(require_permission(PERM_MANAGE_LIBRARY))])
async def scan_lufs(request: LufsScanRequest, db: AsyncSession = Depends(get_session)):
    """
    Disparar escaneo LUFS en segundo plano.
    Retorna 202 Accepted inmediatamente.
    Persiste max_workers y estado en la base de datos.
    """
    if _lufs_scan_in_progress:
        raise HTTPException(status_code=400, detail="LUFS scan already in progress")

    # Persistir max_workers en PostgreSQL
    await _set_setting(db, "lufs_max_workers", str(request.max_workers), "Number of parallel workers for LUFS scan")
    await db.commit()

    await _launch_lufs_scan(request.max_workers)
    return {
        "status": "accepted",
        "message": f"LUFS scan started with {request.max_workers} workers. Use GET /api/library/scan-lufs/status to check progress."
    }


@router.get("/scan-lufs/status")
async def get_lufs_scan_status(
    station_id: int = Depends(get_current_station_id),
    db: AsyncSession = Depends(get_session),
):
    """Get the current LUFS scan status with progress and last run timestamps."""
    from sqlalchemy import select
    from app.database import get_session_sync

    scanner = _get_lufs_scanner()

    max_workers = scanner._max_workers
    if not _lufs_scan_in_progress:
        result = await db.execute(
            select(AppSetting).where(AppSetting.station_id == station_id, AppSetting.key == "lufs_max_workers")
        )
        setting = result.scalar_one_or_none()
        if setting and setting.value.isdigit():
            max_workers = int(setting.value)
            scanner._max_workers = max_workers

    state = await get_scan_state(get_session_sync(), SCAN_LUFS_STATE_KEY, station_id=station_id)

    return {
        "is_scanning": _lufs_scan_in_progress,
        "total": scanner._total,
        "analyzed": scanner._analyzed,
        "skipped": getattr(scanner, "_skipped", 0),
        "last_error": getattr(scanner, "_last_error", None),
        "max_workers": max_workers,
        "last_started_at": state.get("last_started_at"),
        "last_completed_at": state.get("last_completed_at"),
    }


# ─── BPM Batch Scan & Duplicate Detector ───────────────────────────────

_bpm_scan_in_progress = False
_bpm_scanner_instance = None
_bpm_scan_task: Optional[asyncio.Task] = None


def _get_bpm_scanner():
    global _bpm_scanner_instance
    if _bpm_scanner_instance is None:
        from app.services.bpm_detector import BPMScanner
        from app.database import get_session_sync
        _bpm_scanner_instance = BPMScanner(get_session_sync())
    return _bpm_scanner_instance


async def _run_bpm_scan_task(max_workers: int):
    global _bpm_scan_in_progress
    from app.database import get_session_sync

    scanner = _get_bpm_scanner()
    completed_normally = False
    try:
        await scanner.scan_all(max_workers=max_workers)
        completed_normally = True
    except asyncio.CancelledError:
        logger.info("BPM scan task cancelled; state kept active for auto-resume")
        raise
    finally:
        _bpm_scan_in_progress = False
        if completed_normally:
            await mark_scan_completed(get_session_sync(), SCAN_BPM_STATE_KEY)


async def _launch_bpm_scan(max_workers: int, *, is_resume: bool = False):
    global _bpm_scan_in_progress, _bpm_scan_task
    from app.database import get_session_sync

    if _bpm_scan_in_progress:
        return

    _bpm_scan_in_progress = True
    await mark_scan_started(
        get_session_sync(),
        SCAN_BPM_STATE_KEY,
        {"max_workers": max_workers},
        preserve_started_at=is_resume,
    )
    _bpm_scan_task = asyncio.create_task(_run_bpm_scan_task(max_workers))


@router.post("/scan-bpm", dependencies=[Depends(require_permission(PERM_MANAGE_LIBRARY))])
async def scan_bpm(max_workers: int = 2):
    """Trigger background BPM detection for unanalyzed tracks."""
    if _bpm_scan_in_progress:
        raise HTTPException(status_code=400, detail="BPM scan already in progress")

    await _launch_bpm_scan(max_workers)
    return {"status": "accepted", "message": "BPM scan started"}


@router.get("/scan-bpm/status")
async def get_bpm_scan_status(station_id: int = Depends(get_current_station_id)):
    """Get current background BPM scan progress and last run timestamps."""
    from app.database import get_session_sync

    scanner = _get_bpm_scanner()
    state = await get_scan_state(get_session_sync(), SCAN_BPM_STATE_KEY, station_id=station_id)
    return {
        "is_scanning": _bpm_scan_in_progress,
        "total": scanner._total,
        "analyzed": scanner._analyzed,
        "max_workers": scanner._max_workers,
        "last_started_at": state.get("last_started_at"),
        "last_completed_at": state.get("last_completed_at"),
    }


async def resume_interrupted_scans():
    """Auto-resume any library/LUFS/BPM scans that were active before shutdown."""
    from app.database import get_session_sync

    session_factory = get_session_sync()
    if session_factory is None:
        return

    lib_state = await get_scan_state(session_factory, SCAN_LIBRARY_STATE_KEY)
    if lib_state.get("active"):
        paths = lib_state.get("paths") or ["/audio", "/musica"]
        logger.info(f"Auto-resuming interrupted Full Library Scan for paths: {paths}")
        await _launch_library_scan(
            paths=paths,
            recursive=bool(lib_state.get("recursive", True)),
            file_types=lib_state.get("file_types"),
            is_resume=True,
        )

    lufs_state = await get_scan_state(session_factory, SCAN_LUFS_STATE_KEY)
    if lufs_state.get("active"):
        workers = int(lufs_state.get("max_workers") or 4)
        logger.info(f"Auto-resuming interrupted LUFS scan (max_workers={workers})")
        await _launch_lufs_scan(max_workers=workers, is_resume=True)

    bpm_state = await get_scan_state(session_factory, SCAN_BPM_STATE_KEY)
    if bpm_state.get("active"):
        workers = int(bpm_state.get("max_workers") or 2)
        logger.info(f"Auto-resuming interrupted BPM scan (max_workers={workers})")
        await _launch_bpm_scan(max_workers=workers, is_resume=True)


async def cancel_active_scans():
    """Cancel running scan tasks cleanly on shutdown while keeping active=True in DB."""
    for name, task in (
        ("library", _scan_task),
        ("lufs", _lufs_scan_task),
        ("bpm", _bpm_scan_task),
    ):
        if task is not None and not task.done():
            logger.info(f"Cancelling active {name} scan task for shutdown...")
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception as e:
                logger.warning(f"Error cancelling {name} scan task: {e}")


def _normalize_text(val: str) -> str:
    import re
    import unicodedata
    norm = unicodedata.normalize("NFKD", val or "").encode("ascii", "ignore").decode("ascii")
    norm = re.sub(r"[^a-z0-9]+", " ", norm.lower()).strip()
    return norm


@router.get("/duplicates", dependencies=[Depends(require_permission(PERM_MANAGE_LIBRARY))])
async def detect_duplicates(db: AsyncSession = Depends(get_session)):
    """Detect exact (SHA-256 file_hash) and similar (normalized artist+title) duplicate tracks."""
    from collections import defaultdict
    from sqlalchemy import select

    res = await db.execute(select(MusicTrack).where(MusicTrack.disabled == False))
    tracks = res.scalars().all()

    by_hash: dict[str, list] = defaultdict(list)
    by_meta: dict[str, list] = defaultdict(list)

    def _serialize(t: MusicTrack) -> dict:
        return {
            "id": t.id,
            "filename": t.filename,
            "filepath": t.filepath,
            "artist": t.artist,
            "title": t.title,
            "duration": t.duration,
            "bitrate": t.bitrate,
            "file_hash": t.file_hash,
        }

    for t in tracks:
        if t.file_hash:
            by_hash[t.file_hash].append(_serialize(t))
        key = f"{_normalize_text(t.artist)}|{_normalize_text(t.title)}"
        if key != "|":
            by_meta[key].append(_serialize(t))

    exact_groups = [{"key": h, "tracks": grp} for h, grp in by_hash.items() if len(grp) > 1]
    similar_groups = [{"key": k, "tracks": grp} for k, grp in by_meta.items() if len(grp) > 1]

    return {
        "exact_groups": exact_groups,
        "similar_groups": similar_groups,
        "total_exact": len(exact_groups),
        "total_similar": len(similar_groups),
    }
