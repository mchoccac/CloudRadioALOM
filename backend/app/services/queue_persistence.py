"""
Queue persistence service - saves/loads the playback queue to/from PostgreSQL.

This ensures the PLAYLIST QUEUE survives server restarts and page reloads.
"""

import logging
from typing import List

from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import QueueItemDB
from app.engine.radio_engine import RadioEngine, TrackData

logger = logging.getLogger(__name__)


async def save_queue_to_db(session: AsyncSession, engine: RadioEngine) -> None:
    """
    Save the current engine queue to the database.
    Replaces all existing queue items with the current ones.
    """
    # Get current queue from engine
    queue = engine.get_queue()
    
    # Delete all existing queue items
    await session.execute(delete(QueueItemDB))
    
    # Insert current queue items
    for position, item in enumerate(queue):
        db_item = QueueItemDB(
            id=item.id,
            position=position,
            filename=item.filename,
            artist=item.artist,
            title=item.title,
            duration=item.duration,
            is_scheduled=item.is_scheduled,
            voice_track_id=item.voice_track_id,
            vt_filename=item.vt_filename,
            vt_intro_overlap=item.vt_intro_overlap,
            vt_outro_overlap=item.vt_outro_overlap,
        )
        session.add(db_item)
    
    await session.commit()
    logger.debug(f"Saved {len(queue)} queue items to database")


async def load_queue_from_db(session: AsyncSession, engine: RadioEngine) -> None:
    """
    Load the queue from the database into the engine.
    Restores the queue that was saved before the last restart.
    """
    # Query all queue items ordered by position
    result = await session.execute(
        select(QueueItemDB).order_by(QueueItemDB.position)
    )
    db_items = result.scalars().all()
    
    if not db_items:
        logger.info("No saved queue found in database")
        return
    
    # Clear current engine queue
    engine.clear_queue()
    
    # Add each item to the engine
    for db_item in db_items:
        try:
            engine.add_to_queue(
                filename=db_item.filename,
                artist=db_item.artist,
                title=db_item.title,
                voice_track_id=db_item.voice_track_id,
                vt_filename=db_item.vt_filename,
                vt_intro_overlap=db_item.vt_intro_overlap,
                vt_outro_overlap=db_item.vt_outro_overlap,
            )
        except Exception as e:
            logger.warning(f"Could not restore queue item {db_item.filename}: {e}")
    
    logger.info(f"Restored {len(db_items)} queue items from database")
