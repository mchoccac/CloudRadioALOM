"""
UAT tests for preserving Cue In / Intro / Mix Out / Cue Out across
RadioEngine TrackData serialization, PyAVPlayer seek alignment,
and live queue sync on PUT /api/library/tracks/{track_id}.
"""

import math
import struct
import tempfile
import uuid
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np
from httpx import AsyncClient
from sqlalchemy import delete

from app.database import get_session_sync
from app.engine.radio_engine import (
    PyAVPlayer,
    RadioEngine,
    TrackData,
    _track_from_dict,
    _track_to_dict,
)
from app.models.models import MusicTrack


def _write_two_tone_wav(path: Path):
    """0..2s = 220 Hz, 2..4s = 880 Hz stereo WAV."""
    rate = 44100
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        frames = bytearray()
        for i in range(rate * 4):
            freq = 220.0 if i < rate * 2 else 880.0
            val = int(12000 * math.sin(2.0 * math.pi * freq * i / rate))
            frames.extend(struct.pack("<hh", val, val))
        wf.writeframes(bytes(frames))


class TestCueInPlaybackAndSync:
    def test_track_dict_roundtrip_preserves_cue_points(self):
        original = TrackData(
            id="t-1",
            filename="/audio/test.mp3",
            artist="Artist",
            title="Title",
            duration=200.0,
            cue_in_ms=14000,
            intro_ms=25000,
            mix_out_ms=192000,
            cue_out_ms=196000,
        )
        as_dict = _track_to_dict(original)
        restored = _track_from_dict(as_dict)
        assert restored.cue_in_ms == 14000
        assert restored.intro_ms == 25000
        assert restored.mix_out_ms == 192000
        assert restored.cue_out_ms == 196000

    def test_pyav_player_seek_starts_from_cue_in_position(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            wav_path = Path(tmp_dir) / "two_tone.wav"
            _write_two_tone_wav(wav_path)

            player = PyAVPlayer(str(wav_path), volume=1.0, seek_position=2.5)
            player.start()
            try:
                assert player.is_running()
                chunk = player.read_chunk()
                assert chunk is not None
                # Remaining audio from 2.5s..4.0s is <= 1.5s; verify we don't read 4s of audio
                total_bytes = len(chunk)
                while True:
                    nxt = player.read_chunk()
                    if nxt is None:
                        break
                    total_bytes += len(nxt)
                decoded_sec = total_bytes / (44100 * 2 * 2)
                assert 1.0 <= decoded_sec <= 1.7
            finally:
                player.stop()

    async def test_put_track_syncs_cue_points_to_live_queue(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        sf = get_session_sync()
        token = uuid.uuid4().hex[:8]
        filepath = f"/audio/cue_sync_{token}.mp3"
        track_id = None

        async with sf() as db:
            tr = MusicTrack(
                station_id=1,
                filepath=filepath,
                filename=f"cue_sync_{token}.mp3",
                file_extension=".mp3",
                artist="Cue Artist",
                title="Cue Title",
                duration=180.0,
                cue_in_ms=0,
            )
            db.add(tr)
            await db.commit()
            await db.refresh(tr)
            track_id = tr.id

        engine = RadioEngine.__new__(RadioEngine)
        import threading
        engine._lock = threading.RLock()
        engine._queue = [TrackData(id=track_id, filename=filepath, cue_in_ms=0)]
        engine.save_local_queue = lambda: None

        try:
            with patch("app.engine.radio_engine.get_engine", return_value=engine):
                res = await async_client.put(
                    f"/api/library/tracks/{track_id}",
                    json={"cue_in_ms": 14000, "cue_out_ms": 175000},
                    headers=admin_headers,
                )
                assert res.status_code == 200
                assert res.json()["cue_in_ms"] == 14000
                assert engine._queue[0].cue_in_ms == 14000
                assert engine._queue[0].cue_out_ms == 175000
        finally:
            if track_id:
                async with sf() as db:
                    await db.execute(delete(MusicTrack).where(MusicTrack.id == track_id))
                    await db.commit()
