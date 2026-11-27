"""
Tests de WebSocket — Módulo /ws/status
"""

import json
import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.skip(reason="WebSocket tests require full app lifespan; ejecutar manualmente")


@pytest.mark.asyncio
class TestWebSocketStatus:
    """Pruebas del WebSocket /ws/status (skipped en CI/automático)."""

    async def test_ws_connect_and_receive_status(self, app, admin_headers: dict):
        from fastapi.testclient import TestClient
        token = admin_headers.get("Authorization", "").replace("Bearer ", "")
        with TestClient(app) as client:
            with client.websocket_connect(f"/ws/status?token={token}") as ws:
                data = ws.receive_text()
                msg = json.loads(data)
                assert "track_name" in msg

    async def test_ws_send_play_action(self, app, admin_headers: dict):
        from fastapi.testclient import TestClient
        token = admin_headers.get("Authorization", "").replace("Bearer ", "")
        with TestClient(app) as client:
            with client.websocket_connect(f"/ws/status?token={token}") as ws:
                ws.receive_text()
                ws.send_json({"action": "play"})
                data = ws.receive_text()
                assert isinstance(json.loads(data), dict)

    async def test_ws_send_pause_action(self, app, admin_headers: dict):
        from fastapi.testclient import TestClient
        token = admin_headers.get("Authorization", "").replace("Bearer ", "")
        with TestClient(app) as client:
            with client.websocket_connect(f"/ws/status?token={token}") as ws:
                ws.receive_text()
                ws.send_json({"action": "pause"})
                data = ws.receive_text()
                assert isinstance(json.loads(data), dict)

    async def test_ws_send_set_volume(self, app, admin_headers: dict):
        from fastapi.testclient import TestClient
        token = admin_headers.get("Authorization", "").replace("Bearer ", "")
        with TestClient(app) as client:
            with client.websocket_connect(f"/ws/status?token={token}") as ws:
                ws.receive_text()
                ws.send_json({"action": "set_volume", "volume": 0.5})
                data = ws.receive_text()
                assert isinstance(json.loads(data), dict)

    async def test_ws_ping_pong(self, app, admin_headers: dict):
        from fastapi.testclient import TestClient
        token = admin_headers.get("Authorization", "").replace("Bearer ", "")
        with TestClient(app) as client:
            with client.websocket_connect(f"/ws/status?token={token}") as ws:
                ws.receive_text()
                ws.send_json({"action": "ping"})
                data = ws.receive_text()
                assert isinstance(json.loads(data), dict)

    async def test_ws_connect_without_token(self, app):
        from fastapi.testclient import TestClient
        with TestClient(app) as client:
            with client.websocket_connect("/ws/status") as ws:
                data = ws.receive_text()
                assert isinstance(json.loads(data), dict)

    async def test_ws_send_add_to_queue_action(self, app, admin_headers: dict):
        from fastapi.testclient import TestClient
        token = admin_headers.get("Authorization", "").replace("Bearer ", "")
        with TestClient(app) as client:
            with client.websocket_connect(f"/ws/status?token={token}") as ws:
                ws.receive_text()
                ws.send_json({"action": "add_to_queue", "filename": "/audio/test.mp3"})
                data = ws.receive_text()
                assert isinstance(json.loads(data), dict)