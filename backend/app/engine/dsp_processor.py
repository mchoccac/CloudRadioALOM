"""
DSP Processor - Audio effects chain for the Radio Engine.

Provides a chain of DSP effects that can be applied to the audio mix
before broadcasting. Each effect can be individually enabled/disabled
and reordered.

Effects implemented:
  - Gain: Pre-DSP volume control
  - GraphicEQ: 10-band graphic equalizer (32Hz - 16kHz)
  - Compressor: Dynamic range compression
  - AutoAmp: Automatic gain control (AGC)
  - GapKiller: Trim silence at start/end of tracks
"""

import math
import json
import logging
from typing import List, Dict, Any, Optional, Callable
from dataclasses import dataclass, field, asdict

import numpy as np

logger = logging.getLogger(__name__)

# Audio constants (match radio_engine.py)
SAMPLE_RATE = 44100
CHUNK_FRAMES = 1024
CHANNELS = 2


# ─── Effect Base ────────────────────────────────────────────────────────

class DSPEffect:
    """Base class for all DSP effects."""
    
    name: str = "base"
    display_name: str = "Base Effect"
    
    def __init__(self):
        self.enabled: bool = True
        self._params: Dict[str, Any] = {}
    
    def process(self, samples: np.ndarray) -> np.ndarray:
        """Process audio samples. Override in subclasses."""
        return samples
    
    def get_params(self) -> Dict[str, Any]:
        """Get current parameters."""
        return self._params
    
    def set_params(self, params: Dict[str, Any]):
        """Update parameters."""
        self._params.update(params)
    
    def reset(self):
        """Reset effect state (for streaming continuity)."""
        pass


# ─── Gain ───────────────────────────────────────────────────────────────

class GainEffect(DSPEffect):
    """Pre-DSP gain control."""
    
    name = "gain"
    display_name = "Gain"
    
    def __init__(self):
        super().__init__()
        self._params = {
            "gain_db": 0.0,  # dB, -20 to +20
        }
    
    def process(self, samples: np.ndarray) -> np.ndarray:
        if not self.enabled:
            return samples
        
        gain_linear = 10.0 ** (self._params["gain_db"] / 20.0)
        if gain_linear == 1.0:
            return samples
        
        result = samples.astype(np.float32)
        result *= gain_linear
        result = np.clip(result, -32768, 32767).astype(np.int16)
        return result


# ─── Graphic Equalizer ──────────────────────────────────────────────────

