"""
Migration: Add hook_in, hook_out columns (Float seconds, nullable)
to the music_tracks table for the Teaser Generator feature.

These columns store the start/end points of the musical hook (chorus/gancho)
in seconds, used by the teaser generator to extract short previews.

Run: docker compose exec -T backend python3 migrate_hook_columns.py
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
            # Check if hook_in column already exists
            result = await session.execute(
                text("""
                    SELECT column_name FROM information_schema.columns
                    WHERE table_name = 'music_tracks'
                    AND column_name = 'hook_in'
                """)
            )
            if result.scalar_one_or_none():
                logger.info("Columns hook_in/hook_out already exist, skipping migration")
                return

            logger.info("Adding hook_in column (Float, nullable)...")
            await session.execute(text("""
                ALTER TABLE music_tracks
                ADD COLUMN hook_in FLOAT DEFAULT NULL
            """))

            logger.info("Adding hook_out column (Float, nullable)...")
            await session.execute(text("""
                ALTER TABLE music_tracks
                ADD COLUMN hook_out FLOAT DEFAULT NULL
            """))

            await session.commit()
            logger.info("Migration completed successfully!")
            logger.info("Columns added: hook_in (FLOAT), hook_out (FLOAT)")
        except Exception as e:
            await session.rollback()
            logger.error(f"Migration failed: {e}")
            raise


if __name__ == "__main__":
    asyncio.run(migrate())
