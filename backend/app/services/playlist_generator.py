import json
import logging
import random
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional, Dict, Any

from sqlalchemy import select, or_, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import MusicTrack, PlaybackLog, FormatClock, FileType
from app.redis_client import get_redis

logger = logging.getLogger(__name__)


ROTATION_TIER_MULTIPLIERS = {
    "power": 3.0,
    "recurrent": 2.0,
    "standard": 1.5,
    "gold": 1.0,
}


def compute_effective_weight(track: Any) -> float:
    """Compute effective selection weight combining track weight and rotation tier."""
    base = max(1, int(getattr(track, "weight", 100) or 100))
    tier = str(getattr(track, "rotation_tier", "standard") or "standard").lower()
    mult = ROTATION_TIER_MULTIPLIERS.get(tier, 1.5)
    return base * mult


class PlaylistGeneratorPro:
    """
    Intelligent Auto-DJ that selects tracks based on:
    - Hourly Format Clocks (or fallback default clock)
    - Strict anti-repeat separation rules (Artist, Title, Genre, BPM)
    - Weighted selection among coldest eligible tracks with progressive fallback
    """

    def __init__(self, station_id: int = 1):
        self.station_id = station_id
        self.clock = ["A", "B", "A", "C"]
        self.clock_index = 0
        self.min_artist_separation_min = 30
        self.min_title_separation_min = 120
        self.min_genre_separation_min = 15
        self.min_bpm_separation_min = 0
        self.bpm_tolerance = 10.0
        self._recent_selected_artists: deque[str] = deque(maxlen=15)

    async def get_settings(self):
        """Fetch real-time settings from Redis."""
        from app.services.redis_queue import (
            autodj_clock_key,
            autodj_clock_index_key,
            autodj_sep_key,
        )
        redis = get_redis()
        if not redis:
            return

        clock_str = await redis.get(autodj_clock_key(self.station_id))
        if isinstance(clock_str, (bytes, bytearray)):
            clock_str = clock_str.decode()
        if clock_str:
            self.clock = [c for c in clock_str.split(",") if c]

        index_str = await redis.get(autodj_clock_index_key(self.station_id))
        if index_str:
            self.clock_index = int(index_str) % max(1, len(self.clock))

        for suffix, attr, cast in [
            ("artist_sep_min", "min_artist_separation_min", int),
            ("title_sep_min", "min_title_separation_min", int),
            ("genre_sep_min", "min_genre_separation_min", int),
            ("bpm_sep_min", "min_bpm_separation_min", int),
            ("bpm_tolerance", "bpm_tolerance", float),
        ]:
            val = await redis.get(autodj_sep_key(self.station_id, suffix))
            if val is not None:
                try:
                    setattr(self, attr, cast(val))
                except (ValueError, TypeError):
                    pass

    async def save_settings(self):
        from app.services.redis_queue import autodj_clock_index_key
        redis = get_redis()
        if redis:
            await redis.set(autodj_clock_index_key(self.station_id), str(self.clock_index))

    async def _resolve_active_clock(self, session: AsyncSession) -> tuple[List[str], bool]:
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
                    return [str(s) for s in slots], bool(hourly_clock.backtiming_enabled)
            except json.JSONDecodeError:
                pass
        return self.clock or ["A"], False

    @staticmethod
    def _is_daypart_allowed(track: MusicTrack, now: datetime) -> bool:
        """Check 24x7 dayparting grid if enabled on track."""
        if not getattr(track, "dayparting_enabled", False):
            return True
        raw = getattr(track, "dayparting_hours", "") or ""
        if not raw:
            return True
        try:
            grid = json.loads(raw) if raw.strip().startswith("[") else None
            if isinstance(grid, list):
                if len(grid) == 24:
                    return bool(grid[now.hour])
                if len(grid) == 168:
                    idx = ((now.weekday() + 1) % 7) * 24 + now.hour
                    return bool(grid[idx])
        except Exception:
            pass
        if len(raw) == 24:
            return raw[now.hour] == "1"
        if len(raw) == 168:
            idx = ((now.weekday() + 1) % 7) * 24 + now.hour
            return raw[idx] == "1"
        return True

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

    @staticmethod
    def _effective_artist(track_or_dict: Any) -> str:
        """Resolve artist for separation rules, inferring from filename/folder when ID3 is missing."""
        if isinstance(track_or_dict, dict):
            raw_artist = (track_or_dict.get("artist") or "").strip().lower()
            filename = track_or_dict.get("filename") or ""
            filepath = track_or_dict.get("filepath") or filename
        else:
            raw_artist = (getattr(track_or_dict, "artist", None) or "").strip().lower()
            filename = getattr(track_or_dict, "filename", None) or ""
            filepath = getattr(track_or_dict, "filepath", None) or filename

        if raw_artist and raw_artist != "unknown artist":
            return raw_artist

        stem = Path(filename or filepath).stem
        if " - " in stem:
            inferred = stem.split(" - ", 1)[0].strip().lower()
            if inferred:
                return inferred

        parent = Path(filepath).parent.name.strip().lower() if filepath else ""
        return parent or "unknown artist"

    def _filter_candidates(
        self,
        candidates: List[MusicTrack],
        history: Dict[str, Any],
        enforce_artist_title: bool = True,
        enforce_genre_bpm: bool = True,
    ) -> List[MusicTrack]:
        eligible = []
        for t in candidates:
            artist_l = self._effective_artist(t)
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
        """Select the next track obeying Format Clock, FileType, dayparting, queue lookahead, and backtiming."""
        await self.get_settings()
        active_clock, backtiming = await self._resolve_active_clock(session)
        target_category = active_clock[self.clock_index % len(active_clock)]
        now = datetime.utcnow()

        date_filter = and_date_valid(now)
        music_ft_filter = or_(MusicTrack.file_type_id.is_(None), FileType.treat_as_music == True)
        query = (
            select(MusicTrack)
            .outerjoin(FileType, MusicTrack.file_type_id == FileType.id)
            .where(MusicTrack.category == target_category, MusicTrack.disabled == False, music_ft_filter, *date_filter)
            .order_by(MusicTrack.last_played.asc().nullsfirst(), func.random())
            .limit(100)
        )
        candidates = (await session.execute(query)).scalars().all()

        if not candidates:
            logger.warning(f"Auto-DJ: No tracks in category {target_category}, falling back to any music category.")
            query_fb = (
                select(MusicTrack)
                .outerjoin(FileType, MusicTrack.file_type_id == FileType.id)
                .where(MusicTrack.disabled == False, music_ft_filter, *date_filter)
                .order_by(MusicTrack.last_played.asc().nullsfirst(), func.random())
                .limit(100)
            )
            candidates = (await session.execute(query_fb)).scalars().all()

        if not candidates:
            logger.error("Auto-DJ: Library is empty or all tracks disabled!")
            return None

        # Enforce 24x7 dayparting grid (fallback to unfiltered if all blocked)
        daypart_candidates = [t for t in candidates if self._is_daypart_allowed(t, now)]
        if daypart_candidates:
            candidates = daypart_candidates

        history = await self._get_recent_history(session, now)
        if self.min_artist_separation_min > 0:
            history["artists"].update(self._recent_selected_artists)

        # Lookahead: also block artists/titles already sitting in station queue
        redis = get_redis()
        if redis:
            try:
                from app.services.redis_queue import queue_key
                queued_raw = await redis.lrange(queue_key(self.station_id), 0, -1)
                if not queued_raw:
                    queued_raw = await redis.lrange("radio_queue", 0, -1)
                for raw_item in queued_raw:
                    qd = json.loads(raw_item)
                    eff_artist = self._effective_artist(qd)
                    if eff_artist:
                        history["artists"].add(eff_artist)
                    if qd.get("title"):
                        history["titles"].add(qd["title"].strip().lower())
            except Exception:
                pass

        # Progressive relaxation: strict -> relax genre/BPM -> relax artist/title
        pool = self._filter_candidates(candidates, history, enforce_artist_title=True, enforce_genre_bpm=True)
        if not pool:
            pool = self._filter_candidates(candidates, history, enforce_artist_title=True, enforce_genre_bpm=False)
        if not pool:
            pool = list(candidates)

        # Backtiming: if near top of hour (< 600s), prefer tracks fitting remaining seconds
        if backtiming:
            sec_to_hour = (60 - now.minute) * 60 - now.second
            if 20 <= sec_to_hour <= 600:
                pool = sorted(pool, key=lambda t: abs((t.duration or 180.0) - sec_to_hour))

        # Weighted selection among coldest eligible candidates (top 15)
        cold_pool = pool[:15]
        weights = [compute_effective_weight(t) for t in cold_pool]
        selected_track = random.choices(cold_pool, weights=weights, k=1)[0]

        selected_track.last_played = now
        selected_track.playcount += 1
        eff_selected_artist = self._effective_artist(selected_track)
        if eff_selected_artist:
            self._recent_selected_artists.append(eff_selected_artist)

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
