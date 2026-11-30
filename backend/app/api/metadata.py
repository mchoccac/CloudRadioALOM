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


@router.get("/api/public/now-playing")
async def public_now_playing():
    """Public read-only Now Playing metadata for embeddable website widgets."""
    engine = get_engine()
    st = engine.get_status()
    return {
        "artist": st.artist,
        "title": st.title,
        "track_name": st.track_name,
        "duration": st.duration,
        "position": st.position,
        "state": st.state.value,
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
