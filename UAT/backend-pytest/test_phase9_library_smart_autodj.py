"""
Phase 3 (Broadcast Pro Parity) Tests — BPM Detection, Rotation Tiers, Smart Playlists & Duplicates.
"""

from types import SimpleNamespace
import numpy as np
import pytest

from app.services.bpm_detector import estimate_bpm_from_samples
from app.services.playlist_generator import compute_effective_weight
from app.services.library_scanner import compute_file_hash


def test_bpm_estimator_on_synthetic_120bpm_pulse():
    """estimate_bpm_from_samples must detect ~120 BPM on a synthetic 2 Hz beat pulse."""
    sr = 44100
    duration = 10
    samples = np.zeros(sr * duration, dtype=np.float32)
    # 120 BPM = 2 beats/sec -> impulse every 22050 samples
    for beat_idx in range(0, len(samples) - 2000, sr // 2):
        samples[beat_idx : beat_idx + 1500] = 0.8 * np.sin(
            2 * np.pi * 100 * np.arange(1500) / sr
        )
    bpm = estimate_bpm_from_samples(samples, sample_rate=sr)
    assert 115.0 <= bpm <= 125.0


def test_rotation_tier_effective_weight():
    """Power tier must have higher effective weight than Recurrent, Standard, and Gold."""
    p = SimpleNamespace(weight=100, rotation_tier="power")
    r = SimpleNamespace(weight=100, rotation_tier="recurrent")
    s = SimpleNamespace(weight=100, rotation_tier="standard")
    g = SimpleNamespace(weight=100, rotation_tier="gold")

    assert compute_effective_weight(p) > compute_effective_weight(r)
    assert compute_effective_weight(r) > compute_effective_weight(s)
    assert compute_effective_weight(s) > compute_effective_weight(g)


def test_compute_file_hash(tmp_path):
    """compute_file_hash must return identical SHA-256 for identical bytes."""
    f1 = tmp_path / "a.mp3"
    f2 = tmp_path / "b.mp3"
    f1.write_bytes(b"identical-audio-payload")
    f2.write_bytes(b"identical-audio-payload")
    assert compute_file_hash(str(f1)) == compute_file_hash(str(f2))


@pytest.mark.asyncio
async def test_smart_playlists_duplicates_and_bpm_endpoints(
    async_client, admin_headers, normal_user_headers
):
    """Test Smart Playlists CRUD/evaluate, Duplicates API, BPM scan status, and RBAC."""
    from app.database import get_session_sync
    from app.models.models import MusicTrack

    # Seed tracks in test DB
    sf = get_session_sync()
    async with sf() as session:
        t1 = MusicTrack(
            filepath="/audio/dup1.mp3",
            filename="dup1.mp3",
            file_extension=".mp3",
            artist="Café Tacvba",
            title="Ingrata",
            genre="Rock",
            category="A",
            bpm=128.0,
            rating=5,
            rotation_tier="power",
            file_hash="abc123hash",
        )
        t2 = MusicTrack(
            filepath="/audio/dup2.mp3",
            filename="dup2.mp3",
            file_extension=".mp3",
            artist="Cafe Tacvba",
            title="Ingrata!",
            genre="Rock",
            category="A",
            bpm=128.0,
            rating=4,
            rotation_tier="gold",
            file_hash="abc123hash",
        )
        t3 = MusicTrack(
            filepath="/audio/chill.mp3",
            filename="chill.mp3",
            file_extension=".mp3",
            artist="Chill Artist",
            title="Slow Wave",
            genre="Ambient",
            category="B",
            bpm=85.0,
            rating=3,
            rotation_tier="recurrent",
            file_hash="otherhash",
        )
        session.add_all([t1, t2, t3])
        await session.commit()

    # 1. RBAC: normal user cannot query duplicates or create smart playlist
    assert (await async_client.get("/api/library/duplicates", headers=normal_user_headers)).status_code == 403
    assert (
        await async_client.post(
            "/api/playlists/smart",
            json={"name": "Blocked", "rules": {}},
            headers=normal_user_headers,
        )
    ).status_code == 403

    # 2. Duplicates endpoint detects both exact hash and normalized artist+title
    dup_res = await async_client.get("/api/library/duplicates", headers=admin_headers)
    assert dup_res.status_code == 200
    dup_data = dup_res.json()
    assert dup_data["total_exact"] >= 1
    assert dup_data["total_similar"] >= 1

    # 3. Smart Playlist create + evaluate + load-to-queue
    sp_res = await async_client.post(
        "/api/playlists/smart",
        json={
            "name": "High Energy Rock",
            "description": "BPM >= 120",
            "rules": {
                "genres": ["Rock"],
                "bpm_min": 120,
                "bpm_max": 140,
                "rating_min": 4,
                "limit": 10,
            },
        },
        headers=admin_headers,
    )
    assert sp_res.status_code == 201
    sp_id = sp_res.json()["id"]
    assert sp_res.json()["is_smart"] is True

    eval_res = await async_client.get(f"/api/playlists/{sp_id}/evaluate", headers=admin_headers)
    assert eval_res.status_code == 200
    eval_data = eval_res.json()
    assert eval_data["total"] == 2
    assert all(t["genre"] == "Rock" for t in eval_data["tracks"])

    # 4. BPM scan status endpoint
    bpm_st = await async_client.get("/api/library/scan-bpm/status", headers=admin_headers)
    assert bpm_st.status_code == 200
    assert "is_scanning" in bpm_st.json()
