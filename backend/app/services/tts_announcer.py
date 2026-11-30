"""
TTS Announcer - Time & Temperature voice announcement service.

Orchestrates:
1. Fetch current time from system clock
2. Fetch current temperature from OpenWeatherMap API
3. Build a natural Spanish phrase (e.g. "Son las 10 y 30 minutos, la temperatura es de 22 grados")
4. Synthesize the phrase to WAV using Piper TTS (local neural TTS)
5. Return the WAV file path for the RadioEngine to play

All configuration (API key, city, coordinates, TTS voice, etc.) is stored
in the database table `time_temp_config` and auto-created on first use.
"""

import os
import json
import logging
import subprocess
import tempfile
from datetime import datetime
from typing import Optional, Tuple, Dict, Any
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_session_sync

logger = logging.getLogger(__name__)

# ─── Default config (used when DB table is empty) ────────────────────────

DEFAULT_TTS_CONFIG = {
    "openweather_api_key": "",  # Must be configured via UI → stored in DB
    "city_name": "Cobán",
    "lat": 15.4708,
    "lon": -90.3711,
    "units": "metric",
    "lang": "es",
    "enabled": True,
    "template": "Son las %H% con %M% minutos y la temperatura es %T% grados",
    "tts_speed": 1.0,       # Piper speed multiplier (1.0 = normal)
    "tts_voice": "es_ES-carlfm-x_low",

    "tts_noise_scale": 0.667,
    "tts_noise_w": 0.8,
    "tts_length_scale": 1.0,
    "bed_filepath": None,
    "bed_volume": 0.3,
    "ducking_level": 0.2,
    "fade_duration_ms": 200,
}

# ─── Weather API ─────────────────────────────────────────────────────────

OPENWEATHER_URL = "https://api.openweathermap.org/data/2.5/weather"


async def fetch_weather(config: dict) -> dict:
    """
    Fetch current weather from OpenWeatherMap for the configured coordinates.
    
    Args:
        config: TimeTempConfig dict with lat, lon, units, lang, openweather_api_key
    
    Returns:
        dict with temp_c, feels_like_c, description, humidity, icon
    """
    params = {
        "lat": config.get("lat", 15.4708),
        "lon": config.get("lon", -90.3711),
        "units": config.get("units", "metric"),
        "lang": config.get("lang", "es"),
        "appid": config.get("openweather_api_key", ""),
    }
    
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(OPENWEATHER_URL, params=params)
            response.raise_for_status()
            data = response.json()
            
            temp_c = data["main"]["temp"]
            feels_like = data["main"]["feels_like"]
            description = data["weather"][0]["description"]
            humidity = data["main"]["humidity"]
            icon = data["weather"][0]["icon"]
            
            logger.info(
                f"Weather fetched: {config.get('city_name', 'Cobán')} "
                f"{temp_c:.1f}°C, {description}, humidity={humidity}%"
            )
            
            return {
                "temp_c": round(temp_c, 1),
                "feels_like_c": round(feels_like, 1),
                "description": description,
                "humidity": humidity,
                "icon": icon,
            }
    except httpx.HTTPStatusError as e:
        logger.error(f"OpenWeatherMap API error: {e.response.status_code} - {e.response.text}")
        raise
    except httpx.RequestError as e:
        logger.error(f"OpenWeatherMap request failed: {e}")
        raise
    except (KeyError, json.JSONDecodeError) as e:
        logger.error(f"OpenWeatherMap response parse error: {e}")
        raise


# ─── Template-based Phrase Builder ───────────────────────────────

def build_from_template(template: str, hour: int, minute: int, temp_c: float,
                        template_translation: str = "") -> str:
    """
    Build a phrase from a user-defined template with placeholders.
    
    Uses template_translation if provided (non-empty), otherwise falls back
    to the English template. This allows the UI to store English phrases
    with optional Spanish translations.
    
    Supported placeholders:
        %H% → Hour (24h format, 0-23)
        %M% → Minute (0-59)
        %T% → Temperature in °C (rounded to integer)
    
    Example:
        template="It is %H%:%M% and the temperature is %T% degrees"
        template_translation="Son las %H%:%M% y la temperatura es %T% grados"
        → "Son las 10:30 y la temperatura es 22 grados"
    """
    # Use translation if available, otherwise fall back to English template
    effective_template = template_translation if template_translation else template
    
    temp_int = round(temp_c)
    phrase = (effective_template
              .replace("%H%", str(hour))
              .replace("%M%", str(minute))
              .replace("%T%", str(temp_int)))
    logger.debug(f"TTS phrase from template: '{phrase}' (hour={hour}, min={minute}, temp={temp_c})")
    return phrase