class GraphicEqualizerEffect(DSPEffect):
    """
    10-band Graphic Equalizer using biquad peaking filters.
    
    Bands: 32Hz, 64Hz, 125Hz, 250Hz, 500Hz, 1kHz, 2kHz, 4kHz, 8kHz, 16kHz
    Each band has a gain of -12dB to +12dB, Q=1.0 (standard graphic EQ width)
    """
    
    name = "graphic_eq"
    display_name = "Graphic EQ"
    
    # Standard ISO octave band center frequencies
    BAND_FREQUENCIES = [32, 64, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]
    BAND_LABELS = ["32Hz", "64Hz", "125Hz", "250Hz", "500Hz", "1kHz", "2kHz", "4kHz", "8kHz", "16kHz"]
    
    def __init__(self):
        super().__init__()
        self._params = {
            "bands": {str(freq): 0.0 for freq in self.BAND_FREQUENCIES},  # dB per band
            "q": 1.0,  # Quality factor
        }
        # Pre-calculate filter coefficients for each band
        self._coeffs: Dict[int, Dict[str, float]] = {}
        self._update_coeffs()
    
    def _update_coeffs(self):
        """Pre-calculate biquad coefficients for all bands."""
        self._coeffs = {}
        q = self._params["q"]
        for freq in self.BAND_FREQUENCIES:
            gain_db = self._params["bands"].get(str(freq), 0.0)
            self._coeffs[freq] = self._biquad_peaking_coeffs(freq, q, gain_db)
    
    def _biquad_peaking_coeffs(self, freq: float, q: float, gain_db: float) -> Dict[str, float]:
        """
        Calculate biquad peaking filter coefficients.
        Based on RBJ Audio EQ Cookbook.
        """
        if gain_db == 0.0:
            return {"b0": 1.0, "b1": 0.0, "b2": 0.0, "a0": 1.0, "a1": 0.0, "a2": 0.0}
        
        a = 10.0 ** (gain_db / 40.0)  # linear amplitude
        omega = 2.0 * math.pi * freq / SAMPLE_RATE
        alpha = math.sin(omega) / (2.0 * q)
        
        b0 = 1.0 + alpha * a
        b1 = -2.0 * math.cos(omega)
        b2 = 1.0 - alpha * a
        a0 = 1.0 + alpha / a
        a1 = -2.0 * math.cos(omega)
        a2 = 1.0 - alpha / a
        
        # Normalize by a0
        return {
            "b0": b0 / a0, "b1": b1 / a0, "b2": b2 / a0,
            "a0": 1.0, "a1": a1 / a0, "a2": a2 / a0,
        }
    
    def _apply_biquad(self, samples: np.ndarray, coeffs: Dict[str, float], 
                      state: Dict[str, float]) -> np.ndarray:
        """
        Apply a biquad filter to samples.
        Uses Direct Form I (stable, no overflow issues).
        """
        if coeffs["b0"] == 1.0 and coeffs["b1"] == 0.0 and coeffs["b2"] == 0.0:
            return samples  # Bypass for flat response
        
        result = np.zeros_like(samples, dtype=np.float32)
        x = samples.astype(np.float32)
        
        for i in range(len(samples)):
            # Direct Form I
            y = (coeffs["b0"] * x[i] + 
                 coeffs["b1"] * state["x1"] + 
                 coeffs["b2"] * state["x2"] -
                 coeffs["a1"] * state["y1"] - 
                 coeffs["a2"] * state["y2"])
            
            # Shift state
            state["x2"] = state["x1"]
            state["x1"] = x[i]
            state["y2"] = state["y1"]
            state["y1"] = y
            
            result[i] = y
        
        return result
    
    def process(self, samples: np.ndarray) -> np.ndarray:
        if not self.enabled:
            return samples
        
        # Check if all bands are at 0dB (bypass)
        all_zero = all(v == 0.0 for v in self._params["bands"].values())
        if all_zero:
            return samples
        
        # Process each band sequentially (cascaded biquads)
        result = samples.astype(np.float32)
        
        for freq in self.BAND_FREQUENCIES:
            gain_db = self._params["bands"].get(str(freq), 0.0)
            if gain_db == 0.0:
                continue
            
            coeffs = self._coeffs.get(freq)
            if coeffs is None:
                continue
            
            # Apply filter to each channel separately
            for ch in range(CHANNELS):
                channel_data = result[ch::CHANNELS]
                state_key = f"{freq}_{ch}"
                if not hasattr(self, '_biquad_states'):
                    self._biquad_states = {}
                if state_key not in self._biquad_states:
                    self._biquad_states[state_key] = {"x1": 0.0, "x2": 0.0, "y1": 0.0, "y2": 0.0}
                
                filtered = self._apply_biquad(channel_data, coeffs, self._biquad_states[state_key])
                result[ch::CHANNELS] = filtered
        
        result = np.clip(result, -32768, 32767).astype(np.int16)
        return result
    
    def set_params(self, params: Dict[str, Any]):
        """Update parameters and recalculate coefficients."""
        self._params.update(params)
        self._update_coeffs()
    
    def reset(self):
        """Clear biquad state for new stream."""
        self._biquad_states = {}


# ─── Compressor ─────────────────────────────────────────────────────────

