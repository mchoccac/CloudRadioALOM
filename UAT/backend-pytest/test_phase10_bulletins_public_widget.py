"""
Phase 4 (Broadcast Pro Parity) Tests — Text RSS -> TTS Bulletins & Public Embed Widget / Song Requests.
"""

from datetime import datetime
import pytest

from app.services.rss_fetcher import parse_text_headlines_from_xml, fetch_text_headlines


def test_parse_text_headlines_rss_and_atom():
    """parse_text_headlines_from_xml must parse RSS 2.0 and Atom text feeds without enclosures."""
    rss_xml = """<?xml version="1.0"?>
    <rss version="2.0"><channel><title>News</title>
      <item><title><b>Breaking</b> News One</title></item>
      <item><title>Weather Update Two</title></item>
    </channel></rss>"""
    assert parse_text_headlines_from_xml(rss_xml, max_items=3) == [
        "Breaking News One",
        "Weather Update Two",
    ]

    atom_xml = """<?xml version="1.0"?>
    <feed xmlns="http://www.w3.org/2005/Atom"><title>Atom</title>
      <entry><title>Atom Headline 1</title></entry>
    </feed>"""
    assert parse_text_headlines_from_xml(atom_xml, max_items=3) == ["Atom Headline 1"]


@pytest.mark.asyncio
async def test_fetch_text_headlines_blocks_ssrf():
    """fetch_text_headlines must reject private/loopback URLs via SSRF validation."""
    with pytest.raises(Exception):
        await fetch_text_headlines("http://127.0.0.1:8000/secret.xml")


@pytest.mark.asyncio
async def test_public_catalog_now_playing_and_request_anti_repeat(async_client, admin_headers):
    """Test /api/public/catalog, /api/public/now-playing stream_urls, 409 anti-repeat, and Redis enqueue on approve."""
    from pathlib import Path
    import wave
    import numpy as np
    from app.config import settings
    from app.database import get_session_sync
    from app.models.models import MusicTrack, PlaybackLog

    audio_dir = Path(settings.audio_dir)
    audio_dir.mkdir(parents=True, exist_ok=True)
    fresh_path = audio_dir / "embed_unique.wav"
    with wave.open(str(fresh_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(44100)
        wf.writeframes(np.zeros(4410 * 2, dtype=np.int16).tobytes())

    sf = get_session_sync()
    async with sf() as session:
        t_recent = MusicTrack(
            filepath="/audio/recent.mp3",
            filename="recent.mp3",
            file_extension=".mp3",
            artist="Recent Artist",
            title="Recent Hit",
            genre="Pop",
            category="A",
        )
        t_ok = MusicTrack(
            filepath=str(fresh_path),
            filename="embed_unique.wav",
            file_extension=".wav",
            artist="Embed Unique Artist",
            title="Embed Unique Song",
            genre="Pop",
            category="A",
            duration=180.0,
        )
        session.add_all([t_recent, t_ok])
        await session.flush()

        session.add(
            PlaybackLog(
                track_id=t_recent.id,
                filename=t_recent.filepath,
                artist="Recent Artist",
                title="Recent Hit",
                file_type="Music",
                played_at=datetime.utcnow(),
            )
        )
        await session.commit()
        fresh_id = t_ok.id

    # 1. Public now-playing includes stream_urls
    np_res = await async_client.get("/api/public/now-playing")
    assert np_res.status_code == 200
    assert "stream_urls" in np_res.json()

    # 2. Public catalog search works without auth and never leaks filepath
    cat_res = await async_client.get("/api/public/catalog?q=Embed%20Unique")
    assert cat_res.status_code == 200
    cat_data = cat_res.json()
    assert cat_data["total"] >= 1
    assert any(tr["id"] == fresh_id for tr in cat_data["tracks"])
    assert "filepath" not in cat_data["tracks"][0]

    # 3. Song request violating Auto-DJ anti-repetition returns 409 Conflict
    dup_req = await async_client.post(
        "/api/requests",
        json={"artist": "Recent Artist", "title": "Recent Hit", "requester_name": "Listener"},
    )
    assert dup_req.status_code == 409

    # 4. Valid request + DJ approval enqueues into Redis
    ok_req = await async_client.post(
        "/api/requests",
        json={"track_id": fresh_id, "artist": "Embed Unique Artist", "title": "Embed Unique Song", "requester_name": "Ana"},
    )
    assert ok_req.status_code == 201
    req_id = ok_req.json()["id"]

    app_res = await async_client.post(f"/api/requests/{req_id}/approve", headers=admin_headers)
    assert app_res.status_code == 200
    assert app_res.json()["status"] == "approved"
    assert app_res.json()["enqueued"] is True