# ─── Piper TTS Synthesis ────────────────────────────────────────────────

def get_piper_binary() -> str:
    """Get the path to the Piper TTS binary."""
    # Try common locations
    candidates = [
        "piper",  # In PATH (pip install puts it there)
        "/usr/local/bin/piper",
        os.path.expanduser("~/.local/bin/piper"),
    ]
    for candidate in candidates:
        try:
            result = subprocess.run(
                [candidate, "--help"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode == 0 or "piper" in result.stdout.lower():
                return candidate
        except (FileNotFoundError, subprocess.TimeoutExpired):
            continue
    
    # Fallback: try to find it via `which`
    try:
        result = subprocess.run(["which", "piper"], capture_output=True, text=True, timeout=5)
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except Exception:
        pass
    
    logger.warning("Piper binary not found in PATH. Will try 'piper' directly.")
    return "piper"


# ─── HuggingFace base URL for Piper models ────────────────────────────────
PIPER_HF_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main"


def _hf_voice_to_url_path(voice_name: str) -> Optional[str]:
    """
    Convert a Piper voice name like 'es_ES-carlfm-x_low' to the HuggingFace path.
    
    Format: <lang>/<lang_region>/<speaker>/<quality>/<voice_name>
    Example: es/es_ES/carlfm/x_low/es_ES-carlfm-x_low
    """
    # Parse voice name: es_ES-carlfm-x_low → lang="es", region="es_ES", speaker="carlfm", quality="x_low"
    parts = voice_name.split("-")
    if len(parts) < 2:
        logger.warning(f"Cannot parse voice name '{voice_name}' for HuggingFace URL")
        return None
    
    lang_region = parts[0]  # es_ES
    lang = lang_region.split("_")[0]  # es
    
    # The speaker and quality are the remaining parts joined by hyphens
    # e.g. "carlfm-x_low" → speaker="carlfm", quality="x_low"
    rest = "-".join(parts[1:])  # carlfm-x_low
    rest_parts = rest.rsplit("-", 1)  # ["carlfm", "x_low"]
    if len(rest_parts) != 2:
        logger.warning(f"Cannot parse speaker/quality from '{rest}'")
        return None
    
    speaker = rest_parts[0]  # carlfm
    quality = rest_parts[1]  # x_low
    
    return f"{lang}/{lang_region}/{speaker}/{quality}/{voice_name}"


def ensure_model(voice_name: str) -> Optional[str]:
    """
    Ensure the Piper voice model exists locally.
    If not found, download it from HuggingFace automatically.
    
    Returns the path to the model file, or None on failure.
    """
    # First, check if model already exists
    model_path = get_model_path(voice_name)
    if model_path:
        return model_path
    
    # Model not found → download it
    hf_path = _hf_voice_to_url_path(voice_name)
    if not hf_path:
        return None
    
    # Use /usr/share/piper/voices as the primary download directory (mounted volume)
    model_dir = "/usr/share/piper/voices"
    os.makedirs(model_dir, exist_ok=True)
    
    model_url = f"{PIPER_HF_BASE}/{hf_path}.onnx"
    config_url = f"{PIPER_HF_BASE}/{hf_path}.onnx.json"
    
    model_dest = os.path.join(model_dir, f"{voice_name}.onnx")
    config_dest = os.path.join(model_dir, f"{voice_name}.onnx.json")
    
    headers = {"User-Agent": "Mozilla/5.0"}
    
    try:
        logger.info(f"Downloading Piper model: {model_url}")
        # Download .onnx model
        result = subprocess.run(
            ["curl", "-L", "-H", "User-Agent: Mozilla/5.0", "-o", model_dest, model_url],
            capture_output=True, text=True, timeout=120,
        )
        if result.returncode != 0:
            logger.error(f"Failed to download model: {result.stderr[:200]}")
            return None
        
        # Download .onnx.json config
        logger.info(f"Downloading Piper config: {config_url}")
        subprocess.run(
            ["curl", "-L", "-H", "User-Agent: Mozilla/5.0", "-o", config_dest, config_url],
            capture_output=True, text=True, timeout=30,
        )
        
        # Verify
        if os.path.exists(model_dest) and os.path.getsize(model_dest) > 1000:
            logger.info(f"Piper model downloaded: {model_dest} ({os.path.getsize(model_dest)} bytes)")
            return model_dest
        else:
            logger.error(f"Downloaded model file is invalid or empty: {model_dest}")
            return None
            
    except subprocess.TimeoutExpired:
        logger.error(f"Timeout downloading Piper model '{voice_name}'")
        return None
    except Exception as e:
        logger.error(f"Error downloading Piper model '{voice_name}': {e}")
        return None


def get_model_path(voice_name: str) -> Optional[str]:
    """
    Get the full path to a Piper voice model file.
    
    Searches:
    1. settings.tts_model_dir / {voice_name}.onnx
    2. ./tts_models/ (relative to project root)
    3. ~/.local/share/piper/voices/
    4. /usr/share/piper/voices/ (mounted volume)
    """
    search_dirs = [
        getattr(settings, 'tts_model_dir', None),
        os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "tts_models"),
        os.path.expanduser("~/.local/share/piper/voices"),
        "/usr/share/piper/voices",
    ]
    
    for directory in search_dirs:
        if not directory:
            continue
        model_path = os.path.join(directory, f"{voice_name}.onnx")
        if os.path.exists(model_path):
            logger.info(f"Found Piper model: {model_path}")
            return model_path
    
    logger.warning(f"Piper model '{voice_name}.onnx' not found in any search path")
    return None


def _postprocess_wav(wav_path: str) -> str:
    """
    Post-process TTS WAV with ffmpeg: amplify volume and trim leading/trailing silence.

    Piper TTS produces audio at very low volume (especially x_low/low models).
    This function:
    1. Amplifies the audio by 3x to bring it to a normal listening level
    2. Gently trims only absolute silence at the very start and end (-60dB threshold)
    3. Keeps the original sample format (no re-encoding, no compression)

    Args:
        wav_path: Path to the raw Piper-generated WAV file.

    Returns:
        Path to the processed WAV file (same as input if ffmpeg fails).
    """
    try:
        processed_path = wav_path.replace(".wav", "_proc.wav")

        # Gentle ffmpeg processing:
        # 1. volume=3.0: amplify Piper's low output to normal listening level
        # 2. silenceremove: trim only absolute silence at start/end (-60dB threshold)
        #    This is very conservative - won't cut any actual speech
        cmd = [
            "ffmpeg", "-y", "-i", wav_path,
            "-af", (
                "volume=3.0,"
                "silenceremove=start_periods=1:start_threshold=-60dB:start_silence=0.1,"
                "silenceremove=stop_periods=-1:stop_threshold=-60dB:stop_silence=0.1"
            ),
            "-sample_fmt", "s16",
            processed_path,
        ]

        result = subprocess.run(cmd, capture_output=True, timeout=30)

        if result.returncode == 0 and os.path.exists(processed_path) and os.path.getsize(processed_path) > 100:
            logger.info(f"TTS WAV post-processed: {wav_path} -> {processed_path} ({os.path.getsize(processed_path)} bytes)")
            # Remove the original raw WAV
            try:
                os.unlink(wav_path)
            except Exception:
                pass
            return processed_path
        else:
            stderr = result.stderr.decode("utf-8", errors="replace")[:300]
            logger.warning(f"ffmpeg post-processing failed (rc={result.returncode}): {stderr}")
            # Fall back to original
            if os.path.exists(processed_path):
                try:
                    os.unlink(processed_path)
                except Exception:
                    pass
            return wav_path

    except FileNotFoundError:
        logger.warning("ffmpeg not found, skipping TTS WAV post-processing")
        return wav_path
    except subprocess.TimeoutExpired:
        logger.warning("ffmpeg timed out, skipping TTS WAV post-processing")
        return wav_path
    except Exception as e:
        logger.warning(f"ffmpeg post-processing error: {e}, skipping")
        return wav_path


async def synthesize_tts(phrase: str, config: dict) -> Optional[str]:
    """
    Synthesize a text phrase to WAV audio using Piper TTS.
    
    Args:
        phrase: The text to speak (e.g. "Son las 10 y 30 minutos...")
        config: TimeTempConfig dict with tts_voice, tts_speed, etc.
    
    Returns:
        Path to the generated WAV file, or None on failure.
    """
    voice = config.get("tts_voice", "es_ES-carlfm-x_low")
    
    # Auto-download model if not present (persists in mounted volume)
    model_path = ensure_model(voice)
    
    if not model_path:
        logger.error(f"Cannot synthesize TTS: model '{voice}' not found and download failed")
        return None
    
    # Create a temporary WAV file
    tmp_wav = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    tmp_wav_path = tmp_wav.name
    tmp_wav.close()
    
    try:
        # Build Piper command
        piper_bin = get_piper_binary()
        cmd = [
            piper_bin,
            "--model", model_path,
            "--output_file", tmp_wav_path,
            "--length_scale", str(config.get("tts_length_scale", 1.0)),
            "--noise_scale", str(config.get("tts_noise_scale", 0.667)),
            "--noise_w", str(config.get("tts_noise_w", 0.8)),
        ]
        
        # Run Piper with the phrase on stdin
        logger.info(f"Running Piper TTS: {' '.join(cmd[:4])} ...")
        proc = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: subprocess.run(
                cmd,
                input=phrase.encode("utf-8"),
                capture_output=True,
                timeout=120,
            )
        )
        
        if proc.returncode != 0:
            stderr = proc.stderr.decode("utf-8", errors="replace")[:500]
            logger.error(f"Piper TTS failed (rc={proc.returncode}): {stderr}")
            try:
                os.unlink(tmp_wav_path)
            except Exception:
                pass
            return None
        
        # Verify the WAV file was created and has content
        if not os.path.exists(tmp_wav_path) or os.path.getsize(tmp_wav_path) < 100:
            logger.error(f"Piper TTS produced empty or missing file: {tmp_wav_path}")
            try:
                os.unlink(tmp_wav_path)
            except Exception:
                pass
            return None
        
        wav_size = os.path.getsize(tmp_wav_path)
        logger.info(f"TTS WAV generated: {tmp_wav_path} ({wav_size} bytes)")

        # Post-process with ffmpeg: trim silence, normalize, compress
        processed_path = _postprocess_wav(tmp_wav_path)
        if processed_path != tmp_wav_path:
            logger.info(f"TTS WAV post-processed: {processed_path}")
        return processed_path
        
    except subprocess.TimeoutExpired:
        logger.error("Piper TTS timed out after 120 seconds")
        try:
            os.unlink(tmp_wav_path)
        except Exception:
            pass
        return None
    except FileNotFoundError:
        logger.error(f"Piper binary not found. Is 'piper-tts' installed?")
        try:
            os.unlink(tmp_wav_path)
        except Exception:
            pass
        return None
    except Exception as e:
        logger.error(f"Piper TTS error: {e}")
        try:
            os.unlink(tmp_wav_path)
        except Exception:
            pass
        return None


