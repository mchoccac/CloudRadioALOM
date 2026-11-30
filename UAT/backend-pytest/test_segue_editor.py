"""
Fase 3 UAT tests for Visual Segue Editor queue persistence.
"""

import json
from httpx import AsyncClient

from app.redis_client import get_redis
from app.services.redis_queue import QUEUE_KEY


class TestSegueEditor:
    async def test_save_and_get_segue_params_in_queue(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        redis = get_redis()
        await redis.delete(QUEUE_KEY)
        await redis.rpush(
            QUEUE_KEY,
            json.dumps({"id": "q1", "filename": "a.mp3", "title": "Song A", "duration": 180}),
        )
        await redis.rpush(
            QUEUE_KEY,
            json.dumps({"id": "q2", "filename": "b.mp3", "title": "Song B", "duration": 200}),
        )

        try:
            save_res = await async_client.post(
                "/api/voicetrack/segue",
                headers=admin_headers,
                json={
                    "queue_index": 1,
                    "offset_ms": -1200,
                    "duck_level": 0.25,
                    "fade_in_ms": 400,
                    "fade_out_ms": 500,
                },
            )
            assert save_res.status_code == 200
            assert save_res.json()["segue"]["offset_ms"] == -1200

            get_res = await async_client.get("/api/voicetrack/segue/1", headers=admin_headers)
            assert get_res.status_code == 200
            body = get_res.json()
            assert body["segue"]["duck_level"] == 0.25
            assert body["prev_track"]["title"] == "Song A"
            assert body["current_track"]["title"] == "Song B"
        finally:
            await redis.delete(QUEUE_KEY)
