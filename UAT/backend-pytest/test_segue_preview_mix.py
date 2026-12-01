"""
UAT tests for POST /api/voicetrack/segue/preview (3-track mix-minus WAV render).
"""

import math
import struct
import tempfile
import uuid
import wave
from pathlib import Path
from unittest.mock import AsyncMock, patch

from httpx import AsyncClient
from sqlalchemy import delete

from app.api.voicetrack import VOICETRACK_DIR
from app.database import get_session_sync
from app.models.models import VoiceTrackDB


def _write_sine_wav(path: Path, duration_sec: float = 4.0, freq: float = 440.0):
    rate = 44100
    n_samples = int(rate * duration_sec)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        frames = bytearray()
        for i in range(n_samples):
            val = int(10000 * math.sin(2.0 * math.pi * freq * i / rate))
            frames.extend(struct.pack("<hh", val, val))
        wf.writeframes(bytes(frames))


class TestSeguePreviewMix:
    async def test_preview_mix_returns_valid_wav_and_404_when_missing(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        sf = get_session_sync()
        vt_id = str(uuid.uuid4())
        vt_filename = f"vt_preview_{vt_id[:8]}.wav"
        vt_path = VOICETRACK_DIR / vt_filename

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            prev_wav = tmp_path / "outgoing.wav"
            curr_wav = tmp_path / "incoming.wav"
            _write_sine_wav(prev_wav, duration_sec=4.0, freq=330.0)
            _write_sine_wav(curr_wav, duration_sec=4.0, freq=550.0)
            _write_sine_wav(vt_path, duration_sec=2.0, freq=880.0)

            async with sf() as db:
                db.add(
                    VoiceTrackDB(
                        id=vt_id,
                        filename=vt_filename,
                        duration=2.0,
                        intro_overlap=1.0,
                        outro_overlap=1.0,
                    )
                )
                await db.commit()

            try:
                fake_segue_data = {
                    "queue_index": 1,
                    "prev_track": {"filename": str(prev_wav)},
                    "current_track": {"filename": str(curr_wav), "voice_track_id": vt_id},
                    "segue": {"vt_id": vt_id, "offset_ms": 0, "duck_level": 0.2, "fade_in_ms": 300, "fade_out_ms": 300},
                }

                with patch("app.services.redis_queue.get_queue_segue", new=AsyncMock(return_value=fake_segue_data)):
                    res_wf = await async_client.get(
                        "/api/voicetrack/segue/1/waveforms",
                        headers=admin_headers,
                    )
                    assert res_wf.status_code == 200
                    wf_data = res_wf.json()
                    assert len(wf_data["prev_peaks"]) > 0
                    assert len(wf_data["vt_peaks"]) > 0
                    assert len(wf_data["curr_peaks"]) > 0
                    assert all(0.0 <= p <= 1.0 for p in wf_data["curr_peaks"])

                    res = await async_client.post(
                        "/api/voicetrack/segue/preview",
                        json={
                            "queue_index": 1,
                            "vt_id": vt_id,
                            "offset_ms": 200,
                            "duck_level": 0.25,
                            "fade_in_ms": 400,
                            "fade_out_ms": 500,
                            "overlap_ms": 1500,
                        },
                        headers=admin_headers,
                    )
                    assert res.status_code == 200
                    assert res.headers["content-type"].startswith("audio/wav")
                    assert res.content[:4] == b"RIFF"
                    assert res.content[8:12] == b"WAVE"
                    assert len(res.content) > 44

                with patch("app.services.redis_queue.get_queue_segue", new=AsyncMock(return_value=None)):
                    res_404 = await async_client.post(
                        "/api/voicetrack/segue/preview",
                        json={"queue_index": 999},
                        headers=admin_headers,
                    )
                    assert res_404.status_code == 404
            finally:
                if vt_path.exists():
                    vt_path.unlink()
                async with sf() as db:
                    await db.execute(delete(VoiceTrackDB).where(VoiceTrackDB.id == vt_id))
                    await db.commit()
