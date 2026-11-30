"""
Phase 1 Gate Tests — Critical Stability, Thread-Safety, Audio Engine & Security Fixes.
"""

import time
import numpy as np
import pytest

from app.engine.dsp_processor import GapKillerEffect
from app.engine.dtmf_detector import DTMFDetector
from app.engine.radio_engine import RadioEngine
from app.models.schemas import PlaybackState
from app.services.metadata_dispatcher import validate_webhook_url


@pytest.mark.asyncio
async def test_api_status_not_shadowed(async_client):
    """GET /api/status must return TrackStatus fields (not health stub)."""
    res = await async_client.get("/api/status")
    assert res.status_code == 200
    data = res.json()
    assert "state" in data
    assert "queue" in data
    assert "vu_level" in data


@pytest.mark.asyncio
async def test_auto_dj_status_requires_auth(async_client, admin_headers):
    """GET /api/auto-dj/status must require authentication."""
    unauth = await async_client.get("/api/auto-dj/status")
    assert unauth.status_code == 401

    authed = await async_client.get("/api/auto-dj/status", headers=admin_headers)
    assert authed.status_code in (200, 503)


@pytest.mark.asyncio
async def test_change_password_uses_json_body(async_client, admin_headers):
    """POST /api/auth/change-password must accept JSON body, not query strings."""
    res = await async_client.post(
        "/api/auth/change-password?old_password=admin&new_password=newpass",
        headers=admin_headers,
    )
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_relay_url_blocks_ssrf(async_client, admin_headers):
    """PUT /api/settings/relay must reject file:// and internal/metadata IPs."""
    for bad_url in [
        "file:///etc/passwd",
        "http://127.0.0.1:8000/api/status",
        "http://169.254.169.254/latest/meta-data/",
        "http://localhost:6379/",
    ]:
        assert validate_webhook_url(bad_url) is False
        res = await async_client.put(
            "/api/settings/relay",
            json={"relay_url": bad_url, "relay_mode": "GLOBAL"},
            headers=admin_headers,
        )
        assert res.status_code == 400


@pytest.mark.asyncio
async def test_proof_of_performance_html_escapes_xss(async_client, admin_headers, monkeypatch):
    """HTML Proof of Performance must escape XSS payloads in client/title."""
    async def _fake_pop(*args, **kwargs):
        return [
            {
                "played_at": "2026-01-01T12:00:00Z",
                "client": "<script>alert('xss')</script>",
                "spot_title": "<img src=x onerror=alert(1)>",
                "duration_played": 30,
            }
        ]

    import app.api.ads as ads_api
    monkeypatch.setattr(ads_api, "generate_proof_of_performance", _fake_pop)

    res = await async_client.get(
        "/api/ads/reports/proof-of-performance?format=html",
        headers=admin_headers,
    )
    assert res.status_code == 200
    body = res.text
    assert "<script>" not in body
    assert "<img src=x" not in body
    assert "&lt;script&gt;" in body


def test_engine_pause_resume_position_math():
    """Paused wall-clock time must not advance track position on resume."""
    engine = RadioEngine()
    engine._state = PlaybackState.playing
    engine._duration = 120.0
    engine._cue_in_offset = 5.0
    engine._paused_accumulated = 0.0
    engine._play_start_time = time.monotonic() - 10.0

    pos_before = engine._get_position()
    assert 14.5 <= pos_before <= 16.0

    engine._play_start_time = time.monotonic() - 40.0
    engine._paused_accumulated = 30.0

    pos_after = engine._get_position()
    assert 14.5 <= pos_after <= 16.0


def test_gap_killer_only_trims_leading_silence():
    """GapKillerEffect must trim leading silence without zeroing mid-track quiet parts."""
    gk = GapKillerEffect()
    gk.enabled = True
    gk._params["start_trim_ms"] = 1000.0
    gk._params["threshold_db"] = -30.0

    quiet = np.full((1024, 2), 10, dtype=np.int16)
    loud = np.full((1024, 2), 10000, dtype=np.int16)

    out1 = gk.process(quiet)
    assert np.all(out1 == 0)

    out2 = gk.process(loud)
    assert np.array_equal(out2, loud)
    assert gk._leading_done is True

    # Quiet passage mid-track must NOT be zeroed after leading audio started
    out3 = gk.process(quiet)
    assert np.array_equal(out3, quiet)


def test_dtmf_allows_repeated_digits_after_silence():
    """DTMFDetector must reset _last_emitted_digit after inter-digit silence (e.g. *44#)."""
    det = DTMFDetector()
    det._last_emitted_digit = "4"
    det._silence_frames = det.inter_digit_gap_frames
    silence = np.zeros((1024, 2), dtype=np.int16)
    det.feed(silence)
    assert det._last_emitted_digit is None
