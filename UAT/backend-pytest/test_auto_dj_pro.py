"""
Tests de Auto-DJ Pro: Separación Anti-Repetición, Pesos y Relojes Horarios (Fase 2).
"""

from datetime import datetime, timedelta
from httpx import AsyncClient

from app.database import get_session_sync
from app.models.models import MusicTrack, PlaybackLog, FormatClock
from app.services.playlist_generator import PlaylistGeneratorPro


class TestAutoDjPro:
    async def test_separation_rules_and_fallback(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        now = datetime.utcnow()
        # Create 2 tracks in category A: Artist1 (just played in PlaybackLog) and Artist2 (never played)
        async with get_session_sync()() as session:
            t1 = MusicTrack(
                filepath="/audio/uat_sep_1.mp3",
                filename="uat_sep_1.mp3",
                file_extension=".mp3",
                artist="Repeated Artist",
                title="Repeated Title",
                genre="Rock",
                bpm=120.0,
                category="A",
                weight=100,
                duration=180.0,
            )
            t2 = MusicTrack(
                filepath="/audio/uat_sep_2.mp3",
                filename="uat_sep_2.mp3",
                file_extension=".mp3",
                artist="Fresh Artist",
                title="Fresh Title",
                genre="Pop",
                bpm=95.0,
                category="A",
                weight=200,
                duration=180.0,
            )
            session.add_all([t1, t2])
            await session.flush()

            log = PlaybackLog(
                track_id=t1.id,
                filename=t1.filename,
                artist="Repeated Artist",
                title="Repeated Title",
                played_at=now - timedelta(minutes=2),
            )
            session.add(log)
            await session.commit()
            t1_id, t2_id, log_id = t1.id, t2.id, log.id

        try:
            gen = PlaylistGeneratorPro()
            gen.clock = ["A"]
            gen.min_artist_separation_min = 30
            gen.min_title_separation_min = 120
            gen.min_genre_separation_min = 15

            async with get_session_sync()() as session:
                picked = await gen.get_next_track(session)
                assert picked is not None
                assert picked.id == t2_id, "Debe evitar 'Repeated Artist' dentro de la ventana de separación"

                # Now log Fresh Artist too; fallback must still return a valid track instead of None
                session.add(
                    PlaybackLog(
                        track_id=t2_id,
                        filename="uat_sep_2.mp3",
                        artist="Fresh Artist",
                        title="Fresh Title",
                        played_at=now - timedelta(minutes=1),
                    )
                )
                await session.commit()
                fallback_picked = await gen.get_next_track(session)
                assert fallback_picked is not None
        finally:
            async with get_session_sync()() as session:
                for tid in (t1_id, t2_id):
                    obj = await session.get(MusicTrack, tid)
                    if obj:
                        await session.delete(obj)
                log_obj = await session.get(PlaybackLog, log_id)
                if log_obj:
                    await session.delete(log_obj)
                await session.commit()

    async def test_format_clock_crud_and_separation_settings(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        # Update settings with separation parameters
        put_res = await async_client.put(
            "/api/auto-dj/settings",
            headers=admin_headers,
            json={
                "enabled": False,
                "clock": ["A", "B"],
                "min_queue_size": 3,
                "min_artist_separation_min": 45,
                "min_title_separation_min": 90,
                "min_genre_separation_min": 20,
                "min_bpm_separation_min": 10,
                "bpm_tolerance": 8.0,
            },
        )
        assert put_res.status_code == 200

        status_res = await async_client.get("/api/auto-dj/status", headers=admin_headers)
        assert status_res.status_code == 200
        st = status_res.json()
        assert st["min_artist_separation_min"] == 45
        assert st["min_title_separation_min"] == 90
        assert st["min_genre_separation_min"] == 20

        # Create, list, and delete Format Clock
        c_res = await async_client.post(
            "/api/auto-dj/clocks",
            headers=admin_headers,
            json={
                "name": "Morning Drive",
                "hour_of_day": 8,
                "slots": ["A", "B", "C"],
                "backtiming_enabled": True,
                "enabled": True,
            },
        )
        assert c_res.status_code == 201
        clock_id = c_res.json()["id"]

        try:
            list_res = await async_client.get("/api/auto-dj/clocks", headers=admin_headers)
            assert list_res.status_code == 200
            assert any(c["id"] == clock_id for c in list_res.json()["clocks"])
        finally:
            del_res = await async_client.delete(f"/api/auto-dj/clocks/{clock_id}", headers=admin_headers)
            assert del_res.status_code == 200
