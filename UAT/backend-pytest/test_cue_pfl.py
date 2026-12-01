"""
Tests de Cue Points, Auto-Trim de Silencio y PFL (Fase 1).
"""

import wave
import struct
import math
from pathlib import Path
from httpx import AsyncClient

from app.database import get_session_sync
from app.models.models import MusicTrack


def _create_wav_with_silence(path: Path) -> None:
    """Create a 1.5s WAV: 0.5s silence + 0.5s 440Hz tone + 0.5s silence."""
    sr = 44100
    samples = []
    # 0.5s silence
    samples.extend([0] * (sr // 2))
    # 0.5s 440Hz tone
    for i in range(sr // 2):
        samples.append(int(16000 * math.sin(2.0 * math.pi * 440.0 * i / sr)))
    # 0.5s silence
    samples.extend([0] * (sr // 2))

    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(struct.pack("<" + "h" * len(samples), *samples))


class TestCuePointsAndPFL:
    async def test_cue_points_update_and_auto_trim_and_pfl(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        import os
        audio_dir = Path(os.environ["AUDIO_DIR"])
        wav_path = audio_dir / "test_autotrim_cue.wav"
        _create_wav_with_silence(wav_path)

        # Insert track directly in test DB
        async with get_session_sync()() as session:
            track = MusicTrack(
                filepath=str(wav_path),
                filename=wav_path.name,
                file_extension=".wav",
                file_size=wav_path.stat().st_size,
                artist="UAT Artist",
                title="UAT AutoTrim Track",
                duration=1.5,
            )
            session.add(track)
            await session.commit()
            track_id = track.id

        try:
            # 1. Auto-trim should detect leading/trailing silence
            trim_res = await async_client.post(
                f"/api/library/tracks/{track_id}/auto-trim",
                headers=admin_headers,
            )
            assert trim_res.status_code == 200, trim_res.text
            trimmed = trim_res.json()
            assert trimmed["silence_trimmed"] is True
            assert 400 <= trimmed["cue_in_ms"] <= 600
            assert 900 <= trimmed["cue_out_ms"] <= 1100

            # 2. Manual update of cue_in_ms, intro_ms, mix_out_ms, cue_out_ms
            put_res = await async_client.put(
                f"/api/library/tracks/{track_id}",
                headers=admin_headers,
                json={
                    "cue_in_ms": 250,
                    "intro_ms": 400,
                    "mix_out_ms": 1100,
                    "cue_out_ms": 1300,
                },
            )
            assert put_res.status_code == 200, put_res.text
            updated = put_res.json()
            assert updated["cue_in_ms"] == 250
            assert updated["intro_ms"] == 400
            assert updated["mix_out_ms"] == 1100
            assert updated["cue_out_ms"] == 1300

            # 3. PFL requires auth (401 without token) and streams audio with token
            pfl_unauth = await async_client.get(f"/api/library/tracks/{track_id}/pfl")
            assert pfl_unauth.status_code == 401

            pfl_ok = await async_client.get(
                f"/api/library/tracks/{track_id}/pfl",
                headers=admin_headers,
            )
            assert pfl_ok.status_code == 200
            assert len(pfl_ok.content) > 1000
        finally:
            await async_client.delete(f"/api/library/tracks/{track_id}", headers=admin_headers)
            if wav_path.exists():
                wav_path.unlink()
