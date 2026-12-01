"""
Phase 13 Tests: Unified Persistence (PG + Redis) & 9-Module Individual/Global ON-OFF Toggles.
"""

import numpy as np
import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.database import get_session_sync
from app.engine.dsp_processor import DSPChain, get_dsp_chain
from app.models.models import AppSetting
from app.redis_client import get_redis


@pytest.mark.asyncio
async def test_modules_switchboard_get_and_toggle_individual(
    async_client: AsyncClient,
    admin_headers: dict,
):
    """GET /api/settings/modules returns all 9 modules and PUT toggles them individually."""
    res = await async_client.get("/api/settings/modules", headers=admin_headers)
    assert res.status_code == 200
    data = res.json()
    modules = data["modules"]
    expected = {
        "auto_dj",
        "crossfade",
        "microphone",
        "silence_detector",
        "fx_dsp",
        "waveform",
        "stream_recordings",
        "studio_controllers",
        "time_temp",
    }
    assert set(modules.keys()) == expected

    # Toggle crossfade OFF and verify persistence in AppSetting
    put_res = await async_client.put(
        "/api/settings/modules/crossfade",
        json={"enabled": False},
        headers=admin_headers,
    )
    assert put_res.status_code == 200
    assert put_res.json()["modules"]["crossfade"] is False

    async with get_session_sync()() as session:
        row = (
            await session.execute(
                select(AppSetting).where(AppSetting.station_id == 1, AppSetting.key == "crossfade_enabled")
            )
        ).scalar_one_or_none()
        assert row is not None
        assert row.value == "false"

    # Toggle fx_dsp OFF and verify DSPChain.enabled is False
    fx_res = await async_client.put(
        "/api/settings/modules/fx_dsp",
        json={"enabled": False},
        headers=admin_headers,
    )
    assert fx_res.status_code == 200
    assert fx_res.json()["modules"]["fx_dsp"] is False
    assert get_dsp_chain(1).enabled is False

    # Restore fx_dsp & crossfade ON
    await async_client.put("/api/settings/modules/fx_dsp", json={"enabled": True}, headers=admin_headers)
    await async_client.put("/api/settings/modules/crossfade", json={"enabled": True}, headers=admin_headers)
    assert get_dsp_chain(1).enabled is True


@pytest.mark.asyncio
async def test_modules_switchboard_toggle_all(async_client: AsyncClient, admin_headers: dict):
    """POST /api/settings/modules/toggle-all disables then enables all 9 modules."""
    off_res = await async_client.post(
        "/api/settings/modules/toggle-all",
        json={"enabled": False},
        headers=admin_headers,
    )
    assert off_res.status_code == 200
    mods_off = off_res.json()["modules"]
    assert all(v is False for v in mods_off.values())

    on_res = await async_client.post(
        "/api/settings/modules/toggle-all",
        json={"enabled": True},
        headers=admin_headers,
    )
    assert on_res.status_code == 200
    mods_on = on_res.json()["modules"]
    assert all(v is True for v in mods_on.values())


@pytest.mark.asyncio
async def test_autodj_persists_to_postgres_and_hydrates(
    async_client: AsyncClient,
    admin_headers: dict,
):
    """Auto-DJ settings persist to PostgreSQL AppSetting and re-hydrate if Redis is cleared."""
    payload = {
        "enabled": True,
        "clock": ["A", "C", "B"],
        "min_queue_size": 5,
        "min_artist_separation_min": 45,
        "min_title_separation_min": 90,
        "min_genre_separation_min": 20,
        "min_bpm_separation_min": 5,
        "bpm_tolerance": 8.0,
    }
    put_res = await async_client.put("/api/auto-dj/settings", json=payload, headers=admin_headers)
    assert put_res.status_code == 200

    # Clear Redis Auto-DJ keys to simulate Redis flush
    redis = get_redis()
    assert redis is not None
    await redis.delete(
        "station:1:auto_dj_enabled",
        "station:1:auto_dj_clock",
        "station:1:auto_dj_min_queue",
        "station:1:auto_dj_artist_sep_min",
        "station:1:auto_dj_title_sep_min",
        "station:1:auto_dj_genre_sep_min",
        "station:1:auto_dj_bpm_sep_min",
        "station:1:auto_dj_bpm_tolerance",
    )

    # GET /api/auto-dj/status should hydrate from PostgreSQL
    status_res = await async_client.get("/api/auto-dj/status", headers=admin_headers)
    assert status_res.status_code == 200
    body = status_res.json()
    assert body["enabled"] is True
    assert body["clock"] == ["A", "C", "B"]
    assert body["min_queue_size"] == 5
    assert body["min_artist_separation_min"] == 45


def test_dsp_chain_master_bypass():
    """When DSPChain.enabled is False, process() returns samples untouched."""
    chain = DSPChain()
    chain.set_effect_enabled(0, True)  # GainEffect
    chain.get_effect(0).set_params({"gain_db": 12.0})

    samples = np.array([1000, -1000, 500, -500], dtype=np.int16)
    chain.enabled = False
    out_bypassed = chain.process(samples)
    assert np.array_equal(out_bypassed, samples)

    chain.enabled = True
    out_active = chain.process(samples)
    assert not np.array_equal(out_active, samples)
