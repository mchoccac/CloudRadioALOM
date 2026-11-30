"""
EngineRegistry — Per-station runtime isolation for Multi-Station Cloud Radio ALOM.

Manages isolated RadioEngine, RadioScheduler, MultiEncoderManager, HLSStreamer,
AuxPlayerManager, and DSPChain instances keyed by station_id.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Dict, List, Optional

from app.engine.aux_player import AuxPlayerManager, get_aux_manager
from app.engine.dsp_processor import DSPChain, get_dsp_chain
from app.engine.radio_engine import RadioEngine, get_engine
from app.scheduler.scheduler import RadioScheduler, get_scheduler
from app.services.encoder_manager import MultiEncoderManager, get_encoder_manager
from app.services.hls_streamer import HLSStreamer, get_hls_streamer

logger = logging.getLogger(__name__)


@dataclass
class StationRuntime:
    station_id: int
    slug: str
    engine: RadioEngine
    scheduler: RadioScheduler
    encoder_manager: MultiEncoderManager
    hls_streamer: HLSStreamer
    aux_manager: AuxPlayerManager
    dsp_chain: DSPChain
    active: bool = False


class EngineRegistry:
    """Registry managing lifecycle of all active StationRuntime instances."""

    def __init__(self) -> None:
        self._runtimes: Dict[int, StationRuntime] = {}
        self._lock = asyncio.Lock()

    def get_or_create(self, station_id: int, slug: str = "default") -> StationRuntime:
        if station_id not in self._runtimes:
            self._runtimes[station_id] = StationRuntime(
                station_id=station_id,
                slug=slug,
                engine=get_engine(station_id),
                scheduler=get_scheduler(station_id),
                encoder_manager=get_encoder_manager(station_id),
                hls_streamer=get_hls_streamer(station_id),
                aux_manager=get_aux_manager(station_id),
                dsp_chain=get_dsp_chain(station_id),
            )
        elif slug and self._runtimes[station_id].slug != slug:
            self._runtimes[station_id].slug = slug
        return self._runtimes[station_id]

    async def start_station(self, station_id: int, slug: str = "default") -> StationRuntime:
        async with self._lock:
            rt = self.get_or_create(station_id, slug=slug)
            if not rt.active:
                await rt.scheduler.start()
                rt.active = True
                logger.info("Started StationRuntime station_id=%s slug=%s", station_id, slug)
            return rt

    async def stop_station(self, station_id: int) -> None:
        async with self._lock:
            rt = self._runtimes.get(station_id)
            if not rt:
                return
            try:
                rt.encoder_manager.stop_all()
                rt.hls_streamer.stop()
                await rt.scheduler.stop()
                rt.engine.cleanup()
            except Exception as exc:
                logger.error("Error stopping station_id=%s: %s", station_id, exc)
            finally:
                rt.active = False

    def is_station_running(self, station_id: int) -> bool:
        rt = self._runtimes.get(station_id)
        return bool(rt and rt.active)

    def list_active_station_ids(self) -> List[int]:
        return [sid for sid, rt in self._runtimes.items() if rt.active] or [1]

    async def shutdown_all(self) -> None:
        for sid in list(self._runtimes.keys()):
            await self.stop_station(sid)


_registry: Optional[EngineRegistry] = None


def get_engine_registry() -> EngineRegistry:
    global _registry
    if _registry is None:
        _registry = EngineRegistry()
    return _registry
