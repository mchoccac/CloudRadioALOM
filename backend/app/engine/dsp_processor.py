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
import threading
from typing import List, Dict, Any, Optional, Callable
from dataclasses import dataclass, field, asdict

import numpy as np
from scipy.signal import butter, lfilter, sosfilt, sosfilt_zi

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

        if samples.dtype == np.float32:
            return samples * gain_linear

        result = samples.astype(np.float32)
        result *= gain_linear
        return np.clip(result, -32768, 32767).astype(np.int16)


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
                      state_key: str) -> np.ndarray:
        """Apply a biquad filter using compiled C scipy.signal.lfilter with persistent state."""
        if coeffs["b0"] == 1.0 and coeffs["b1"] == 0.0 and coeffs["b2"] == 0.0:
            return samples  # Bypass for flat response

        b = np.array([coeffs["b0"], coeffs["b1"], coeffs["b2"]], dtype=np.float64)
        a = np.array([1.0, coeffs["a1"], coeffs["a2"]], dtype=np.float64)

        if not hasattr(self, "_biquad_states"):
            self._biquad_states = {}
        zi = self._biquad_states.get(state_key)
        if zi is None:
            zi = np.zeros(2, dtype=np.float64)

        filtered, zf = lfilter(b, a, samples.astype(np.float64, copy=False), zi=zi)
        self._biquad_states[state_key] = zf
        return filtered.astype(np.float32)

    def process(self, samples: np.ndarray) -> np.ndarray:
        if not self.enabled:
            return samples

        # Check if all bands are at 0dB (bypass)
        if all(v == 0.0 for v in self._params["bands"].values()):
            return samples

        is_float = samples.dtype == np.float32
        result = samples.copy() if is_float else samples.astype(np.float32)

        for freq in self.BAND_FREQUENCIES:
            gain_db = self._params["bands"].get(str(freq), 0.0)
            if gain_db == 0.0:
                continue

            coeffs = self._coeffs.get(freq)
            if coeffs is None:
                continue

            for ch in range(CHANNELS):
                channel_data = result[ch::CHANNELS]
                state_key = f"{freq}_{ch}"
                result[ch::CHANNELS] = self._apply_biquad(channel_data, coeffs, state_key)

        if is_float:
            return result
        return np.clip(result, -32768, 32767).astype(np.int16)
    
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

        is_float = samples.dtype == np.float32
        x = samples if is_float else samples.astype(np.float32)
        frames = len(x) // CHANNELS
        if frames == 0:
            return samples

        stereo = x[: frames * CHANNELS].reshape(frames, CHANNELS)
        frame_peaks = np.max(np.abs(stereo), axis=1)
        level_db = np.where(
            frame_peaks < 1.0,
            -120.0,
            20.0 * np.log10(np.maximum(frame_peaks, 1.0) / 32768.0),
        )

        half_knee = knee / 2.0
        gain_db = np.zeros(frames, dtype=np.float32)
        above_knee = level_db > (threshold + half_knee)
        gain_db[above_knee] = (threshold - level_db[above_knee]) * (1.0 - 1.0 / ratio)

        if knee > 0:
            in_knee = (level_db > (threshold - half_knee)) & (~above_knee)
            if np.any(in_knee):
                x_knee = level_db[in_knee] - threshold + half_knee
                gain_db[in_knee] = x_knee * (1.0 / ratio - 1.0) / (2.0 * knee) * x_knee

        target_gain = np.power(10.0, gain_db / 20.0).astype(np.float64)

        if self._envelope == 0.0:
            self._envelope = 1.0

        attack_coeff = math.exp(-1.0 / (attack_s * SAMPLE_RATE)) if attack_s > 0 else 0.0
        release_coeff = math.exp(-1.0 / (release_s * SAMPLE_RATE)) if release_s > 0 else 0.0
        coeff = attack_coeff if float(np.mean(target_gain)) < self._envelope else release_coeff

        smoothed_gain, _ = lfilter(
            [1.0 - coeff],
            [1.0, -coeff],
            target_gain,
            zi=[coeff * self._envelope],
        )
        self._envelope = float(smoothed_gain[-1])

        makeup_linear = 10.0 ** (makeup_db / 20.0)
        gain_stereo = (smoothed_gain.astype(np.float32) * makeup_linear)[:, np.newaxis]
        out = (stereo * gain_stereo).reshape(-1)

        if is_float:
            return out
        return np.clip(out, -32768, 32767).astype(np.int16)
    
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
        is_float = samples.dtype == np.float32
        x = samples if is_float else samples.astype(np.float32)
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
        if is_float:
            return result
        return np.clip(result, -32768, 32767).astype(np.int16)
    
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
        self._leading_done: bool = False
    
    def process(self, samples: np.ndarray) -> np.ndarray:
        if not self.enabled:
            return samples
        
        start_frames = int((self._params["start_trim_ms"] / 1000.0) * SAMPLE_RATE)
        
        if start_frames > 0 and not self._track_ended and not self._leading_done:
            # Trim silence only from start until audio exceeds threshold
            x = samples.astype(np.float32)
            rms = math.sqrt(np.mean(x ** 2))
            threshold = 10.0 ** (self._params["threshold_db"] / 20.0) * 32768.0
            
            if rms < threshold:
                return np.zeros_like(samples)
            self._leading_done = True
        
        return samples
    
    def reset(self):
        self._silence_frames_remaining = 0
        self._track_ended = False
        self._leading_done = False