class CompressorEffect(DSPEffect):
    """
    Dynamic range compressor.
    
    Reduces the level of audio when it exceeds a threshold,
    making loud sounds quieter and allowing overall level to be increased.
    """
    
    name = "compressor"
    display_name = "Compressor"
    
    def __init__(self):
        super().__init__()
        self._params = {
            "threshold_db": -12.0,  # dB, -60 to 0
            "ratio": 2.5,           # 1:1 to 20:1
            "attack_ms": 10.0,      # ms, 0.1 to 100
            "release_ms": 100.0,    # ms, 10 to 1000
            "makeup_gain_db": 0.0,  # dB, 0 to 20 (disabled by default to avoid clipping)
            "knee_db": 6.0,         # dB, 0 to 12 (soft knee width)
        }
        self.enabled = False  # Disabled by default - enable from UI if needed
        self._envelope: float = 0.0  # Current gain reduction envelope
    
    def process(self, samples: np.ndarray) -> np.ndarray:
        if not self.enabled:
            return samples
        
        threshold = self._params["threshold_db"]
        ratio = self._params["ratio"]
        attack_s = self._params["attack_ms"] / 1000.0
        release_s = self._params["release_ms"] / 1000.0
        makeup_db = self._params["makeup_gain_db"]
        knee = self._params["knee_db"]
        
        # Convert to float for processing
        x = samples.astype(np.float32)
        result = np.zeros_like(x)
        
        # Attack and release coefficients (per-frame)
        attack_coeff = math.exp(-1.0 / (attack_s * SAMPLE_RATE)) if attack_s > 0 else 0
        release_coeff = math.exp(-1.0 / (release_s * SAMPLE_RATE)) if release_s > 0 else 0
        
        makeup_linear = 10.0 ** (makeup_db / 20.0)
        
        # Initialize envelope if 0
        if self._envelope == 0.0:
            self._envelope = 1.0
            
        # Process frames (linked stereo)
        for i in range(0, len(x), CHANNELS):
            # Calculate peak level of this frame across all channels
            frame_peak = 0.0
            for ch in range(CHANNELS):
                if i + ch < len(x):
                    frame_peak = max(frame_peak, abs(x[i + ch]))
                    
            if frame_peak < 1:
                level_db = -120.0
            else:
                level_db = 20.0 * math.log10(frame_peak / 32768.0)
            
            # Compute target gain reduction
            if level_db > (threshold - knee / 2.0):
                if knee > 0 and level_db > (threshold - knee / 2.0) and level_db < (threshold + knee / 2.0):
                    # Soft knee
                    x_knee = level_db - threshold + knee / 2.0
                    gain_db = x_knee * (1.0 / ratio - 1.0) / (2.0 * knee) * x_knee
                else:
                    # Hard knee / above knee
                    gain_db = (threshold - level_db) * (1.0 - 1.0 / ratio)
            else:
                gain_db = 0.0
            
            # Convert to linear gain reduction (<= 1.0)
            target_gain = 10.0 ** (gain_db / 20.0)
            
            # Smooth envelope
            if target_gain < self._envelope:
                # Attack phase (reducing gain)
                self._envelope = attack_coeff * self._envelope + (1.0 - attack_coeff) * target_gain
            else:
                # Release phase (recovering gain)
                self._envelope = release_coeff * self._envelope + (1.0 - release_coeff) * target_gain
            
            # Apply gain reduction + makeup gain
            frame_gain = self._envelope * makeup_linear
            for ch in range(CHANNELS):
                if i + ch < len(x):
                    result[i + ch] = x[i + ch] * frame_gain
        
        result = np.clip(result, -32768, 32767).astype(np.int16)
        return result
    
    def reset(self):
        self._envelope = 0.0


# ─── AutoAmp (AGC) ─────────────────────────────────────────────────────

