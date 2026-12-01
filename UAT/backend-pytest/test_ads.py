"""
Tests de Ad Scheduler: Campañas, Vigencia, Category Clash, Sweepers y Proof of Performance (Fase 3).
"""

from datetime import datetime, timedelta
from httpx import AsyncClient

from app.database import get_session_sync
from app.models.models import PlaybackLog


class TestAdScheduler:
    async def test_campaign_date_validity_category_clash_and_sweepers(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        now = datetime.utcnow()
        # 1. Active Auto campaign A (priority 20)
        c1 = await async_client.post(
            "/api/ads/campaigns",
            headers=admin_headers,
            json={
                "client_name": "Toyota",
                "campaign_name": "Summer Sale",
                "advertiser_category": "Automotive",
                "start_date": (now - timedelta(days=1)).isoformat(),
                "end_date": (now + timedelta(days=1)).isoformat(),
                "priority": 20,
                "enabled": True,
            },
        )
        assert c1.status_code == 201
        c1_id = c1.json()["id"]

        # 2. Active Auto campaign B (same Automotive category, priority 15)
        c2 = await async_client.post(
            "/api/ads/campaigns",
            headers=admin_headers,
            json={
                "client_name": "Honda",
                "campaign_name": "Civic Promo",
                "advertiser_category": "Automotive",
                "start_date": (now - timedelta(days=1)).isoformat(),
                "end_date": (now + timedelta(days=1)).isoformat(),
                "priority": 15,
                "enabled": True,
            },
        )
        assert c2.status_code == 201
        c2_id = c2.json()["id"]

        # 3. Active Banking campaign (priority 10) — should be placed between Automotive spots!
        c3 = await async_client.post(
            "/api/ads/campaigns",
            headers=admin_headers,
            json={
                "client_name": "Banco Industrial",
                "campaign_name": "Credit Card",
                "advertiser_category": "Banking",
                "start_date": (now - timedelta(days=1)).isoformat(),
                "end_date": (now + timedelta(days=1)).isoformat(),
                "priority": 10,
                "enabled": True,
            },
        )
        assert c3.status_code == 201
        c3_id = c3.json()["id"]

        # 4. Expired campaign (should be excluded)
        c4 = await async_client.post(
            "/api/ads/campaigns",
            headers=admin_headers,
            json={
                "client_name": "Expired Corp",
                "campaign_name": "Old Ad",
                "advertiser_category": "Retail",
                "start_date": (now - timedelta(days=10)).isoformat(),
                "end_date": (now - timedelta(days=2)).isoformat(),
                "priority": 50,
                "enabled": True,
            },
        )
        assert c4.status_code == 201
        c4_id = c4.json()["id"]

        slot_id = None
        try:
            for cid, title, fp in [
                (c1_id, "Toyota Spot", "/audio/toyota.mp3"),
                (c2_id, "Honda Spot", "/audio/honda.mp3"),
                (c3_id, "Bank Spot", "/audio/bank.mp3"),
                (c4_id, "Expired Spot", "/audio/expired.mp3"),
            ]:
                sr = await async_client.post(
                    "/api/ads/spots",
                    headers=admin_headers,
                    json={"campaign_id": cid, "title": title, "filepath": fp},
                )
                assert sr.status_code == 201

            slot_res = await async_client.post(
                "/api/ads/slots",
                headers=admin_headers,
                json={
                    "name": "Midday Break",
                    "hour": 12,
                    "minute": 30,
                    "intro_sweeper": "/audio/sweeper_in.mp3",
                    "outro_sweeper": "/audio/sweeper_out.mp3",
                    "campaign_ids": [c1_id, c2_id, c3_id, c4_id],
                },
            )
            assert slot_res.status_code == 201
            slot_id = slot_res.json()["id"]

            prev_res = await async_client.post(
                f"/api/ads/slots/{slot_id}/preview-break",
                headers=admin_headers,
            )
            assert prev_res.status_code == 200
            items = prev_res.json()["items"]

            # Sweepers at start and end + 3 eligible spots (expired excluded)
            assert items[0]["type"] == "sweeper_in"
            assert items[-1]["type"] == "sweeper_out"
            spots_only = [i for i in items if i["type"] == "spot"]
            assert len(spots_only) == 3
            assert all(s["client_name"] != "Expired Corp" for s in spots_only)
            # Category Clash check: Automotive -> Banking -> Automotive
            assert spots_only[0]["advertiser_category"] == "Automotive"
            assert spots_only[1]["advertiser_category"] == "Banking"
            assert spots_only[2]["advertiser_category"] == "Automotive"
        finally:
            if slot_id:
                await async_client.delete(f"/api/ads/slots/{slot_id}", headers=admin_headers)
            for cid in (c1_id, c2_id, c3_id, c4_id):
                await async_client.delete(f"/api/ads/campaigns/{cid}", headers=admin_headers)

    async def test_proof_of_performance_csv_and_json(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        async with get_session_sync()() as session:
            log = PlaybackLog(
                filename="/audio/toyota.mp3",
                artist="Toyota",
                title="Toyota Spot",
                file_type="Commercial",
                duration=30.0,
                duration_played=30.0,
            )
            session.add(log)
            await session.commit()
            log_id = log.id

        try:
            json_res = await async_client.get(
                "/api/ads/reports/proof-of-performance?client=Toyota&format=json",
                headers=admin_headers,
            )
            assert json_res.status_code == 200
            assert json_res.json()["total"] >= 1

            csv_res = await async_client.get(
                "/api/ads/reports/proof-of-performance?client=Toyota&format=csv",
                headers=admin_headers,
            )
            assert csv_res.status_code == 200
            assert "Toyota" in csv_res.text
        finally:
            async with get_session_sync()() as session:
                obj = await session.get(PlaybackLog, log_id)
                if obj:
                    await session.delete(obj)
                await session.commit()
