"""
Icecast Audience Telemetry Worker — Non-blocking periodic listener stats collector.
Supports Icecast /status-json.xsl (JSON) and /admin/stats (XML).
"""

import asyncio
import logging
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Any, Dict, Optional

import httpx

logger = logging.getLogger(__name__)


def parse_icecast_stats(payload: Any, mount: str = "/stream") -> Dict[str, Any]:
    """Parse Icecast JSON or XML stats into {listeners, peak_listeners, mount, current_track}."""
    if isinstance(payload, dict):
        icestats = payload.get("icestats", payload)
        sources = icestats.get("source", [])
        if isinstance(sources, dict):
            sources = [sources]
        target = None
        for src in sources:
            listenurl = str(src.get("listenurl", ""))
            if listenurl.endswith(mount) or src.get("mount") == mount:
                target = src
                break
        if target is None and sources:
            target = sources[0]
        if target:
            return {
                "listeners": int(target.get("listeners", 0) or 0),
                "peak_listeners": int(target.get("listener_peak", target.get("listeners", 0)) or 0),
                "mount": mount,
                "current_track": str(target.get("title", "") or ""),
            }
        return {"listeners": 0, "peak_listeners": 0, "mount": mount, "current_track": ""}

    if isinstance(payload, str):
        root = ET.fromstring(payload)
        for src in root.findall(".//source"):
            m = src.attrib.get("mount", "")
            if m == mount or not mount:
                listeners = int(src.findtext("listeners", "0") or 0)
                peak = int(src.findtext("listener_peak", str(listeners)) or listeners)
                title = src.findtext("title", "") or ""
                return {
                    "listeners": listeners,
                    "peak_listeners": peak,
                    "mount": m or mount,
                    "current_track": title,
                }
    return {"listeners": 0, "peak_listeners": 0, "mount": mount, "current_track": ""}


async def fetch_and_record_icecast_stats(
    session_factory,
    stats_url: str = "http://icecast:8000/status-json.xsl",
    mount: str = "/stream",
    current_track_fallback: str = "",
) -> Optional[Dict[str, Any]]:
    """Fetch Icecast stats asynchronously and store a ListenerSnapshot row."""
    from app.models.models import ListenerSnapshot

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(stats_url)
            if resp.status_code >= 400:
                return None
            ct = resp.headers.get("content-type", "")
            parsed = parse_icecast_stats(resp.json() if "json" in ct or resp.text.lstrip().startswith("{") else resp.text, mount)
    except Exception as e:
        logger.debug(f"Icecast stats fetch skipped: {e}")
        return None

    track_name = parsed["current_track"] or current_track_fallback
    async with session_factory() as session:
        snap = ListenerSnapshot(
            recorded_at=datetime.utcnow(),
            listeners=parsed["listeners"],
            peak_listeners=parsed["peak_listeners"],
            mount=parsed["mount"],
            current_track=track_name[:512],
        )
        session.add(snap)
        await session.commit()
    return parsed


async def icecast_stats_worker(interval_sec: int = 60):
    """Background worker that records Icecast listener snapshots periodically."""
    from app.database import _async_session_maker
    from app.engine.radio_engine import get_engine

    while True:
        try:
            await asyncio.sleep(interval_sec)
            if _async_session_maker is None:
                continue
            engine = get_engine()
            st = engine.get_status()
            if not getattr(engine.icecast_client, "running", False):
                continue
            icecast_settings = getattr(engine.icecast_client, "settings", {}) or {}
            host = icecast_settings.get("icecast_host") or "icecast"
            port = icecast_settings.get("icecast_port") or 8000
            mount = icecast_settings.get("icecast_mount") or "/live"
            url = f"http://{host}:{port}/status-json.xsl"
            await fetch_and_record_icecast_stats(
                _async_session_maker,
                stats_url=url,
                mount=mount,
                current_track_fallback=st.track_name or "",
            )
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.debug(f"icecast_stats_worker error: {e}")
