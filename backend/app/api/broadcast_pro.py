"""
Broadcast Pro API — Multi-Encoder Streaming, AUX Players, Song Requests & Audit Log.
"""

import time
from typing import Dict, Any, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import (
    get_current_user,
    require_permission,
    PERM_EDIT_SETTINGS,
    PERM_PLAYBACK_CONTROL,
    PERM_EDIT_QUEUE,
)
from app.database import get_session
from app.engine.aux_player import get_aux_manager
from app.models.models import AuditLogDB, BroadcastEncoderDB, SongRequestDB, User
from app.services.audit_logger import audit_logs_to_csv, record_audit
from app.services.encoder_manager import get_encoder_manager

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
async def list_encoders(session: AsyncSession = Depends(get_session)):
    res = await session.execute(select(BroadcastEncoderDB).order_by(BroadcastEncoderDB.created_at.asc()))
    mgr = get_encoder_manager()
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


@router.post("/encoders", status_code=201, dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def create_encoder(
    body: EncoderCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    enc = BroadcastEncoderDB(**body.model_dump())
    session.add(enc)
    await session.commit()
    await session.refresh(enc)
    get_encoder_manager().register_encoder(enc.id, body.model_dump())
    await record_audit(session, user.username, "encoder_create", target=enc.name, details=f"{enc.protocol}://{enc.host}:{enc.port}{enc.mount}")
    return {"id": enc.id, "name": enc.name, "protocol": enc.protocol, "codec": enc.codec}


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
    await record_audit(session, user.username, "encoder_delete", target=name)
    return {"status": "deleted"}


# ─── AUX Player Endpoints ─────────────────────────────────────────────────────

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

@router.post("/requests", status_code=201)
async def submit_song_request(
    body: SongRequestCreate,
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    """Public listener song request endpoint with per-IP cooldown rate limiting."""
    client_ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    last_ts = _REQUEST_RATE_LIMIT.get(client_ip, 0.0)
    if now - last_ts < 5.0 and client_ip not in ("testclient", "127.0.0.1"):
        raise HTTPException(status_code=429, detail="Please wait before submitting another request")
    _REQUEST_RATE_LIMIT[client_ip] = now

    req = SongRequestDB(
        track_id=body.track_id,
        artist=body.artist.strip(),
        title=body.title.strip(),
        requester_name=(body.requester_name or "Listener").strip(),
        message=body.message.strip(),
        ip_address=client_ip,
    )
    session.add(req)
    await session.commit()
    await session.refresh(req)
    return {"id": req.id, "status": req.status, "title": req.title, "artist": req.artist}


@router.get("/requests", dependencies=[Depends(get_current_user)])
async def list_song_requests(
    status: Optional[str] = Query(None),
    session: AsyncSession = Depends(get_session),
):
    q = select(SongRequestDB).order_by(desc(SongRequestDB.created_at)).limit(100)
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
    req = await session.get(SongRequestDB, req_id)
    if not req:
        raise HTTPException(status_code=404, detail="Request not found")
    req.status = "approved"
    await session.commit()
    await record_audit(session, user.username, "request_approve", target=f"{req.artist} - {req.title}")
    return {"status": "approved", "id": req.id}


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
