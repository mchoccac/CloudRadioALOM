"""
Playback Logger - Persistence of track playback events for reporting/auditing.

Architecture:
  - RadioEngine calls log_track_start() when a track begins playing
  - RadioEngine calls log_track_end() when a track ends or is skipped
  - Uses an asyncio.Queue to decouple DB writes from the audio thread
  - A background worker processes the queue and writes to PostgreSQL
"""

import uuid
import json
import logging
import asyncio
from datetime import datetime, timezone
from typing import Optional, Dict, Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.models import PlaybackLog

logger = logging.getLogger(__name__)


class PlaybackLogger:
    """
    Logs track playback events to PostgreSQL asynchronously.

    Usage:
        logger = PlaybackLogger()
        await logger.start()
        logger.log_start(track_data)  # called from audio thread
        logger.log_end(track_id)      # called from audio thread
        # ... later ...
        await logger.stop()
    """

    def __init__(self, db_session_factory=None):
        self._queue: asyncio.Queue = asyncio.Queue(maxsize=1000)
        self._worker_task: Optional[asyncio.Task] = None
        self._running = False
        self._pending: Dict[str, Dict[str, Any]] = {}  # track_id -> start info
        self._db_session_factory = db_session_factory
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    async def start(self):
        """Start the background worker."""
        if self._running:
            return
        self._running = True
        loop = asyncio.get_running_loop()
        self._loop = loop
        self._worker_task = loop.create_task(self._worker_loop())
        logger.info("PlaybackLogger started")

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
        logger.info("PlaybackLogger stopped")

    def _enqueue_threadsafe(self, item: Dict[str, Any]) -> bool:
        def _put():
            try:
                self._queue.put_nowait(item)
            except asyncio.QueueFull:
                logger.warning("PlaybackLogger queue full, dropping event")

        if self._loop and self._loop.is_running():
            try:
                if asyncio.get_running_loop() is self._loop:
                    _put()
                    return True
            except RuntimeError:
                pass
            try:
                self._loop.call_soon_threadsafe(_put)
                return True
            except RuntimeError:
                pass
        try:
            self._queue.put_nowait(item)
            return True
        except asyncio.QueueFull:
            logger.warning("PlaybackLogger queue full, dropping event")
            return False

    def log_start(self, track_data: Dict[str, Any]) -> Optional[str]:
        """
        Called when a track starts playing.
        Creates a pending entry and queues a DB insert.
        """
        if not self._running:
            return None

        log_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)

        # Store pending info for duration_played calculation
        self._pending[log_id] = {
            "start_time": now,
            "track_data": track_data,
        }

        if not self._enqueue_threadsafe({
            "action": "insert",
            "log_id": log_id,
            "track_data": track_data,
            "played_at": now,
        }):
            self._pending.pop(log_id, None)
            return None
        return log_id

    def log_end(self, log_id: str):
        """
        Called when a track ends or is skipped.
        Queues an update to set duration_played and ended_at.
        """
        if not self._running:
            return

        pending = self._pending.pop(log_id, None)
        if pending is None:
            return

        now = datetime.now(timezone.utc)
        duration_played = (now - pending["start_time"]).total_seconds()

        self._enqueue_threadsafe({
            "action": "update",
            "log_id": log_id,
            "duration_played": duration_played,
            "ended_at": now,
        })

    async def _worker_loop(self):
        """Background worker: processes the queue and writes to DB."""
        logger.info("PlaybackLogger worker started")
        session: Optional[AsyncSession] = None

        try:
            while self._running:
                try:
                    item = await asyncio.wait_for(
                        self._queue.get(), timeout=1.0
                    )
                except asyncio.TimeoutError:
                    continue

                try:
                    if self._db_session_factory:
                        session = self._db_session_factory()
                        await self._process_item(session, item)
                        await session.commit()
                    else:
                        # No DB factory available, just log
                        logger.debug(f"PlaybackLogger (no DB): {item['action']} {item.get('log_id', '')}")
                except Exception as e:
                    logger.error(f"PlaybackLogger worker error: {e}")
                    if session:
                        await session.rollback()
                finally:
                    if session:
                        await session.close()
                        session = None

        except asyncio.CancelledError:
            logger.debug("PlaybackLogger worker cancelled")
        except Exception as e:
            logger.error(f"PlaybackLogger worker fatal error: {e}")
        finally:
            logger.info("PlaybackLogger worker finished")

    async def _process_item(self, session: AsyncSession, item: dict):
        """Process a single queue item (insert or update)."""
        action = item["action"]
        log_id = item["log_id"]

        if action == "insert":
            track_data = item["track_data"]
            played_at = item["played_at"]

            log_entry = PlaybackLog(
                id=log_id,
                track_id=track_data.get("track_id"),
                filename=track_data.get("filename", ""),
                title=track_data.get("title", "Unknown Title"),
                artist=track_data.get("artist", "Unknown Artist"),
                file_type=track_data.get("file_type", "Music"),
                played_at=played_at,
                duration=track_data.get("duration", 0.0),
            )
            session.add(log_entry)

        elif action == "update":
            duration_played = item.get("duration_played", 0.0)
            ended_at = item.get("ended_at")
            result = await session.execute(
                select(PlaybackLog).where(PlaybackLog.id == log_id)
            )
            log_entry = result.scalar_one_or_none()
            if log_entry:
                log_entry.duration_played = duration_played
                if ended_at:
                    log_entry.ended_at = ended_at

    def get_pending_count(self) -> int:
        """Get number of pending (in-flight) tracks."""
        return len(self._pending)

    def get_queue_size(self) -> int:
        """Get current queue size."""
        return self._queue.qsize()


# Singleton instance
_logger_instance: Optional[PlaybackLogger] = None


def get_playback_logger() -> PlaybackLogger:
    """Get or create the singleton PlaybackLogger instance."""
    global _logger_instance
    if _logger_instance is None:
        _logger_instance = PlaybackLogger()
    return _logger_instance
