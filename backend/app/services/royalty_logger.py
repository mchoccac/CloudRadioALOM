"""
Royalty Logger - Immutable logging of music playback for royalty reporting.

Architecture:
  - RadioEngine calls log_playback() when a music track finishes playing
  - Uses an asyncio.Queue to decouple DB writes from the audio thread
  - A background worker processes the queue and writes to PostgreSQL
  - Only logs tracks where file_type == "Music" (excludes Jingles, Beds, etc.)

This is SEPARATE from PlaybackLogger (which logs ALL playback for general reports).
RoyaltyLogger only logs music tracks with the metadata required by
BMI, ASCAP, SGAE, SoundExchange, etc.
"""

import uuid
import logging
import asyncio
from datetime import datetime, timezone
from typing import Optional, Dict, Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.royalty_log import RoyaltyLog

logger = logging.getLogger(__name__)

# File types that should be EXCLUDED from royalty logs
NON_ROYALTY_FILE_TYPES = {"Jingle", "Station ID", "Commercial", "Bed", "Voice Track", "Teaser"}


class RoyaltyLogger:
    """
    Logs music playback events for royalty reporting.

    Usage:
        rlogger = RoyaltyLogger()
        await rlogger.start()
        rlogger.log_playback(track_data)  # called from audio thread
        # ... later ...
        await rlogger.stop()
    """

    def __init__(self, db_session_factory=None):
        self._queue: asyncio.Queue = asyncio.Queue(maxsize=1000)
        self._worker_task: Optional[asyncio.Task] = None
        self._running = False
        self._db_session_factory = db_session_factory

    async def start(self):
        """Start the background worker."""
        if self._running:
            return
        self._running = True
        loop = asyncio.get_event_loop()
        self._worker_task = loop.create_task(self._worker_loop())
        logger.info("RoyaltyLogger started")

    async def stop(self):
        """Stop the background worker."""
        self._running = False
        if self._worker_task:
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass
            self._worker_task = None
        logger.info("RoyaltyLogger stopped")

    def log_playback(self, track_data: Dict[str, Any]) -> Optional[str]:
        """
        Called when a music track finishes playing.
        Queues an insert into the royalty_logs table.

        Thread-safe: can be called from any thread (audio thread, API thread, etc.).
        Uses call_soon_threadsafe to schedule the put on the asyncio event loop.

        Only logs tracks where file_type is NOT in NON_ROYALTY_FILE_TYPES.

        Args:
            track_data: dict with keys:
                - track_id: str (UUID from MusicTrack)
                - filename: str
                - title: str
                - artist: str
                - album: str
                - isrc: str (optional)
                - composer: str (optional)
                - publisher: str (optional)
                - file_extension: str
                - file_type: str (Music, Commercial, Jingle, etc.)
                - duration: float
                - played_at: datetime (when playback started)
                - duration_played: float (how many seconds were actually played)

        Returns:
            log_id (str) if queued successfully, None otherwise.
        """
        if not self._running:
            return None

        # Skip non-music file types (Jingles, Beds, Station IDs, etc.)
        file_type = track_data.get("file_type", "Music")
        if file_type in NON_ROYALTY_FILE_TYPES:
            return None

        log_id = str(uuid.uuid4())
        item = {
            "action": "insert",
            "log_id": log_id,
            "track_data": track_data,
        }

        try:
            # asyncio.Queue is NOT thread-safe, so we must schedule the put
            # on the event loop thread via call_soon_threadsafe.
            loop = asyncio.get_running_loop()
            loop.call_soon_threadsafe(self._queue.put_nowait, item)
            return log_id
        except RuntimeError:
            # No running event loop in this thread - fallback to direct put
            try:
                self._queue.put_nowait(item)
                return log_id
            except asyncio.QueueFull:
                logger.warning("RoyaltyLogger queue full, dropping event")
                return None
        except asyncio.QueueFull:
            logger.warning("RoyaltyLogger queue full, dropping event")
            return None

    async def _worker_loop(self):
        """Background worker: processes the queue and writes to DB."""
        logger.info("RoyaltyLogger worker started")
        session: Optional[AsyncSession] = None

        try:
            while self._running:
                try:
                    item = await asyncio.wait_for(
                        self._queue.get(), timeout=1.0
                    )
                except asyncio.TimeoutError:
                    continue

                async_session: Optional[AsyncSession] = None
                try:
                    if self._db_session_factory:
                        async_session = self._db_session_factory()
                        if async_session is None:
                            continue
                        await self._process_item(async_session, item)
                        await async_session.commit()
                    else:
                        logger.debug(f"RoyaltyLogger (no DB): {item['action']} {item.get('log_id', '')}")
                except Exception as e:
                    logger.error(f"RoyaltyLogger worker error: {e}", exc_info=True)
                    if async_session:
                        await async_session.rollback()
                finally:
                    if async_session:
                        await async_session.close()

        except asyncio.CancelledError:
            logger.debug("RoyaltyLogger worker cancelled")
        except Exception as e:
            logger.error(f"RoyaltyLogger worker fatal error: {e}")
        finally:
            logger.info("RoyaltyLogger worker finished")

    @staticmethod
    def _sanitize_utf8(value: str) -> str:
        """Sanitize a string value to ensure it's valid UTF-8 for PostgreSQL.
        
        Removes null bytes, replaces invalid UTF-8 sequences, and strips
        non-printable control characters that could cause DB insertion errors.
        
        Args:
            value: The string to sanitize
            
        Returns:
            Sanitized string safe for DB storage
        """
        if not isinstance(value, str):
            value = str(value)
        # Remove null bytes first (PostgreSQL cannot store \x00 in UTF8 columns)
        value = value.replace('\x00', '')
        # Ensure valid UTF-8 encoding (replace any invalid sequences)
        value = value.encode('utf-8', errors='replace').decode('utf-8')
        # Remove non-printable control characters (keep newline, tab, carriage return)
        value = ''.join(c if c.isprintable() or c in '\n\r\t' else '' for c in value)
        return value.strip()

    async def _process_item(self, session: AsyncSession, item: dict):
        """Process a single queue item (insert)."""
        action = item["action"]
        log_id = item["log_id"]

        if action == "insert":
            track_data = item["track_data"]

            log_entry = RoyaltyLog(
                id=log_id,
                track_id=track_data.get("track_id"),
                filename=self._sanitize_utf8(track_data.get("filename", "")),
                title=self._sanitize_utf8(track_data.get("title", "Unknown Title")),
                artist=self._sanitize_utf8(track_data.get("artist", "Unknown Artist")),
                album=self._sanitize_utf8(track_data.get("album", "")),
                isrc=self._sanitize_utf8(track_data.get("isrc", "")),
                composer=self._sanitize_utf8(track_data.get("composer", "")),
                publisher=self._sanitize_utf8(track_data.get("publisher", "")),
                file_extension=self._sanitize_utf8(track_data.get("file_extension", "")),
                file_type=self._sanitize_utf8(track_data.get("file_type", "Music")),
                duration=track_data.get("duration", 0.0),
                played_at=track_data.get("played_at", datetime.utcnow()),
                duration_played=track_data.get("duration_played"),
            )
            session.add(log_entry)

    def get_queue_size(self) -> int:
        """Get current queue size."""
        return self._queue.qsize()


# Singleton instance
_logger_instance: Optional[RoyaltyLogger] = None


def get_royalty_logger() -> RoyaltyLogger:
    """Get or create the singleton RoyaltyLogger instance."""
    global _logger_instance
    if _logger_instance is None:
        _logger_instance = RoyaltyLogger()
    return _logger_instance
