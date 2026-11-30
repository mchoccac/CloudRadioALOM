"""
Metadata Webhooks & Public Embeddable Widget Endpoints.
"""

import json
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import require_permission, PERM_EDIT_SETTINGS
from app.database import get_session
from app.engine.radio_engine import get_engine
from app.models.models import PlaybackLog
from app.redis_client import get_redis
from app.services.metadata_dispatcher import validate_webhook_url, dispatch_webhook

router = APIRouter(tags=["Metadata & Widgets"])


class WebhookConfig(BaseModel):
    enabled: bool = False
    url: str = ""
    format: str = "json"  # json | xml | txt


class BroadcastOutputsConfig(BaseModel):
    tunein_enabled: bool = False
    tunein_partner_id: str = ""
    tunein_partner_key: str = ""
    tunein_station_id: str = ""
    rds_enabled: bool = False
    rds_host: str = ""
    rds_port: int = 5000
    rds_protocol: str = "tcp"  # tcp | udp


@router.get("/api/metadata/broadcast-outputs", response_model=BroadcastOutputsConfig)
async def get_broadcast_outputs(user=Depends(require_permission(PERM_EDIT_SETTINGS))):
    redis = get_redis()
    if not redis:
        return BroadcastOutputsConfig()
    raw = await redis.get("metadata_broadcast_outputs")
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode()
    if raw:
        try:
            return BroadcastOutputsConfig(**json.loads(raw))
        except Exception:
            pass
    return BroadcastOutputsConfig()


@router.put("/api/metadata/broadcast-outputs", response_model=BroadcastOutputsConfig)
async def update_broadcast_outputs(
    config: BroadcastOutputsConfig,
    user=Depends(require_permission(PERM_EDIT_SETTINGS)),
):
    redis = get_redis()
    if redis:
        await redis.set("metadata_broadcast_outputs", config.model_dump_json())
    return config


@router.get("/api/metadata/webhooks", response_model=WebhookConfig)
async def get_webhook_config(user=Depends(require_permission(PERM_EDIT_SETTINGS))):
    redis = get_redis()
    if not redis:
        return WebhookConfig()
    raw = await redis.get("metadata_webhook_config")
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode()
    if raw:
        try:
            return WebhookConfig(**json.loads(raw))
        except Exception:
            pass
    return WebhookConfig()


@router.put("/api/metadata/webhooks", response_model=WebhookConfig)
async def update_webhook_config(
    config: WebhookConfig,
    user=Depends(require_permission(PERM_EDIT_SETTINGS)),
):
    if config.url.strip() and not validate_webhook_url(config.url):
        raise HTTPException(status_code=400, detail="Invalid or unsafe webhook URL")
    redis = get_redis()
    if redis:
        await redis.set("metadata_webhook_config", config.model_dump_json())
    return config


@router.post("/api/metadata/webhooks/test")
async def test_webhook(user=Depends(require_permission(PERM_EDIT_SETTINGS))):
    cfg = await get_webhook_config(user)
    if not cfg.url:
        raise HTTPException(status_code=400, detail="No webhook URL configured")
    ok = await dispatch_webhook(
        cfg.url,
        {"artist": "Cloud Radio ALOM", "title": "Webhook Test", "status": "playing"},
        fmt=cfg.format,
        retries=0,
    )
    return {"delivered": ok, "url": cfg.url}


async def _resolve_station_by_slug(session: AsyncSession, station_slug: str):
    from app.models.models import StationDB
    res = await session.execute(select(StationDB).where(StationDB.slug == station_slug))
    st = res.scalar_one_or_none()
    if st is None:
        raise HTTPException(status_code=404, detail=f"Station '{station_slug}' not found")
    return st


