"""
Observability & Prometheus Metrics API (/api/metrics and /api/metrics/json).
"""

import logging
from fastapi import APIRouter, Depends, Response

from app.auth.deps import get_current_user
from app.engine.dsp_processor import get_dsp_chain
from app.engine.radio_engine import get_engine
from app.services.redis_queue import get_queue

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Observability"])


async def _collect_metrics() -> dict:
    engine = get_engine()
    st = engine.get_status()
    queue_items = await get_queue()
    dsp_chain = get_dsp_chain()
    active_dsp = sum(1 for eff in dsp_chain.get_effects() if eff.enabled)

    from app.api.websocket import manager
    ws_clients = len(manager._connections)

    icecast_connected = 1 if getattr(engine.icecast_client, "running", False) else 0
    relay_active = 1 if getattr(st, "relay_mode", "NONE") not in ("NONE", "", None) else 0
    is_playing = 1 if st.state.value == "playing" else 0

    return {
        "state": st.state.value,
        "playing": is_playing,
        "queue_length": len(queue_items),
        "ws_clients": ws_clients,
        "icecast_connected": icecast_connected,
        "relay_active": relay_active,
        "dsp_active_effects": active_dsp,
        "mic_active": 1 if engine.is_mic_active() else 0,
    }


@router.get("/api/metrics")
async def prometheus_metrics():
    """Prometheus text exposition metrics endpoint."""
    m = await _collect_metrics()
    lines = [
        "# HELP cloud_radio_engine_playing 1 if RadioEngine is currently playing",
        "# TYPE cloud_radio_engine_playing gauge",
        f"cloud_radio_engine_playing {m['playing']}",
        "# HELP cloud_radio_queue_length Number of items in Redis playback queue",
        "# TYPE cloud_radio_queue_length gauge",
        f"cloud_radio_queue_length {m['queue_length']}",
        "# HELP cloud_radio_ws_clients Active /ws/status WebSocket clients",
        "# TYPE cloud_radio_ws_clients gauge",
        f"cloud_radio_ws_clients {m['ws_clients']}",
        "# HELP cloud_radio_icecast_connected 1 if Icecast source client is connected",
        "# TYPE cloud_radio_icecast_connected gauge",
        f"cloud_radio_icecast_connected {m['icecast_connected']}",
        "# HELP cloud_radio_relay_active 1 if Network Relay is currently active",
        "# TYPE cloud_radio_relay_active gauge",
        f"cloud_radio_relay_active {m['relay_active']}",
        "# HELP cloud_radio_dsp_active_effects Number of enabled DSP effects",
        "# TYPE cloud_radio_dsp_active_effects gauge",
        f"cloud_radio_dsp_active_effects {m['dsp_active_effects']}",
        "# HELP cloud_radio_mic_active 1 if browser microphone is active",
        "# TYPE cloud_radio_mic_active gauge",
        f"cloud_radio_mic_active {m['mic_active']}",
    ]
    return Response(content="\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")


@router.get("/api/metrics/json")
async def json_metrics(user=Depends(get_current_user)):
    """Authenticated JSON telemetry summary."""
    return await _collect_metrics()
