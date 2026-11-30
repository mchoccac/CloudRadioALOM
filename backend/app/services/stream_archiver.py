"""
Stream Archiver - Continuous recording of the final mixed audio stream.

Architecture:
  - Registers as an audio callback on RadioEngine (receives PCM S16LE 44100Hz stereo)
  - Uses an asyncio.Queue to pass PCM chunks from the audio thread to an async worker
  - The async worker pipes PCM data to an FFmpeg subprocess for MP3/AAC encoding
  - Files are automatically segmented every hour (radio_archive_YYYY-MM-DD_HH-MM-SS.mp3)
  - A cleanup worker runs daily to remove files older than retention_days
  - All settings (enabled, format, bitrate, retention) are read from Redis/DB
"""

import os
import re
import uuid
import signal
import logging
import asyncio
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional, Callable

from app.config import settings

logger = logging.getLogger(__name__)

# Audio constants (must match RadioEngine)
SAMPLE_RATE = 44100
CHANNELS = 2
SAMPLE_WIDTH = 2  # 16-bit
FRAME_SIZE = SAMPLE_WIDTH * CHANNELS  # 4 bytes per frame

# ─── Format helpers ──────────────────────────────────────────────────────

# Map format -> (FFmpeg output format, audio codec, file extension)
FORMAT_CONFIG = {
    "mp3": ("mp3", "libmp3lame", ".mp3"),
    "aac": ("adts", "aac", ".aac"),
    "ogg": ("ogg", "libvorbis", ".ogg"),
}


def _get_archive_pattern(fmt: str = "mp3") -> str:
    """Build the regex pattern for archive filenames based on format."""
    ext = FORMAT_CONFIG.get(fmt, FORMAT_CONFIG["mp3"])[2]
    ext_escaped = ext.replace(".", r"\.")
    return rf"radio_archive_\d{{4}}-\d{{2}}-\d{{2}}_\d{{2}}-\d{{2}}-\d{{2}}{ext_escaped}"


# ─── Redis helpers ───────────────────────────────────────────────────────


async def _redis_get(key: str, default: str) -> str:
    """Get a value from Redis, returning default on failure."""
    try:
        from app.redis_client import get_redis
        redis = get_redis()
        if redis:
            val = await redis.get(key)
            if val is not None:
                if isinstance(val, (bytes, bytearray)):
                    return val.decode()
                return str(val)
    except Exception:
        pass
    return default


async def _get_archive_format(station_id: int = 1) -> str:
    """Get archive format from Redis, fallback to 'mp3'."""
    from app.services.redis_queue import archive_redis_key
    return await _redis_get(archive_redis_key(station_id, "format"), "mp3")


async def _get_archive_bitrate(station_id: int = 1) -> int:
    """Get archive bitrate from Redis, fallback to 128000."""
    from app.services.redis_queue import archive_redis_key
    val = await _redis_get(archive_redis_key(station_id, "bitrate"), "128000")
    try:
        return int(val)
    except (ValueError, TypeError):
        return 128000


async def _get_archive_retention_days(station_id: int = 1) -> int:
    """Get archive retention days from Redis, fallback to 30."""
    from app.services.redis_queue import archive_redis_key
    val = await _redis_get(archive_redis_key(station_id, "retention_days"), "30")
    try:
        return int(val)
    except (ValueError, TypeError):
        return 30


# ─── Zero-byte cleanup ───────────────────────────────────────────────────


def _cleanup_zero_byte_files():
    """Remove any 0-byte archive files (left from crashes / abrupt shutdowns)."""
    archive_dir = settings.archive_dir
    if not os.path.isdir(archive_dir):
        return
    removed = 0
    for filename in os.listdir(archive_dir):
        if not re.match(r"radio_archive_.+", filename):
            continue
        filepath = os.path.join(archive_dir, filename)
        try:
            if os.path.isfile(filepath) and os.path.getsize(filepath) == 0:
                os.remove(filepath)
                removed += 1
                logger.warning(f"Removed 0-byte corrupt archive file: {filename}")
        except Exception as e:
            logger.warning(f"Could not check/remove {filepath}: {e}")
    if removed > 0:
        logger.info(f"Cleaned up {removed} zero-byte archive file(s)")


# ─── StreamArchiver ──────────────────────────────────────────────────────


