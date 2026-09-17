"""
Migration: Create teasers table for persisting generated teasers.
Run inside the backend container:
    docker compose exec backend python migrate_teasers_table.py
"""

import asyncio
import logging

from app.database import init_db, close_db, Base
from app.models.models import TeaserDB

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def migrate():
    logger.info("Initializing database engine...")
    await init_db()
    
    # Base.metadata.create_all is called inside init_db, which picks up
    # all imported models (including TeaserDB since we imported it above).
    # If the table already exists, SQLAlchemy's create_all is a no-op.
    logger.info("✅ teasers table created/verified successfully!")
    
    await close_db()


if __name__ == "__main__":
    asyncio.run(migrate())
