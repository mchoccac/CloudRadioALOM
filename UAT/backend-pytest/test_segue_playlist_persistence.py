"""
UAT tests verifying that Visual Segue Editor parameters
(offset_ms, duck_level, fade_in_ms, fade_out_ms, overlap_ms)
persist in PostgreSQL (playlist_tracks.segue_json) across
save_queue_as_playlist -> get_playlist_tracks -> load_playlist_to_queue.
"""

import tempfile
import uuid
import wave
from pathlib import Path
from unittest.mock import MagicMock, patch

from sqlalchemy import delete

from app.database import get_session_sync
from app.models.models import PlaylistDB, PlaylistTrackDB
from app.services.playlist_service import (
    get_playlist_tracks,
    load_playlist_to_queue,
    save_current_queue_as_playlist,
)


def _write_silence_wav(path: Path):
    rate = 44100
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(b"\x00" * (rate * 4))


class TestSeguePlaylistPersistence:
    async def test_save_and_reload_segue_params_in_postgresql(self):
        sf = get_session_sync()
        token = uuid.uuid4().hex[:8]
        playlist_id = None

        segue_params = {
            "vt_id": None,
            "offset_ms": 450,
            "duck_level": 0.15,
            "fade_in_ms": 500,
            "fade_out_ms": 600,
            "overlap_ms": 3200,
        }

        with tempfile.TemporaryDirectory() as tmp_dir:
            wav_path = Path(tmp_dir) / f"segue_persist_{token}.wav"
            _write_silence_wav(wav_path)

            try:
                async with sf() as db:
                    pl = await save_current_queue_as_playlist(
                        db,
                        name=f"SeguePL_{token}",
                        tracks=[
                            {
                                "filename": str(wav_path),
                                "artist": "Segue Artist",
                                "title": "Segue Track",
                                "duration": 1.0,
                                "segue": segue_params,
                            }
                        ],
                    )
                    playlist_id = pl["id"]

                    saved_tracks = await get_playlist_tracks(db, playlist_id, check_files=False)
                    assert len(saved_tracks) == 1
                    assert saved_tracks[0]["segue"] == segue_params

                    mock_engine = MagicMock()
                    with patch("app.engine.radio_engine.get_engine", return_value=mock_engine):
                        res = await load_playlist_to_queue(db, playlist_id, clear_existing=False)
                        assert res["loaded_count"] == 1
                        mock_engine.add_to_queue.assert_called_once()
                        assert mock_engine.add_to_queue.call_args.kwargs["segue"] == segue_params
            finally:
                if playlist_id:
                    async with sf() as db:
                        await db.execute(delete(PlaylistTrackDB).where(PlaylistTrackDB.playlist_id == playlist_id))
                        await db.execute(delete(PlaylistDB).where(PlaylistDB.id == playlist_id))
                        await db.commit()
