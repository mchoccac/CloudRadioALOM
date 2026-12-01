"""
LUFS Scanner - EBU R128 batch analyzer using Pedalboard + Pyloudnorm.

Architecture:
  - Pedalboard decodes any audio format (MP3, FLAC, OGG, AAC, WAV) to numpy arrays
  - Pyloudnorm measures Integrated LUFS (EBU R128)
  - ProcessPoolExecutor parallelizes CPU-bound analysis across cores
  - Batch commits (50 tracks) to PostgreSQL for I/O efficiency
  - Incremental: only processes tracks where integrated_lufs IS NULL
"""

import logging
import asyncio
import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from typing import List, Optional
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.models import MusicTrack

logger = logging.getLogger(__name__)

BATCH_SIZE = 50
MAX_WORKERS = 4


# ─── Audio loader with deep-scan fallback (style VLC) ───────────────────

def robust_load_audio(filepath: str):
    """
    Load audio using Pedalboard (fast path). If that fails due to format issues,
    fall back to PyAV with deep probing (ignores extension, corrupt metadata).

    Returns (audio_array, sample_rate) where audio_array has shape (samples, channels).
    """
    import os
    import numpy as np
    from app.services.library_scanner import VIDEO_AUDIO_EXTENSIONS

    ext = os.path.splitext(filepath)[1].lower()

    # ── Attempt 1: Pedalboard (fast, handles most audio-only formats) ──────
    if ext not in VIDEO_AUDIO_EXTENSIONS:
        try:
            from pedalboard.io import AudioFile
            with AudioFile(filepath) as f:
                audio = f.read(int(f.samplerate * f.duration))
                rate = int(f.samplerate)
            # Pedalboard returns (channels, samples) → transpose to (samples, channels)
            if audio.ndim == 2 and audio.shape[0] < audio.shape[1]:
                audio = audio.T
            elif audio.ndim == 1:
                audio = audio.reshape(-1, 1)
            return audio, rate
        except Exception:
            pass  # Fall through to PyAV deep scan

    # ── Attempt 2: PyAV deep scan (style VLC – ignore extension, deep probe) ──
    import av

    # Try multiple metadata encodings to handle Latin-1 ID3/MP4 tags
    container = None
    for meta_encoding in ['utf-8', 'latin-1']:
        try:
            container = av.open(filepath, format=None,
                options={'probesize': '5000000', 'analyzeduration': '5000000'},
                metadata_encoding=meta_encoding)
            break
        except UnicodeError:
            continue
        except Exception:
            raise
    if container is None:
        raise RuntimeError(f"Failed to open {filepath} with any metadata encoding")

    with container:
        stream = container.streams.audio[0]
        resampler = av.AudioResampler(
            format='flt',
            layout='stereo',
            rate=48000,
        )
        frames = []
        for frame in container.decode(audio=0):
            for resampled_frame in resampler.resample(frame):
                frames.append(resampled_frame.to_ndarray())

    if not frames:
        raise RuntimeError(f"No audio frames found in {filepath} after deep scan")

    audio = np.concatenate(frames, axis=1)  # (channels, samples)
    audio = audio.T  # → (samples, channels)
    return audio, 48000


# ─── Worker function (CPU-bound, runs in ProcessPoolExecutor) ────────────

def analyze_lufs(filepath: str) -> Optional[float]:
    """
    Analyze integrated LUFS of an audio file using robust_load_audio + Pyloudnorm.

    Gracefully handles two edge-case families without crashing the scanner:
      1. Audio too short (ringtones, sound effects, etc.)  → warning, skip
      2. Unsupported / corrupt format (faux MP3s, exotic codecs) → warning, skip

    Returns None when analysis is not possible ⇒ caller filters these tracks.
    """
    import numpy as np
    import pyloudnorm as pyln

    try:
        audio, rate = robust_load_audio(filepath)

        # pyloudnorm expects (samples, channels) as float64
        if audio.ndim == 1:
            audio = audio.reshape(-1, 1)
        if audio.ndim == 2 and audio.shape[0] < audio.shape[1]:
            audio = audio.T

        meter = pyln.Meter(rate)
        lufs = meter.integrated_loudness(audio.astype(np.float64))
        if not np.isfinite(lufs):
            return -70.0
        return float(round(lufs, 2))

    except ValueError as e:
        error_str = str(e).lower()
        if "block size" in error_str or "length" in error_str:
            logger.warning(
                f"Audio too short for LUFS analysis, skipping: {filepath} — {e}"
            )
        else:
            logger.warning(
                f"LUFS analysis failed for {filepath}: {e}"
            )
        return None

    except Exception as e:
        error_str = str(e).lower()
        if "known or supported format" in error_str or "failed to open audio" in error_str:
            logger.warning(
                f"Unsupported audio format after deep scan, skipping: {filepath} — {e}"
            )
        else:
            logger.error(
                f"LUFS analysis failed for {filepath}: {e}"
            )
        return None


def _isolated_worker_entry(filepath: str, result_queue) -> None:
    """Top-level picklable entry point for single-file isolated LUFS analysis."""
    result_queue.put(analyze_lufs(filepath))


