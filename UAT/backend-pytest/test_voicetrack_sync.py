"""
Tests for bidirectional Voice Track deletion sync (VoiceTrackManager <-> PlaylistQueue <-> SavedPlaylist).
"""

import json
from httpx import AsyncClient

from app.database import get_session_sync
from app.models.models import PlaylistDB, PlaylistTrackDB, VoiceTrackDB
from app.redis_client import get_redis
from app.services.redis_queue import QUEUE_KEY


class TestVoiceTrackSync:
    async def test_delete_voicetrack_purges_queue_and_updates_active_playlist(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        redis = get_redis()
        await redis.delete(QUEUE_KEY)
        await redis.delete("active_playlist_id")

        async with get_session_sync()() as session:
            vt1 = VoiceTrackDB(
                filename="vt_sync_1.wav",
                duration=4.5,
                assigned_artist="Artist 1",
                assigned_title="Track 1",
            )
            vt2 = VoiceTrackDB(
                filename="vt_sync_2.wav",
                duration=3.0,
                assigned_artist="Artist 2",
                assigned_title="Track 2",
            )
            pl = PlaylistDB(name="Sync Test Playlist")
            session.add_all([vt1, vt2, pl])
            await session.flush()
            pt1 = PlaylistTrackDB(
                playlist_id=pl.id,
                position=0,
                filename="song1.mp3",
                title="Track 1",
                artist="Artist 1",
                voice_track_id=vt1.id,
                vt_filename=vt1.filename,
            )
            session.add(pt1)
            await session.commit()
            vt1_id, vt2_id, pl_id = vt1.id, vt2.id, pl.id

        await redis.set("active_playlist_id", pl_id)
        await redis.rpush(
            QUEUE_KEY,
            json.dumps({
                "id": "q-sync-1",
                "filename": "song1.mp3",
                "title": "Track 1",
                "artist": "Artist 1",
                "duration": 180.0,
                "voice_track_id": vt1_id,
                "vt_filename": "vt_sync_1.wav",
            }),
        )
        await redis.rpush(
            QUEUE_KEY,
            json.dumps({
                "id": "q-sync-2",
                "filename": "song2.mp3",
                "title": "Track 2",
                "artist": "Artist 2",
                "duration": 200.0,
                "voice_track_id": vt2_id,
                "vt_filename": "vt_sync_2.wav",
            }),
        )

        try:
            # 1. Delete from VOICE TRACKS panel -> must clear Redis queue & active SavedPlaylist
            del1 = await async_client.delete(f"/api/voicetrack/{vt1_id}", headers=admin_headers)
            assert del1.status_code == 200

            q_items = [json.loads(x) for x in await redis.lrange(QUEUE_KEY, 0, -1)]
            assert q_items[0]["voice_track_id"] is None

            pl_res = await async_client.get(f"/api/playlists/{pl_id}/tracks", headers=admin_headers)
            assert pl_res.status_code == 200
            pl_tracks = pl_res.json().get("tracks") if isinstance(pl_res.json(), dict) else pl_res.json()
            assert pl_tracks[0]["voice_track_id"] is None

            # 2. Delete from PLAYLIST queue badge -> must also delete VoiceTrackDB
            del2 = await async_client.delete("/api/queue/1/voice_track", headers=admin_headers)
            assert del2.status_code == 200

            async with get_session_sync()() as session:
                assert await session.get(VoiceTrackDB, vt2_id) is None
        finally:
            await redis.delete(QUEUE_KEY)
            await redis.delete("active_playlist_id")
            await async_client.delete(f"/api/playlists/{pl_id}", headers=admin_headers)
