import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from app.services import scan_state
from app.services.library_scanner import LibraryScanner


class _DummyResult:
    def __init__(self, obj):
        self._obj = obj

    def scalar_one_or_none(self):
        return self._obj


class _DummySession:
    def __init__(self, store: dict):
        self._store = store
        self.commits = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def execute(self, stmt):
        compiled = str(stmt.compile(compile_kwargs={"literal_binds": True}))
        key = None
        for k in (
            scan_state.SCAN_LIBRARY_STATE_KEY,
            scan_state.SCAN_LUFS_STATE_KEY,
            scan_state.SCAN_BPM_STATE_KEY,
        ):
            if k in compiled:
                key = k
                break
        return _DummyResult(self._store.get(key))

    def add(self, obj):
        self._store[obj.key] = obj

    async def commit(self):
        self.commits += 1


class TestResumableScans(unittest.IsolatedAsyncioTestCase):
    async def test_scan_state_lifecycle(self):
        store = {}

        def factory():
            return _DummySession(store)

        started = await scan_state.mark_scan_started(
            factory, scan_state.SCAN_LUFS_STATE_KEY, {"max_workers": 4}
        )
        self.assertTrue(started["active"])
        self.assertEqual(started["max_workers"], 4)
        self.assertTrue(started["last_started_at"])
        self.assertNotIn("last_completed_at", started)

        resumed = await scan_state.mark_scan_started(
            factory,
            scan_state.SCAN_LUFS_STATE_KEY,
            {"max_workers": 4},
            preserve_started_at=True,
        )
        self.assertEqual(resumed["last_started_at"], started["last_started_at"])

        completed = await scan_state.mark_scan_completed(factory, scan_state.SCAN_LUFS_STATE_KEY)
        self.assertFalse(completed["active"])
        self.assertTrue(completed["last_completed_at"])

        read_back = await scan_state.get_scan_state(factory, scan_state.SCAN_LUFS_STATE_KEY)
        self.assertFalse(read_back["active"])
        self.assertEqual(read_back["last_completed_at"], completed["last_completed_at"])

    async def test_library_scanner_incremental_skip_and_preserve_fields(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            audio_file = Path(tmp_dir) / "song.mp3"
            audio_file.write_bytes(b"fake-mp3-content")
            stat_size = audio_file.stat().st_size

            existing_track = SimpleNamespace(
                filepath=str(audio_file.absolute()),
                file_size=stat_size,
                silence_trimmed=True,
                file_hash="abc123",
                bpm=128.0,
                bpm_detected=True,
                waveform_peaks=[0.1, 0.5, 0.2],
                date_modified=None,
            )

            mock_db = AsyncMock()
            scanner = LibraryScanner(mock_db)
            scanner._find_by_path = AsyncMock(return_value=existing_track)
            scanner._extract_metadata = MagicMock(return_value={"bpm": 0.0, "waveform_peaks": []})

            res_skip = await scanner._process_file(audio_file, force_rescan=False)
            self.assertEqual(res_skip, "skipped")
            scanner._extract_metadata.assert_not_called()

            res_force = await scanner._process_file(audio_file, force_rescan=True)
            self.assertEqual(res_force, "updated")
            self.assertEqual(existing_track.bpm, 128.0)
            self.assertEqual(existing_track.waveform_peaks, [0.1, 0.5, 0.2])

    async def test_library_scanner_batch_commits_and_cancel(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            for i in range(5):
                (tmp_path / f"track_{i}.mp3").write_bytes(b"data")

            mock_db = AsyncMock()
            scanner = LibraryScanner(mock_db)
            scanner.SCAN_BATCH_SIZE = 2

            calls = 0

            async def fake_process(fp, force_rescan=False):
                nonlocal calls
                calls += 1
                if calls == 4:
                    raise asyncio.CancelledError()
                return "added"

            scanner._process_file = fake_process

            with self.assertRaises(asyncio.CancelledError):
                await scanner.scan_directory(str(tmp_path), file_types=[".mp3"])

            self.assertEqual(mock_db.commit.await_count, 2)


if __name__ == "__main__":
    unittest.main()
