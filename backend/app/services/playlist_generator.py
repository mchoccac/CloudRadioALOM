import json
import logging
import random
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any

from sqlalchemy import select, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import MusicTrack, PlaybackLog, FormatClock
from app.redis_client import get_redis

logger = logging.getLogger(__name__)


class PlaylistGeneratorPro:
    """
    Intelligent Auto-DJ that selects tracks based on:
    - Hourly Format Clocks (or fallback default clock)
    - Strict anti-repeat separation rules (Artist, Title, Genre, BPM)
    - Weighted selection among coldest eligible tracks with progressive fallback
    """

    def __init__(self):
        self.clock = ["A", "B", "A", "C"]
        self.clock_index = 0
        self.min_artist_separation_min = 30
        self.min_title_separation_min = 120
        self.min_genre_separation_min = 15
        self.min_bpm_separation_min = 0
        self.bpm_tolerance = 10.0

    async def get_settings(self):
        """Fetch real-time settings from Redis."""
        redis = get_redis()
        if not redis:
            return

        clock_str = await redis.get("auto_dj_clock")
        if isinstance(clock_str, (bytes, bytearray)):
            clock_str = clock_str.decode()
        if clock_str:
            self.clock = [c for c in clock_str.split(",") if c]

        index_str = await redis.get("auto_dj_clock_index")
        if index_str:
            self.clock_index = int(index_str) % max(1, len(self.clock))

        for key, attr, cast in [
            ("auto_dj_artist_sep_min", "min_artist_separation_min", int),
            ("auto_dj_title_sep_min", "min_title_separation_min", int),
            ("auto_dj_genre_sep_min", "min_genre_separation_min", int),
            ("auto_dj_bpm_sep_min", "min_bpm_separation_min", int),
            ("auto_dj_bpm_tolerance", "bpm_tolerance", float),
        ]:
            val = await redis.get(key)
            if val is not None:
                try:
                    setattr(self, attr, cast(val))
                except (ValueError, TypeError):
                    pass

    async def save_settings(self):
        redis = get_redis()
        if redis:
            await redis.set("auto_dj_clock_index", str(self.clock_index))

    async def _resolve_active_clock(self, session: AsyncSession) -> List[str]:
        """Use hourly FormatClock if defined and enabled for the current hour."""
        current_hour = datetime.now().hour
        res = await session.execute(
            select(FormatClock)
            .where(FormatClock.enabled == True, FormatClock.hour_of_day == current_hour)
            .limit(1)
        )
        hourly_clock = res.scalar_one_or_none()
        if hourly_clock and hourly_clock.slots_json:
            try:
                slots = json.loads(hourly_clock.slots_json)
                if isinstance(slots, list) and slots:
                    return [str(s) for s in slots]
            except json.JSONDecodeError:
                pass
        return self.clock or ["A"]

    async def _get_recent_history(self, session: AsyncSession, now: datetime) -> Dict[str, Any]:
        """Query PlaybackLog within the maximum separation window."""
        max_window = max(
            self.min_artist_separation_min,
            self.min_title_separation_min,
            self.min_genre_separation_min,
            self.min_bpm_separation_min,
        )
        if max_window <= 0:
            return {"artists": set(), "titles": set(), "genres": set(), "recent_bpms": []}

        cutoff = now - timedelta(minutes=max_window)
        res = await session.execute(
            select(PlaybackLog.artist, PlaybackLog.title, PlaybackLog.played_at, PlaybackLog.track_id)
            .where(PlaybackLog.played_at >= cutoff)
            .order_by(PlaybackLog.played_at.desc())
        )
        rows = res.all()

        blocked_artists = set()
        blocked_titles = set()
        recent_track_ids = []

        for artist, title, played_at, track_id in rows:
            played_naive = played_at.replace(tzinfo=None) if played_at.tzinfo else played_at
            age_min = (now - played_naive).total_seconds() / 60.0
            if artist and age_min <= self.min_artist_separation_min:
                blocked_artists.add(artist.strip().lower())
            if title and age_min <= self.min_title_separation_min:
                blocked_titles.add(title.strip().lower())
            if track_id and age_min <= max(self.min_genre_separation_min, self.min_bpm_separation_min):
                recent_track_ids.append((track_id, age_min))

        blocked_genres = set()
        recent_bpms = []
        if recent_track_ids:
            ids_only = list({tid for tid, _ in recent_track_ids})
            t_res = await session.execute(
                select(MusicTrack.id, MusicTrack.genre, MusicTrack.bpm).where(MusicTrack.id.in_(ids_only))
            )
            track_meta = {tid: (genre, bpm) for tid, genre, bpm in t_res.all()}
            for tid, age_min in recent_track_ids:
                meta = track_meta.get(tid)
                if not meta:
                    continue
                genre, bpm = meta
                if genre and age_min <= self.min_genre_separation_min:
                    blocked_genres.add(genre.strip().lower())
                if bpm and bpm > 0 and age_min <= self.min_bpm_separation_min:
                    recent_bpms.append(bpm)

        return {
            "artists": blocked_artists,
            "titles": blocked_titles,
            "genres": blocked_genres,
            "recent_bpms": recent_bpms,
        }

    def _filter_candidates(
        self,
        candidates: List[MusicTrack],
        history: Dict[str, Any],
        enforce_artist_title: bool = True,
        enforce_genre_bpm: bool = True,
    ) -> List[MusicTrack]:
        eligible = []
        for t in candidates:
            artist_l = (t.artist or "").strip().lower()
            title_l = (t.title or "").strip().lower()
            genre_l = (t.genre or "").strip().lower()

            if enforce_artist_title:
                if artist_l and artist_l in history["artists"]:
                    continue
                if title_l and title_l in history["titles"]:
                    continue

            if enforce_genre_bpm:
                if genre_l and genre_l in history["genres"]:
                    continue
                if t.bpm and t.bpm > 0 and history["recent_bpms"]:
                    if any(abs(t.bpm - rb) <= self.bpm_tolerance for rb in history["recent_bpms"]):
                        continue

            eligible.append(t)
        return eligible

    async def get_next_track(self, session: AsyncSession) -> Optional[MusicTrack]:
        """Select the next track obeying Format Clock, separation rules, and weights."""
        await self.get_settings()
        active_clock = await self._resolve_active_clock(session)
        target_category = active_clock[self.clock_index % len(active_clock)]
        now = datetime.utcnow()

        date_filter = and_date_valid(now)
        query = (
            select(MusicTrack)
            .where(MusicTrack.category == target_category, MusicTrack.disabled == False, *date_filter)
            .order_by(MusicTrack.last_played.asc().nullsfirst())
            .limit(50)
        )
        candidates = (await session.execute(query)).scalars().all()

        if not candidates:
            logger.warning(f"Auto-DJ: No tracks in category {target_category}, falling back to any category.")
            query_fb = (
                select(MusicTrack)
                .where(MusicTrack.disabled == False, *date_filter)
                .order_by(MusicTrack.last_played.asc().nullsfirst())
                .limit(50)
            )
            candidates = (await session.execute(query_fb)).scalars().all()

        if not candidates:
            logger.error("Auto-DJ: Library is empty or all tracks disabled!")
            return None

        history = await self._get_recent_history(session, now)

        # Progressive relaxation: strict -> relax genre/BPM -> relax artist/title
        pool = self._filter_candidates(candidates, history, enforce_artist_title=True, enforce_genre_bpm=True)
        if not pool:
            pool = self._filter_candidates(candidates, history, enforce_artist_title=True, enforce_genre_bpm=False)
        if not pool:
            pool = list(candidates)

        # Weighted selection among coldest eligible candidates (top 15)
        cold_pool = pool[:15]
        weights = [max(1, int(getattr(t, "weight", 100) or 100)) for t in cold_pool]
        selected_track = random.choices(cold_pool, weights=weights, k=1)[0]

        selected_track.last_played = now
        selected_track.playcount += 1

        self.clock_index = (self.clock_index + 1) % len(active_clock)
        await self.save_settings()
        await session.commit()
        await session.refresh(selected_track)

        logger.info(
            f"Auto-DJ: Selected '{selected_track.title}' by '{selected_track.artist}' (Cat={target_category})"
        )
        return selected_track


def and_date_valid(now: datetime):
    return [
        or_(MusicTrack.start_date.is_(None), MusicTrack.start_date <= now),
        or_(MusicTrack.end_date.is_(None), MusicTrack.end_date >= now),
    ]


# Singleton instance
generator = PlaylistGeneratorPro()