# ─── Database Config Loader ─────────────────────────────────────────────

async def load_tts_config(session: AsyncSession) -> dict:
    """
    Load TTS configuration from the database.
    If no config exists, auto-create one with defaults.
    
    Returns:
        dict with all TimeTempConfig fields.
    """
    from app.models.models import TimeTempConfig
    
    result = await session.execute(select(TimeTempConfig).limit(1))
    config_record = result.scalar_one_or_none()
    
    if config_record is None:
        # Auto-create with defaults
        config_record = TimeTempConfig(**DEFAULT_TTS_CONFIG)
        session.add(config_record)
        await session.commit()
        await session.refresh(config_record)
        logger.info("Auto-created default TimeTempConfig in database")
    
    # Convert ORM to dict
    config_dict = {
        "openweather_api_key": config_record.openweather_api_key,
        "city_name": config_record.city_name,
        "lat": config_record.lat,
        "lon": config_record.lon,
        "units": config_record.units,
        "lang": config_record.lang,
        "enabled": config_record.enabled,
        "template": config_record.template,
        "template_translation": config_record.template_translation,
        "tts_speed": config_record.tts_speed,
        "tts_voice": config_record.tts_voice,
        "tts_noise_scale": config_record.tts_noise_scale,
        "tts_noise_w": config_record.tts_noise_w,
        "tts_length_scale": config_record.tts_length_scale,
        "bed_filepath": config_record.bed_filepath,
        "bed_volume": config_record.bed_volume,
        "ducking_level": config_record.ducking_level,
        "fade_duration_ms": config_record.fade_duration_ms,
    }
    
    return config_dict


