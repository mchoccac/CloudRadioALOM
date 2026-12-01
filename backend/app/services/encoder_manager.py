"""
Multi-Encoder Streaming Manager — Manages N concurrent Icecast2 / Shoutcast2 encoders
with metadata templates and exponential backoff state tracking.
"""

import asyncio
import time
from typing import Dict, Any, Optional
import numpy as np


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
    """Runtime status, backoff tracker, and PCM fan-out manager for configured encoders."""

    def __init__(self):
        self._runtime: Dict[str, Dict[str, Any]] = {}
        self._clients: Dict[str, Any] = {}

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

    def sync_encoder(self, enc_id: str, config: Dict[str, Any]):
        """Register/update an encoder client and start or stop it based on `enabled`."""
        from app.services.icecast_client import IcecastClient

        if enc_id not in self._runtime:
            self.register_encoder(enc_id, config)
        else:
            self._runtime[enc_id]["config"] = config

        client = self._clients.get(enc_id)
        if client is None:
            client = IcecastClient(
                encoder_id=enc_id,
                on_connected=self.mark_connected,
                on_disconnected=self.mark_disconnected,
            )
            self._clients[enc_id] = client

        client.update_settings({
            "broadcast_enabled": bool(config.get("enabled", False)),
            "icecast_host": config.get("host", "icecast"),
            "icecast_port": int(config.get("port", 8000)),
            "icecast_mount": config.get("mount", "/live"),
            "icecast_password": config.get("password", "hackme"),
            "icecast_bitrate": int(config.get("bitrate", 128)),
            "icecast_format": config.get("codec", "mp3"),
            "metadata_template": config.get("metadata_template", "%artist - %title"),
            "protocol": config.get("protocol", "icecast2"),
            "icecast_name": config.get("name", "Cloud Radio ALOM"),
        })

    def remove_encoder(self, enc_id: str):
        """Stop and remove an encoder client and its runtime state."""
        client = self._clients.pop(enc_id, None)
        if client is not None:
            client.stop()
        self._runtime.pop(enc_id, None)

    def push_audio_chunk(self, chunk: np.ndarray):
        """Non-blocking fan-out of a PCM audio chunk to all active encoder clients."""
        for client in list(self._clients.values()):
            if getattr(client, "running", False):
                client.push_audio_chunk(chunk)

    async def update_metadata_all(self, artist: str, title: str, do_not_send_title: bool = False):
        """Concurrently update metadata across all active encoder clients."""
        tasks = [
            client.update_metadata(artist, title, do_not_send_title=do_not_send_title)
            for client in list(self._clients.values())
            if getattr(client, "running", False)
        ]
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    def stop_all(self):
        """Stop all active encoder clients cleanly."""
        for client in list(self._clients.values()):
            client.stop()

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

    def get_all_statuses(self) -> Dict[str, Dict[str, Any]]:
        """Return runtime statuses for all registered encoders (used by /ws/status)."""
        out: Dict[str, Dict[str, Any]] = {}
        for enc_id, st in self._runtime.items():
            cfg = st.get("config") or {}
            status = self.get_status(enc_id)
            status["name"] = cfg.get("name", "")
            status["enabled"] = bool(cfg.get("enabled", False))
            out[enc_id] = status
        return out


_encoder_managers: Dict[int, MultiEncoderManager] = {}


def get_encoder_manager(station_id: int = 1) -> MultiEncoderManager:
    if station_id not in _encoder_managers:
        _encoder_managers[station_id] = MultiEncoderManager()
    return _encoder_managers[station_id]