class AutoAmpEffect(DSPEffect):
    """
    Automatic Gain Control (AGC).
    
    Maintains the output level at a target RMS level by automatically
    adjusting gain.
    """
    
    name = "autoamp"
    display_name = "AutoAmp"
    
    def __init__(self):
        super().__init__()
        self._params = {
            "target_rms_db": -16.0,  # Target RMS level in dB
            "attack_ms": 200.0,      # How fast to increase gain
            "release_ms": 2000.0,    # How fast to decrease gain
            "max_gain_db": 9.0,      # Maximum gain boost
            "min_gain_db": -9.0,     # Maximum gain reduction
        }
        self.enabled = False  # Disabled by default - enable from UI if needed
        self._current_gain_db: float = 0.0
    
    def process(self, samples: np.ndarray) -> np.ndarray:
        if not self.enabled:
            return samples
        
        target_db = self._params["target_rms_db"]
        attack_s = self._params["attack_ms"] / 1000.0
        release_s = self._params["release_ms"] / 1000.0
        max_gain = self._params["max_gain_db"]
        min_gain = self._params["min_gain_db"]
        
        # Calculate RMS of this chunk
        x = samples.astype(np.float32)
        rms = math.sqrt(np.mean(x ** 2))
        
        if rms < 1:
            current_db = -120.0
        else:
            current_db = 20.0 * math.log10(rms / 32768.0)
        
        # How much gain do we need?
        needed_gain_db = target_db - current_db
        needed_gain_db = max(min_gain, min(max_gain, needed_gain_db))
        
        # Smooth gain changes (based on chunks per second)
        frames = len(samples) // CHANNELS
        if frames == 0:
            return samples
            
        chunks_per_sec = SAMPLE_RATE / frames
        attack_coeff = math.exp(-1.0 / (attack_s * chunks_per_sec)) if attack_s > 0 else 0
        release_coeff = math.exp(-1.0 / (release_s * chunks_per_sec)) if release_s > 0 else 0
        
        start_gain_db = self._current_gain_db
        
        if needed_gain_db < self._current_gain_db:
            # Need to reduce gain (release)
            self._current_gain_db = (release_coeff * self._current_gain_db + 
                                     (1.0 - release_coeff) * needed_gain_db)
        else:
            # Need to increase gain (attack)
            self._current_gain_db = (attack_coeff * self._current_gain_db + 
                                     (1.0 - attack_coeff) * needed_gain_db)
        
        # Apply gain with linear interpolation to prevent zipper noise
        start_gain_linear = 10.0 ** (start_gain_db / 20.0)
        end_gain_linear = 10.0 ** (self._current_gain_db / 20.0)
        
        # Create interpolated gain curve
        gain_curve = np.linspace(start_gain_linear, end_gain_linear, len(x), dtype=np.float32)
        
        result = x * gain_curve
        result = np.clip(result, -32768, 32767).astype(np.int16)
        
        return result
    
    def reset(self):
        self._current_gain_db = 0.0


# ─── Gap Killer ─────────────────────────────────────────────────────────

class GapKillerEffect(DSPEffect):
    """
    Gap Killer - removes silence at the beginning and end of tracks.
    
    Trims silence in real-time during playback.
    """
    
    name = "gap_killer"
    display_name = "Gap Killer"
    
    def __init__(self):
        super().__init__()
        self.enabled = False  # Disabled by default - not needed for radio
        self._params = {
            "start_trim_ms": 0.0,   # ms to trim from start (0-5000)
            "end_trim_ms": 0.0,     # ms to trim from end (0-5000)
            "threshold_db": -40.0,  # dB threshold for silence detection
        }
        self._silence_frames_remaining: int = 0
        self._track_ended: bool = False
    
    def process(self, samples: np.ndarray) -> np.ndarray:
        if not self.enabled:
            return samples
        
        start_frames = int((self._params["start_trim_ms"] / 1000.0) * SAMPLE_RATE)
        
        if start_frames > 0 and not self._track_ended:
            # Trim silence from start
            x = samples.astype(np.float32)
            rms = math.sqrt(np.mean(x ** 2))
            threshold = 10.0 ** (self._params["threshold_db"] / 20.0) * 32768.0
            
            if rms < threshold:
                # Still in silence, zero out
                return np.zeros_like(samples)
        
        return samples
    
    def reset(self):
        self._silence_frames_remaining = 0
        self._track_ended = False


# ─── DSP Chain ──────────────────────────────────────────────────────────

