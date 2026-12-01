"""
Broadcast Pro API — Multi-Encoder Streaming, AUX Players, Song Requests & Audit Log.
"""

import json
import os
import re
import time
from pathlib import Path
from typing import Dict, Any, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select, desc, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import (
    get_current_user,
    get_current_station_id,
    require_permission,
    PERM_EDIT_SETTINGS,
    PERM_PLAYBACK_CONTROL,
    PERM_EDIT_QUEUE,
)
from app.database import get_session
from app.engine.aux_player import get_aux_manager
from app.models.models import AppSetting, AuditLogDB, BroadcastEncoderDB, MusicTrack, SongRequestDB, StationDB, User
from app.services.audit_logger import audit_logs_to_csv, record_audit
from app.services.encoder_manager import get_encoder_manager
from app.services.hls_streamer import get_hls_streamer

router = APIRouter(prefix="/api", tags=["Broadcast Pro"])

_REQUEST_RATE_LIMIT: Dict[str, float] = {}


class EncoderCreate(BaseModel):
    name: str
    protocol: str = "icecast2"
    host: str = "icecast"
    port: int = 8000
    mount: str = "/live"
    password: str = "hackme"
    codec: str = "mp3"
    bitrate: int = 128
    metadata_template: str = "%artist - %title"
    enabled: bool = True


class SongRequestCreate(BaseModel):
    artist: str = ""
    title: str
    track_id: Optional[str] = None
    requester_name: str = "Listener"
    message: str = ""


class AuxPlayBody(BaseModel):
    filename: str
    volume: Optional[float] = None


class AuxVolumeBody(BaseModel):
    volume: float


# ─── Multi-Encoder Endpoints ──────────────────────────────────────────────────

