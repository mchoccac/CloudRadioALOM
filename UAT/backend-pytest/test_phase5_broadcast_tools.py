"""
Phase 5 Gate Tests — Stereo VU + Clip + Momentary LUFS & Active Carts Status.
"""

import numpy as np
import pytest

from app.engine.radio_engine import RadioEngine


def test_stereo_vu_clip_and_lufs():
    """RadioEngine._calculate_stereo_vu must report L/R dB and detect clipping."""
    engine = RadioEngine()
    # Stereo test: left channel loud, right channel quiet
    left = np.full(1024, 16384.0, dtype=np.float32)
    right = np.full(1024, 1024.0, dtype=np.float32)
    interleaved = np.empty(2048, dtype=np.int16)
    interleaved[0::2] = left.astype(np.int16)
    interleaved[1::2] = right.astype(np.int16)

    avg_db, l_db, r_db, clip = engine._calculate_stereo_vu(interleaved)
    assert l_db > r_db + 15.0
    assert clip is False

    # Clipping test
    clipped = np.full(2048, 32767, dtype=np.int16)
    _, _, _, clip_true = engine._calculate_stereo_vu(clipped)
    assert clip_true is True


@pytest.mark.asyncio
async def test_status_exposes_stereo_vu_and_active_carts(async_client):
    """GET /api/status must expose vu_left, vu_right, clip_detected, momentary_lufs, active_carts."""
    res = await async_client.get("/api/status")
    assert res.status_code == 200
    data = res.json()
    for field in ("vu_left", "vu_right", "clip_detected", "momentary_lufs", "active_carts"):
        assert field in data
