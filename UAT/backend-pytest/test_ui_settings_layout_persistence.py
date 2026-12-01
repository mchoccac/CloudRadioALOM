"""
UAT tests for PostgreSQL persistence of UI layout preferences
(split_workspace, panel_left_w, panel_right_w) via GET/PUT /api/settings/ui.
"""

from httpx import AsyncClient


class TestUiSettingsLayoutPersistence:
    async def test_ui_layout_prefs_persist_in_postgres(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        # Save original values to restore cleanly
        orig_res = await async_client.get("/api/settings/ui", headers=admin_headers)
        assert orig_res.status_code == 200
        orig = orig_res.json()

        try:
            put_res = await async_client.put(
                "/api/settings/ui",
                json={
                    "split_workspace": True,
                    "panel_left_w": 380,
                    "panel_right_w": 410,
                },
                headers=admin_headers,
            )
            assert put_res.status_code == 200
            updated = put_res.json()
            assert updated["split_workspace"] is True
            assert updated["panel_left_w"] == 380
            assert updated["panel_right_w"] == 410

            # Re-read from DB via GET
            get_res = await async_client.get("/api/settings/ui", headers=admin_headers)
            assert get_res.status_code == 200
            fetched = get_res.json()
            assert fetched["split_workspace"] is True
            assert fetched["panel_left_w"] == 380
            assert fetched["panel_right_w"] == 410
        finally:
            await async_client.put(
                "/api/settings/ui",
                json={
                    "split_workspace": orig.get("split_workspace", False),
                    "panel_left_w": orig.get("panel_left_w", 320),
                    "panel_right_w": orig.get("panel_right_w", 330),
                },
                headers=admin_headers,
            )
