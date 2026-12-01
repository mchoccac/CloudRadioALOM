"""
UAT test verifying that generate_teaser() creates the teasers directory
automatically when it does not exist yet.
"""

import math
import struct
import tempfile
import threading
import wave
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from sqlalchemy import delete

from app.config import settings
from app.database import get_session_sync
from app.models.models import MusicTrack, TeaserDB
from app.services.teaser_generator import generate_teaser


def _write_sine_wav(path: Path, duration_sec: float = 4.0, freq: float = 440.0):
    rate = 44100
    n_samples = int(rate * duration_sec)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        frames = bytearray()
        for i in range(n_samples):
            val = int(12000 * math.sin(2.0 * math.pi * freq * i / rate))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))


class _DummyEngine:
    def __init__(self):
        self._lock = threading.Lock()
        self._queue = []
        self._current_index = 0
        self.inserted = []

    def get_queue(self):
        return []

    def insert_track(self, filename: str, position: str = "queue_after_current", run_immediately: bool = False):
        self.inserted.append(filename)

    def save_local_queue(self):
        pass

    def _broadcast_status(self):
        pass


async def test_generate_teaser_creates_missing_teasers_dir():
    sf = get_session_sync()
    track_id = None
    teaser_filepath = None

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        wav_path = tmp_path / "sample_hook.wav"
        _write_sine_wav(wav_path, duration_sec=4.0)

        async with sf() as db:
            track = MusicTrack(
                station_id=1,
                filepath=str(wav_path),
                filename="sample_hook.wav",
                file_extension=".wav",
                artist="Teaser Test Artist",
                title="Teaser Test Track",
                duration=4.0,
                hook_in=0.5,
                hook_out=2.5,
            )
            db.add(track)
            await db.commit()
            await db.refresh(track)
            track_id = track.id

        dummy_engine = _DummyEngine()
        dummy_redis = MagicMock()
        dummy_redis.get = AsyncMock(return_value=None)
        dummy_redis.lrange = AsyncMock(return_value=[])

        try:
            with (
                patch.object(settings, "audio_dir", str(tmp_path)),
                patch("app.engine.radio_engine.get_engine", return_value=dummy_engine),
                patch("app.services.teaser_generator.get_redis", return_value=dummy_redis),
            ):
                teasers_dir = tmp_path / "teasers"
                assert not teasers_dir.exists()

                result = await generate_teaser()

                assert result["status"] == "ok", f"Unexpected result: {result}"
                assert teasers_dir.is_dir()
                assert len(dummy_engine.inserted) == 1
                teaser_filepath = dummy_engine.inserted[0]
                assert Path(teaser_filepath).is_file()
        finally:
            async with sf() as db:
                if track_id:
                    await db.execute(delete(MusicTrack).where(MusicTrack.id == track_id))
                if teaser_filepath:
                    await db.execute(delete(TeaserDB).where(TeaserDB.filename == teaser_filepath))
                await db.commit()
