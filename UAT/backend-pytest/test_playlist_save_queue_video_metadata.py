"""
Tests UAT para Save/Replace Queue as Playlist con pistas de video (.webm/.mp4)
sin etiquetas ID3 (reproducción on-the-fly).
"""

import subprocess
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.database import get_session_sync
from app.services import playlist_service


class TestPlaylistSaveQueueVideoMetadata:
    async def test_save_replace_and_check_video_track_without_id3(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            video_path = Path(tmp_dir) / "Vicentico - No Te Apartes.webm"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-f", "lavfi", "-i", "color=c=black:s=160x120:d=1",
                    "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                    "-t", "1",
                    "-c:v", "libvpx",
                    "-c:a", "libopus",
                    str(video_path),
                ],
                check=True,
                capture_output=True,
            )

            sf = get_session_sync()
            async with sf() as session:
                queue_tracks = [
                    {
                        "filename": str(video_path),
                        "artist": "Unknown Artist",
                        "title": "Unknown Title",
                        "duration": 0.0,
                    }
                ]
                created = await playlist_service.save_current_queue_as_playlist(
                    session,
                    name="Video Fly Playlist",
                    tracks=queue_tracks,
                )
                assert created is not None
                pl_id = created["id"]

                # Replace queue in existing playlist with same un-tagged video track
                replaced = await playlist_service.replace_queue_in_playlist(
                    session,
                    playlist_id=pl_id,
                    tracks=queue_tracks,
                )
                assert replaced is not None

                saved_tracks = await playlist_service.get_playlist_tracks(
                    session, pl_id, check_files=True
                )
                assert len(saved_tracks) == 1
                assert saved_tracks[0]["filename"] == str(video_path)
                assert saved_tracks[0]["title"] == "Vicentico - No Te Apartes"
                assert saved_tracks[0]["file_exists"] is True
                assert saved_tracks[0]["duration"] > 0.5

                # Verify reload into engine queue preserves original video path for on-the-fly playback
                fake_engine = MagicMock()
                with patch("app.engine.radio_engine.get_engine", return_value=fake_engine):
                    loaded = await playlist_service.load_playlist_to_queue(
                        session, pl_id, clear_existing=True
                    )
                assert loaded["loaded_count"] == 1
                assert loaded["failed_count"] == 0
                fake_engine.add_to_queue.assert_called_once()
                assert fake_engine.add_to_queue.call_args.kwargs["filename"] == str(video_path)

                await playlist_service.delete_playlist(session, pl_id)
