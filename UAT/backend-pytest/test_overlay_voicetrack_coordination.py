"""
UAT tests for coordinating Scheduled Events (overlay) and Voice Tracks
so they queue/defer cleanly instead of talking over each other.
"""

import asyncio
import threading
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

from app.engine.radio_engine import PlaybackState, RadioEngine, TrackData
from app.scheduler.scheduler import RadioScheduler, ScheduledEvent


def _make_bare_engine() -> RadioEngine:
    engine = RadioEngine.__new__(RadioEngine)
    engine._lock = threading.RLock()
    engine._vt_active = False
    engine._vt_triggered = False
    engine._cart_players = {}
    engine._state = PlaybackState.playing
    engine._queue = []
    engine._current_index = 0
    engine._duration = 120.0
    engine._position = 0.0
    engine._get_position = lambda: engine._position
    return engine


class TestOverlayVoiceTrackCoordination:
    def test_engine_voice_channel_helpers_and_imminent_window(self):
        engine = _make_bare_engine()
        track = TrackData(
            id="t1",
            filename="/audio/song.mp3",
            title="Song",
            artist="Artist",
            duration=120.0,
            voice_track_id="vt-1",
            vt_filename="vt_1.wav",
            vt_intro_overlap=4.0,
        )
        engine._queue = [track]

        # Far from VT trigger (trigger = 116s, pos = 100s) -> not imminent
        engine._position = 100.0
        assert engine.is_voice_track_active() is False
        assert engine.is_overlay_active() is False
        assert engine.is_voice_track_imminent(window_sec=5.0) is False

        # Within 5s guard window (pos = 112s >= 116 - 5) -> imminent
        engine._position = 112.0
        assert engine.is_voice_track_imminent(window_sec=5.0) is True

        # Active VT
        engine._vt_active = True
        assert engine.is_voice_track_active() is True

        # Active overlay cart
        mock_player = MagicMock()
        mock_player.is_running.return_value = True
        engine._cart_players["cart_1"] = {"player": mock_player}
        assert engine.is_overlay_active() is True

    def test_voice_track_trigger_defers_while_overlay_is_active(self):
        engine = _make_bare_engine()
        track = TrackData(
            id="t1",
            filename="/audio/song.mp3",
            title="Song",
            artist="Artist",
            duration=120.0,
            voice_track_id="vt-1",
            vt_filename="vt_1.wav",
            vt_intro_overlap=4.0,
        )
        engine._queue = [track]

        mock_player = MagicMock()
        mock_player.is_running.return_value = True
        engine._cart_players["cart_1"] = {"player": mock_player}

        # At trigger point (116s) with active overlay and >0.5s remaining -> defer VT
        assert engine._should_trigger_voice_track(track, position=116.5, duration=120.0) is False

        # Once overlay finishes -> trigger VT immediately
        mock_player.is_running.return_value = False
        assert engine._should_trigger_voice_track(track, position=117.0, duration=120.0) is True

        # Safety fallback near hard track end (<=0.5s left) -> do not stall
        mock_player.is_running.return_value = True
        assert engine._should_trigger_voice_track(track, position=119.6, duration=120.0) is True

    async def test_scheduler_defers_overlay_until_voice_track_finishes(self):
        scheduler = RadioScheduler()
        state = {"vt_active": True}

        engine = MagicMock()
        engine.get_status.return_value = MagicMock(is_playing=True)
        engine.is_voice_track_active.side_effect = lambda: state["vt_active"]
        engine.is_voice_track_imminent.return_value = False
        engine.is_overlay_active.return_value = False

        event = ScheduledEvent(
            id="ev-tts-overlay",
            name="Hourly Time",
            filename="",
            action="say_time_temp",
            hour=1,
            minute=0,
            overlay=True,
            enabled=True,
        )

        async def _release_vt():
            await asyncio.sleep(0.12)
            state["vt_active"] = False

        with (
            patch(
                "app.services.tts_announcer.get_tts_announcement",
                new=AsyncMock(return_value=("/tmp/tts.wav", {"temp": "22C"}, {"ducking_level": 0.2})),
            ),
            patch("app.database.get_session_sync") as mock_sf,
            patch.object(
                scheduler,
                "_wait_for_voice_channel_free",
                wraps=lambda eng: RadioScheduler._wait_for_voice_channel_free(
                    scheduler, eng, timeout_sec=2.0, guard_window_sec=5.0, poll_interval_sec=0.05
                ),
            ),
        ):
            mock_session = MagicMock()
            mock_session.__aenter__ = AsyncMock(return_value=mock_session)
            mock_session.__aexit__ = AsyncMock(return_value=None)
            mock_sf.return_value = MagicMock(return_value=mock_session)

            releaser = asyncio.create_task(_release_vt())
            await scheduler._execute_event(event, engine)
            await releaser

        engine.play_tts_announcement.assert_called_once_with(
            "/tmp/tts.wav", config={"ducking_level": 0.2}
        )

    async def test_scheduler_wait_respects_timeout_if_channel_never_frees(self):
        scheduler = RadioScheduler()
        engine = MagicMock()
        engine.is_voice_track_active.return_value = True
        engine.is_voice_track_imminent.return_value = False
        engine.is_overlay_active.return_value = False

        start = asyncio.get_running_loop().time()
        await scheduler._wait_for_voice_channel_free(
            engine, timeout_sec=0.15, guard_window_sec=5.0, poll_interval_sec=0.05
        )
        elapsed = asyncio.get_running_loop().time() - start
        assert 0.12 <= elapsed < 1.0

    def test_engine_is_teaser_active_detects_teaser_track(self):
        engine = _make_bare_engine()
        normal_track = TrackData(
            id="t-normal",
            filename="/audio/music/song.mp3",
            title="Normal Song",
            artist="Artist",
            duration=180.0,
        )
        teaser_track = TrackData(
            id="t-teaser",
            filename="/audio/teasers/teaser_12345.wav",
            title="🎵 Coming up... Song A + Song B",
            artist="ALOM",
            duration=15.0,
            is_scheduled=True,
        )

        engine._queue = [normal_track, teaser_track]
        engine._current_index = 0
        assert engine.is_teaser_active() is False

        engine._current_index = 1
        assert engine.is_teaser_active() is True

    async def test_scheduler_defers_overlay_until_teaser_finishes(self):
        scheduler = RadioScheduler()
        state = {"teaser_active": True}

        engine = MagicMock()
        engine.get_status.return_value = MagicMock(is_playing=True)
        engine.is_voice_track_active.return_value = False
        engine.is_voice_track_imminent.return_value = False
        engine.is_overlay_active.return_value = False
        engine.is_teaser_active.side_effect = lambda: state["teaser_active"]

        event = ScheduledEvent(
            id="ev-play-overlay",
            name="Station ID Overlay",
            filename="/audio/jingles/id.mp3",
            action="play",
            hour=1,
            minute=0,
            overlay=True,
            enabled=True,
        )

        async def _finish_teaser():
            await asyncio.sleep(0.12)
            state["teaser_active"] = False

        with patch.object(
            scheduler,
            "_wait_for_voice_channel_free",
            wraps=lambda eng: RadioScheduler._wait_for_voice_channel_free(
                scheduler, eng, timeout_sec=2.0, guard_window_sec=5.0, poll_interval_sec=0.05
            ),
        ):
            finisher = asyncio.create_task(_finish_teaser())
            await scheduler._execute_event(event, engine)
            await finisher

        engine.play_cart.assert_called_once()
