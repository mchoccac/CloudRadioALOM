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
from fastapi.responses import FileResponse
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
from app.services.library_scanner import LibraryScanner
from app.utils.waveform import generate_waveform_peaks
from app.api.settings import _set_setting
from app.auth.deps import get_current_user, get_current_station_id, require_permission, PERM_MANAGE_LIBRARY

_scan_in_progress = False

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
    return MusicTrackResponse.model_validate(track)


# ─── Library Scanning ──────────────────────────────────────────────────

@router.get("/scan/status")
async def get_scan_status(
    station_id: int = Depends(get_current_station_id),
    db: AsyncSession = Depends(get_session),
):
    """Get the current scan status and configured paths."""
    from sqlalchemy import select
    result = await db.execute(
        select(AppSetting).where(AppSetting.station_id == station_id, AppSetting.key == "library_scan_paths")
    )
    setting = result.scalar_one_or_none()
    scan_paths = setting.value if setting else "/audio, /musica"
    return {"is_scanning": _scan_in_progress, "scan_paths": scan_paths}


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

@router.post("/scan", response_model=LibraryScanResponse, dependencies=[Depends(require_permission(PERM_MANAGE_LIBRARY))])
async def scan_library(
    request: LibraryScanRequest,
    db: AsyncSession = Depends(get_session),
):
    """Scan a directory and add/update tracks in the library."""
    global _scan_in_progress
    if _scan_in_progress:
        raise HTTPException(status_code=400, detail="A scan is already in progress.")
    
    _scan_in_progress = True
    try:
        logger.info(f"=== FULL LIBRARY SCAN STARTED === Path: {request.path}")
        scanner = LibraryScanner(db)
        result = await scanner.scan_directory(
            path=request.path,
            recursive=request.recursive,
            file_types=request.file_types,
        )
        logger.info(f"=== FULL LIBRARY SCAN FINISHED === Scanned: {result.get('scanned')}, Added: {result.get('added')}, Updated: {result.get('updated')}, Errors: {result.get('errors')}")
        return LibraryScanResponse(**result)
    finally:
        _scan_in_progress = False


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


@router.post("/scan-lufs", dependencies=[Depends(require_permission(PERM_MANAGE_LIBRARY))])
async def scan_lufs(request: LufsScanRequest, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_session)):
    """
    Disparar escaneo LUFS en segundo plano.
    Retorna 202 Accepted inmediatamente.
    Persiste max_workers en la base de datos.
    """
    global _lufs_scan_in_progress
    if _lufs_scan_in_progress:
        raise HTTPException(status_code=400, detail="LUFS scan already in progress")

    # Persistir max_workers en PostgreSQL
    await _set_setting(db, "lufs_max_workers", str(request.max_workers), "Number of parallel workers for LUFS scan")
    await db.commit()

    _lufs_scan_in_progress = True
    scanner = _get_lufs_scanner()
    scanner._max_workers = request.max_workers

    async def _run_scan():
        try:
            await scanner.scan_all(max_workers=request.max_workers)
        finally:
            global _lufs_scan_in_progress
            _lufs_scan_in_progress = False

    background_tasks.add_task(_run_scan)
    return {
        "status": "accepted",
        "message": f"LUFS scan started with {request.max_workers} workers. Use GET /api/library/scan-lufs/status to check progress."
    }


@router.get("/scan-lufs/status")
async def get_lufs_scan_status(
    station_id: int = Depends(get_current_station_id),
    db: AsyncSession = Depends(get_session),
):
    """Get the current LUFS scan status with progress."""
    scanner = _get_lufs_scanner()
    
    max_workers = scanner._max_workers
    if not _lufs_scan_in_progress:
        from sqlalchemy import select
        result = await db.execute(
            select(AppSetting).where(AppSetting.station_id == station_id, AppSetting.key == "lufs_max_workers")
        )
        setting = result.scalar_one_or_none()
        if setting and setting.value.isdigit():
            max_workers = int(setting.value)
            scanner._max_workers = max_workers

    return {
        "is_scanning": _lufs_scan_in_progress,
        "total": scanner._total,
        "analyzed": scanner._analyzed,
        "max_workers": max_workers,
    }


# ─── BPM Batch Scan & Duplicate Detector ───────────────────────────────

_bpm_scan_in_progress = False
_bpm_scanner_instance = None


def _get_bpm_scanner():
    global _bpm_scanner_instance
    if _bpm_scanner_instance is None:
        from app.services.bpm_detector import BPMScanner
        from app.database import get_session_sync
        _bpm_scanner_instance = BPMScanner(get_session_sync())
    return _bpm_scanner_instance


@router.post("/scan-bpm", dependencies=[Depends(require_permission(PERM_MANAGE_LIBRARY))])
async def scan_bpm(background_tasks: BackgroundTasks, max_workers: int = 2):
    """Trigger background BPM detection for unanalyzed tracks."""
    global _bpm_scan_in_progress
    if _bpm_scan_in_progress:
        raise HTTPException(status_code=400, detail="BPM scan already in progress")

    _bpm_scan_in_progress = True
    scanner = _get_bpm_scanner()

    async def _run_bpm():
        try:
            await scanner.scan_all(max_workers=max_workers)
        finally:
            global _bpm_scan_in_progress
            _bpm_scan_in_progress = False

    background_tasks.add_task(_run_bpm)
    return {"status": "accepted", "message": "BPM scan started"}


@router.get("/scan-bpm/status")
async def get_bpm_scan_status():
    """Get current background BPM scan progress."""
    scanner = _get_bpm_scanner()
    return {
        "is_scanning": _bpm_scan_in_progress,
        "total": scanner._total,
        "analyzed": scanner._analyzed,
        "max_workers": scanner._max_workers,
    }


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
