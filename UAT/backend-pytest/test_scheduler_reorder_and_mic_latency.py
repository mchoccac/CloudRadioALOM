"""
Tests for Scheduler persistent drag-and-drop ordering and low-latency MIC buffer bounds.
"""

import numpy as np
from httpx import AsyncClient

from app.engine.radio_engine import CHUNK_FRAMES, SAMPLE_WIDTH, get_engine


class TestSchedulerReorderAndMicLatency:
    async def test_scheduler_reorder_persists_in_db(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        r1 = await async_client.post(
            "/api/scheduler",
            headers=admin_headers,
            json={"name": "Order First", "action": "say_time_temp", "hour": 10, "minute": 0, "days_of_week": "1111111"},
        )
        r2 = await async_client.post(
            "/api/scheduler",
            headers=admin_headers,
            json={"name": "Order Second", "action": "say_time_temp", "hour": 11, "minute": 0, "days_of_week": "1111111"},
        )
        assert r1.status_code == 200 and r2.status_code == 200
        id1, id2 = r1.json()["id"], r2.json()["id"]

        try:
            reord = await async_client.post(
                "/api/scheduler/reorder",
                headers=admin_headers,
                json={"event_ids": [id2, id1]},
            )
            assert reord.status_code == 200

            listed = await async_client.get("/api/scheduler", headers=admin_headers)
            assert listed.status_code == 200
            ids = [e["id"] for e in listed.json()["events"]]
            assert ids.index(id2) < ids.index(id1)
        finally:
            await async_client.delete(f"/api/scheduler/{id1}", headers=admin_headers)
            await async_client.delete(f"/api/scheduler/{id2}", headers=admin_headers)

    def test_mic_buffer_cap_and_cleanup(self):
        engine = get_engine()
        engine.mic_off()

        # Pre-populate stale raw buffer to verify mic_on clears it
        engine._mic_raw_buffer.extend(b"\x01\x02" * 5000)
        engine.mic_on()
        assert len(engine._mic_raw_buffer) == 0

        # Push 10 chunks of mono PCM (10 * CHUNK_FRAMES * SAMPLE_WIDTH bytes)
        one_chunk = b"\x10\x00" * CHUNK_FRAMES
        for _ in range(10):
            engine.push_mic_audio(one_chunk)

        mixed = np.zeros(CHUNK_FRAMES * 2, dtype=np.float32)
        engine._mix_mic(mixed)

        # _mix_mic caps _mic_raw_buffer to max 4 chunks (before consuming 1 chunk -> <= 3 chunks)
        expected_bytes = CHUNK_FRAMES * SAMPLE_WIDTH
        assert len(engine._mic_raw_buffer) <= expected_bytes * 3

        engine.mic_off()
        assert len(engine._mic_raw_buffer) == 0
        assert engine._mic_buffer.empty()
