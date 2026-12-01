"""
UAT tests for automatic cue point hydration from PostgreSQL (MusicTrack)
into RadioEngine and Saved Playlists (load_playlist_to_queue).
"""

import tempfile
import threading
import uuid
import wave
from pathlib import Path
from unittest.mock import MagicMock, patch

from sqlalchemy import delete

from app.database import get_session_sync
from app.engine.radio_engine import RadioEngine, TrackData
from app.models.models import MusicTrack, PlaylistDB, PlaylistTrackDB
from app.services.playlist_service import load_playlist_to_queue


def _write_silence_wav(path: Path, duration_sec: float = 1.0):
    rate = 44100
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(b"\x00" * (rate * 4))


class TestAutoHydrateCuePoints:
    async def test_async_hydrate_track_cue_points_reads_db_values(self):
        sf = get_session_sync()
        token = uuid.uuid4().hex[:8]
        filepath = f"/audio/hydrate_{token}.mp3"
        track_id = None

        async with sf() as db:
            tr = MusicTrack(
                station_id=1,
                filepath=filepath,
                filename=f"hydrate_{token}.mp3",
                file_extension=".mp3",
                artist="Hydrate Artist",
                title="Hydrate Title",
                duration=200.0,
                cue_in_ms=14000,
                intro_ms=22000,
                mix_out_ms=191000,
                cue_out_ms=195000,
            )
            db.add(tr)
            await db.commit()
            await db.refresh(tr)
            track_id = tr.id

        engine = RadioEngine.__new__(RadioEngine)
        engine.station_id = 1
        engine._lock = threading.RLock()
        engine._current_index = 0
        # Stale TrackData sitting in queue with cue_in_ms=0
        stale = TrackData(id="old-local-id", filename=filepath, cue_in_ms=0)
        engine._queue = [stale]

        try:
            await engine.async_hydrate_index_cue_points(0)
            assert stale.cue_in_ms == 14000
            assert stale.intro_ms == 22000
            assert stale.mix_out_ms == 191000
            assert stale.cue_out_ms == 195000
        finally:
            if track_id:
                async with sf() as db:
                    await db.execute(delete(MusicTrack).where(MusicTrack.id == track_id))
                    await db.commit()

    async def test_load_playlist_to_queue_hydrates_cue_points(self):
        sf = get_session_sync()
        token = uuid.uuid4().hex[:8]
        track_id = None
        playlist_id = None

        with tempfile.TemporaryDirectory() as tmp_dir:
            wav_path = Path(tmp_dir) / f"pl_hydrate_{token}.wav"
            _write_silence_wav(wav_path)

            async with sf() as db:
                tr = MusicTrack(
                    station_id=1,
                    filepath=str(wav_path),
                    filename=wav_path.name,
                    file_extension=".wav",
                    artist="PL Artist",
                    title="PL Title",
                    duration=1.0,
                    cue_in_ms=14000,
                    intro_ms=18000,
                    mix_out_ms=170000,
                    cue_out_ms=175000,
                )
                db.add(tr)

                pl = PlaylistDB(id=str(uuid.uuid4()), name=f"PL_{token}")
                db.add(pl)
                await db.flush()
                playlist_id = pl.id

                pt = PlaylistTrackDB(
                    id=str(uuid.uuid4()),
                    playlist_id=playlist_id,
                    position=0,
                    filename=str(wav_path),
                    artist="PL Artist",
                    title="PL Title",
                    duration=1.0,
                )
                db.add(pt)
                await db.commit()
                await db.refresh(tr)
                track_id = tr.id

            mock_engine = MagicMock()
            try:
                async with sf() as db:
                    with patch("app.engine.radio_engine.get_engine", return_value=mock_engine):
                        res = await load_playlist_to_queue(db, playlist_id, clear_existing=False)
                        assert res["loaded_count"] == 1
                        mock_engine.add_to_queue.assert_called_once()
                        kwargs = mock_engine.add_to_queue.call_args.kwargs
                        assert kwargs["cue_in_ms"] == 14000
                        assert kwargs["intro_ms"] == 18000
                        assert kwargs["mix_out_ms"] == 170000
                        assert kwargs["cue_out_ms"] == 175000
            finally:
                async with sf() as db:
                    if playlist_id:
                        await db.execute(delete(PlaylistTrackDB).where(PlaylistTrackDB.playlist_id == playlist_id))
                        await db.execute(delete(PlaylistDB).where(PlaylistDB.id == playlist_id))
                    if track_id:
                        await db.execute(delete(MusicTrack).where(MusicTrack.id == track_id))
                    await db.commit()
