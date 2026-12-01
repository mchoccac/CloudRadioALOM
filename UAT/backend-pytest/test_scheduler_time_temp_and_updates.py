"""
Tests UAT del Scheduler para eventos `say_time_temp`, actualizaciones (`PUT /api/scheduler/{id}`),
eventos one-time con acciones no-play y ejecución no bloqueante en `_check_events`.
"""

import asyncio
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from httpx import AsyncClient

from app.scheduler.scheduler import RadioScheduler, ScheduledEvent, get_scheduler


class TestSchedulerTimeTempAndUpdates:
    async def test_recurring_say_time_temp_triggers_and_resets(self):
        sched = RadioScheduler()
        fake_engine = MagicMock()
        fake_engine.get_status.return_value = SimpleNamespace(is_playing=True)

        ev = ScheduledEvent(
            id="tt-rec-1",
            name="10_15PM",
            action="say_time_temp",
            filename=None,
            hour=23,
            minute=56,
            second=0,
            days_of_week=[0, 1, 2, 3, 4, 5, 6],
            overlay=False,
            insert_position="queue_after_current",
            enabled=True,
        )
        sched._events.append(ev)

        fake_tts = AsyncMock(return_value=("/tmp/fake_tts.wav", {"hour": 23, "minute": 56}, {"ducking_level": 0.2}))
        with patch("app.scheduler.scheduler.get_engine", return_value=fake_engine), \
             patch("app.services.tts_announcer.get_tts_announcement", fake_tts):
            # Trigger at exact scheduled minute
            await sched._check_events(datetime(2026, 11, 30, 23, 56, 2))
            await asyncio.sleep(0.05)

            assert ev._executed is True
            fake_tts.assert_awaited_once()
            fake_engine.insert_track.assert_called_once()
            fake_engine.play_tts_announcement.assert_not_called()

            # Same minute should not double-trigger
            await sched._check_events(datetime(2026, 11, 30, 23, 56, 10))
            await asyncio.sleep(0.05)
            assert fake_tts.await_count == 1

            # Next minute resets _executed flag
            await sched._check_events(datetime(2026, 11, 30, 23, 57, 0))
            assert ev._executed is False

    async def test_say_time_temp_respects_overlay_and_do_not_run_if_stopped(self):
        sched = RadioScheduler()
        fake_engine = MagicMock()
        fake_engine.get_status.return_value = SimpleNamespace(is_playing=False)

        ev_stopped = ScheduledEvent(
            id="tt-stop",
            name="Skip when stopped",
            action="say_time_temp",
            filename=None,
            hour=10,
            minute=0,
            overlay=True,
            do_not_run_if_stopped=True,
        )
        fake_tts = AsyncMock(return_value=("/tmp/fake_tts.wav", {}, {"ducking_level": 0.2}))
        with patch("app.services.tts_announcer.get_tts_announcement", fake_tts):
            await sched._execute_event(ev_stopped, fake_engine)
            fake_tts.assert_not_awaited()

            # When playing + overlay=True -> play_tts_announcement
            fake_engine.get_status.return_value = SimpleNamespace(is_playing=True)
            await sched._execute_event(ev_stopped, fake_engine)
            fake_tts.assert_awaited_once()
            fake_engine.play_tts_announcement.assert_called_once_with(
                "/tmp/fake_tts.wav", config={"ducking_level": 0.2}
            )

    async def test_one_time_event_preserves_say_time_temp_action(self):
        sched = RadioScheduler()
        fake_engine = MagicMock()
        fake_engine.get_status.return_value = SimpleNamespace(is_playing=True)

        target_dt = datetime(2026, 11, 30, 23, 58, 0)
        se = sched.add_one_time_event(
            name="OneTime TTS",
            filename="",
            scheduled_at=target_dt,
            overlay=True,
            action="say_time_temp",
            event_id="ot-tts-1",
        )
        assert se.action == "say_time_temp"
        assert se.id == "ot-tts-1"

        fake_tts = AsyncMock(return_value=("/tmp/ot.wav", {}, {"ducking_level": 0.2}))
        with patch("app.scheduler.scheduler.get_engine", return_value=fake_engine), \
             patch("app.services.tts_announcer.get_tts_announcement", fake_tts):
            await sched._check_events(datetime(2026, 11, 30, 23, 58, 3))
            await asyncio.sleep(0.05)

            assert se._executed is True
            assert se.enabled is False
            fake_engine.play_tts_announcement.assert_called_once()

    async def test_put_scheduler_update_preserves_all_in_memory_fields(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        create_res = await async_client.post(
            "/api/scheduler",
            headers=admin_headers,
            json={
                "name": "TimeTemp Check",
                "action": "say_time_temp",
                "hour": 22,
                "minute": 15,
                "days_of_week": "1111111",
                "enabled": True,
                "overlay": False,
                "insert_position": "queue_after_current",
                "do_not_run_if_stopped": False,
            },
        )
        assert create_res.status_code in (200, 201)
        event_id = create_res.json()["id"]

        put_res = await async_client.put(
            f"/api/scheduler/{event_id}",
            headers=admin_headers,
            json={
                "hour": 23,
                "minute": 56,
                "insert_position": "queue_top",
                "do_not_run_if_stopped": True,
                "run_immediately": True,
                "pause_playlist": True,
                "overlay": False,
            },
        )
        assert put_res.status_code == 200

        sched = get_scheduler()
        in_mem = next((e for e in sched.get_events() if e.id == event_id), None)
        assert in_mem is not None
        assert in_mem.hour == 23
        assert in_mem.minute == 56
        assert in_mem.action == "say_time_temp"
        assert in_mem.insert_position == "queue_top"
        assert in_mem.do_not_run_if_stopped is True
        assert in_mem.run_immediately is True
        assert in_mem.pause_playlist is True
        assert in_mem.overlay is False

        await async_client.delete(f"/api/scheduler/{event_id}", headers=admin_headers)
