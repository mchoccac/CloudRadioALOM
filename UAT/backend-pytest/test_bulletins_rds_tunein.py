"""
Fase 5 UAT tests for Dynamic TTS Bulletins, TuneIn AIR API, and RDS/RBDS socket.
"""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch
from httpx import AsyncClient

from app.services.metadata_dispatcher import dispatch_rds_text, dispatch_tunein_air


class TestBulletinsRdsTuneIn:
    async def test_dynamic_bulletin_preview_endpoint(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        res = await async_client.post("/api/tts/bulletin/preview", headers=admin_headers)
        assert res.status_code == 200
        assert "Boletín informativo" in res.json()["script"]

    async def test_tunein_air_and_rds_tcp_dispatch(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        # 1. Persist broadcast outputs config
        put_res = await async_client.put(
            "/api/metadata/broadcast-outputs",
            headers=admin_headers,
            json={
                "tunein_enabled": True,
                "tunein_partner_id": "p123",
                "tunein_partner_key": "k456",
                "tunein_station_id": "s789",
                "rds_enabled": True,
                "rds_host": "127.0.0.1",
                "rds_port": 5000,
                "rds_protocol": "tcp",
            },
        )
        assert put_res.status_code == 200
        assert put_res.json()["tunein_station_id"] == "s789"

        # 2. Mocked TuneIn AIR dispatch
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        with patch("app.services.metadata_dispatcher.httpx.AsyncClient") as mock_client:
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_resp)
            ok = await dispatch_tunein_air("p123", "k456", "s789", "Artist", "Title")
            assert ok is True

        # 3. Local loopback TCP server for RDS socket test
        received = []

        async def handle_client(reader, writer):
            data = await reader.read(256)
            received.append(data.decode("utf-8"))
            writer.close()
            await writer.wait_closed()

        server = await asyncio.start_server(handle_client, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        try:
            ok_rds = await dispatch_rds_text("127.0.0.1", port, "Artist - Song", protocol="tcp")
            assert ok_rds is True
            await asyncio.sleep(0.05)
            assert any("RT=Artist - Song" in m for m in received)
        finally:
            server.close()
            await server.wait_closed()
