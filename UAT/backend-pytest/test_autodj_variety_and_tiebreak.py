"""
Tests UAT para desempate aleatorio (func.random()), lookahead multi-estación
y separación de artistas en pistas sin etiquetas ID3 en Intelligent Auto-DJ.
"""

import json

from sqlalchemy import delete

from app.database import get_session_sync
from app.models.models import MusicTrack
from app.redis_client import get_redis
from app.services.playlist_generator import PlaylistGeneratorPro
from app.services.redis_queue import queue_key


class TestAutoDjVarietyAndTiebreak:
    async def test_random_tiebreak_avoids_single_artist_alphabetical_lock(self):
        sf = get_session_sync()
        gen = PlaylistGeneratorPro(station_id=1)
        created_ids = []

        try:
            created_tracks = []
            async with sf() as session:
                # Insert 60 tracks from "AAA Artist" first, then 20 distinct artists (all last_played=None)
                for i in range(60):
                    t = MusicTrack(
                        filepath=f"/musica/aaa/track_{i}.mp3",
                        filename=f"track_{i}.mp3",
                        file_extension=".mp3",
                        artist="AAA Artist",
                        title=f"AAA Song {i}",
                        category="A",
                        duration=180.0,
                        last_played=None,
                    )
                    session.add(t)
                    created_tracks.append(t)
                for i in range(20):
                    t = MusicTrack(
                        filepath=f"/musica/variety/artist_{i}.mp3",
                        filename=f"artist_{i}.mp3",
                        file_extension=".mp3",
                        artist=f"Variety Artist {i}",
                        title=f"Variety Song {i}",
                        category="A",
                        duration=180.0,
                        last_played=None,
                    )
                    session.add(t)
                    created_tracks.append(t)
                await session.commit()
                created_ids.extend(t.id for t in created_tracks if t.id)

            selected_artists = []
            async with sf() as session:
                for _ in range(10):
                    track = await gen.get_next_track(session)
                    assert track is not None
                    selected_artists.append(track.artist)

            # Must pick multiple distinct artists, not repeat "AAA Artist"
            assert len(set(selected_artists)) >= 8
        finally:
            async with sf() as session:
                await session.execute(delete(MusicTrack).where(MusicTrack.id.in_(created_ids)))
                await session.commit()

    async def test_lookahead_uses_station_queue_key_and_infers_unknown_artist(self):
        sf = get_session_sync()
        gen = PlaylistGeneratorPro(station_id=1)
        redis = get_redis()

        # _effective_artist distinguishes un-tagged files by "Artist - Title" prefix
        t1 = MusicTrack(
            filepath="/dwhelper/Vicentico - Tema 1.webm",
            filename="Vicentico - Tema 1.webm",
            file_extension=".webm",
            artist="Unknown Artist",
            title="Vicentico - Tema 1",
            category="A",
        )
        t2 = MusicTrack(
            filepath="/dwhelper/Chayanne - Tema 2.webm",
            filename="Chayanne - Tema 2.webm",
            file_extension=".webm",
            artist="Unknown Artist",
            title="Chayanne - Tema 2",
            category="A",
        )
        assert gen._effective_artist(t1) == "vicentico"
        assert gen._effective_artist(t2) == "chayanne"

        # Pre-populate station:1 queue in Redis with "Blocked Artist"
        if redis:
            await redis.delete(queue_key(1))
            await redis.rpush(
                queue_key(1),
                json.dumps({"artist": "Blocked Artist", "title": "Queued Song"}),
            )

        blocked_t = MusicTrack(
            filepath="/musica/blocked.mp3",
            filename="blocked.mp3",
            file_extension=".mp3",
            artist="Blocked Artist",
            title="Other Blocked Song",
            category="B",
            duration=180.0,
            last_played=None,
        )
        allowed_t = MusicTrack(
            filepath="/musica/allowed.mp3",
            filename="allowed.mp3",
            file_extension=".mp3",
            artist="Allowed Artist",
            title="Fresh Song",
            category="B",
            duration=180.0,
            last_played=None,
        )
        try:
            async with sf() as session:
                session.add_all([blocked_t, allowed_t])
                await session.commit()

            gen.clock = ["B"]
            gen.clock_index = 0
            async with sf() as session:
                picked = await gen.get_next_track(session)
                assert picked is not None
                assert picked.artist == "Allowed Artist"
        finally:
            if redis:
                await redis.delete(queue_key(1))
            async with sf() as session:
                await session.execute(
                    delete(MusicTrack).where(MusicTrack.id.in_([blocked_t.id, allowed_t.id]))
                )
                await session.commit()
