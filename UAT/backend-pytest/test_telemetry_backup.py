"""
Fase 4 UAT tests for Icecast Audience Telemetry & Cloud S3 Backup.
"""

from unittest.mock import AsyncMock, MagicMock, patch
from httpx import AsyncClient

from app.database import get_session_sync
from app.services.icecast_stats import fetch_and_record_icecast_stats, parse_icecast_stats


class TestAudienceTelemetryAndCloudBackup:
    async def test_parse_icecast_json_and_xml_stats(self):
        json_payload = {
            "icestats": {
                "source": {
                    "listenurl": "http://icecast:8000/stream",
                    "listeners": 42,
                    "listener_peak": 55,
                    "title": "Artist - Track",
                }
            }
        }
        parsed = parse_icecast_stats(json_payload, "/stream")
        assert parsed["listeners"] == 42
        assert parsed["peak_listeners"] == 55
        assert parsed["current_track"] == "Artist - Track"

        xml_payload = (
            '<icestats><source mount="/stream"><listeners>18</listeners>'
            "<listener_peak>25</listener_peak><title>XML Song</title></source></icestats>"
        )
        parsed_xml = parse_icecast_stats(xml_payload, "/stream")
        assert parsed_xml["listeners"] == 18
        assert parsed_xml["peak_listeners"] == 25

    async def test_audience_endpoint_and_cloud_sync(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.headers = {"content-type": "application/json"}
        mock_resp.text = "{}"
        mock_resp.json.return_value = {
            "icestats": {"source": {"listenurl": "http://icecast:8000/stream", "listeners": 31, "listener_peak": 40, "title": "Live Show"}}
        }
        with patch("app.services.icecast_stats.httpx.AsyncClient") as mock_client:
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_resp)
            await fetch_and_record_icecast_stats(get_session_sync())

        aud = await async_client.get("/api/reports/audience", headers=admin_headers)
        assert aud.status_code == 200
        data = aud.json()
        assert data["latest_listeners"] == 31
        assert data["peak_listeners"] == 40

        cs = await async_client.get("/api/archive/cloud-status", headers=admin_headers)
        assert cs.status_code == 200
        assert cs.json()["configured"] is False

        sync = await async_client.post("/api/archive/cloud-sync", headers=admin_headers)
        assert sync.status_code == 200
        assert sync.json()["configured"] is False
