import unittest
from unittest.mock import AsyncMock, MagicMock

from app.services.library_scanner import LibraryScanner


class TestLibrarySearch(unittest.IsolatedAsyncioTestCase):
    def test_normalize_search_tokens_strips_accents_and_punctuation(self):
        self.assertEqual(
            LibraryScanner._normalize_search_tokens("Ángeles Negros - Murió la Flor.mp3"),
            ["angeles", "negros", "murio", "la", "flor", "mp3"],
        )
        self.assertEqual(
            LibraryScanner._normalize_search_tokens("Belinda Ft. Pitbull (Egoísta) [2010]"),
            ["belinda", "ft", "pitbull", "egoista", "2010"],
        )
        self.assertEqual(
            LibraryScanner._normalize_search_tokens("   ---  "),
            [],
        )

    async def test_search_tracks_builds_relevance_order_and_uses_count(self):
        mock_db = AsyncMock()
        count_result = MagicMock()
        count_result.scalar.return_value = 2
        tracks_result = MagicMock()
        tracks_result.scalars.return_value.all.return_value = []
        mock_db.execute = AsyncMock(side_effect=[count_result, tracks_result])

        scanner = LibraryScanner(mock_db)
        tracks, total = await scanner.search_tracks(
            query="angeles negros - murio",
            artist="Angeles Negros",
            page=1,
            page_size=50,
            station_id=1,
        )

        self.assertEqual(total, 2)
        self.assertEqual(tracks, [])
        self.assertEqual(mock_db.execute.await_count, 2)

        count_stmt_sql = str(mock_db.execute.await_args_list[0].args[0])
        main_stmt_sql = str(mock_db.execute.await_args_list[1].args[0])

        self.assertIn("count(music_tracks.id)", count_stmt_sql.lower())
        self.assertIn("album_artist", main_stmt_sql.lower())
        self.assertIn("track_tags", main_stmt_sql.lower())
        self.assertIn("case", main_stmt_sql.lower())
        self.assertIn("music_tracks.filename", main_stmt_sql.lower())


if __name__ == "__main__":
    unittest.main()
