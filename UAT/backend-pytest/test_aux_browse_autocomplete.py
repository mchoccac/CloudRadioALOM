"""
UAT tests for GET /api/aux/browse (AUX 1 & AUX 2 path & library autocomplete).
"""

import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch

from httpx import AsyncClient
from sqlalchemy import delete

from app.config import settings
from app.database import get_session_sync
from app.models.models import MusicTrack


class TestAuxBrowseAutocomplete:
    async def test_browse_roots_and_single_level_and_traversal_block(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        with tempfile.TemporaryDirectory() as tmp_dir:
            root_path = Path(tmp_dir).resolve()
            sub_dir = root_path / "beds"
            sub_dir.mkdir()
            (sub_dir / "warm_bed.wav").write_bytes(b"RIFF")
            (sub_dir / "notes.txt").write_text("ignore me")
            (root_path / "jingle_intro.mp3").write_bytes(b"ID3")

            with patch.object(settings, "audio_dir", str(root_path)):
                # 1. "/" lists allowed root directories
                res_root = await async_client.get(
                    "/api/aux/browse",
                    params={"q": "/"},
                    headers=admin_headers,
                )
                assert res_root.status_code == 200
                root_paths = [item["path"] for item in res_root.json()["items"]]
                assert f"{root_path}/" in root_paths

                # 2. Browsing inside root_path lists subfolder + .mp3, ignoring .txt
                res_dir = await async_client.get(
                    "/api/aux/browse",
                    params={"q": f"{root_path}/"},
                    headers=admin_headers,
                )
                assert res_dir.status_code == 200
                items = res_dir.json()["items"]
                names = {i["name"]: i["type"] for i in items}
                assert names.get("beds") == "dir"
                assert names.get("jingle_intro.mp3") == "file"

                # 3. Prefix filter inside subfolder
                res_sub = await async_client.get(
                    "/api/aux/browse",
                    params={"q": f"{sub_dir}/warm"},
                    headers=admin_headers,
                )
                assert res_sub.status_code == 200
                sub_items = res_sub.json()["items"]
                assert len(sub_items) == 1
                assert sub_items[0]["name"] == "warm_bed.wav"
                assert sub_items[0]["type"] == "file"

                # 4. Path traversal / system directory blocked with 403
                res_etc = await async_client.get(
                    "/api/aux/browse",
                    params={"q": "/etc/"},
                    headers=admin_headers,
                )
                assert res_etc.status_code == 403

                res_trav = await async_client.get(
                    "/api/aux/browse",
                    params={"q": f"{root_path}/../../etc/"},
                    headers=admin_headers,
                )
                assert res_trav.status_code == 403

    async def test_browse_non_slash_searches_music_library(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        token = uuid.uuid4().hex[:8]
        sf = get_session_sync()
        track_id = None

        async with sf() as db:
            track = MusicTrack(
                station_id=1,
                filepath=f"/audio/aux_search_{token}.mp3",
                filename=f"aux_search_{token}.mp3",
                file_extension=".mp3",
                artist=f"AuxArtist_{token}",
                title=f"AuxTitle_{token}",
                duration=120.0,
            )
            db.add(track)
            await db.commit()
            await db.refresh(track)
            track_id = track.id

        try:
            res = await async_client.get(
                "/api/aux/browse",
                params={"q": f"AuxTitle_{token}"},
                headers=admin_headers,
            )
            assert res.status_code == 200
            items = res.json()["items"]
            assert any(i["path"] == f"/audio/aux_search_{token}.mp3" for i in items)
        finally:
            if track_id:
                async with sf() as db:
                    await db.execute(delete(MusicTrack).where(MusicTrack.id == track_id))
                    await db.commit()