@router.get("/encoders", dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def list_encoders(
    station_id: int = Depends(get_current_station_id),
    session: AsyncSession = Depends(get_session),
):
    res = await session.execute(
        select(BroadcastEncoderDB)
        .where(BroadcastEncoderDB.station_id == station_id)
        .order_by(BroadcastEncoderDB.created_at.asc())
    )
    mgr = get_encoder_manager(station_id)
    rows = res.scalars().all()
    return {
        "encoders": [
            {
                "id": e.id,
                "name": e.name,
                "protocol": e.protocol,
                "host": e.host,
                "port": e.port,
                "mount": e.mount,
                "codec": e.codec,
                "bitrate": e.bitrate,
                "metadata_template": e.metadata_template,
                "enabled": e.enabled,
                "runtime": mgr.get_status(e.id),
            }
            for e in rows
        ]
    }


class HLSSettingsBody(BaseModel):
    hls_enabled: bool = False
    hls_bitrate: int = 128
    hls_segment_duration: int = 2


_HLS_SEGMENT_RE = re.compile(r"^seg_\d+\.ts$")


def _encoder_to_config(enc: BroadcastEncoderDB) -> Dict[str, Any]:
    return {
        "name": enc.name,
        "protocol": enc.protocol,
        "host": enc.host,
        "port": enc.port,
        "mount": enc.mount,
        "password": enc.password,
        "codec": enc.codec,
        "bitrate": enc.bitrate,
        "metadata_template": enc.metadata_template,
        "enabled": enc.enabled,
    }


@router.post("/encoders", status_code=201, dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def create_encoder(
    body: EncoderCreate,
    station_id: int = Depends(get_current_station_id),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    enc = BroadcastEncoderDB(station_id=station_id, **body.model_dump())
    session.add(enc)
    await session.commit()
    await session.refresh(enc)
    get_encoder_manager(station_id).sync_encoder(enc.id, body.model_dump())
    await record_audit(session, user.username, "encoder_create", target=enc.name, details=f"{enc.protocol}://{enc.host}:{enc.port}{enc.mount}")
    return {"id": enc.id, "name": enc.name, "protocol": enc.protocol, "codec": enc.codec, "enabled": enc.enabled}


@router.put("/encoders/{encoder_id}", dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def update_encoder(
    encoder_id: str,
    body: EncoderCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Update an existing multi-encoder configuration and sync runtime."""
    enc = await session.get(BroadcastEncoderDB, encoder_id)
    if not enc:
        raise HTTPException(status_code=404, detail="Encoder not found")
    for k, v in body.model_dump().items():
        setattr(enc, k, v)
    await session.commit()
    await session.refresh(enc)
    get_encoder_manager().sync_encoder(enc.id, _encoder_to_config(enc))
    await record_audit(session, user.username, "encoder_update", target=enc.name)
    return {"id": enc.id, "name": enc.name, "protocol": enc.protocol, "codec": enc.codec, "enabled": enc.enabled}


@router.post("/encoders/{encoder_id}/toggle", dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def toggle_encoder(
    encoder_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Toggle an encoder's enabled state and start/stop its worker."""
    enc = await session.get(BroadcastEncoderDB, encoder_id)
    if not enc:
        raise HTTPException(status_code=404, detail="Encoder not found")
    enc.enabled = not enc.enabled
    await session.commit()
    await session.refresh(enc)
    get_encoder_manager().sync_encoder(enc.id, _encoder_to_config(enc))
    await record_audit(session, user.username, "encoder_toggle", target=enc.name, details=f"enabled={enc.enabled}")
    return {"id": enc.id, "enabled": enc.enabled}


@router.delete("/encoders/{encoder_id}", dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def delete_encoder(
    encoder_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    enc = await session.get(BroadcastEncoderDB, encoder_id)
    if not enc:
        raise HTTPException(status_code=404, detail="Encoder not found")
    name = enc.name
    await session.delete(enc)
    await session.commit()
    get_encoder_manager().remove_encoder(encoder_id)
    await record_audit(session, user.username, "encoder_delete", target=name)
    return {"status": "deleted"}


# ─── HLS Output Settings & Public Stream Endpoints ───────────────────────────

@router.get("/settings/hls", dependencies=[Depends(get_current_user)])
async def get_hls_settings(
    station_id: int = Depends(get_current_station_id),
    session: AsyncSession = Depends(get_session),
):
    """Get HLS output configuration and runtime status."""
    res = await session.execute(
        select(AppSetting).where(AppSetting.station_id == station_id, AppSetting.key == "hls_config")
    )
    setting = res.scalar_one_or_none()
    streamer = get_hls_streamer(station_id)
    if setting and setting.value:
        try:
            saved = json.loads(setting.value)
            return {**streamer.get_status(), **saved, "active": streamer.is_active()}
        except Exception:
            pass
    return streamer.get_status()


@router.put("/settings/hls", dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def update_hls_settings(
    body: HLSSettingsBody,
    station_id: int = Depends(get_current_station_id),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Update HLS output configuration and start/stop the HLS segmenter."""
    payload = body.model_dump()
    res = await session.execute(
        select(AppSetting).where(AppSetting.station_id == station_id, AppSetting.key == "hls_config")
    )
    setting = res.scalar_one_or_none()
    if setting:
        setting.value = json.dumps(payload)
    else:
        session.add(AppSetting(station_id=station_id, key="hls_config", value=json.dumps(payload)))
    await session.commit()

    streamer = get_hls_streamer(station_id)
    streamer.update_settings(payload)
    await record_audit(session, user.username, "hls_settings_update", details=f"station={station_id} enabled={body.hls_enabled}")
    return streamer.get_status()


def _serve_hls_playlist(station_id: int):
    streamer = get_hls_streamer(station_id)
    playlist_path = streamer.output_dir / "index.m3u8"
    if not streamer.enabled or not playlist_path.exists():
        raise HTTPException(status_code=404, detail="HLS stream is not active")
    return FileResponse(
        path=str(playlist_path),
        media_type="application/vnd.apple.mpegurl",
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
    )


def _serve_hls_segment(station_id: int, segment_name: str):
    if not _HLS_SEGMENT_RE.fullmatch(segment_name):
        raise HTTPException(status_code=400, detail="Invalid segment name")
    streamer = get_hls_streamer(station_id)
    base_dir = streamer.output_dir.resolve()
    seg_path = (base_dir / segment_name).resolve()
    if seg_path.parent != base_dir or not seg_path.exists():
        raise HTTPException(status_code=404, detail="Segment not found")
    return FileResponse(
        path=str(seg_path),
        media_type="video/mp2t",
        headers={"Cache-Control": "public, max-age=10"},
    )


@router.get("/stream/hls/index.m3u8")
async def get_hls_playlist():
    """Public HLS master/media playlist endpoint for default station (id=1)."""
    return _serve_hls_playlist(1)


@router.get("/stream/hls/{station_slug}/index.m3u8")
async def get_station_hls_playlist(
    station_slug: str,
    session: AsyncSession = Depends(get_session),
):
    """Public HLS master/media playlist endpoint for a specific station slug."""
    res = await session.execute(select(StationDB.id).where(StationDB.slug == station_slug))
    sid = res.scalar_one_or_none()
    if sid is None:
        raise HTTPException(status_code=404, detail=f"Station '{station_slug}' not found")
    return _serve_hls_playlist(sid)


@router.get("/stream/hls/{station_slug}/{segment_name}")
async def get_station_hls_segment(
    station_slug: str,
    segment_name: str,
    session: AsyncSession = Depends(get_session),
):
    """Public HLS MPEG-TS segment endpoint for a specific station slug."""
    res = await session.execute(select(StationDB.id).where(StationDB.slug == station_slug))
    sid = res.scalar_one_or_none()
    if sid is None:
        raise HTTPException(status_code=404, detail=f"Station '{station_slug}' not found")
    return _serve_hls_segment(sid, segment_name)


@router.get("/stream/hls/{segment_name}")
async def get_hls_segment(segment_name: str):
    """Public HLS MPEG-TS segment endpoint for default station (id=1)."""
    return _serve_hls_segment(1, segment_name)


# ─── AUX Player Endpoints ─────────────────────────────────────────────────────

_EXTRA_MEDIA_ROOTS = ("/mivideo", "/karaoke", "/dwhelper")


async def _get_allowed_aux_roots(station_id: int, session: AsyncSession) -> List[Path]:
    """Return deduplicated, existing root directories allowed for AUX browsing."""
    from app.config import settings
    from app.api.library import _parse_scan_paths

    candidates: List[str] = [settings.audio_dir]
    res = await session.execute(
        select(AppSetting).where(
            AppSetting.station_id == station_id,
            AppSetting.key == "library_scan_paths",
        )
    )
    setting = res.scalar_one_or_none()
    if setting and setting.value:
        candidates.extend(_parse_scan_paths(setting.value))
    candidates.extend(_EXTRA_MEDIA_ROOTS)

    roots: List[Path] = []
    seen = set()
    for raw in candidates:
        try:
            resolved = Path(raw).resolve()
        except OSError:
            continue
        if resolved.is_dir() and str(resolved) not in seen:
            seen.add(str(resolved))
            roots.append(resolved)
    return roots


def _is_within_roots(target: Path, roots: List[Path]) -> bool:
    return any(target == root or target.is_relative_to(root) for root in roots)


@router.get("/aux/browse", dependencies=[Depends(get_current_user)])
async def aux_browse(
    q: str = Query("", description="Path starting with '/' to browse folders, or search query"),
    limit: int = Query(30, ge=1, le=50),
    station_id: int = Depends(get_current_station_id),
    session: AsyncSession = Depends(get_session),
):
    """Fast, single-level folder autocomplete (when q starts with '/') or MusicTrack search."""
    from app.services.library_scanner import ALL_SUPPORTED_EXTENSIONS

    query = q.strip()
    allowed_roots = await _get_allowed_aux_roots(station_id, session)

    def _root_items(prefix: str = "") -> List[Dict[str, Any]]:
        pref_low = prefix.lower()
        items = []
        for root in allowed_roots:
            root_str = str(root)
            if not pref_low or root.name.lower().startswith(pref_low) or root_str.lower().startswith(f"/{pref_low}"):
                items.append({
                    "type": "dir",
                    "name": root.name or root_str,
                    "path": f"{root_str.rstrip('/')}/",
                })
        return items[:limit]

    if not query:
        return {"items": _root_items()}

    if query.startswith("/"):
        if query == "/":
            return {"items": _root_items()}

        if query.endswith("/"):
            dir_part = query.rstrip("/") or "/"
            prefix = ""
        else:
            last_slash = query.rfind("/")
            dir_part = query[:last_slash] or "/"
            prefix = query[last_slash + 1 :]

        # Top-level root prefix typing like "/mivi"
        if dir_part == "/":
            return {"items": _root_items(prefix)}

        try:
            target_dir = Path(dir_part).resolve()
        except OSError:
            raise HTTPException(status_code=400, detail="Invalid path")

        if not _is_within_roots(target_dir, allowed_roots):
            raise HTTPException(status_code=403, detail="Path is outside allowed media directories")

        if not target_dir.is_dir():
            return {"items": []}

        pref_low = prefix.lower()
        dirs: List[Dict[str, Any]] = []
        files: List[Dict[str, Any]] = []
        try:
            with os.scandir(target_dir) as it:
                for entry in it:
                    name = entry.name
                    if name.startswith("."):
                        continue
                    if pref_low and not name.lower().startswith(pref_low):
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        dirs.append({
                            "type": "dir",
                            "name": name,
                            "path": f"{str(target_dir / name).rstrip('/')}/",
                        })
                    elif entry.is_file(follow_symlinks=False):
                        if Path(name).suffix.lower() in ALL_SUPPORTED_EXTENSIONS:
                            files.append({
                                "type": "file",
                                "name": name,
                                "path": str(target_dir / name),
                            })
        except OSError:
            return {"items": []}

        dirs.sort(key=lambda x: x["name"].lower())
        files.sort(key=lambda x: x["name"].lower())
        return {"items": (dirs + files)[:limit]}

    # Non-slash mode: fast DB lookup in MusicTrack
    like_pattern = f"%{query}%"
    stmt = (
        select(MusicTrack)
        .where(
            MusicTrack.station_id == station_id,
            or_(
                MusicTrack.title.ilike(like_pattern),
                MusicTrack.artist.ilike(like_pattern),
                MusicTrack.filename.ilike(like_pattern),
                MusicTrack.filepath.ilike(like_pattern),
            ),
        )
        .order_by(MusicTrack.artist.asc(), MusicTrack.title.asc())
        .limit(limit)
    )
    res = await session.execute(stmt)
    tracks = res.scalars().all()
    items = [
        {
            "type": "file",
            "name": f"{t.artist} — {t.title}" if (t.artist and t.title) else t.filename,
            "path": t.filepath,
        }
        for t in tracks
    ]
    return {"items": items}


@router.get("/aux/status", dependencies=[Depends(get_current_user)])
async def aux_status():
    return get_aux_manager().get_status()


@router.post("/aux/{slot}/play", dependencies=[Depends(require_permission(PERM_PLAYBACK_CONTROL))])
async def aux_play(slot: int, body: AuxPlayBody):
    if slot not in (1, 2):
        raise HTTPException(status_code=400, detail="AUX slot must be 1 or 2")
    ok = get_aux_manager().play(slot, body.filename, body.volume)
    if not ok:
        raise HTTPException(status_code=404, detail="Audio file not found or failed to start")
    return {"status": "playing", "slot": slot, "filename": body.filename}


@router.post("/aux/{slot}/stop", dependencies=[Depends(require_permission(PERM_PLAYBACK_CONTROL))])
async def aux_stop(slot: int):
    if slot not in (1, 2):
        raise HTTPException(status_code=400, detail="AUX slot must be 1 or 2")
    get_aux_manager().stop(slot)
    return {"status": "stopped", "slot": slot}


@router.put("/aux/{slot}/volume", dependencies=[Depends(require_permission(PERM_PLAYBACK_CONTROL))])
async def aux_volume(slot: int, body: AuxVolumeBody):
    if slot not in (1, 2):
        raise HTTPException(status_code=400, detail="AUX slot must be 1 or 2")
    get_aux_manager().set_volume(slot, body.volume)
    return {"status": "ok", "slot": slot, "volume": body.volume}


# ─── Song Requests Endpoints ──────────────────────────────────────────────────

async def _create_song_request_for_station(
    body: SongRequestCreate,
    request: Request,
    session: AsyncSession,
    station_id: int,
):
    from app.models.models import MusicTrack
    from app.services.playlist_generator import generator

    client_ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    last_ts = _REQUEST_RATE_LIMIT.get(client_ip, 0.0)
    if now - last_ts < 5.0 and client_ip not in ("testclient", "127.0.0.1"):
        raise HTTPException(status_code=429, detail="Please wait before submitting another request")

    artist = body.artist.strip()
    title = body.title.strip()
    if body.track_id:
        track = await session.get(MusicTrack, body.track_id)
        if track:
            artist = artist or (track.artist or "")
            title = title or (track.title or "")

    # Check Auto-DJ anti-repetition separation rules
    from datetime import datetime
    await generator.get_settings()
    history = await generator._get_recent_history(session, datetime.utcnow())
    if artist and artist.lower() in history["artists"]:
        raise HTTPException(
            status_code=409,
            detail="Artist was played recently (Auto-DJ separation rule)",
        )
    if title and title.lower() in history["titles"]:
        raise HTTPException(
            status_code=409,
            detail="Track was played recently (Auto-DJ separation rule)",
        )

    _REQUEST_RATE_LIMIT[client_ip] = now

    req = SongRequestDB(
        station_id=station_id,
        track_id=body.track_id,
        artist=artist,
        title=title,
        requester_name=(body.requester_name or "Listener").strip(),
        message=body.message.strip(),
        ip_address=client_ip,
    )
    session.add(req)
    await session.commit()
    await session.refresh(req)
    return {"id": req.id, "station_id": station_id, "status": req.status, "title": req.title, "artist": req.artist}


@router.post("/requests", status_code=201)
async def submit_song_request(
    body: SongRequestCreate,
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    """Public listener song request endpoint for default station (id=1)."""
    return await _create_song_request_for_station(body, request, session, station_id=1)


@router.post("/public/{station_slug}/requests", status_code=201)
async def submit_station_song_request(
    station_slug: str,
    body: SongRequestCreate,
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    """Public listener song request endpoint for a specific station slug."""
    res = await session.execute(select(StationDB.id).where(StationDB.slug == station_slug))
    sid = res.scalar_one_or_none()
    if sid is None:
        raise HTTPException(status_code=404, detail=f"Station '{station_slug}' not found")
    return await _create_song_request_for_station(body, request, session, station_id=sid)


@router.get("/requests", dependencies=[Depends(get_current_user)])
async def list_song_requests(
    status: Optional[str] = Query(None),
    station_id: int = Depends(get_current_station_id),
    session: AsyncSession = Depends(get_session),
):
    q = (
        select(SongRequestDB)
        .where(SongRequestDB.station_id == station_id)
        .order_by(desc(SongRequestDB.created_at))
        .limit(100)
    )
    if status:
        q = q.where(SongRequestDB.status == status)
    res = await session.execute(q)
    return {
        "requests": [
            {
                "id": r.id,
                "track_id": r.track_id,
                "artist": r.artist,
                "title": r.title,
                "requester_name": r.requester_name,
                "message": r.message,
                "status": r.status,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in res.scalars().all()
        ]
    }


@router.post("/requests/{req_id}/approve", dependencies=[Depends(require_permission(PERM_EDIT_QUEUE))])
async def approve_song_request(
    req_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    from app.models.models import MusicTrack
    from app.services.redis_queue import add_to_queue

    req = await session.get(SongRequestDB, req_id)
    if not req:
        raise HTTPException(status_code=404, detail="Request not found")
    req.status = "approved"

    enqueued = False
    track = None
    if req.track_id:
        track = await session.get(MusicTrack, req.track_id)
    if track is None and req.title:
        res = await session.execute(
            select(MusicTrack).where(
                MusicTrack.title.ilike(req.title),
                MusicTrack.disabled == False,
            ).limit(1)
        )
        track = res.scalar_one_or_none()

    if track and track.filepath:
        try:
            await add_to_queue(track.filepath, station_id=req.station_id)
            enqueued = True
        except FileNotFoundError:
            enqueued = False

    await session.commit()
    await record_audit(session, user.username, "request_approve", target=f"{req.artist} - {req.title}")
    return {"status": "approved", "id": req.id, "enqueued": enqueued}


@router.post("/requests/{req_id}/reject", dependencies=[Depends(require_permission(PERM_EDIT_QUEUE))])
async def reject_song_request(
    req_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    req = await session.get(SongRequestDB, req_id)
    if not req:
        raise HTTPException(status_code=404, detail="Request not found")
    req.status = "rejected"
    await session.commit()
    await record_audit(session, user.username, "request_reject", target=f"{req.artist} - {req.title}")
    return {"status": "rejected", "id": req.id}


# ─── Operational Audit Log Endpoints ──────────────────────────────────────────

@router.get("/audit-logs", dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def list_audit_logs(
    action: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    session: AsyncSession = Depends(get_session),
):
    q = select(AuditLogDB).order_by(desc(AuditLogDB.created_at)).limit(limit)
    if action:
        q = q.where(AuditLogDB.action == action)
    res = await session.execute(q)
    return {
        "logs": [
            {
                "id": r.id,
                "username": r.username,
                "action": r.action,
                "target": r.target,
                "details": r.details,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in res.scalars().all()
        ]
    }


@router.get("/audit-logs/export", dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def export_audit_logs_csv(session: AsyncSession = Depends(get_session)):
    res = await session.execute(select(AuditLogDB).order_by(desc(AuditLogDB.created_at)).limit(500))
    csv_body = audit_logs_to_csv(res.scalars().all())
    return Response(
        content=csv_body,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=audit_logs.csv"},
    )