def _analyze_single_isolated(filepath: str, timeout_sec: int = 45) -> Optional[float]:
    """Run analyze_lufs in a single-use spawned subprocess so native crashes cannot kill the batch."""
    ctx = multiprocessing.get_context("spawn")
    q = ctx.Queue(maxsize=1)
    proc = ctx.Process(target=_isolated_worker_entry, args=(filepath, q))
    proc.start()
    proc.join(timeout=timeout_sec)

    if proc.is_alive():
        logger.warning(f"LUFS poison-pill file timed out ({timeout_sec}s), skipping: {filepath}")
        proc.kill()
        proc.join(timeout=5)
        return None

    if proc.exitcode != 0:
        logger.warning(f"LUFS poison-pill file crashed worker (exit={proc.exitcode}), skipping: {filepath}")
        return None

    try:
        return q.get_nowait() if not q.empty() else None
    except Exception:
        return None


# ─── Scanner class ──────────────────────────────────────────────────────

class LUFSScanner:
    """
    Scans the music library for tracks without LUFS data,
    analyzes them in parallel using multiprocessing,
    and bulk-updates the database in batches.
    """

    def __init__(self, db_session_factory):
        self.db_session_factory = db_session_factory
        self._running = False
        self._total = 0
        self._analyzed = 0
        self._skipped = 0
        self._last_error: Optional[str] = None
        self._max_workers = MAX_WORKERS

    async def scan_all(self, max_workers: int = 4) -> dict:
        """
        Scan all tracks where integrated_lufs IS NULL.
        Returns summary dict with status, total, analyzed.
        """
        if self._running:
            logger.warning("LUFS scan already in progress")
            return {"status": "already_running", "total": 0, "analyzed": 0}

        self._running = True
        self._last_error = None
        self._skipped = 0
        try:
            # 1. Get pending tracks (exclude tracks already attempted/normalized)
            session = self.db_session_factory()
            async with session:
                result = await session.execute(
                    select(MusicTrack)
                    .where(
                        MusicTrack.integrated_lufs.is_(None),
                        MusicTrack.is_normalized == False,
                    )
                    .order_by(MusicTrack.id.asc())
                )
                pending = result.scalars().all()

            total = len(pending)
            self._total = total
            self._analyzed = 0
            logger.info(f"LUFS scan: {total} tracks pending analysis")

            if total == 0:
                return {"status": "completed", "total": 0, "analyzed": 0}

            # 2. Process in batches with spawn context and BrokenProcessPool recovery
            analyzed = 0
            loop = asyncio.get_running_loop()
            mp_ctx = multiprocessing.get_context("spawn")
            executor = ProcessPoolExecutor(max_workers=max_workers, mp_context=mp_ctx)
            try:
                for i in range(0, total, BATCH_SIZE):
                    batch = pending[i:i + BATCH_SIZE]
                    filepaths = [t.filepath for t in batch]

                    try:
                        lufs_results = await loop.run_in_executor(
                            None, lambda fp=filepaths, ex=executor: list(ex.map(analyze_lufs, fp))
                        )
                    except BrokenProcessPool:
                        logger.warning(
                            f"LUFS worker pool crashed on batch {i // BATCH_SIZE + 1}; "
                            f"isolating {len(batch)} tracks one-by-one..."
                        )
                        try:
                            executor.shutdown(wait=False, cancel_futures=True)
                        except Exception:
                            pass
                        lufs_results = []
                        for fp in filepaths:
                            res_val = await loop.run_in_executor(None, _analyze_single_isolated, fp)
                            lufs_results.append(res_val)
                        # Recreate healthy worker pool for subsequent batches
                        executor = ProcessPoolExecutor(max_workers=max_workers, mp_context=mp_ctx)

                    # 3. Bulk update in PostgreSQL (mark all attempted tracks is_normalized=True)
                    session = self.db_session_factory()
                    async with session:
                        for track, lufs in zip(batch, lufs_results):
                            values = {"is_normalized": True}
                            if lufs is not None:
                                values["integrated_lufs"] = lufs
                            await session.execute(
                                update(MusicTrack)
                                .where(MusicTrack.id == track.id)
                                .values(**values)
                            )
                        await session.commit()

                    batch_analyzed = len([l for l in lufs_results if l is not None])
                    self._skipped += len(batch) - batch_analyzed
                    analyzed += batch_analyzed
                    self._analyzed = min(i + BATCH_SIZE, total)
                    logger.info(
                        f"LUFS progress: {self._analyzed}/{total} "
                        f"({batch_analyzed} analyzed in this batch)"
                    )
            finally:
                try:
                    executor.shutdown(wait=True, cancel_futures=True)
                except Exception:
                    pass

            return {"status": "completed", "total": total, "analyzed": analyzed, "skipped": self._skipped}

        except asyncio.CancelledError:
            logger.info(f"LUFS scan cancelled at {self._analyzed}/{self._total}; preserving active state for resume")
            raise

        except Exception as e:
            self._last_error = str(e)
            logger.error(f"LUFS scan error: {e}")
            return {"status": "error", "total": self._total, "analyzed": self._analyzed, "error": str(e)}

        finally:
            self._running = False