# ─── Multiband Broadcast Compressor ──────────────────────────────────────

BROADCAST_PRESETS: Dict[str, Dict[str, Any]] = {
    "FM Pop/Hit": {
        "description": "Punchy low end, forward mids, bright highs with -0.5 dBFS broadcast limiter",
        "multiband": {
            "low_crossover_hz": 220.0,
            "high_crossover_hz": 3600.0,
            "attack_ms": 8.0,
            "release_ms": 100.0,
            "low_threshold_db": -15.0,
            "low_ratio": 3.5,
            "low_makeup_db": 2.5,
            "mid_threshold_db": -14.0,
            "mid_ratio": 4.0,
            "mid_makeup_db": 3.0,
            "high_threshold_db": -15.0,
            "high_ratio": 3.5,
            "high_makeup_db": 2.5,
            "limiter_ceiling_db": -0.5,
            "preset": "FM Pop/Hit",
        },
        "autoamp_enabled": True,
        "autoamp_target_rms_db": -14.0,
    },
    "Talk/News": {
        "description": "Focused vocal presence, tight bass control, gentle highs",
        "multiband": {
            "low_crossover_hz": 200.0,
            "high_crossover_hz": 3200.0,
            "attack_ms": 5.0,
            "release_ms": 80.0,
            "low_threshold_db": -18.0,
            "low_ratio": 3.0,
            "low_makeup_db": 0.5,
            "mid_threshold_db": -16.0,
            "mid_ratio": 4.5,
            "mid_makeup_db": 3.5,
            "high_threshold_db": -18.0,
            "high_ratio": 3.0,
            "high_makeup_db": 1.5,
            "limiter_ceiling_db": -1.0,
            "preset": "Talk/News",
        },
        "autoamp_enabled": True,
        "autoamp_target_rms_db": -16.0,
    },
    "Warm Classic": {
        "description": "Warm low-mids, smooth dynamic glue, relaxed high-end",
        "multiband": {
            "low_crossover_hz": 280.0,
            "high_crossover_hz": 3400.0,
            "attack_ms": 15.0,
            "release_ms": 160.0,
            "low_threshold_db": -14.0,
            "low_ratio": 2.5,
            "low_makeup_db": 2.0,
            "mid_threshold_db": -13.0,
            "mid_ratio": 2.5,
            "mid_makeup_db": 1.5,
            "high_threshold_db": -16.0,
            "high_ratio": 2.2,
            "high_makeup_db": 1.0,
            "limiter_ceiling_db": -0.8,
            "preset": "Warm Classic",
        },
        "autoamp_enabled": True,
        "autoamp_target_rms_db": -15.5,
    },
    "Transparent Broadcast": {
        "description": "Subtle 3-band leveling preserving natural dynamics",
        "multiband": {
            "low_crossover_hz": 250.0,
            "high_crossover_hz": 3500.0,
            "attack_ms": 20.0,
            "release_ms": 220.0,
            "low_threshold_db": -12.0,
            "low_ratio": 1.8,
            "low_makeup_db": 1.0,
            "mid_threshold_db": -12.0,
            "mid_ratio": 2.0,
            "mid_makeup_db": 1.0,
            "high_threshold_db": -13.0,
            "high_ratio": 1.8,
            "high_makeup_db": 1.0,
            "limiter_ceiling_db": -1.0,
            "preset": "Transparent Broadcast",
        },
        "autoamp_enabled": False,
        "autoamp_target_rms_db": -16.0,
    },
}


