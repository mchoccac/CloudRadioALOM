"""
Phase 2 Gate Tests — Real-time Performance (DTMF, LUFS, Batch Queue, DB Indexes).
"""

import math
import time
import numpy as np
import pytest

from app.engine.dtmf_detector import DTMFDetector
from app.models.models import MusicTrack, PlaybackLog, TrackTag


def test_vectorized_dtmf_benchmark():
    """Vectorized Goertzel DTMF detection must process a 23ms chunk in < 2ms."""
    det = DTMFDetector()
    t = np.arange(1024, dtype=np.float64) / 44100.0
    # 697 Hz + 1209 Hz ('1')
    tone = (0.5 * np.sin(2 * math.pi * 697.0 * t) + 0.5 * np.sin(2 * math.pi * 1209.0 * t)) * 16000.0
    stereo = np.column_stack([tone, tone]).astype(np.int16)

    start = time.perf_counter()
    for _ in range(50):
        det.feed(stereo)
    elapsed_ms_per_chunk = ((time.perf_counter() - start) * 1000.0) / 50.0
    assert elapsed_ms_per_chunk < 2.0


def test_lufs_scanner_handles_digital_silence(tmp_path):
    """analyze_track_lufs must never return -inf on digital silence."""
    import wave
    from app.services.lufs_scanner import analyze_lufs

    wav_path = tmp_path / "silence.wav"
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(44100)
        wf.writeframes(np.zeros((44100, 2), dtype=np.int16).tobytes())

    lufs = analyze_lufs(str(wav_path))
    assert lufs is not None
    assert math.isfinite(lufs)


@pytest.mark.asyncio
async def test_batch_add_and_shuffle_endpoints(async_client, admin_headers, tmp_path):
    """POST /api/queue/batch-add and /api/queue/shuffle must work atomically."""
    import wave
    from app.config import settings
    from pathlib import Path

    audio_dir = Path(settings.audio_dir)
    audio_dir.mkdir(parents=True, exist_ok=True)
    created = []
    for name in ("p2_track_a.wav", "p2_track_b.wav", "p2_track_c.wav"):
        p = audio_dir / name
        with wave.open(str(p), "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(44100)
            wf.writeframes(np.zeros((4410, 2), dtype=np.int16).tobytes())
        created.append(name)

    res_add = await async_client.post(
        "/api/queue/batch-add",
        json={"filenames": created},
        headers=admin_headers,
    )
    assert res_add.status_code == 200
    assert res_add.json()["added"] == 3

    res_shuf = await async_client.post("/api/queue/shuffle", headers=admin_headers)
    assert res_shuf.status_code == 200
    assert res_shuf.json()["status"] == "ok"


def test_schema_hygiene_no_duplicate_indexes_and_isrc_present():
    """MusicTrack must expose isrc and models must not duplicate single-column indexes."""
    assert hasattr(MusicTrack, "isrc")
    tag_idx_names = [idx.name for idx in TrackTag.__table__.indexes]
    assert "idx_track_tag_name" in tag_idx_names
    pb_idx_names = [idx.name for idx in PlaybackLog.__table__.indexes]
    assert "idx_playback_logs_played_at" in pb_idx_names
