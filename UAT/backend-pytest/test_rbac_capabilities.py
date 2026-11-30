"""
Phase 3 UAT tests for RBAC & Capability-Based Security across all backend routers.
"""

import uuid
from httpx import AsyncClient


class TestRbacCapabilities:
    async def _create_and_login(
        self,
        async_client: AsyncClient,
        admin_headers: dict,
        username: str,
        password: str,
        perms: dict,
    ) -> tuple[int, dict]:
        payload = {
            "username": username,
            "password": password,
            "is_admin": False,
            "full_access": False,
            "permissions": perms,
        }
        create_res = await async_client.post("/api/users", headers=admin_headers, json=payload)
        assert create_res.status_code == 201, create_res.text
        user_id = create_res.json()["id"]

        login_res = await async_client.post(
            "/api/auth/login",
            json={"username": username, "password": password},
        )
        assert login_res.status_code == 200, login_res.text
        token = login_res.json()["access_token"]
        return user_id, {"Authorization": f"Bearer {token}"}

    async def test_viewer_denied_all_mutating_capabilities(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        suffix = uuid.uuid4().hex[:8]
        user_id, viewer_headers = await self._create_and_login(
            async_client,
            admin_headers,
            f"viewer_{suffix}",
            "Pass1234!",
            {
                "manage_users": False,
                "edit_settings": False,
                "edit_dsp": False,
                "manage_library": False,
                "manage_playlists": False,
                "manage_cartwall": False,
                "manage_scheduler": False,
                "playback_control": False,
                "edit_queue": False,
                "use_mic": False,
                "run_now_scheduler": False,
            },
        )
        try:
            # Read endpoints & personal UI settings remain accessible
            assert (await async_client.get("/api/status", headers=viewer_headers)).status_code == 200
            assert (await async_client.get("/api/settings/ui", headers=viewer_headers)).status_code == 200

            # Mutating capability-guarded endpoints must return 403 Forbidden
            denied_calls = [
                ("POST", "/api/play", None),
                ("POST", "/api/pause", None),
                ("POST", "/api/queue/clear", None),
                ("PUT", "/api/settings/crossfade", {"crossfade_seconds": 3}),
                ("PUT", "/api/settings/volume", {"master_volume": 0.8}),
                ("POST", "/api/library/scan/paths", {"paths": ["/music"]}),
                ("POST", "/api/playlists", {"name": "Blocked Playlist"}),
                ("POST", "/api/cartwall/configs", {"name": "Blocked", "rows": 3, "cols": 3, "cells": []}),
                ("POST", "/api/cartwall/stop", None),
                ("POST", "/api/archive/toggle", {"enabled": False}),
                ("PUT", "/api/dsp", []),
                ("POST", "/api/scheduler", {"name": "Blocked", "hour": 12, "minute": 0, "action": "play"}),
                ("GET", "/api/users", None),
            ]
            for method, path, body in denied_calls:
                res = await async_client.request(method, path, headers=viewer_headers, json=body)
                assert res.status_code == 403, f"Expected 403 for {method} {path}, got {res.status_code}: {res.text}"
        finally:
            await async_client.delete(f"/api/users/{user_id}", headers=admin_headers)

    async def test_dj_role_allows_cabina_and_denies_admin_settings(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        suffix = uuid.uuid4().hex[:8]
        user_id, dj_headers = await self._create_and_login(
            async_client,
            admin_headers,
            f"dj_{suffix}",
            "Pass1234!",
            {
                "manage_users": False,
                "edit_settings": False,
                "edit_dsp": False,
                "manage_library": False,
                "manage_playlists": False,
                "manage_cartwall": False,
                "manage_scheduler": False,
                "playback_control": True,
                "edit_queue": True,
                "use_mic": True,
                "run_now_scheduler": False,
            },
        )
        try:
            # Allowed Cabina capabilities
            assert (await async_client.post("/api/pause", headers=dj_headers)).status_code == 200
            assert (await async_client.post("/api/queue/clear", headers=dj_headers)).status_code == 200
            assert (await async_client.post("/api/cartwall/stop", headers=dj_headers)).status_code == 200

            # Denied Admin / Settings / Library / Scheduler capabilities
            assert (await async_client.put("/api/settings/crossfade", headers=dj_headers, json={"crossfade_seconds": 3})).status_code == 403
            assert (await async_client.post("/api/library/scan/paths", headers=dj_headers, json={"paths": ["/music"]})).status_code == 403
            assert (await async_client.post("/api/scheduler", headers=dj_headers, json={"name": "Blocked", "hour": 12, "minute": 0, "action": "play"})).status_code == 403
            assert (await async_client.get("/api/users", headers=dj_headers)).status_code == 403

            # Admin (full_access=True) still has access
            assert (await async_client.get("/api/users", headers=admin_headers)).status_code == 200
        finally:
            await async_client.delete(f"/api/users/{user_id}", headers=admin_headers)
