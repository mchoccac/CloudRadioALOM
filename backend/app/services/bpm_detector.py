"""
BPM Detector & Batch Scanner — Lightweight onset-autocorrelation BPM estimator
using PyAV + NumPy running off the FastAPI Event Loop.
"""

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

import av
import numpy as np
from sqlalchemy import select

from app.models.models import MusicTrack

logger = logging.getLogger(__name__)


def estimate_bpm_from_samples(
    samples: np.ndarray,
    sample_rate: int = 44100,
    min_bpm: float = 60.0,
    max_bpm: float = 190.0,
) -> float:
    """Estimate tempo (BPM) from mono float32 PCM samples using onset autocorrelation."""
    if samples is None or len(samples) < sample_rate * 2:
        return 0.0

    hop = 512
    n_frames = len(samples) // hop
    if n_frames < 64:
        return 0.0

    trimmed = samples[: n_frames * hop].reshape(n_frames, hop)
    energy = np.sqrt(np.mean(trimmed * trimmed, axis=1) + 1e-12)
    if float(np.max(energy)) < 1e-4:
        return 0.0

    onset = np.maximum(0.0, np.diff(energy, prepend=energy[0]))
    onset -= np.mean(onset)
    if float(np.std(onset)) < 1e-6:
        return 0.0

    # Fast FFT autocorrelation
    n_fft = 1 << (2 * len(onset) - 1).bit_length()
    spec = np.fft.rfft(onset, n=n_fft)
    acf = np.fft.irfft(spec * np.conj(spec), n=n_fft)[: len(onset)]

    env_rate = sample_rate / float(hop)
    lag_min = max(1, int(round(60.0 * env_rate / max_bpm)))
    lag_max = min(len(acf) - 1, int(round(60.0 * env_rate / min_bpm)))
    if lag_max <= lag_min:
        return 0.0

    window = acf[lag_min : lag_max + 1]
    best_idx = int(np.argmax(window))
    best_lag = lag_min + best_idx
    if best_lag <= 0 or window[best_idx] <= 0:
        return 0.0

    bpm = 60.0 * env_rate / float(best_lag)
    return round(float(bpm), 1)


def detect_bpm(filepath: str, max_seconds: float = 45.0) -> float:
    """Decode up to `max_seconds` from the track center via PyAV and estimate BPM."""
    container = None
    try:
        container = av.open(filepath)
        audio_stream = next((s for s in container.streams if s.type == "audio"), None)
        if audio_stream is None:
            return 0.0

        dur = float(audio_stream.duration * audio_stream.time_base) if audio_stream.duration else 0.0
        if dur > max_seconds + 10.0:
            start_sec = (dur - max_seconds) / 2.0
            try:
                container.seek(int(start_sec / float(audio_stream.time_base)), stream=audio_stream)
            except Exception:
                pass

        resampler = av.audio.resampler.AudioResampler(format="flt", layout="mono", rate=44100)
        chunks = []
        max_samples = int(44100 * max_seconds)
        collected = 0

        for packet in container.demux(audio_stream):
            for frame in packet.decode():
                for r_frame in resampler.resample(frame):
                    arr = r_frame.to_ndarray().reshape(-1)
                    chunks.append(arr)
                    collected += len(arr)
                    if collected >= max_samples:
                        break
                if collected >= max_samples:
                    break
            if collected >= max_samples:
                break

        if not chunks:
            return 0.0
        pcm = np.concatenate(chunks)[:max_samples].astype(np.float32)
        return estimate_bpm_from_samples(pcm, sample_rate=44100)
    except Exception as e:
        logger.debug(f"BPM detection failed for {filepath}: {e}")
        return 0.0
    finally:
        if container is not None:
            try:
                container.close()
            except Exception:
                pass


class BPMScanner:
    """Background batch BPM scanner for unanalyzed library tracks."""

    def __init__(self, session_factory):
        self._session_factory = session_factory
        self._total = 0
        self._analyzed = 0
        self._max_workers = 2

    async def scan_all(self, max_workers: int = 2):
        self._max_workers = max(1, min(4, int(max_workers)))
        if self._session_factory is None:
            return

        async with self._session_factory() as db:
            res = await db.execute(
                select(MusicTrack).where(MusicTrack.bpm_detected == False)
            )
            tracks = res.scalars().all()
            self._total = len(tracks)
            self._analyzed = 0
            if not tracks:
                return

            loop = asyncio.get_running_loop()
            try:
                with ThreadPoolExecutor(max_workers=self._max_workers) as pool:
                    for t in tracks:
                        bpm = await loop.run_in_executor(pool, detect_bpm, t.filepath)
                        if bpm > 0:
                            t.bpm = bpm
                        t.bpm_detected = True
                        self._analyzed += 1
                        if self._analyzed % 10 == 0:
                            await db.commit()
                await db.commit()
            except asyncio.CancelledError:
                logger.info(f"BPM scan cancelled at {self._analyzed}/{self._total}; committing current batch...")
                try:
                    await db.commit()
                except Exception as e:
                    logger.warning(f"Failed to commit partial BPM batch: {e}")
                raise
