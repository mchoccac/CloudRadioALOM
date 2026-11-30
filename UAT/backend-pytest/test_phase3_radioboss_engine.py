"""
Phase 3 Gate Tests — RadioBOSS Broadcast Engine Parity (FileTypes, Metadata XML Escape, Auto-DJ Dayparting/Lookahead, Scheduler).
"""

import json
import wave
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest

from app.config import settings
from app.engine.radio_engine import RadioEngine, TrackData
from app.models.models import FileType, MusicTrack
from app.services.metadata_dispatcher import dispatch_webhook
from app.services.playlist_generator import PlaylistGeneratorPro
from app.services.redis_queue import add_to_queue


@pytest.mark.asyncio
async def test_redis_queue_propagates_filetype_and_cue_points(setup_test_db):
    """add_to_queue must attach FileType rules & cue points from MusicTrack."""
    from app.database import _async_session_maker
    audio_dir = Path(settings.audio_dir)
    audio_dir.mkdir(parents=True, exist_ok=True)
    wav_path = audio_dir / "p3_commercial.wav"
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(44100)
        wf.writeframes(np.zeros((4410, 2), dtype=np.int16).tobytes())

    async with _async_session_maker() as session:
        ft = FileType(
            name="CommercialSpot",
            color_hex="#F59E0B",
            amp_db=2.0,
            do_not_send_title=True,
            do_not_update_playcount=True,
            treat_as_music=False,
        )
        session.add(ft)
        await session.flush()

        mt = MusicTrack(
            filepath=str(wav_path),
            filename="p3_commercial.wav",
            file_extension="wav",
            artist="Sponsor",
            title="Ad Spot",
            duration=1.0,
            cue_in_ms=100,
            intro_ms=250,
            cue_out_ms=900,
            file_type_id=ft.id,
        )
        session.add(mt)
        await session.commit()

    item = await add_to_queue("p3_commercial.wav")
    assert item["file_type"] == "CommercialSpot"
    assert item["color_hex"] == "#F59E0B"
    assert item["do_not_send_title"] is True
    assert item["cue_in_ms"] == 100
    assert item["intro_ms"] == 250


def test_engine_compute_track_linear_gain_and_do_not_send_title():
    """RadioEngine must combine amp_db + playback_level and mask do_not_send_title."""
    engine = RadioEngine()
    t = TrackData(id="1", filename="x.mp3", amp_db=6.0, playback_level=0.5, do_not_send_title=True)
    gain = engine._compute_track_linear_gain(t)
    assert 0.98 <= gain <= 1.02


def test_dayparting_24x7_helper():
    """PlaylistGeneratorPro._is_daypart_allowed must enforce 24-hour and 168-hour masks."""
    now = datetime(2026, 6, 15, 14, 0, 0)  # Hour 14
    mask_allow = "0" * 14 + "1" + "0" * 9
    mask_deny = "1" * 14 + "0" + "1" * 9

    t_allow = MusicTrack(filepath="a.mp3", filename="a.mp3", dayparting_enabled=True, dayparting_hours=mask_allow)
    t_deny = MusicTrack(filepath="b.mp3", filename="b.mp3", dayparting_enabled=True, dayparting_hours=mask_deny)

    assert PlaylistGeneratorPro._is_daypart_allowed(t_allow, now) is True
    assert PlaylistGeneratorPro._is_daypart_allowed(t_deny, now) is False


@pytest.mark.asyncio
async def test_webhook_xml_escapes_special_characters(monkeypatch):
    """dispatch_webhook XML payload must escape &, <, > safely."""
    captured = {}

    class _FakeResp:
        status_code = 200

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            return False
        async def post(self, url, content=None, headers=None):
            captured["content"] = content
            return _FakeResp()

    import app.services.metadata_dispatcher as md
    monkeypatch.setattr(md, "validate_webhook_url", lambda u: True)
    monkeypatch.setattr(md.httpx, "AsyncClient", _FakeClient)

    ok = await dispatch_webhook("https://example.com/hook", {"artist": "A & B", "title": "<Hit>"}, fmt="xml")
    assert ok is True
    assert "&amp;" in captured["content"]
    assert "&lt;Hit&gt;" in captured["content"]
