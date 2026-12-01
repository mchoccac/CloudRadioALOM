"""
Phase 6 Gate Tests — Multi-Encoder, AUX Players, Song Requests & Audit Log.
"""

import wave
from pathlib import Path
import numpy as np
import pytest

from app.config import settings
from app.services.encoder_manager import format_metadata_template, MultiEncoderManager


def test_multi_encoder_metadata_template_and_backoff():
    """format_metadata_template and MultiEncoderManager backoff must behave as specified."""
    assert format_metadata_template("%artist - %title | %station", "Daft Punk", "One More Time", "RadioCC") == "Daft Punk - One More Time | RadioCC"
    assert format_metadata_template("%artist - %title", "A", "B", "RadioCC", do_not_send_title=True) == "RadioCC"

    mgr = MultiEncoderManager()
    mgr.register_encoder("enc1", {"host": "icecast"})
    assert mgr.mark_disconnected("enc1") == 2
    assert mgr.mark_disconnected("enc1") == 4
    mgr.mark_connected("enc1")
    st = mgr.get_status("enc1")
    assert st["connected"] is True
    assert st["backoff_sec"] == 2


@pytest.mark.asyncio
async def test_encoders_crud_requests_and_audit_log(async_client, admin_headers):
    """Multi-Encoder CRUD, Song Requests approve/reject, and Audit Log CSV export must work."""
    # 1. Create & list encoder
    enc_res = await async_client.post(
        "/api/encoders",
        json={"name": "Main MP3", "protocol": "icecast2", "codec": "mp3", "bitrate": 192},
        headers=admin_headers,
    )
    assert enc_res.status_code == 201
    enc_id = enc_res.json()["id"]

    list_res = await async_client.get("/api/encoders", headers=admin_headers)
    assert list_res.status_code == 200
    assert any(e["id"] == enc_id for e in list_res.json()["encoders"])

    # 2. Public Song Request submission + DJ approval
    req_res = await async_client.post(
        "/api/requests",
        json={"artist": "Queen", "title": "Bohemian Rhapsody", "requester_name": "Alex"},
    )
    assert req_res.status_code == 201
    req_id = req_res.json()["id"]

    app_res = await async_client.post(f"/api/requests/{req_id}/approve", headers=admin_headers)
    assert app_res.status_code == 200
    assert app_res.json()["status"] == "approved"

    # 3. Audit Log + CSV export
    log_res = await async_client.get("/api/audit-logs", headers=admin_headers)
    assert log_res.status_code == 200
    assert any(l["action"] == "encoder_create" for l in log_res.json()["logs"])

    csv_res = await async_client.get("/api/audit-logs/export", headers=admin_headers)
    assert csv_res.status_code == 200
    assert "encoder_create" in csv_res.text

    # 4. Delete encoder
    del_res = await async_client.delete(f"/api/encoders/{enc_id}", headers=admin_headers)
    assert del_res.status_code == 200


@pytest.mark.asyncio
async def test_aux_player_status_and_volume(async_client, admin_headers):
    """AUX status and volume endpoints must respond cleanly."""
    st_res = await async_client.get("/api/aux/status", headers=admin_headers)
    assert st_res.status_code == 200
    assert "aux1" in st_res.json() and "aux2" in st_res.json()

    vol_res = await async_client.put("/api/aux/1/volume", json={"volume": 0.65}, headers=admin_headers)
    assert vol_res.status_code == 200
    assert vol_res.json()["volume"] == 0.65
