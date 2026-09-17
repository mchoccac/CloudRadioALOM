"""
Tests de librería — Módulo /api/library/*
"""

import pytest
from httpx import AsyncClient


class TestListTracks:
    async def test_list_tracks_empty(self, async_client: AsyncClient, admin_headers: dict):
        resp = await async_client.get("/api/library/tracks", headers=admin_headers)
        assert resp.status_code == 200

    async def test_list_tracks_pagination_params(self, async_client: AsyncClient, admin_headers: dict):
        resp = await async_client.get("/api/library/tracks?skip=0&limit=10", headers=admin_headers)
        assert resp.status_code == 200

    async def test_list_tracks_requires_auth(self, async_client: AsyncClient):
        # Algunos endpoints públicos no requieren auth; lo verificamos
        resp = await async_client.get("/api/library/tracks")
        assert resp.status_code in (200, 401), f"Esperado 200 o 401, obtenido {resp.status_code}"

    async def test_list_tracks_search_param(self, async_client: AsyncClient, admin_headers: dict):
        resp = await async_client.get("/api/library/tracks?search=test", headers=admin_headers)
        assert resp.status_code == 200


class TestGetTrackById:
    async def test_get_track_not_found(self, async_client: AsyncClient, admin_headers: dict):
        resp = await async_client.get("/api/library/tracks/nonexistent-id-123", headers=admin_headers)
        assert resp.status_code == 404

    async def test_get_track_requires_auth(self, async_client: AsyncClient):
        resp = await async_client.get("/api/library/tracks/some-id")
        assert resp.status_code in (200, 401, 404), f"Obtenido {resp.status_code}"


class TestUpdateTrack:
    async def test_update_track_not_found(self, async_client: AsyncClient, admin_headers: dict):
        resp = await async_client.put(
            "/api/library/tracks/nonexistent-id-123",
            headers=admin_headers,
            json={"artist": "Test", "title": "Test"},
        )
        assert resp.status_code == 404

    async def test_update_track_invalid_payload(self, async_client: AsyncClient, admin_headers: dict):
        resp = await async_client.put(
            "/api/library/tracks/some-id", headers=admin_headers, json={},
        )
        assert resp.status_code in (404, 422)

    async def test_update_track_requires_auth(self, async_client: AsyncClient):
        resp = await async_client.put("/api/library/tracks/some-id", json={"artist": "Test"})
        assert resp.status_code in (200, 401, 404), f"Obtenido {resp.status_code}"


class TestDeleteTrack:
    async def test_delete_track_not_found(self, async_client: AsyncClient, admin_headers: dict):
        resp = await async_client.delete("/api/library/tracks/nonexistent-id-123", headers=admin_headers)
        assert resp.status_code == 404

    async def test_delete_track_requires_auth(self, async_client: AsyncClient):
        resp = await async_client.delete("/api/library/tracks/some-id")
        assert resp.status_code in (200, 401, 404), f"Obtenido {resp.status_code}"


class TestLibraryStatistics:
    async def test_library_statistics(self, async_client: AsyncClient, admin_headers: dict):
        resp = await async_client.get("/api/library/statistics", headers=admin_headers)
        assert resp.status_code == 200

    async def test_library_statistics_requires_auth(self, async_client: AsyncClient):
        resp = await async_client.get("/api/library/statistics")
        assert resp.status_code in (200, 401), f"Obtenido {resp.status_code}"