# ─── Main Orchestrator ──────────────────────────────────────────────────

async def get_tts_announcement(session: AsyncSession) -> Tuple[Optional[str], Optional[dict], Optional[dict]]:
    """
    Main entry point: generate a complete Time & Temp TTS announcement.
    
    Steps:
    1. Load config from DB (auto-creates if empty)
    2. Get current system time
    3. Fetch weather from OpenWeatherMap
    4. Build Spanish phrase
    5. Synthesize with Piper TTS
    
    Returns:
        Tuple of (wav_filepath, metadata_dict, config_dict) or (None, None, None) on failure.
    """
    try:
        # 1. Load config
        config = await load_tts_config(session)
        
        if not config.get("enabled", True):
            logger.info("TTS Announcer is disabled in config")
            return None, None, None
        
        # 2. Get current time
        now = datetime.now()
        hour = now.hour
        minute = now.minute
        
        # 3. Fetch weather
        try:
            weather = await fetch_weather(config)
        except Exception as e:
            logger.warning(f"Weather fetch failed, using fallback: {e}")
            weather = {"temp_c": 0.0, "feels_like_c": 0.0, "description": "no disponible", "humidity": 0}
        
        temp_c = weather["temp_c"]
        
        # 4. Build phrase from user-defined template with placeholders
        template = config.get("template", "It is %H%:%M% and the temperature is %T% degrees")
        template_translation = config.get("template_translation", "")
        phrase = build_from_template(template, hour, minute, temp_c, template_translation)
        
        # 5. Synthesize TTS
        wav_path = await synthesize_tts(phrase, config)

        
        if wav_path is None:
            logger.error("Failed to generate TTS audio")
            return None, None, None
        
        metadata = {
            "hour": hour,
            "minute": minute,
            "temp_c": temp_c,
            "description": weather.get("description", ""),
            "phrase": phrase,
            "city": config.get("city_name", "Cobán"),
        }
        
        return wav_path, metadata, config
        
    except Exception as e:
        logger.error(f"TTS announcement failed: {e}", exc_info=True)
        return None, None, None


