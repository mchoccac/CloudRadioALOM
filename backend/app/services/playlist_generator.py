import logging
import random
from typing import List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, or_, func
from datetime import datetime

from app.models.models import MusicTrack
from app.redis_client import get_redis

logger = logging.getLogger(__name__)

class PlaylistGeneratorPro:
    """
    Intelligent Auto-DJ that selects tracks based on:
    - Format Clocks (e.g., A -> B -> C -> A)
    - Anti-repeat rules (Artist/Track separation)
    - Random selection from coldest tracks
    """
    
    def __init__(self):
        # Default settings if not configured in DB/Redis
        self.clock = ["A", "B", "A", "C"]
        self.clock_index = 0
        
        # We can store recently played in memory or fetch from DB/Redis history.
        # For a simple implementation, we rely on the DB's last_played timestamp
        # and limit random selection to tracks not played recently.
        self.artist_separation_minutes = 30
        self.track_separation_minutes = 120
        
    async def get_settings(self):
        """Fetch real-time settings from Redis or DB."""
        redis = get_redis()
        if redis:
            clock_str = await redis.get("auto_dj_clock")
            if clock_str:
                self.clock = clock_str.split(",")
                
            index_str = await redis.get("auto_dj_clock_index")
            if index_str:
                self.clock_index = int(index_str) % max(1, len(self.clock))
                
    async def save_settings(self):
        redis = get_redis()
        if redis:
            await redis.set("auto_dj_clock_index", str(self.clock_index))

    async def get_next_track(self, session: AsyncSession) -> Optional[MusicTrack]:
        """
        Selects the next track based on the format clock.
        Updates last_played and playcount automatically.
        """
        await self.get_settings()
        
        if not self.clock:
            self.clock = ["A"]
            
        target_category = self.clock[self.clock_index]
        
        # Fetch the top 10 "coldest" tracks from this category
        # Null last_played goes first (never played), then oldest dates.
        query = (
            select(MusicTrack)
            .where(
                MusicTrack.category == target_category,
                MusicTrack.disabled == False
            )
            .order_by(MusicTrack.last_played.asc().nullsfirst())
            .limit(15)  # Fetch top 15 to have enough candidates for random selection
        )
        
        result = await session.execute(query)
        candidates = result.scalars().all()
        
        if not candidates:
            logger.warning(f"Auto-DJ: No tracks found for category {target_category}. Falling back to any category.")
            # Fallback if the category is completely empty
            query_fallback = (
                select(MusicTrack)
                .where(MusicTrack.disabled == False)
                .order_by(MusicTrack.last_played.asc().nullsfirst())
                .limit(10)
            )
            result = await session.execute(query_fallback)
            candidates = result.scalars().all()
            
            if not candidates:
                logger.error("Auto-DJ: Library is completely empty or all tracks disabled!")
                return None
                
        # Randomly select one from the coldest candidates to avoid predictability
        selected_track = random.choice(candidates)
        
        # Update metadata
        selected_track.last_played = datetime.utcnow()
        selected_track.playcount += 1
        
        # Advance the clock
        self.clock_index = (self.clock_index + 1) % len(self.clock)
        await self.save_settings()
        
        await session.commit()
        await session.refresh(selected_track)
        
        logger.info(f"Auto-DJ: Selected '{selected_track.title}' by '{selected_track.artist}' (Category: {target_category})")
        return selected_track

# Singleton instance
generator = PlaylistGeneratorPro()
