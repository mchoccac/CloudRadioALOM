"""
Multi-Encoder Streaming Manager — Manages N concurrent Icecast2 / Shoutcast2 encoders
with metadata templates and exponential backoff state tracking.
"""

import time
from typing import Dict, Any, Optional


def format_metadata_template(
    template: str,
    artist: str,
    title: str,
    station: str = "Cloud Radio",
    do_not_send_title: bool = False,
) -> str:
    """Render a RadioBOSS-style metadata template (%artist, %title, %station)."""
    if do_not_send_title:
        return station
    tpl = template or "%artist - %title"
    rendered = (
        tpl.replace("%artist", artist or "")
        .replace("%title", title or "")
        .replace("%station", station or "")
    )
    return rendered.strip(" -|") or station


class MultiEncoderManager:
    """In-memory runtime status & backoff tracker for configured encoders."""

    def __init__(self):
        self._runtime: Dict[str, Dict[str, Any]] = {}

    def register_encoder(self, enc_id: str, config: Dict[str, Any]):
        self._runtime[enc_id] = {
            "id": enc_id,
            "connected": False,
            "started_at": None,
            "reconnect_attempts": 0,
            "backoff_sec": 2,
            "last_metadata": "",
            "config": config,
        }

    def mark_connected(self, enc_id: str):
        st = self._runtime.setdefault(enc_id, {"id": enc_id})
        st["connected"] = True
        st["started_at"] = time.time()
        st["reconnect_attempts"] = 0
        st["backoff_sec"] = 2

    def mark_disconnected(self, enc_id: str) -> int:
        st = self._runtime.setdefault(enc_id, {"id": enc_id, "reconnect_attempts": 0, "backoff_sec": 2})
        st["connected"] = False
        st["reconnect_attempts"] = st.get("reconnect_attempts", 0) + 1
        st["backoff_sec"] = min(60, 2 ** min(5, st["reconnect_attempts"]))
        return st["backoff_sec"]

    def get_status(self, enc_id: str) -> Dict[str, Any]:
        st = self._runtime.get(enc_id, {})
        uptime = int(time.time() - st["started_at"]) if st.get("connected") and st.get("started_at") else 0
        return {
            "connected": bool(st.get("connected", False)),
            "uptime_sec": uptime,
            "reconnect_attempts": int(st.get("reconnect_attempts", 0)),
            "backoff_sec": int(st.get("backoff_sec", 2)),
        }


_encoder_manager: Optional[MultiEncoderManager] = None


def get_encoder_manager() -> MultiEncoderManager:
    global _encoder_manager
    if _encoder_manager is None:
        _encoder_manager = MultiEncoderManager()
    return _encoder_manager
