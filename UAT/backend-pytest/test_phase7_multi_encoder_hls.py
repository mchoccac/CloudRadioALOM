"""
Phase 1 (Broadcast Pro Parity) Tests — Multi-Encoder Streaming & HLS Output.
"""

import numpy as np
import pytest

from app.services.encoder_manager import MultiEncoderManager
from app.services.hls_streamer import HLSStreamer, SAMPLE_RATE, CHANNELS


def test_multi_encoder_fanout_and_lifecycle():
    """MultiEncoderManager sync, status reporting, and non-blocking fan-out."""
    mgr = MultiEncoderManager()
    mgr.sync_encoder("e1", {
        "name": "MP3 128",
        "protocol": "icecast2",
        "host": "127.0.0.1",
        "port": 18000,
        "mount": "/mp3",
        "codec": "mp3",
        "bitrate": 128,
        "enabled": False,
    })
    mgr.sync_encoder("e2", {
        "name": "AAC 64",
        "protocol": "icecast2",
        "host": "127.0.0.1",
        "port": 18000,
        "mount": "/aac",
        "codec": "aac",
        "bitrate": 64,
        "enabled": False,
    })

    statuses = mgr.get_all_statuses()
    assert "e1" in statuses and "e2" in statuses
    assert statuses["e1"]["name"] == "MP3 128"
    assert statuses["e2"]["enabled"] is False

    # Fan-out must be non-blocking even when no clients are running
    chunk = np.zeros(1024 * CHANNELS, dtype=np.int16)
    mgr.push_audio_chunk(chunk)

    mgr.remove_encoder("e1")
    assert "e1" not in mgr.get_all_statuses()
    mgr.stop_all()


def test_hls_streamer_cpu_guard_atomic_playlist_and_cleanup(tmp_path):
    """HLSStreamer must consume zero queue work when disabled, rotate segments, and clean up on stop."""
    hls = HLSStreamer(output_dir=str(tmp_path / "hls"))

    # 1. Disabled safeguard: push_audio_chunk must not enqueue anything
    chunk = np.zeros(1024 * CHANNELS, dtype=np.int16)
    hls.push_audio_chunk(chunk)
    assert hls._queue.empty()
    assert hls.is_active() is False

    # 2. Direct segment encoding & sliding window cleanup
    hls.enabled = True
    hls.segment_duration = 1
    hls.playlist_size = 3
    hls.output_dir.mkdir(parents=True, exist_ok=True)

    one_sec = np.zeros(SAMPLE_RATE * CHANNELS, dtype=np.int16)
    for _ in range(5):
        res = hls._encode_segment([one_sec])
        assert res is not None

    playlist_file = hls.output_dir / "index.m3u8"
    assert playlist_file.exists()
    content = playlist_file.read_text(encoding="utf-8")
    assert "#EXTM3U" in content
    assert "#EXT-X-MEDIA-SEQUENCE:2" in content

    ts_files = sorted(p.name for p in hls.output_dir.glob("*.ts"))
    assert len(ts_files) == 3
    assert ts_files == ["seg_000002.ts", "seg_000003.ts", "seg_000004.ts"]

    # 3. Stop must clean up all .ts and .m3u8 files (no orphans)
    hls.stop()
    assert list(hls.output_dir.glob("*.ts")) == []
    assert not playlist_file.exists()


@pytest.mark.asyncio
async def test_encoders_update_toggle_and_hls_endpoints(async_client, admin_headers, normal_user_headers, tmp_path):
    """Test PUT/toggle encoders, HLS settings, public HLS serving, Path Traversal, and RBAC."""
    # 1. RBAC: normal user cannot create encoder or update HLS settings
    forbidden_enc = await async_client.post(
        "/api/encoders",
        json={"name": "Blocked", "host": "icecast", "port": 8000, "mount": "/blocked"},
        headers=normal_user_headers,
    )
    assert forbidden_enc.status_code == 403

    forbidden_hls = await async_client.put(
        "/api/settings/hls",
        json={"hls_enabled": True, "hls_bitrate": 128, "hls_segment_duration": 2},
        headers=normal_user_headers,
    )
    assert forbidden_hls.status_code == 403

    # 2. Create, update, toggle, and delete encoder
    c_res = await async_client.post(
        "/api/encoders",
        json={"name": "Primary", "protocol": "icecast2", "host": "127.0.0.1", "port": 18000, "mount": "/p1", "codec": "mp3", "bitrate": 128, "enabled": False},
        headers=admin_headers,
    )
    assert c_res.status_code == 201
    enc_id = c_res.json()["id"]

    u_res = await async_client.put(
        f"/api/encoders/{enc_id}",
        json={"name": "Primary Updated", "protocol": "icecast2", "host": "127.0.0.1", "port": 18000, "mount": "/p2", "codec": "aac", "bitrate": 96, "enabled": False},
        headers=admin_headers,
    )
    assert u_res.status_code == 200
    assert u_res.json()["name"] == "Primary Updated"
    assert u_res.json()["codec"] == "aac"

    t_res = await async_client.post(f"/api/encoders/{enc_id}/toggle", headers=admin_headers)
    assert t_res.status_code == 200
    assert t_res.json()["enabled"] is True

    # Toggle back off so no background socket loop lingers
    t_res2 = await async_client.post(f"/api/encoders/{enc_id}/toggle", headers=admin_headers)
    assert t_res2.status_code == 200
    assert t_res2.json()["enabled"] is False

    d_res = await async_client.delete(f"/api/encoders/{enc_id}", headers=admin_headers)
    assert d_res.status_code == 200

    # 3. HLS settings & public serving + Path Traversal check
    from app.services.hls_streamer import get_hls_streamer
    hls = get_hls_streamer()
    hls.output_dir = tmp_path / "api_hls"

    # Disabled initially -> 404 on playlist
    m3u8_off = await async_client.get("/api/stream/hls/index.m3u8")
    assert m3u8_off.status_code == 404

    # Enable HLS via API
    hls_on = await async_client.put(
        "/api/settings/hls",
        json={"hls_enabled": True, "hls_bitrate": 128, "hls_segment_duration": 2},
        headers=admin_headers,
    )
    assert hls_on.status_code == 200
    assert hls_on.json()["hls_enabled"] is True

    # Generate a segment to verify public serving
    one_sec = np.zeros(SAMPLE_RATE * CHANNELS, dtype=np.int16)
    seg_name, _ = hls._encode_segment([one_sec])

    m3u8_on = await async_client.get("/api/stream/hls/index.m3u8")
    assert m3u8_on.status_code == 200
    assert "#EXTM3U" in m3u8_on.text
    assert seg_name in m3u8_on.text

    seg_res = await async_client.get(f"/api/stream/hls/{seg_name}")
    assert seg_res.status_code == 200
    assert len(seg_res.content) > 0

    # Path traversal / invalid segment name must be rejected with 400
    bad_seg = await async_client.get("/api/stream/hls/..%2F..%2Fetc%2Fpasswd")
    assert bad_seg.status_code in (400, 404)
    bad_seg2 = await async_client.get("/api/stream/hls/evil.txt")
    assert bad_seg2.status_code == 400

    # Disable HLS cleanly
    hls_off = await async_client.put(
        "/api/settings/hls",
        json={"hls_enabled": False, "hls_bitrate": 128, "hls_segment_duration": 2},
        headers=admin_headers,
    )
    assert hls_off.status_code == 200
    assert hls_off.json()["hls_enabled"] is False
