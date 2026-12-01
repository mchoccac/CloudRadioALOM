import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

from mutagen.asf import ASF

from app.api.library import _stream_transcoded_mp3
from app.services.library_scanner import LibraryScanner, SUPPORTED_EXTENSIONS


class TestWmaSupport(unittest.IsolatedAsyncioTestCase):
    def test_wma_in_supported_extensions(self):
        self.assertIn(".wma", SUPPORTED_EXTENSIONS)
        self.assertIs(SUPPORTED_EXTENSIONS[".wma"], ASF)

    async def test_wma_metadata_extraction_and_pfl_transcode(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            wma_path = Path(tmp_dir) / "sample_track.wma"
            # Generate a real 1-second silent WMA file via ffmpeg
            proc = subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                    "-t", "1",
                    "-c:a", "wmav2",
                    str(wma_path),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(proc.returncode, 0)

            # Write ASF metadata tags
            asf = ASF(str(wma_path))
            asf["Title"] = ["Murió la Flor"]
            asf["Author"] = ["Ángeles Negros"]
            asf["WM/AlbumTitle"] = ["Éxitos"]
            asf["WM/Genre"] = ["Balada"]
            asf["WM/Year"] = ["1970"]
            asf["WM/TrackNumber"] = ["3"]
            asf.save()

            scanner = LibraryScanner(AsyncMock())
            meta = scanner._extract_metadata(wma_path)
            self.assertEqual(meta["title"], "Murió la Flor")
            self.assertEqual(meta["artist"], "Ángeles Negros")
            self.assertEqual(meta["album"], "Éxitos")
            self.assertEqual(meta["genre"], "Balada")
            self.assertEqual(meta["year"], "1970")
            self.assertEqual(meta["track_number"], 3)
            self.assertGreater(meta["duration"], 0.5)

            # Transcode on-the-fly to MP3 for PFL
            chunks = []
            async for chunk in _stream_transcoded_mp3(wma_path):
                chunks.append(chunk)
            mp3_bytes = b"".join(chunks)
            self.assertGreater(len(mp3_bytes), 500)
            self.assertTrue(
                mp3_bytes.startswith(b"ID3") or (mp3_bytes[0] == 0xFF and (mp3_bytes[1] & 0xE0) == 0xE0),
                f"Expected valid MP3 header, got {mp3_bytes[:4]!r}",
            )


if __name__ == "__main__":
    unittest.main()
