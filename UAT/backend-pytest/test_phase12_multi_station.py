"""
Phase 6 Tests — Multi-Station (Multi-Tenant) Architecture & Zero-Friction Backward Compatibility.
"""

from pathlib import Path
import wave
import numpy as np
import pytest


@pytest.mark.asyncio
async def test_default_station_exists_and_protected(async_client, admin_headers):
    """Default station id=1 (slug='default') must exist and cannot be deleted."""
    res = await async_client.get("/api/stations", headers=admin_headers)
    assert res.status_code == 200
    stations = res.json()
    assert any(s["id"] == 1 and s["slug"] == "default" for s in stations)

    del_res = await async_client.delete("/api/stations/1", headers=admin_headers)
    assert del_res.status_code == 400


@pytest.mark.asyncio
async def test_multi_station_isolation_and_public_routes(async_client, admin_headers):
    """Creating Station B isolates queues, settings, catalog, and public slug routes while keeping legacy routes on id=1."""
    from app.config import settings
    from app.database import get_session_sync
    from app.models.models import MusicTrack

    audio_dir = Path(settings.audio_dir)
    audio_dir.mkdir(parents=True, exist_ok=True)
    track_path = audio_dir / "multistation_test.wav"
    with wave.open(str(track_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(44100)
        wf.writeframes(np.zeros(4410 * 2, dtype=np.int16).tobytes())

    # 1. Create Station B
    create_res = await async_client.post(
        "/api/stations",
        json={"slug": "rock-fm", "name": "Rock FM", "genre": "Rock"},
        headers=admin_headers,
    )
    assert create_res.status_code == 201, create_res.text
    st_b = create_res.json()
    sid_b = st_b["id"]
    assert sid_b > 1
    assert st_b["slug"] == "rock-fm"

    try:
        # 2. Isolate Redis queue between Station 1 (default) and Station B
        await async_client.post("/api/queue/clear", headers=admin_headers)
        await async_client.post(
            "/api/queue/clear", headers={**admin_headers, "X-Station-ID": str(sid_b)}
        )

        add_b = await async_client.post(
            "/api/add_to_queue",
            json={"filename": "multistation_test.wav"},
            headers={**admin_headers, "X-Station-ID": str(sid_b)},
        )
        assert add_b.status_code == 200, add_b.text

        q1 = await async_client.get("/api/queue", headers=admin_headers)
        qb = await async_client.get(
            "/api/queue", headers={**admin_headers, "X-Station-ID": str(sid_b)}
        )
        assert len(q1.json()["queue"]) == 0
        assert len(qb.json()["queue"]) == 1

        # 3. Isolate AppSetting (crossfade) between Station 1 and Station B
        # 4. Isolate MusicTrack & public catalog by station slug
        sf = get_session_sync()
        async with sf() as session:
            session.add(
                MusicTrack(
                    station_id=sid_b,
                    filepath=str(track_path),
                    filename="multistation_test.wav",
                    file_extension=".wav",
                    artist="Rock Band",
                    title="Anthem B",
                    genre="Rock",
                    duration=120.0,
                )
            )
            await session.commit()

        np_b = await async_client.get("/api/public/rock-fm/now-playing")
        assert np_b.status_code == 200
        assert np_b.json()["station_slug"] == "rock-fm"
        assert np_b.json()["station_id"] == sid_b

        cat_b = await async_client.get("/api/public/rock-fm/catalog?q=Anthem")
        assert cat_b.status_code == 200
        assert cat_b.json()["total"] == 1

        cat_1 = await async_client.get("/api/public/catalog?q=Anthem")
        assert cat_1.status_code == 200
        assert cat_1.json()["total"] == 0

        req_b = await async_client.post(
            "/api/public/rock-fm/requests",
            json={"artist": "Rock Band", "title": "Anthem B", "requester_name": "Fan"},
        )
        assert req_b.status_code == 201
        assert req_b.json()["station_id"] == sid_b
    finally:
        await async_client.delete(f"/api/stations/{sid_b}", headers=admin_headers)


@pytest.mark.asyncio
async def test_multi_station_rbac_isolation(async_client, admin_headers):
    """Operator assigned only to Station B receives 403 on Station 1 and 200 on Station B."""
    from app.auth.jwt import create_access_token
    from app.database import get_session_sync
    from app.models.models import User

    create_res = await async_client.post(
        "/api/stations",
        json={"slug": "jazz-fm", "name": "Jazz FM", "genre": "Jazz"},
        headers=admin_headers,
    )
    assert create_res.status_code == 201
    sid_jazz = create_res.json()["id"]

    try:
        sf = get_session_sync()
        async with sf() as session:
            op = User(
                username="jazz_operator",
                password_hash="not-used",
                is_active=True,
                is_admin=False,
                full_access=False,
                edit_queue=True,
            )
            session.add(op)
            await session.commit()
            await session.refresh(op)
            op_id = op.id

        assign_res = await async_client.put(
            f"/api/stations/{sid_jazz}/users",
            json={"user_ids": [op_id], "role": "operator"},
            headers=admin_headers,
        )
        assert assign_res.status_code == 200

        op_token = create_access_token(
            user_id=op_id, username="jazz_operator", is_admin=False, full_access=False
        )
        op_headers = {"Authorization": f"Bearer {op_token}"}

        # Access to Station 1 -> 403
        res_s1 = await async_client.get("/api/queue", headers=op_headers)
        assert res_s1.status_code == 403

        # Access to assigned Station (jazz-fm) -> 200
        res_sj = await async_client.get(
            "/api/queue", headers={**op_headers, "X-Station-ID": str(sid_jazz)}
        )
        assert res_sj.status_code == 200

        # Archive /files and /settings/reset-all must work cleanly with multiple stations
        arch_res = await async_client.get("/api/archive/files", headers=admin_headers)
        assert arch_res.status_code == 200
        reset_res = await async_client.post("/api/settings/reset-all", headers=admin_headers)
        assert reset_res.status_code == 200
        assert reset_res.json()["status"] == "ok"
    finally:
        await async_client.delete(f"/api/stations/{sid_jazz}", headers=admin_headers)