class StreamArchiver:
    """
    Records the final mixed audio stream to disk with hourly segmentation.

    Uses FFmpeg as a subprocess for reliable MP3/AAC encoding.
    PCM data is piped to FFmpeg's stdin.

    Usage:
        archiver = StreamArchiver()
        archiver.start(engine)  # registers callback and starts worker
        # ... later ...
        archiver.stop()
    """

    def __init__(self):
        self._queue: asyncio.Queue = asyncio.Queue(maxsize=500)
        self._worker_task: Optional[asyncio.Task] = None
        self._running = False
        self._engine = None

        # FFmpeg subprocess state
        self._ffmpeg_proc: Optional[asyncio.subprocess.Process] = None
        self._current_filepath: Optional[str] = None
        self._current_hour: Optional[str] = None  # "YYYY-MM-DD_HH"

        # Callback reference (to unregister)
        self._audio_callback: Optional[Callable] = None

        # Unique instance ID to prevent filename collisions on restart
        self._instance_id: str = uuid.uuid4().hex[:8]

        # Ensure archive directory exists
        os.makedirs(settings.archive_dir, exist_ok=True)

        # Clean up any 0-byte files from previous crashes
        _cleanup_zero_byte_files()

    def start(self, engine):
        """Start the archiver: register callback and launch worker."""
        if self._running:
            logger.warning("StreamArchiver already running")
            return

        self._engine = engine
        self._running = True

        # Start the async worker and capture its event loop
        loop = asyncio.get_running_loop()
        self._loop = loop
        self._worker_task = loop.create_task(self._worker_loop())

        def _safe_put(pcm_data: bytes):
            if not self._running:
                return
            try:
                self._queue.put_nowait(pcm_data)
            except asyncio.QueueFull:
                pass

        # Create the audio callback (called from audio thread)
        def _on_audio(pcm_data: bytes, is_cmd: bool):
            """Called from audio thread for every PCM chunk."""
            if is_cmd or not self._running:
                return
            if self._loop and self._loop.is_running():
                try:
                    self._loop.call_soon_threadsafe(_safe_put, pcm_data)
                    return
                except RuntimeError:
                    pass
            _safe_put(pcm_data)

        self._audio_callback = _on_audio
        engine.on_audio_data(_on_audio)

        logger.info(f"StreamArchiver started → {settings.archive_dir}")

    async def stop(self):
        """Stop the archiver: unregister callback and close current file."""
        self._running = False

        if self._audio_callback and self._engine:
            self._engine.remove_audio_callback(self._audio_callback)
            self._audio_callback = None

        if self._worker_task:
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass
            self._worker_task = None

        await self._close_current_file()
        logger.info("StreamArchiver stopped")

    async def _worker_loop(self):
        """Async worker: consumes PCM chunks from the queue and pipes to FFmpeg."""
        logger.info("Stream archiver worker started")
        try:
            while self._running:
                try:
                    # Wait for PCM data with timeout (so we can check _running)
                    pcm_data = await asyncio.wait_for(
                        self._queue.get(), timeout=1.0
                    )
                except asyncio.TimeoutError:
                    continue

                # Check if we need to start a new hourly file
                await self._check_hourly_segment()

                if self._ffmpeg_proc is None:
                    continue

                # Write PCM data to FFmpeg's stdin
                try:
                    self._ffmpeg_proc.stdin.write(pcm_data)
                    await self._ffmpeg_proc.stdin.drain()
                except BrokenPipeError:
                    logger.error("FFmpeg pipe broken, restarting...")
                    await self._close_current_file()
                except Exception as e:
                    logger.error(f"Error writing to FFmpeg: {e}")
                    await self._close_current_file()

        except asyncio.CancelledError:
            logger.debug("Stream archiver worker cancelled")
        except Exception as e:
            logger.error(f"Stream archiver worker error: {e}")
        finally:
            await self._close_current_file()
            logger.info("Stream archiver worker finished")

    async def _check_hourly_segment(self):
        """Check if we need to start a new hourly file."""
        now = datetime.now()
        hour_key = now.strftime("%Y-%m-%d_%H")

        if hour_key == self._current_hour and self._ffmpeg_proc is not None:
            return  # Still in the same hour

        # Close current file if open
        await self._close_current_file()

        # Generate filename: radio_archive_2026-07-02_15-32-17_a1b2c3d4.mp3
        # HH-MM-SS shows exact creation time; instance ID prevents collisions on restart
        fmt = await _get_archive_format()
        filename = f"radio_archive_{now.strftime('%Y-%m-%d_%H-%M-%S')}_{self._instance_id}.{fmt}"
        filepath = os.path.join(settings.archive_dir, filename)

        try:
            await self._open_new_file(filepath)
            self._current_filepath = filepath
            self._current_hour = hour_key
            logger.info(f"New archive segment started: {filepath}")
        except Exception as e:
            logger.error(f"Failed to open archive file {filepath}: {e}")
            self._ffmpeg_proc = None
            self._current_filepath = None

    async def _open_new_file(self, filepath: str):
        """Open a new FFmpeg subprocess for encoding."""
        fmt = await _get_archive_format()
        bitrate = await _get_archive_bitrate()
        out_fmt, codec, _ = FORMAT_CONFIG[fmt]

        # Convert bitrate from bps to FFmpeg's "k" format (e.g. 128000 -> "128k")
        bitrate_k = f"{bitrate // 1000}k"

        # Build FFmpeg command
        # Input: raw PCM S16LE 44100Hz stereo from stdin
        # Output: MP3/AAC/OGG file
        cmd = [
            "ffmpeg",
            "-y",  # Overwrite output file
            "-f", "s16le",       # Input format: signed 16-bit little-endian
            "-ar", str(SAMPLE_RATE),  # Input sample rate
            "-ac", str(CHANNELS),     # Input channels
            "-i", "pipe:0",      # Read from stdin
            "-c:a", codec,       # Audio codec
            "-f", out_fmt,       # Output format
            "-b:a", bitrate_k,   # Audio bitrate
            "-ar", str(SAMPLE_RATE),  # Output sample rate (same as input)
            "-ac", str(CHANNELS),     # Output channels (same as input)
            filepath,
        ]

        logger.debug(f"Starting FFmpeg: {' '.join(cmd)}")

        self._ffmpeg_proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        self._stderr_lines: list[str] = []

        async def _drain_stderr(proc):
            try:
                while proc.stderr:
                    line = await proc.stderr.readline()
                    if not line:
                        break
                    self._stderr_lines.append(line.decode("utf-8", errors="replace").rstrip())
                    if len(self._stderr_lines) > 30:
                        self._stderr_lines.pop(0)
            except Exception:
                pass

        self._stderr_task = asyncio.create_task(_drain_stderr(self._ffmpeg_proc))

    async def _close_current_file(self):
        """Close the current FFmpeg subprocess, finalizing the file."""
        if self._ffmpeg_proc is None:
            return

        try:
            # Close stdin to signal FFmpeg to finalize the file
            if self._ffmpeg_proc.stdin:
                self._ffmpeg_proc.stdin.close()

            # Wait for FFmpeg to finish (with timeout)
            try:
                await asyncio.wait_for(self._ffmpeg_proc.wait(), timeout=5.0)
            except asyncio.TimeoutError:
                logger.warning("FFmpeg did not exit in time, killing...")
                self._ffmpeg_proc.kill()
                await self._ffmpeg_proc.wait()

            if getattr(self, "_stderr_task", None):
                try:
                    await asyncio.wait_for(self._stderr_task, timeout=1.0)
                except Exception:
                    self._stderr_task.cancel()
                self._stderr_task = None

            if getattr(self, "_stderr_lines", None):
                for line in self._stderr_lines[-5:]:
                    logger.debug(f"FFmpeg: {line}")
                for line in lines[-3:]:
                    logger.debug(f"FFmpeg: {line}")

        except Exception as e:
            logger.error(f"Error closing FFmpeg process: {e}")
        finally:
            self._ffmpeg_proc = None
            self._current_filepath = None
            self._current_hour = None

    async def restart(self):
        """
        Restart the archiver with new settings immediately.
        Closes the current file and starts a new one with the latest format/bitrate.
        """
        if not self._running:
            logger.warning("StreamArchiver not running, cannot restart")
            return
        logger.info("Restarting StreamArchiver with new settings...")
        await self._close_current_file()
        # The worker loop will open a new file on the next PCM chunk
        logger.info("StreamArchiver restart complete")

    def get_current_filepath(self) -> Optional[str]:
        """Get the path of the currently active archive file."""
        return self._current_filepath

    def get_archive_size_bytes(self) -> int:
        """Get total size of all archive files in bytes."""
        total = 0
        archive_path = Path(settings.archive_dir)
        if archive_path.exists():
            for f in archive_path.iterdir():
                if f.is_file() and re.match(r"radio_archive_.+", f.name):
                    total += f.stat().st_size
        return total

    def get_archive_file_count(self) -> int:
        """Get number of archive files."""
        count = 0
        archive_path = Path(settings.archive_dir)
        if archive_path.exists():
            for f in archive_path.iterdir():
                if f.is_file() and re.match(r"radio_archive_.+", f.name):
                    count += 1
        return count


