"""
Fase 6 UAT tests for Studio UI Preferences (Dark/Light theme, ES/EN language, Tour state).
"""

from httpx import AsyncClient


class TestUiPreferences:
    async def test_ui_theme_language_and_tour_persistence(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        get_res = await async_client.get("/api/settings/ui", headers=admin_headers)
        assert get_res.status_code == 200
        data = get_res.json()
        assert "theme" in data
        assert "language" in data
        assert "tour_completed" in data

        put_res = await async_client.put(
            "/api/settings/ui",
            headers=admin_headers,
            json={"theme": "light", "language": "es", "tour_completed": True},
        )
        assert put_res.status_code == 200
        assert put_res.json()["theme"] == "light"
        assert put_res.json()["language"] == "es"
        assert put_res.json()["tour_completed"] is True

        # Restore defaults
        await async_client.put(
            "/api/settings/ui",
            headers=admin_headers,
            json={"theme": "dark", "language": "en", "tour_completed": False},
        )
