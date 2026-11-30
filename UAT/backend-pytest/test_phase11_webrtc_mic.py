"""
Phase 5 Tests — Ultra-Low-Latency WebRTC Microphone (aiortc + Opus) & Auth/Fallback.
"""

import asyncio
from fractions import Fraction
import numpy as np
import pytest
import av
from aiortc import RTCPeerConnection, RTCSessionDescription, MediaStreamTrack

from app.config import settings
from app.engine.radio_engine import get_engine
from app.services.webrtc_mic import get_webrtc_mic_manager


class SyntheticSineAudioTrack(MediaStreamTrack):
    """Generates silent/sine-wave 20ms mono 48kHz audio frames for aiortc negotiation tests."""

    kind = "audio"

    def __init__(self) -> None:
        super().__init__()
        self._pts = 0
        self._samples = 960  # 20ms at 48kHz

    async def recv(self) -> av.AudioFrame:
        await asyncio.sleep(0.02)
        t = np.arange(self._pts, self._pts + self._samples, dtype=np.float32) / 48000.0
        pcm = (np.sin(2.0 * np.pi * 440.0 * t) * 8000.0).astype(np.int16).reshape(1, -1)
        frame = av.AudioFrame.from_ndarray(pcm, format="s16", layout="mono")
        frame.sample_rate = 48000
        frame.pts = self._pts
        frame.time_base = Fraction(1, 48000)
        self._pts += self._samples
        return frame


@pytest.mark.asyncio
async def test_webrtc_config_and_permissions(async_client, admin_headers):
    """GET /api/webrtc/config is accessible; offer/delete enforce JWT and use_mic permission."""
    from app.auth.jwt import create_access_token
    from app.database import get_session_sync
    from app.models.models import User

    # Config works without auth
    res = await async_client.get("/api/webrtc/config")
    assert res.status_code == 200
    data = res.json()
    assert "enabled" in data
    assert isinstance(data["ice_servers"], list)

    # Offer & delete without auth -> 401
    res_unauth = await async_client.post(
        "/api/webrtc/mic/offer", json={"sdp": "v=0", "type": "offer"}
    )
    assert res_unauth.status_code == 401

    res_del_unauth = await async_client.delete("/api/webrtc/mic/nonexistent")
    assert res_del_unauth.status_code == 401

    # User without use_mic permission -> 403
    sf = get_session_sync()
    async with sf() as db_session:
        no_mic_user = User(
            username="nomic_webrtc",
            password_hash="not-needed-for-jwt-test",
            is_active=True,
            use_mic=False,
        )
        db_session.add(no_mic_user)
        await db_session.commit()
        await db_session.refresh(no_mic_user)
        token = create_access_token(
            user_id=no_mic_user.id,
            username=no_mic_user.username,
            is_admin=False,
            full_access=False,
        )
    headers_no_mic = {"Authorization": f"Bearer {token}"}

    res_forbidden = await async_client.post(
        "/api/webrtc/mic/offer",
        json={"sdp": "v=0", "type": "offer"},
        headers=headers_no_mic,
    )
    assert res_forbidden.status_code == 403


@pytest.mark.asyncio
async def test_webrtc_disabled_returns_503(async_client, admin_headers, monkeypatch):
    """When webrtc_enabled=False, POST /api/webrtc/mic/offer returns 503."""
    monkeypatch.setattr(settings, "webrtc_enabled", False)
    res = await async_client.post(
        "/api/webrtc/mic/offer",
        json={"sdp": "v=0", "type": "offer"},
        headers=admin_headers,
    )
    assert res.status_code == 503


@pytest.mark.asyncio
async def test_webrtc_sdp_negotiation_and_cleanup(async_client, admin_headers, monkeypatch):
    """Full aiortc RTCPeerConnection SDP offer/answer negotiation, audio track activation, and DELETE cleanup."""
    monkeypatch.setattr(settings, "webrtc_enabled", True)
    engine = get_engine()
    if engine.is_mic_active():
        engine.mic_off()

    client_pc = RTCPeerConnection()
    track = SyntheticSineAudioTrack()
    client_pc.addTrack(track)

    try:
        offer = await client_pc.createOffer()
        await client_pc.setLocalDescription(offer)

        res = await async_client.post(
            "/api/webrtc/mic/offer",
            json={
                "sdp": client_pc.localDescription.sdp,
                "type": client_pc.localDescription.type,
                "station_id": 1,
            },
            headers=admin_headers,
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["peer_id"]
        assert body["type"] == "answer"
        assert "v=0" in body["sdp"]

        await client_pc.setRemoteDescription(
            RTCSessionDescription(sdp=body["sdp"], type=body["type"])
        )

        # Wait briefly for ICE + track callback
        await asyncio.sleep(0.5)
        assert get_webrtc_mic_manager().active_peer_count() >= 1
        assert engine.is_mic_active() is True

        # Close peer cleanly via DELETE endpoint
        del_res = await async_client.delete(
            f"/api/webrtc/mic/{body['peer_id']}", headers=admin_headers
        )
        assert del_res.status_code == 200
        assert del_res.json()["closed"] is True
        assert engine.is_mic_active() is False
    finally:
        await client_pc.close()
        await get_webrtc_mic_manager().close_all()
        if engine.is_mic_active():
            engine.mic_off()