# ─── Cleanup Worker ─────────────────────────────────────────────────────

async def archive_cleanup_worker():
    """
    Background task that runs daily to delete archive files
    older than the configured retention days.
    Reads retention_days from Redis (set by /api/settings/archive-retention).
    Falls back to 30 if Redis is unavailable.
    """
    while True:
        try:
            retention_days = await _get_archive_retention_days()
            _cleanup_old_archives(retention_days)
        except Exception as e:
            logger.error(f"Archive cleanup error: {e}")

        # Sleep for 24 hours
        await asyncio.sleep(86400)


def _cleanup_old_archives(retention_days: int = 30):
    """Delete archive files older than retention_days."""
    archive_dir = settings.archive_dir
    cutoff = datetime.now() - timedelta(days=retention_days)

    if not os.path.isdir(archive_dir):
        logger.warning(f"Archive directory does not exist: {archive_dir}")
        return

    deleted = 0
    for filename in os.listdir(archive_dir):
        if not re.match(r"radio_archive_.+", filename):
            continue

        filepath = os.path.join(archive_dir, filename)
        try:
            mtime = datetime.fromtimestamp(os.path.getmtime(filepath))
            if mtime < cutoff:
                os.remove(filepath)
                deleted += 1
                logger.debug(f"Deleted old archive: {filename}")
        except Exception as e:
            logger.warning(f"Could not delete {filepath}: {e}")

    if deleted > 0:
        logger.info(f"Archive cleanup: deleted {deleted} file(s) older than {retention_days} days")


# Singleton instance
_archiver_instance: Optional[StreamArchiver] = None


def get_archiver() -> StreamArchiver:
    """Get or create the singleton StreamArchiver instance."""
    global _archiver_instance
    if _archiver_instance is None:
        _archiver_instance = StreamArchiver()
    return _archiver_instance
