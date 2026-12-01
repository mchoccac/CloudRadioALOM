"""
Phase 2 (Broadcast Pro Parity) Tests — Auto Intro, Smooth Scheduler Overlay, and Mic Bed.
"""

import wave
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

from app.config import settings
from app.engine.radio_engine import RadioEngine, SAMPLE_RATE, CHANNELS


def _write_test_wav(path: Path, duration_sec: float = 0.5):
    path.parent.mkdir(parents=True, exist_ok=True)
    frames = np.zeros(int(SAMPLE_RATE * duration_sec) * CHANNELS, dtype=np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(frames.tobytes())


def test_auto_intro_delay_calculation():
    """compute_auto_intro_delay_ms must align sweeper end with intro_ms and skip if too long."""
    # 8s intro, 3s sweeper, 200ms margin -> trigger at 4800ms
    assert RadioEngine.compute_auto_intro_delay_ms(8000, 3000, 200) == 4800
    # Exact fit -> 0ms delay
    assert RadioEngine.compute_auto_intro_delay_ms(3000, 3000, 200) == 0
    # Sweeper longer than intro -> None (do not cut or delay song)
    assert RadioEngine.compute_auto_intro_delay_ms(2000, 3500, 200) is None
    # No intro -> None
    assert RadioEngine.compute_auto_intro_delay_ms(0, 2000, 200) is None


def test_mic_bed_loop_fade_out_and_path_safety(tmp_path, monkeypatch):
    """Mic bed must reject path traversal, start on mic_on, and fade out smoothly on mic_off."""
    monkeypatch.setattr(settings, "audio_dir", str(tmp_path))
    bed_file = tmp_path / "beds" / "soft_bed.wav"
    _write_test_wav(bed_file, duration_sec=0.3)

    engine = RadioEngine()
    assert engine._resolve_safe_bed_path("../../etc/passwd") is None
    assert engine._resolve_safe_bed_path("beds/soft_bed.wav") == bed_file.resolve()

    engine.update_mic_settings({
        "ducking_level": 0.25,
        "mic_amplifier": 1.0,
        "bed_enabled": True,
        "bed_filename": "beds/soft_bed.wav",
        "bed_volume": 0.4,
        "bed_fade_out_ms": 200,
    })

    engine.mic_on()
    assert engine.is_mic_active() is True
    assert engine._mic_bed_player is not None

    mixed = np.zeros(1024 * CHANNELS, dtype=np.float32)
    out = engine._mix_mic_bed(mixed)
    assert out.shape == mixed.shape

    engine.mic_off()
    assert engine.is_mic_active() is False
    assert engine._mic_bed_fading_out is True

    # Run enough mix steps to complete fade-out and stop player cleanly
    for _ in range(25):
        if engine._mic_bed_player is None:
            break
        engine._mix_mic_bed(np.zeros(1024 * CHANNELS, dtype=np.float32))
    assert engine._mic_bed_player is None
    engine.cleanup()


@pytest.mark.asyncio
async def test_scheduler_overlay_passes_smooth_fade():
    """Scheduler overlay execution must pass fade_duration_ms=300 and safe duck_volume."""
    from app.scheduler.scheduler import RadioScheduler, ScheduledEvent

    sched = RadioScheduler()
    mock_engine = MagicMock()

    ev = ScheduledEvent(
        id="ov1",
        name="Overlay Test",
        action="play",
        filename="/audio/id.mp3",
        hour=12,
        minute=0,
        overlay=True,
        playlist_volume=None,
        pause_playlist=False,
    )
    await sched._execute_event(ev, mock_engine)
    mock_engine.play_cart.assert_called_once_with(
        "/audio/id.mp3",
        duck_volume=0.25,
        pause_playlist=False,
        fade_duration_ms=300,
    )


@pytest.mark.asyncio
async def test_mic_bed_and_auto_intro_endpoints_and_rbac(async_client, admin_headers, normal_user_headers):
    """Test GET/PUT /api/settings/mic (bed fields), /api/settings/auto-intro, path traversal, and RBAC."""
    # RBAC checks
    r_mic = await async_client.put(
        "/api/settings/mic",
        json={"ducking_level": 0.2, "mic_amplifier": 1.0, "push_to_talk": False, "bed_enabled": True},
        headers=normal_user_headers,
    )
    assert r_mic.status_code == 403

    r_ai = await async_client.put(
        "/api/settings/auto-intro",
        json={"enabled": True, "sweeper_category": "Jingle", "duck_volume": 0.3, "min_intro_ms": 3000, "safety_margin_ms": 200},
        headers=normal_user_headers,
    )
    assert r_ai.status_code == 403

    # Path traversal rejection on bed_filename
    bad_bed = await async_client.put(
        "/api/settings/mic",
        json={
            "ducking_level": 0.2,
            "mic_amplifier": 1.0,
            "push_to_talk": False,
            "bed_enabled": True,
            "bed_filename": "../../etc/passwd",
            "bed_volume": 0.3,
            "bed_fade_out_ms": 500,
        },
        headers=admin_headers,
    )
    assert bad_bed.status_code == 400

    # Valid mic bed save
    ok_bed = await async_client.put(
        "/api/settings/mic",
        json={
            "ducking_level": 0.2,
            "mic_amplifier": 1.0,
            "push_to_talk": False,
            "bed_enabled": True,
            "bed_filename": "beds/loop.mp3",
            "bed_volume": 0.3,
            "bed_fade_out_ms": 600,
        },
        headers=admin_headers,
    )
    assert ok_bed.status_code == 200
    assert ok_bed.json()["bed_enabled"] is True
    assert ok_bed.json()["bed_filename"] == "beds/loop.mp3"

    # Valid auto-intro save & readback
    ok_ai = await async_client.put(
        "/api/settings/auto-intro",
        json={"enabled": True, "sweeper_category": "Station ID", "duck_volume": 0.4, "min_intro_ms": 4000, "safety_margin_ms": 150},
        headers=admin_headers,
    )
    assert ok_ai.status_code == 200
    assert ok_ai.json()["enabled"] is True

    get_ai = await async_client.get("/api/settings/auto-intro", headers=admin_headers)
    assert get_ai.status_code == 200
    assert get_ai.json()["sweeper_category"] == "Station ID"
    assert get_ai.json()["min_intro_ms"] == 4000