class DSPChain:
    """
    Manages a chain of DSP effects applied in order.
    
    Features:
      - Add/remove effects
      - Enable/disable individual effects
      - Reorder effects (move up/down)
      - Save/load configuration
      - Process audio through the chain
    """
    
    def __init__(self):
        self._effects: List[DSPEffect] = []
        self._init_default_chain()
    
    def _init_default_chain(self):
        """Initialize with default effects in recommended order."""
        self._effects = [
            GainEffect(),
            GraphicEqualizerEffect(),
            CompressorEffect(),
            AutoAmpEffect(),
            GapKillerEffect(),
        ]
    
    def add_effect(self, effect: DSPEffect, index: Optional[int] = None):
        """Add an effect at the specified index (or end)."""
        if index is not None:
            self._effects.insert(index, effect)
        else:
            self._effects.append(effect)
    
    def remove_effect(self, index: int) -> bool:
        """Remove an effect by index."""
        if 0 <= index < len(self._effects):
            self._effects.pop(index)
            return True
        return False
    
    def move_effect(self, from_index: int, to_index: int) -> bool:
        """Move an effect from one position to another."""
        if not (0 <= from_index < len(self._effects) and 
                0 <= to_index < len(self._effects)):
            return False
        effect = self._effects.pop(from_index)
        self._effects.insert(to_index, effect)
        return True
    
    def set_effect_enabled(self, index: int, enabled: bool) -> bool:
        """Enable or disable an effect by index."""
        if 0 <= index < len(self._effects):
            self._effects[index].enabled = enabled
            return True
        return False
    
    def get_effect(self, index: int) -> Optional[DSPEffect]:
        """Get an effect by index."""
        if 0 <= index < len(self._effects):
            return self._effects[index]
        return None
    
    def get_effects(self) -> List[DSPEffect]:
        """Get all effects."""
        return list(self._effects)
    
    def process(self, samples: np.ndarray) -> np.ndarray:
        """Process audio through the entire chain."""
        result = samples
        for effect in self._effects:
            if effect.enabled:
                try:
                    result = effect.process(result)
                except Exception as e:
                    logger.error(f"DSP effect '{effect.name}' error: {e}")
        return result
    
    def reset_all(self):
        """Reset all effects (for new track/stream)."""
        for effect in self._effects:
            effect.reset()
    
    def to_dict(self) -> List[Dict[str, Any]]:
        """Serialize the chain configuration."""
        return [
            {
                "name": effect.name,
                "display_name": effect.display_name,
                "enabled": effect.enabled,
                "params": effect.get_params(),
            }
            for effect in self._effects
        ]
    
    def from_dict(self, config: List[Dict[str, Any]]):
        """Load chain configuration from a list."""
        # Map effect names to classes
        effect_classes = {
            "gain": GainEffect,
            "graphic_eq": GraphicEqualizerEffect,
            "compressor": CompressorEffect,
            "autoamp": AutoAmpEffect,
            "gap_killer": GapKillerEffect,
        }
        
        new_effects = []
        for item in config:
            name = item.get("name", "")
            cls = effect_classes.get(name)
            if cls:
                effect = cls()
                effect.enabled = item.get("enabled", True)
                effect.set_params(item.get("params", {}))
                new_effects.append(effect)
        
        if new_effects:
            self._effects = new_effects
    
    def get_vu_level(self, samples: np.ndarray) -> float:
        """Calculate VU level in dB from processed samples."""
        if len(samples) == 0:
            return -120.0
        rms = math.sqrt(np.mean(samples.astype(np.float32) ** 2))
        if rms < 1:
            return -120.0
        return 20.0 * math.log10(rms / 32768.0)


# Singleton instance
_dsp_chain: Optional[DSPChain] = None


def get_dsp_chain() -> DSPChain:
    """Get or create the singleton DSP chain."""
    global _dsp_chain
    if _dsp_chain is None:
        _dsp_chain = DSPChain()
        # Try to load persisted config from DB (best-effort, non-blocking)
        try:
            _load_dsp_from_db(_dsp_chain)
        except Exception as e:
            logger.warning(f"Could not load DSP config from DB (using defaults): {e}")
    return _dsp_chain


def _load_dsp_from_db(chain: DSPChain):
    """
    Load DSP configuration from the database.
    Called once at startup. Uses a synchronous session to avoid
    async complexity during engine initialization.
    """
    import os
    from sqlalchemy import create_engine, text

    from app.config import settings

    db_url = (
        f"postgresql+psycopg2://{settings.db_user}:{settings.db_password}"
        f"@{settings.db_host}:{settings.db_port}/{settings.db_name}"
    )

    engine = create_engine(db_url)
    try:
        with engine.connect() as conn:
            result = conn.execute(
                text("SELECT config_json FROM dsp_config LIMIT 1")
            )
            row = result.fetchone()
            if row:
                config = json.loads(row[0])
                chain.from_dict(config)
                logger.info("DSP config loaded from database")
    finally:
        engine.dispose()