# Import asyncio for run_in_executor
import asyncio


async def build_dynamic_bulletin_script(
    session: AsyncSession,
    headlines: Optional[list[str]] = None,
    max_headlines: int = 3,
) -> str:
    """Build a dynamic news + weather bulletin script from enabled RSS feeds and weather config."""
    from app.models.models import RssFeed

    config = await load_tts_config(session)
    city = config.get("city_name", "Cobán")
    now = datetime.now()

    try:
        weather = await fetch_weather(config) if config.get("openweather_api_key") else {"temp_c": 22.0, "description": "despejado"}
    except Exception:
        weather = {"temp_c": 22.0, "description": "despejado"}

    if headlines is None:
        from app.services.rss_fetcher import fetch_text_headlines

        res = await session.execute(
            select(RssFeed).where(RssFeed.enabled == True).limit(max_headlines)
        )
        feeds = res.scalars().all()
        collected: list[str] = []
        for f in feeds:
            try:
                items = await fetch_text_headlines(f.url, max_items=2)
                if items:
                    collected.extend(items)
                elif f.name:
                    collected.append(f"Boletín de {f.name}.")
            except Exception:
                if f.name:
                    collected.append(f"Boletín de {f.name}.")
        headlines = collected[:max_headlines]

    parts = [
        f"Boletín informativo. Son las {now.strftime('%H:%M')} en {city}.",
        f"La temperatura actual es de {round(float(weather.get('temp_c', 22.0)))} grados.",
    ]
    if headlines:
        parts.append("Titulares recientes: " + " ".join(headlines[:max_headlines]))
    else:
        parts.append("Sin titulares RSS activos por el momento.")
    return " ".join(parts)
