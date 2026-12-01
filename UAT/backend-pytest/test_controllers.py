"""
Fase 2 UAT tests for Studio Controllers (Web MIDI & Hotkeys persistence).
"""

from httpx import AsyncClient


class TestStudioControllers:
    async def test_get_and_update_controller_mappings(
        self, async_client: AsyncClient, admin_headers: dict
    ):
        res = await async_client.get("/api/settings/controllers", headers=admin_headers)
        assert res.status_code == 200
        data = res.json()
        assert "hotkeys" in data
        assert "midi" in data

        payload = {
            "hotkeys": {"Space": "play_pause", "KeyN": "next", "F1": "cart_1"},
            "midi": {"note:60": "cart_1", "cc:64": "mic_toggle"},
            "midi_enabled": True,
            "hotkeys_enabled": True,
        }
        upd = await async_client.put(
            "/api/settings/controllers",
            headers=admin_headers,
            json=payload,
        )
        assert upd.status_code == 200
        assert upd.json()["midi"]["note:60"] == "cart_1"

        res2 = await async_client.get("/api/settings/controllers", headers=admin_headers)
        assert res2.status_code == 200
        assert res2.json()["hotkeys"]["F1"] == "cart_1"
        assert res2.json()["midi"]["cc:64"] == "mic_toggle"
