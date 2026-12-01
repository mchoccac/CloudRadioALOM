"""
WebRTC Microphone Signaling API routes (/api/webrtc/*).
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app.auth.deps import PERM_USE_MIC, get_optional_user, require_permission, user_has_permission
from app.config import settings
from app.models.models import User
from app.services.webrtc_mic import get_webrtc_mic_manager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/webrtc", tags=["webrtc"])


class WebRTCOfferRequest(BaseModel):
    sdp: str
    type: str = "offer"
    station_id: int = 1


class WebRTCAnswerResponse(BaseModel):
    peer_id: str
    sdp: str
    type: str


@router.get("/config")
async def get_webrtc_config(user: Optional[User] = Depends(get_optional_user)):
    """Return WebRTC availability and ICE servers."""
    manager = get_webrtc_mic_manager()
    include_turn = bool(user is not None and user_has_permission(user, PERM_USE_MIC))
    return {
        "enabled": bool(settings.webrtc_enabled),
        "ice_servers": manager.get_ice_servers_dict(include_turn_credentials=include_turn),
    }


@router.post("/mic/offer", response_model=WebRTCAnswerResponse)
async def webrtc_mic_offer(
    payload: WebRTCOfferRequest,
    user: User = Depends(require_permission(PERM_USE_MIC)),
):
    """Receive an SDP offer from the browser and return an SDP answer + peer_id."""
    if not settings.webrtc_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="WebRTC microphone is disabled",
        )
    if not payload.sdp.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="SDP offer cannot be empty",
        )

    from app.engine.radio_engine import get_engine
    engine = get_engine(payload.station_id)
    if not getattr(engine, "_mic_enabled", True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Microphone module is disabled in studio settings",
        )

    manager = get_webrtc_mic_manager()
    try:
        answer = await manager.handle_offer(
            sdp=payload.sdp,
            sdp_type=payload.type,
            station_id=payload.station_id,
            user_id=user.id,
        )
        return answer
    except Exception as exc:
        logger.error("WebRTC SDP negotiation failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"WebRTC negotiation failed: {exc}",
        )


@router.delete("/mic/{peer_id}")
async def webrtc_mic_close(
    peer_id: str,
    user: User = Depends(require_permission(PERM_USE_MIC)),
):
    """Close an active WebRTC microphone peer session (idempotent)."""
    manager = get_webrtc_mic_manager()
    closed = await manager.close_peer(peer_id)
    return {"status": "ok", "closed": closed, "peer_id": peer_id}
