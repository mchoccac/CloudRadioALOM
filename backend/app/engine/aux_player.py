"""
AUX Players (AUX 1 & AUX 2) — Independent simultaneous overlay/bed decks.
"""

import logging
import threading
from pathlib import Path
from typing import Dict, Any, Optional
import numpy as np

from app.config import settings

logger = logging.getLogger(__name__)


class AuxPlayerManager:
    """Manages AUX 1 and AUX 2 independent playback decks."""

    def __init__(self):
        self._lock = threading.RLock()
        self._decks: Dict[int, Dict[str, Any]] = {
            1: {"player": None, "filename": None, "volume": 0.8, "playing": False},
            2: {"player": None, "filename": None, "volume": 0.8, "playing": False},
        }

    def play(self, slot: int, filename: str, volume: Optional[float] = None) -> bool:
        if slot not in (1, 2):
            return False
        from app.engine.radio_engine import PyAVPlayer

        path = Path(filename)
        if not path.is_absolute():
            path = Path(settings.audio_dir) / filename
        if not path.exists():
            return False

        with self._lock:
            deck = self._decks[slot]
            if deck["player"] is not None:
                deck["player"].stop()
                deck["player"] = None
            vol = max(0.0, min(1.5, float(volume if volume is not None else deck["volume"])))
            player = PyAVPlayer(str(path), volume=vol)
            player.start()
            deck["player"] = player
            deck["filename"] = filename
            deck["volume"] = vol
            deck["playing"] = player.is_running()
            return deck["playing"]

    def stop(self, slot: int) -> bool:
        if slot not in (1, 2):
            return False
        with self._lock:
            deck = self._decks[slot]
            if deck["player"] is not None:
                deck["player"].stop()
                deck["player"] = None
            deck["playing"] = False
            return True

    def set_volume(self, slot: int, volume: float) -> bool:
        if slot not in (1, 2):
            return False
        with self._lock:
            vol = max(0.0, min(1.5, float(volume)))
            deck = self._decks[slot]
            deck["volume"] = vol
            if deck["player"] is not None:
                deck["player"].set_volume(vol)
            return True

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            out = {}
            for slot, deck in self._decks.items():
                p = deck["player"]
                running = bool(p and p.is_running())
                if not running and deck["playing"]:
                    deck["playing"] = False
                    deck["player"] = None
                out[f"aux{slot}"] = {
                    "slot": slot,
                    "filename": deck["filename"],
                    "volume": deck["volume"],
                    "playing": running,
                }
            return out

    def mix_into(self, mixed: np.ndarray) -> np.ndarray:
        """Mix active AUX deck audio into the main float32 buffer."""
        with self._lock:
            for slot, deck in self._decks.items():
                player = deck["player"]
                if player is None:
                    continue
                if not player.is_running():
                    deck["playing"] = False
                    deck["player"] = None
                    continue
                chunk = player.read_chunk()
                if chunk is None:
                    continue
                aux_arr = np.frombuffer(chunk, dtype=np.int16).astype(np.float32) * deck["volume"]
                if len(aux_arr) < len(mixed):
                    aux_arr = np.pad(aux_arr, (0, len(mixed) - len(aux_arr)))
                elif len(aux_arr) > len(mixed):
                    aux_arr = aux_arr[:len(mixed)]
                mixed = mixed + aux_arr
            return mixed


_aux_managers: dict[int, AuxPlayerManager] = {}


def get_aux_manager(station_id: int = 1) -> AuxPlayerManager:
    if station_id not in _aux_managers:
        _aux_managers[station_id] = AuxPlayerManager()
    return _aux_managers[station_id]
