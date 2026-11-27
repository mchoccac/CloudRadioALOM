"""
Migration: Add vt_filename, vt_intro_overlap, vt_outro_overlap columns
to the playlist_tracks table.

Run: python -m backend.migrate_vt_columns
"""

import asyncio
import logging

from sqlalchemy import text
from app.database import init_db, get_session_sync

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def migrate():
    await init_db()
    session_maker = get_session_sync()

    async with session_maker() as session:
        try:
            # Check if columns already exist
            result = await session.execute(
                text("""
                    SELECT column_name FROM information_schema.columns
                    WHERE table_name = 'playlist_tracks'
                    AND column_name = 'vt_filename'
                """)
            )
            if result.scalar_one_or_none():
                logger.info("Columns already exist, skipping migration")
                return

            logger.info("Adding vt_filename column...")
            await session.execute(text("""
                ALTER TABLE playlist_tracks
                ADD COLUMN vt_filename VARCHAR(1024) DEFAULT NULL
            """))

            logger.info("Adding vt_intro_overlap column...")
            await session.execute(text("""
                ALTER TABLE playlist_tracks
                ADD COLUMN vt_intro_overlap FLOAT DEFAULT 0.0
            """))

            logger.info("Adding vt_outro_overlap column...")
            await session.execute(text("""
                ALTER TABLE playlist_tracks
                ADD COLUMN vt_outro_overlap FLOAT DEFAULT 0.0
            """))

            await session.commit()
            logger.info("Migration completed successfully!")
        except Exception as e:
            await session.rollback()
            logger.error(f"Migration failed: {e}")
            raise


if __name__ == "__main__":
    asyncio.run(migrate())