async def _build_now_playing_payload(station_id: int, station_slug: str, icecast_mount_default: str = "/live") -> dict:
    from app.services.hls_streamer import get_hls_streamer

    engine = get_engine(station_id)
    st = engine.get_status()
    hls_active = get_hls_streamer(station_id).is_active()
    ic_cfg = getattr(engine.icecast_client, "settings", {}) or {}
    icecast_mount = ic_cfg.get("icecast_mount", icecast_mount_default)
    hls_path = (
        "/api/stream/hls/index.m3u8"
        if station_id == 1
        else f"/api/stream/hls/{station_slug}/index.m3u8"
    )
    return {
        "station_id": station_id,
        "station_slug": station_slug,
        "artist": st.artist,
        "title": st.title,
        "track_name": st.track_name,
        "duration": st.duration,
        "position": st.position,
        "state": st.state.value,
        "hls_active": hls_active,
        "stream_urls": {
            "hls": hls_path if hls_active else None,
            "icecast": icecast_mount,
        },
    }


@router.get("/api/public/now-playing")
async def public_now_playing():
    """Public read-only Now Playing metadata for default station (id=1)."""
    return await _build_now_playing_payload(station_id=1, station_slug="default")


@router.get("/api/public/{station_slug}/now-playing")
async def public_station_now_playing(
    station_slug: str,
    session: AsyncSession = Depends(get_session),
):
    """Public read-only Now Playing metadata for a specific station slug."""
    station = await _resolve_station_by_slug(session, station_slug)
    return await _build_now_playing_payload(
        station_id=station.id,
        station_slug=station.slug,
        icecast_mount_default=station.icecast_mount or f"/{station.slug}",
    )


async def _query_public_catalog(
    session: AsyncSession,
    station_id: int,
    q: Optional[str],
    page: int,
    page_size: int,
):
    from sqlalchemy import func, or_
    from app.models.models import MusicTrack

    stmt = select(MusicTrack).where(MusicTrack.station_id == station_id, MusicTrack.disabled == False)
    count_stmt = select(func.count(MusicTrack.id)).where(
        MusicTrack.station_id == station_id, MusicTrack.disabled == False
    )

    if q and q.strip():
        term = f"%{q.strip()}%"
        filt = or_(
            MusicTrack.artist.ilike(term),
            MusicTrack.title.ilike(term),
            MusicTrack.album.ilike(term),
        )
        stmt = stmt.where(filt)
        count_stmt = count_stmt.where(filt)

    total = int((await session.execute(count_stmt)).scalar() or 0)
    res = await session.execute(
        stmt.order_by(MusicTrack.artist.asc(), MusicTrack.title.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    tracks = res.scalars().all()
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "tracks": [
            {
                "id": t.id,
                "artist": t.artist,
                "title": t.title,
                "album": t.album,
                "genre": t.genre,
                "duration": t.duration,
            }
            for t in tracks
        ],
    }


@router.get("/api/public/catalog")
async def public_catalog(
    q: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
    session: AsyncSession = Depends(get_session),
):
    """Public read-only searchable music catalog for default station (id=1)."""
    return await _query_public_catalog(session, station_id=1, q=q, page=page, page_size=page_size)


@router.get("/api/public/{station_slug}/catalog")
async def public_station_catalog(
    station_slug: str,
    q: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
    session: AsyncSession = Depends(get_session),
):
    """Public read-only searchable music catalog for a specific station slug."""
    station = await _resolve_station_by_slug(session, station_slug)
    return await _query_public_catalog(
        session, station_id=station.id, q=q, page=page, page_size=page_size
    )
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "tracks": [
            {
                "id": t.id,
                "artist": t.artist,
                "title": t.title,
                "album": t.album,
                "duration": t.duration,
            }
            for t in tracks
        ],
    }


@router.get("/api/public/history")
async def public_history(
    limit: int = Query(10, ge=1, le=50),
    session: AsyncSession = Depends(get_session),
):
    """Public read-only recent playback history for embeddable widgets."""
    res = await session.execute(
        select(PlaybackLog)
        .where(PlaybackLog.file_type == "Music")
        .order_by(PlaybackLog.played_at.desc())
        .limit(limit)
    )
    logs = res.scalars().all()
    return {
        "history": [
            {
                "artist": l.artist,
                "title": l.title,
                "played_at": l.played_at.isoformat() if l.played_at else None,
            }
            for l in logs
        ]
    }
