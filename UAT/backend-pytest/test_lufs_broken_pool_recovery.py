"""
Tests UAT para recuperación automática de LUFSScanner ante BrokenProcessPool
(crash nativo en un archivo corrupto / poison-pill).
"""

import math
import multiprocessing
import struct
import tempfile
import wave
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import delete, select

from app.database import get_session_sync
from app.models.models import MusicTrack
from app.services import lufs_scanner as lufs_mod
from app.services.lufs_scanner import LUFSScanner, _analyze_single_isolated


def _write_sine_wav(path: Path, duration_sec: float = 2.0, freq: float = 440.0):
    rate = 44100
    n_samples = int(rate * duration_sec)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        frames = bytearray()
        for i in range(n_samples):
            val = int(16000 * math.sin(2.0 * math.pi * freq * i / rate))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))


def _crashing_worker(filepath: str, result_queue):
    import os
    os._exit(139)  # Simulate SIGSEGV native crash


class _BrokenBatchExecutor:
    def __init__(self, *args, **kwargs):
        pass

    def map(self, *args, **kwargs):
        raise BrokenProcessPool("Simulated native worker crash")

    def shutdown(self, *args, **kwargs):
        pass


class TestLufsBrokenPoolRecovery:
    def test_analyze_single_isolated_survives_native_crash(self):
        with patch.object(lufs_mod, "_isolated_worker_entry", _crashing_worker):
            res = _analyze_single_isolated("/tmp/poison.mp3", timeout_sec=5)
            assert res is None

    async def test_recovers_from_broken_process_pool_with_real_audio(self):
        sf = get_session_sync()
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            wav1 = tmp_path / "valid_1.wav"
            wav2 = tmp_path / "valid_2.wav"
            poison = tmp_path / "poison_corrupt.mp3"
            _write_sine_wav(wav1)
            _write_sine_wav(wav2)
            poison.write_bytes(b"not-valid-audio-data" * 20)

            tracks = [
                MusicTrack(
                    filepath=str(wav1),
                    filename="valid_1.wav",
                    file_extension=".wav",
                    artist="A1",
                    title="T1",
                    integrated_lufs=None,
                    is_normalized=False,
                ),
                MusicTrack(
                    filepath=str(poison),
                    filename="poison_corrupt.mp3",
                    file_extension=".mp3",
                    artist="A2",
                    title="T2",
                    integrated_lufs=None,
                    is_normalized=False,
                ),
                MusicTrack(
                    filepath=str(wav2),
                    filename="valid_2.wav",
                    file_extension=".wav",
                    artist="A3",
                    title="T3",
                    integrated_lufs=None,
                    is_normalized=False,
                ),
            ]

            created_ids = []
            try:
                async with sf() as session:
                    session.add_all(tracks)
                    await session.commit()
                    created_ids = [t.id for t in tracks]

                scanner = LUFSScanner(sf)
                with patch.object(lufs_mod, "ProcessPoolExecutor", _BrokenBatchExecutor):
                    res = await scanner.scan_all(max_workers=2)

                assert res["status"] == "completed"
                assert res["total"] == 3
                assert res["analyzed"] == 2
                assert res["skipped"] == 1

                async with sf() as session:
                    rows = (
                        await session.execute(
                            select(MusicTrack).where(MusicTrack.id.in_(created_ids))
                        )
                    ).scalars().all()
                    by_name = {r.filename: r for r in rows}

                    assert by_name["valid_1.wav"].integrated_lufs is not None
                    assert by_name["valid_1.wav"].is_normalized is True
                    assert by_name["valid_2.wav"].integrated_lufs is not None
                    assert by_name["valid_2.wav"].is_normalized is True
                    assert by_name["poison_corrupt.mp3"].integrated_lufs is None
                    assert by_name["poison_corrupt.mp3"].is_normalized is True
            finally:
                if created_ids:
                    async with sf() as session:
                        await session.execute(
                            delete(MusicTrack).where(MusicTrack.id.in_(created_ids))
                        )
                        await session.commit()
