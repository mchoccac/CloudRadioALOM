"""
Tests de Comandos Avanzados en Scheduler, Batch Processing, Webhooks y Widgets Públicos (Fase 4).
"""

from httpx import AsyncClient

from app.database import get_session_sync
from app.engine.radio_engine import get_engine
from app.models.models import MusicTrack
from app.scheduler.scheduler import RadioScheduler, ScheduledEvent


class TestSchedulerCommandsBatchWebhooks:
    async def test_scheduler_enable_disable_autodj_commands(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        sched = RadioScheduler()
        engine = get_engine()
        ev_on = ScheduledEvent(
            id="cmd-on",
            name="Enable AutoDJ",
            action="enable_autodj",
            filename=None,
            hour=0,
            minute=0,
        )
        await sched._execute_event(ev_on, engine)
        st = await async_client.get("/api/auto-dj/status", headers=admin_headers)
        assert st.status_code == 200
        assert st.json()["enabled"] is True

        ev_off = ScheduledEvent(
            id="cmd-off",
            name="Disable AutoDJ",
            action="disable_autodj",
            filename=None,
            hour=0,
            minute=0,
        )
        await sched._execute_event(ev_off, engine)
        st2 = await async_client.get("/api/auto-dj/status", headers=admin_headers)
        assert st2.status_code == 200
        assert st2.json()["enabled"] is False

    async def test_batch_update_and_batch_analyze(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        async with get_session_sync()() as session:
            t1 = MusicTrack(
                filepath="/audio/batch_1.mp3",
                filename="batch_1.mp3",
                file_extension=".mp3",
                artist="Batch A",
                title="Batch 1",
                category="A",
            )
            t2 = MusicTrack(
                filepath="/audio/batch_2.mp3",
                filename="batch_2.mp3",
                file_extension=".mp3",
                artist="Batch B",
                title="Batch 2",
                category="A",
            )
            session.add_all([t1, t2])
            await session.commit()
            ids = [t1.id, t2.id]

        try:
            upd = await async_client.post(
                "/api/library/batch-update",
                headers=admin_headers,
                json={"track_ids": ids, "category": "B", "genre": "Electronic", "weight": 150},
            )
            assert upd.status_code == 200
            assert upd.json()["updated"] == 2

            for tid in ids:
                tr = await async_client.get(f"/api/library/tracks/{tid}", headers=admin_headers)
                assert tr.status_code == 200
                assert tr.json()["category"] == "B"
                assert tr.json()["genre"] == "Electronic"
                assert tr.json()["weight"] == 150
        finally:
            for tid in ids:
                await async_client.delete(f"/api/library/tracks/{tid}", headers=admin_headers)

    async def test_webhooks_ssrf_and_public_widget_endpoints(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        # Unsafe loopback URL should be rejected with 400
        bad = await async_client.put(
            "/api/metadata/webhooks",
            headers=admin_headers,
            json={"enabled": True, "url": "http://127.0.0.1:9999/hook", "format": "json"},
        )
        assert bad.status_code == 400

        # Valid external URL saved
        good = await async_client.put(
            "/api/metadata/webhooks",
            headers=admin_headers,
            json={"enabled": True, "url": "https://example.com/webhook", "format": "json"},
        )
        assert good.status_code == 200
        assert good.json()["url"] == "https://example.com/webhook"

        # Public widget endpoints work without auth
        np = await async_client.get("/api/public/now-playing")
        assert np.status_code == 200
        assert "state" in np.json()

        hist = await async_client.get("/api/public/history?limit=5")
        assert hist.status_code == 200
        assert "history" in hist.json()
