"""
Fase 1 UAT tests for Production Hardening & Observability (/api/metrics).
"""

from httpx import AsyncClient


class TestMetricsAndHardening:
    async def test_prometheus_metrics_endpoint(self, async_client: AsyncClient):
        res = await async_client.get("/api/metrics")
        assert res.status_code == 200
        assert "text/plain" in res.headers.get("content-type", "")
        body = res.text
        assert "cloud_radio_engine_playing" in body
        assert "cloud_radio_queue_length" in body
        assert "cloud_radio_dsp_active_effects" in body

    async def test_json_metrics_requires_auth(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        unauth = await async_client.get("/api/metrics/json")
        assert unauth.status_code == 401

        auth = await async_client.get("/api/metrics/json", headers=admin_headers)
        assert auth.status_code == 200
        data = auth.json()
        assert "queue_length" in data
        assert "dsp_active_effects" in data
