import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

from app.api.library import PFL_TRANSCODE_EXTENSIONS, _stream_transcoded_mp3
from app.services.library_scanner import (
    LibraryScanner,
    VIDEO_AUDIO_EXTENSIONS,
    probe_media_audio_metadata,
)


class TestVideoAudioSupport(unittest.IsolatedAsyncioTestCase):
    def test_all_13_extensions_registered(self):
        expected = {
            ".mp4", ".avi", ".webm", ".flv", ".mkv", ".mpg", ".mpeg",
            ".dat", ".wmv", ".divx", ".vob", ".m4v", ".mov",
        }
        self.assertTrue(expected.issubset(VIDEO_AUDIO_EXTENSIONS))
        self.assertTrue(expected.issubset(PFL_TRANSCODE_EXTENSIONS))

    async def test_rejects_video_without_audio_and_non_media_dat(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            silent_mp4 = Path(tmp_dir) / "silent_video.mp4"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-f", "lavfi", "-i", "color=c=black:s=160x120:d=1",
                    "-c:v", "mpeg4",
                    str(silent_mp4),
                ],
                check=True,
                capture_output=True,
            )

            non_media_dat = Path(tmp_dir) / "binary_data.dat"
            non_media_dat.write_bytes(b"\x00\x01\x02\x03not-a-video-file" * 50)

            self.assertIsNone(probe_media_audio_metadata(silent_mp4))
            self.assertIsNone(probe_media_audio_metadata(non_media_dat))

            mock_db = AsyncMock()
            scanner = LibraryScanner(mock_db)
            scanner._find_by_path = AsyncMock(return_value=None)

            self.assertEqual(await scanner._process_file(silent_mp4), "skipped_no_audio")
            self.assertEqual(await scanner._process_file(non_media_dat), "skipped_no_audio")
            mock_db.add.assert_not_called()

    async def test_indexes_video_with_audio_and_transcodes_pfl(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            av_mkv = Path(tmp_dir) / "concert_clip.mkv"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-f", "lavfi", "-i", "color=c=black:s=160x120:d=1",
                    "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                    "-t", "1",
                    "-c:v", "mpeg4",
                    "-c:a", "aac",
                    "-metadata", "title=Live Track",
                    "-metadata", "artist=Studio Band",
                    str(av_mkv),
                ],
                check=True,
                capture_output=True,
            )

            meta = probe_media_audio_metadata(av_mkv)
            self.assertIsNotNone(meta)
            self.assertEqual(meta["title"], "Live Track")
            self.assertEqual(meta["artist"], "Studio Band")
            self.assertGreater(meta["duration"], 0.5)
            self.assertEqual(meta["sample_rate"], 44100)

            chunks = []
            async for chunk in _stream_transcoded_mp3(av_mkv):
                chunks.append(chunk)
            mp3_bytes = b"".join(chunks)
            self.assertGreater(len(mp3_bytes), 500)
            self.assertTrue(
                mp3_bytes.startswith(b"ID3") or (mp3_bytes[0] == 0xFF and (mp3_bytes[1] & 0xE0) == 0xE0),
                f"Expected valid MP3 stream, got {mp3_bytes[:4]!r}",
            )


if __name__ == "__main__":
    unittest.main()