class MultibandCompressorEffect(DSPEffect):
    """
    3-Band Linkwitz-Riley (LR4) Broadcast Multiband Compressor + Soft Limiter.

    Splits audio into Low / Mid / High bands using compiled C scipy.signal.sosfilt
    with persistent filter states, applies independent compression per band, sums
    the bands, and applies a smooth tanh broadcast limiter.
    """

    name = "multiband_compressor"
    display_name = "Multiband Broadcast"

    def __init__(self):
        super().__init__()
        self.enabled = False
        self._params = dict(BROADCAST_PRESETS["Transparent Broadcast"]["multiband"])
        self._params["preset"] = "custom"
        self._sos_lp1 = None
        self._sos_hp1 = None
        self._sos_lp2 = None
        self._sos_hp2 = None
        self._zi: Dict[str, np.ndarray] = {}
        self._band_envs: Dict[str, float] = {"low": 1.0, "mid": 1.0, "high": 1.0}
        self._last_crossovers: tuple = (0.0, 0.0)
        self._rebuild_crossover()

    def _rebuild_crossover(self):
        low_hz = max(60.0, min(1000.0, float(self._params.get("low_crossover_hz", 250.0))))
        high_hz = max(low_hz + 200.0, min(16000.0, float(self._params.get("high_crossover_hz", 3500.0))))
        if (low_hz, high_hz) == self._last_crossovers and self._sos_lp1 is not None:
            return

        lp1 = butter(2, low_hz, btype="low", fs=SAMPLE_RATE, output="sos")
        hp1 = butter(2, low_hz, btype="high", fs=SAMPLE_RATE, output="sos")
        lp2 = butter(2, high_hz, btype="low", fs=SAMPLE_RATE, output="sos")
        hp2 = butter(2, high_hz, btype="high", fs=SAMPLE_RATE, output="sos")

        self._sos_lp1 = np.vstack([lp1, lp1])
        self._sos_hp1 = np.vstack([hp1, hp1])
        self._sos_lp2 = np.vstack([lp2, lp2])
        self._sos_hp2 = np.vstack([hp2, hp2])

        self._zi = {
            "lp1": np.zeros((self._sos_lp1.shape[0], 2, CHANNELS), dtype=np.float64),
            "hp1": np.zeros((self._sos_hp1.shape[0], 2, CHANNELS), dtype=np.float64),
            "lp2": np.zeros((self._sos_lp2.shape[0], 2, CHANNELS), dtype=np.float64),
            "hp2": np.zeros((self._sos_hp2.shape[0], 2, CHANNELS), dtype=np.float64),
        }
        self._last_crossovers = (low_hz, high_hz)

    def set_params(self, params: Dict[str, Any]):
        super().set_params(params)
        self._rebuild_crossover()

    def _compress_band(
        self,
        band: np.ndarray,
        threshold_db: float,
        ratio: float,
        makeup_db: float,
        attack_coeff: float,
        release_coeff: float,
        env_key: str,
    ) -> np.ndarray:
        peaks = np.max(np.abs(band), axis=1)
        level_db = np.where(
            peaks < 1.0,
            -120.0,
            20.0 * np.log10(np.maximum(peaks, 1.0) / 32768.0),
        )
        ratio = max(1.0, float(ratio))
        gain_db = np.where(
            level_db > threshold_db,
            (threshold_db - level_db) * (1.0 - 1.0 / ratio),
            0.0,
        )
        target_gain = np.power(10.0, gain_db / 20.0)
        env = self._band_envs[env_key]
        coeff = attack_coeff if float(np.mean(target_gain)) < env else release_coeff
        smoothed_gain, _ = lfilter(
            [1.0 - coeff],
            [1.0, -coeff],
            target_gain,
            zi=[coeff * env],
        )
        self._band_envs[env_key] = float(smoothed_gain[-1])
        makeup_linear = 10.0 ** (makeup_db / 20.0)
        return band * (smoothed_gain * makeup_linear)[:, np.newaxis]

    def process(self, samples: np.ndarray) -> np.ndarray:
        if not self.enabled:
            return samples

        is_float = samples.dtype == np.float32
        x = samples if is_float else samples.astype(np.float32)
        frames = len(x) // CHANNELS
        if frames == 0:
            return samples

        self._rebuild_crossover()
        stereo = x[: frames * CHANNELS].reshape(frames, CHANNELS).astype(np.float64)

        low_band, self._zi["lp1"] = sosfilt(self._sos_lp1, stereo, axis=0, zi=self._zi["lp1"])
        mid_hp, self._zi["hp1"] = sosfilt(self._sos_hp1, stereo, axis=0, zi=self._zi["hp1"])
        mid_band, self._zi["lp2"] = sosfilt(self._sos_lp2, mid_hp, axis=0, zi=self._zi["lp2"])
        high_band, self._zi["hp2"] = sosfilt(self._sos_hp2, stereo, axis=0, zi=self._zi["hp2"])

        attack_s = max(0.0005, float(self._params.get("attack_ms", 10.0)) / 1000.0)
        release_s = max(0.005, float(self._params.get("release_ms", 120.0)) / 1000.0)
        attack_coeff = math.exp(-1.0 / (attack_s * SAMPLE_RATE))
        release_coeff = math.exp(-1.0 / (release_s * SAMPLE_RATE))

        low_out = self._compress_band(
            low_band,
            float(self._params.get("low_threshold_db", -16.0)),
            float(self._params.get("low_ratio", 3.0)),
            float(self._params.get("low_makeup_db", 2.0)),
            attack_coeff,
            release_coeff,
            "low",
        )
        mid_out = self._compress_band(
            mid_band,
            float(self._params.get("mid_threshold_db", -14.0)),
            float(self._params.get("mid_ratio", 3.5)),
            float(self._params.get("mid_makeup_db", 2.5)),
            attack_coeff,
            release_coeff,
            "mid",
        )
        high_out = self._compress_band(
            high_band,
            float(self._params.get("high_threshold_db", -15.0)),
            float(self._params.get("high_ratio", 3.0)),
            float(self._params.get("high_makeup_db", 2.0)),
            attack_coeff,
            release_coeff,
            "high",
        )

        summed = low_out + mid_out + high_out
        ceiling_db = min(0.0, max(-12.0, float(self._params.get("limiter_ceiling_db", -0.5))))
        ceiling = 32768.0 * (10.0 ** (ceiling_db / 20.0))
        limited = ceiling * np.tanh(summed / ceiling)

        out = limited.reshape(-1).astype(np.float32)
        if is_float:
            return out
        return np.clip(out, -32768, 32767).astype(np.int16)

    def reset(self):
        self._band_envs = {"low": 1.0, "mid": 1.0, "high": 1.0}
        for key in self._zi:
            self._zi[key].fill(0.0)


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
        self._lock = threading.RLock()
        self.enabled: bool = True
        self._init_default_chain()

    def _init_default_chain(self):
        """Initialize with default effects in recommended order."""
        self._effects = [
            GainEffect(),
            GraphicEqualizerEffect(),
            CompressorEffect(),
            MultibandCompressorEffect(),
            AutoAmpEffect(),
            GapKillerEffect(),
        ]

    def add_effect(self, effect: DSPEffect, index: Optional[int] = None):
        """Add an effect at the specified index (or end)."""
        with self._lock:
            if index is not None:
                self._effects.insert(index, effect)
            else:
                self._effects.append(effect)

    def remove_effect(self, index: int) -> bool:
        """Remove an effect by index."""
        with self._lock:
            if 0 <= index < len(self._effects):
                self._effects.pop(index)
                return True
            return False

    def move_effect(self, from_index: int, to_index: int) -> bool:
        """Move an effect from one position to another."""
        with self._lock:
            if not (0 <= from_index < len(self._effects) and
                    0 <= to_index < len(self._effects)):
                return False
            effect = self._effects.pop(from_index)
            self._effects.insert(to_index, effect)
            return True

    def set_effect_enabled(self, index: int, enabled: bool) -> bool:
        """Enable or disable an effect by index."""
        with self._lock:
            if 0 <= index < len(self._effects):
                self._effects[index].enabled = enabled
                return True
            return False

    def get_effect(self, index: int) -> Optional[DSPEffect]:
        """Get an effect by index."""
        with self._lock:
            if 0 <= index < len(self._effects):
                return self._effects[index]
            return None

    def get_effects(self) -> List[DSPEffect]:
        """Get all effects."""
        with self._lock:
            return list(self._effects)

    def process(self, samples: np.ndarray) -> np.ndarray:
        """Process audio through the entire chain using a single float32 pass."""
        with self._lock:
            if not self.enabled:
                return samples
            active_effects = [e for e in self._effects if e.enabled]
            if not active_effects:
                return samples

            is_float = samples.dtype == np.float32
            result = samples if is_float else samples.astype(np.float32)
            for effect in active_effects:
                try:
                    result = effect.process(result)
                except Exception as e:
                    logger.error(f"DSP effect '{effect.name}' error: {e}")

            if is_float:
                return result
            return np.clip(result, -32768, 32767).astype(np.int16)

    def reset_all(self):
        """Reset all effects (for new track/stream)."""
        with self._lock:
            for effect in self._effects:
                effect.reset()

    def to_dict(self) -> List[Dict[str, Any]]:
        """Serialize the chain configuration."""
        with self._lock:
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
        effect_classes = {
            "gain": GainEffect,
            "graphic_eq": GraphicEqualizerEffect,
            "compressor": CompressorEffect,
            "multiband_compressor": MultibandCompressorEffect,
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
            with self._lock:
                self._effects = new_effects

    def apply_preset(self, preset_name: str) -> bool:
        """Apply a named broadcast FM preset to the DSP chain."""
        preset = BROADCAST_PRESETS.get(preset_name)
        if not preset:
            return False

        with self._lock:
            mb_effect = next(
                (e for e in self._effects if e.name == "multiband_compressor"),
                None,
            )
            if mb_effect is None:
                mb_effect = MultibandCompressorEffect()
                self._effects.append(mb_effect)
            mb_effect.enabled = True
            mb_effect.set_params(preset["multiband"])

            autoamp = next(
                (e for e in self._effects if e.name == "autoamp"),
                None,
            )
            if autoamp is not None:
                autoamp.enabled = bool(preset.get("autoamp_enabled", False))
                if "autoamp_target_rms_db" in preset:
                    autoamp.set_params({"target_rms_db": preset["autoamp_target_rms_db"]})
        return True
    
    def get_vu_level(self, samples: np.ndarray) -> float:
        """Calculate VU level in dB from processed samples."""
        if len(samples) == 0:
            return -120.0
        rms = math.sqrt(np.mean(samples.astype(np.float32) ** 2))
        if rms < 1:
            return -120.0
        return 20.0 * math.log10(rms / 32768.0)


# Per-station DSP chain registry
_dsp_chains: dict[int, DSPChain] = {}


def get_dsp_chain(station_id: int = 1) -> DSPChain:
    """Get or create the DSP chain for a given station_id."""
    if station_id not in _dsp_chains:
        chain = DSPChain()
        try:
            _load_dsp_from_db(chain, station_id=station_id)
        except Exception as e:
            logger.warning(f"Could not load DSP config from DB (using defaults): {e}")
        _dsp_chains[station_id] = chain
    return _dsp_chains[station_id]


def _load_dsp_from_db(chain: DSPChain, station_id: int = 1):
    """
    Load DSP configuration from the database.
    Called once at startup. Uses a synchronous session to avoid
    async complexity during engine initialization.
    """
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
                text("SELECT config_json FROM dsp_config WHERE station_id = :sid LIMIT 1"),
                {"sid": station_id},
            )
            row = result.fetchone()
            if row:
                config = json.loads(row[0])
                chain.from_dict(config)
                logger.info("DSP config loaded from database for station %s", station_id)

            enabled_res = conn.execute(
                text("SELECT value FROM app_settings WHERE station_id = :sid AND key = 'dsp_enabled' LIMIT 1"),
                {"sid": station_id},
            )
            enabled_row = enabled_res.fetchone()
            if enabled_row and enabled_row[0] is not None:
                chain.enabled = str(enabled_row[0]).lower() in ("true", "1", "yes")
    finally:
        engine.dispose()
