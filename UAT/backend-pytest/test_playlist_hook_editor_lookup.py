"""
UAT tests for Playlist -> Hook Editor track lookup by filepath/filename
via GET /api/library/tracks/by-path.
"""

import uuid
from httpx import AsyncClient
from sqlalchemy import delete

from app.database import get_session_sync
from app.models.models import MusicTrack


class TestPlaylistHookEditorLookup:
    async def test_lookup_by_path_and_filename_and_not_found(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        unique_name = f"hook_lookup_{uuid.uuid4().hex[:8]}.mp3"
        abs_path = f"/audio/{unique_name}"
        sf = get_session_sync()
        track_id: str | None = None

        async with sf() as db:
            track = MusicTrack(
                station_id=1,
                filepath=abs_path,
                filename=unique_name,
                file_extension=".mp3",
                artist="Hook Test Artist",
                title="Hook Test Title",
                duration=180.0,
                hook_in=12.5,
                hook_out=27.5,
            )
            db.add(track)
            await db.commit()
            await db.refresh(track)
            track_id = track.id

        try:
            # 1. Lookup by exact absolute filepath
            res_abs = await async_client.get(
                "/api/library/tracks/by-path",
                params={"filepath": abs_path},
                headers=admin_headers,
            )
            assert res_abs.status_code == 200
            data_abs = res_abs.json()
            assert data_abs["id"] == track_id
            assert data_abs["hook_in"] == 12.5
            assert data_abs["hook_out"] == 27.5

            # 2. Lookup by relative filename
            res_rel = await async_client.get(
                "/api/library/tracks/by-path",
                params={"filepath": unique_name},
                headers=admin_headers,
            )
            assert res_rel.status_code == 200
            assert res_rel.json()["id"] == track_id

            # 3. Missing track returns 404
            res_missing = await async_client.get(
                "/api/library/tracks/by-path",
                params={"filepath": "/audio/nonexistent_hook_track_999.mp3"},
                headers=admin_headers,
            )
            assert res_missing.status_code == 404

            # 4. Empty filepath returns 400
            res_empty = await async_client.get(
                "/api/library/tracks/by-path",
                params={"filepath": "   "},
                headers=admin_headers,
            )
            assert res_empty.status_code == 400

            # 5. Route /tracks/{track_id} still resolves cleanly without collision
            res_by_id = await async_client.get(
                f"/api/library/tracks/{track_id}",
                headers=admin_headers,
            )
            assert res_by_id.status_code == 200
            assert res_by_id.json()["id"] == track_id
        finally:
            if track_id:
                async with sf() as db:
                    await db.execute(delete(MusicTrack).where(MusicTrack.id == track_id))
                    await db.commit()
