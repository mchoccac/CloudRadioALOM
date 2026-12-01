"""
WebRTC Ultra-Low-Latency Microphone Manager using aiortc (Opus over UDP).

Decodes incoming WebRTC audio tracks (Opus -> S16LE mono 44100 Hz via PyAV)
and feeds PCM chunks directly into RadioEngine.push_mic_audio(), reusing all
existing ducking, Mic Bed looping, and fade-out behavior without blocking
the FastAPI event loop.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Optional

import aioice.ice
import av
import numpy as np
from aiortc import RTCConfiguration, RTCIceServer, RTCPeerConnection, RTCSessionDescription
from aiortc.mediastreams import MediaStreamError

from app.config import settings
from app.engine.radio_engine import get_engine

logger = logging.getLogger(__name__)

_AIOICE_PATCHED = False
_NEXT_PORT_OFFSET = 0


def _parse_udp_port_range() -> tuple[int, int]:
    raw = (settings.webrtc_udp_port_range or "40000-40020").strip()
    try:
        start_s, end_s = raw.split("-", 1)
        start_p, end_p = int(start_s), int(end_s)
        if 1024 <= start_p <= end_p <= 65535:
            return start_p, end_p
    except Exception:
        pass
    return 40000, 40020


def _install_aioice_port_range_patch() -> None:
    """
    Bind aioice UDP sockets within WEBRTC_UDP_PORT_RANGE and advertise a reachable
    host candidate (WEBRTC_PUBLIC_IP or 127.0.0.1 for local Docker) so WebRTC
    connects directly over mapped Docker UDP ports.
    """
    global _AIOICE_PATCHED
    if _AIOICE_PATCHED:
        return
    _AIOICE_PATCHED = True

    orig_get_candidates = aioice.ice.Connection.get_component_candidates

    async def _patched_get_candidates(self, component: int, addresses: list[str], timeout: int = 5):
        global _NEXT_PORT_OFFSET
        min_p, max_p = _parse_udp_port_range()
        span = max(1, max_p - min_p + 1)
        loop = asyncio.get_running_loop()
        orig_create_dgram = loop.create_datagram_endpoint

        async def _ranged_create_dgram(protocol_factory, local_addr=None, **kwargs):
            global _NEXT_PORT_OFFSET
            if (
                local_addr is not None
                and isinstance(local_addr, tuple)
                and len(local_addr) == 2
                and local_addr[1] == 0
            ):
                addr = local_addr[0]
                for attempt in range(span):
                    port = min_p + ((_NEXT_PORT_OFFSET + attempt) % span)
                    try:
                        res = await orig_create_dgram(
                            protocol_factory, local_addr=(addr, port), **kwargs
                        )
                        _NEXT_PORT_OFFSET = (_NEXT_PORT_OFFSET + attempt + 1) % span
                        return res
                    except OSError:
                        continue
            return await orig_create_dgram(protocol_factory, local_addr=local_addr, **kwargs)

        loop.create_datagram_endpoint = _ranged_create_dgram  # type: ignore[method-assign]
        try:
            candidates = await orig_get_candidates(self, component, addresses, timeout=min(timeout, 1))
        finally:
            loop.create_datagram_endpoint = orig_create_dgram  # type: ignore[method-assign]

        extra_ip = (settings.webrtc_public_ip or "").strip()
        existing_hosts = {(c.host, c.port) for c in candidates}
        added: list[aioice.ice.Candidate] = []
        for c in candidates:
            if c.type != "host":
                continue
            try:
                if ipaddress.ip_address(c.host).version != 4:
                    continue
            except ValueError:
                continue

            target_ip = extra_ip if extra_ip else ("127.0.0.1" if c.host != "127.0.0.1" else "")
            if target_ip and (target_ip, c.port) not in existing_hosts:
                added.append(
                    aioice.ice.Candidate(
                        foundation=aioice.ice.candidate_foundation("host", "udp", target_ip),
                        component=c.component,
                        transport="udp",
                        priority=aioice.ice.candidate_priority(c.component, "host"),
                        host=target_ip,
                        port=c.port,
                        type="host",
                    )
                )
                existing_hosts.add((target_ip, c.port))

        return candidates + added

    aioice.ice.Connection.get_component_candidates = _patched_get_candidates  # type: ignore[method-assign]


@dataclass
class PeerSession:
    peer_id: str
    pc: RTCPeerConnection
    station_id: int
    user_id: int
    consumer_task: Optional[asyncio.Task] = None
    created_at: float = field(default_factory=time.time)


class WebRTCMicManager:
    """Manages active WebRTC RTCPeerConnection microphone sessions."""

    def __init__(self) -> None:
        self._peers: dict[str, PeerSession] = {}
        self._lock = asyncio.Lock()
        _install_aioice_port_range_patch()

    def get_ice_servers_dict(self, include_turn_credentials: bool = False) -> list[dict]:
        """Return public ICE server dicts for frontend RTCPeerConnection."""
        servers: list[dict] = []
        if settings.webrtc_stun_url:
            servers.append({"urls": [settings.webrtc_stun_url]})
        if settings.webrtc_turn_url and include_turn_credentials:
            turn_entry: dict = {"urls": [settings.webrtc_turn_url]}
            if settings.webrtc_turn_user:
                turn_entry["username"] = settings.webrtc_turn_user
            if settings.webrtc_turn_pass:
                turn_entry["credential"] = settings.webrtc_turn_pass
            servers.append(turn_entry)
        return servers

    def _build_rtc_configuration(self) -> RTCConfiguration:
        ice_servers: list[RTCIceServer] = []
        # Skip external STUN in backend when explicit public IP is provided without TURN
        if settings.webrtc_stun_url and not (settings.webrtc_public_ip and not settings.webrtc_turn_url):
            ice_servers.append(RTCIceServer(urls=[settings.webrtc_stun_url]))
        if settings.webrtc_turn_url:
            ice_servers.append(
                RTCIceServer(
                    urls=[settings.webrtc_turn_url],
                    username=settings.webrtc_turn_user or None,
                    credential=settings.webrtc_turn_pass or None,
                )
            )
        return RTCConfiguration(iceServers=ice_servers)

    async def _wait_for_ice_gathering(self, pc: RTCPeerConnection, timeout: float = 0.4) -> None:
        """Wait briefly (<=400ms) for ICE candidates without stalling in LAN/Docker."""
        if pc.iceGatheringState == "complete":
            return

        done = asyncio.Event()

        @pc.on("icegatheringstatechange")
        def _on_ice_gathering_state_change() -> None:
            if pc.iceGatheringState == "complete":
                done.set()

        try:
            await asyncio.wait_for(done.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            logger.debug("ICE gathering timed out after %.1fs; proceeding with gathered candidates", timeout)

    async def _consume_audio_track(self, peer_id: str, track, station_id: int) -> None:
        """Decode incoming Opus frames to S16LE 44100 Hz mono PCM and push to RadioEngine."""
        resampler = av.AudioResampler(format="s16", layout="mono", rate=44100)
        engine = get_engine(station_id)
        if not engine.is_mic_active():
            engine.mic_on()
            logger.info("WebRTC mic activated on station_id=%s (peer=%s)", station_id, peer_id)

        try:
            while True:
                frame = await track.recv()
                resampled = resampler.resample(frame)
                if not resampled:
                    continue
                for rframe in resampled:
                    arr = rframe.to_ndarray()
                    if arr.dtype != np.int16:
                        arr = arr.astype(np.int16)
                    pcm_bytes = arr.tobytes()
                    if pcm_bytes and engine.is_mic_active():
                        engine.push_mic_audio(pcm_bytes)
        except MediaStreamError:
            logger.info("WebRTC audio track ended (peer=%s)", peer_id)
        except asyncio.CancelledError:
            logger.debug("WebRTC audio consumer cancelled (peer=%s)", peer_id)
            raise
        except Exception as exc:
            logger.error("WebRTC audio consumer error (peer=%s): %s", peer_id, exc)

    async def handle_offer(
        self,
        sdp: str,
        sdp_type: str,
        station_id: int = 1,
        user_id: int = 0,
    ) -> dict:
        """Negotiate an SDP offer and return {peer_id, sdp, type}."""
        peer_id = str(uuid.uuid4())
        pc = RTCPeerConnection(configuration=self._build_rtc_configuration())
        session = PeerSession(peer_id=peer_id, pc=pc, station_id=station_id, user_id=user_id)

        async with self._lock:
            self._peers[peer_id] = session

        @pc.on("track")
        def on_track(track) -> None:
            if track.kind == "audio":
                logger.info("WebRTC received audio track for peer=%s station=%s", peer_id, station_id)
                session.consumer_task = asyncio.create_task(
                    self._consume_audio_track(peer_id, track, station_id)
                )

        @pc.on("connectionstatechange")
        def on_connectionstatechange() -> None:
            state = pc.connectionState
            logger.info("WebRTC peer=%s connectionState=%s", peer_id, state)
            if state in ("failed", "closed", "disconnected"):
                asyncio.create_task(self.close_peer(peer_id))

        @pc.on("iceconnectionstatechange")
        def on_iceconnectionstatechange() -> None:
            state = pc.iceConnectionState
            if state in ("failed", "closed"):
                logger.info("WebRTC peer=%s iceConnectionState=%s; closing", peer_id, state)
                asyncio.create_task(self.close_peer(peer_id))

        try:
            await pc.setRemoteDescription(RTCSessionDescription(sdp=sdp, type=sdp_type))
            answer = await pc.createAnswer()
            await pc.setLocalDescription(answer)
            await self._wait_for_ice_gathering(
                pc, timeout=min(float(settings.webrtc_ice_timeout_sec), 0.4)
            )
            return {
                "peer_id": peer_id,
                "sdp": pc.localDescription.sdp,
                "type": pc.localDescription.type,
            }
        except Exception:
            await self.close_peer(peer_id)
            raise

    async def close_peer(self, peer_id: str) -> bool:
        """Close a WebRTC peer session and turn off mic if no peers remain for that station."""
        async with self._lock:
            session = self._peers.pop(peer_id, None)
            if session is None:
                return False
            remaining_for_station = any(
                p.station_id == session.station_id for p in self._peers.values()
            )

        if session.consumer_task and not session.consumer_task.done():
            session.consumer_task.cancel()
            try:
                await session.consumer_task
            except asyncio.CancelledError:
                pass
            except Exception:
                pass

        try:
            await session.pc.close()
        except Exception as exc:
            logger.debug("Error closing RTCPeerConnection %s: %s", peer_id, exc)

        if not remaining_for_station:
            engine = get_engine(session.station_id)
            if engine.is_mic_active():
                engine.mic_off()
                logger.info("WebRTC mic deactivated on station_id=%s (peer=%s closed)", session.station_id, peer_id)

        return True

    async def close_all(self) -> None:
        """Close all active WebRTC peer sessions (used on app shutdown)."""
        async with self._lock:
            peer_ids = list(self._peers.keys())
        for pid in peer_ids:
            await self.close_peer(pid)

    def active_peer_count(self) -> int:
        return len(self._peers)


_webrtc_mic_manager: Optional[WebRTCMicManager] = None


def get_webrtc_mic_manager() -> WebRTCMicManager:
    global _webrtc_mic_manager
    if _webrtc_mic_manager is None:
        _webrtc_mic_manager = WebRTCMicManager()
    return _webrtc_mic_manager
