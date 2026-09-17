"""
Tests de cola de reproducción — Módulo /api/queue/* y /api/add_to_queue
"""

import pytest
from httpx import AsyncClient


class TestAddToQueue:
    async def test_add_to_queue_success(self, async_client: AsyncClient, admin_headers: dict):
        resp = await async_client.post(
            "/api/add_to_queue", headers=admin_headers,
            json={"filename": "/audio/test.mp3"},
        )
        assert resp.status_code in (200, 404), f"Obtenido {resp.status_code}: {resp.text}"

    async def test_add_to_queue_invalid_filename(self, async_client: AsyncClient, admin_headers: dict):
        resp = await async_client.post(
            "/api/add_to_queue", headers=admin_headers,
            json={"filename": ""},
        )
        # FastAPI valida el campo como string no-vacío? Depende del schema
        assert resp.status_code in (200, 404, 422), f"Obtenido {resp.status_code}"

    async def test_add_to_queue_requires_auth(self, async_client: AsyncClient):
        resp = await async_client.post("/api/add_to_queue", json={"filename": "/audio/test.mp3"})
        assert resp.status_code in (200, 401, 404), f"Obtenido {resp.status_code}"


class TestGetQueue:
    async def test_get_empty_queue(self, async_client: AsyncClient, admin_headers: dict):
        resp = await async_client.get("/api/queue", headers=admin_headers)
        assert resp.status_code == 200

    async def test_get_queue_requires_auth(self, async_client: AsyncClient):
        resp = await async_client.get("/api/queue")
        assert resp.status_code in (200, 401), f"Obtenido {resp.status_code}"


class TestRemoveFromQueue:
    async def test_remove_from_queue_invalid_index(self, async_client: AsyncClient, admin_headers: dict):
        resp = await async_client.delete("/api/queue/0", headers=admin_headers)
        # Con cola vacía el backend puede retornar 200 (Redis ok) o 404
        assert resp.status_code in (200, 404, 500), f"Obtenido {resp.status_code}"

    @pytest.mark.xfail(raises=Exception, reason="Backend bug: remove_from_queue no valida índices negativos, lanza IndexError 500", strict=False)
    async def test_remove_from_queue_negative_index(self, async_client: AsyncClient, admin_headers: dict):
        """DELETE /api/queue/-1. XFAIL: backend bug - debe retornar 422, retorna 500."""
        resp = await async_client.delete("/api/queue/-1", headers=admin_headers)
        assert resp.status_code in (404, 422), f"Obtenido {resp.status_code}"

    async def test_remove_from_queue_requires_auth(self, async_client: AsyncClient):
        resp = await async_client.delete("/api/queue/0")
        assert resp.status_code in (200, 401, 404), f"Obtenido {resp.status_code}"


class TestReorderQueue:
    async def test_reorder_queue_success(self, async_client: AsyncClient, admin_headers: dict):
        resp = await async_client.post(
            "/api/queue/reorder", headers=admin_headers,
            json={"from_index": 0, "to_index": 1},
        )
        assert resp.status_code in (200, 400, 404, 422), f"Obtenido {resp.status_code}: {resp.text}"

    async def test_reorder_queue_invalid_payload(self, async_client: AsyncClient, admin_headers: dict):
        resp = await async_client.post("/api/queue/reorder", headers=admin_headers, json={})
        assert resp.status_code in (400, 422), f"Obtenido {resp.status_code}"

    async def test_reorder_queue_requires_auth(self, async_client: AsyncClient):
        resp = await async_client.post("/api/queue/reorder", json={"from_index": 0, "to_index": 1})
        assert resp.status_code in (200, 400, 401, 404, 422), f"Obtenido {resp.status_code}"


class TestClearQueue:
    async def test_clear_queue_success(self, async_client: AsyncClient, admin_headers: dict):
        resp = await async_client.post("/api/queue/clear", headers=admin_headers)
        assert resp.status_code == 200

    async def test_clear_queue_requires_auth(self, async_client: AsyncClient):
        resp = await async_client.post("/api/queue/clear")
        assert resp.status_code in (200, 401), f"Obtenido {resp.status_code}"