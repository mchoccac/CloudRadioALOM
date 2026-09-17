"""
Piper TTS Voice Catalog (Dynamic).

Fetches the official Piper voice catalog from HuggingFace voices.json,
so we always have the latest voices without manual maintenance.

Source: https://huggingface.co/rhasspy/piper-voices/raw/main/voices.json
"""

import os
import json
import logging
import subprocess
import time
from typing import List, Dict, Optional, Tuple
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

# ─── Constants ───────────────────────────────────────────────────────────

VOICES_JSON_URL = "https://huggingface.co/rhasspy/piper-voices/raw/main/voices.json"
PIPER_HF_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main"

# Cache the catalog in memory for 10 minutes
_catalog_cache: Optional[list[dict]] = None
_catalog_cache_time: float = 0
_CATALOG_CACHE_TTL = 600  # 10 seconds

# ─── Quality mapping ─────────────────────────────────────────────────────

QUALITY_LABELS = {
    "x_low": "baja",
    "low": "baja",
    "medium": "media",
    "high": "alta",
}

QUALITY_ORDER = {"x_low": 0, "low": 1, "medium": 2, "high": 3}


def _map_quality(quality: str) -> str:
    """Map Piper quality codes to Spanish labels."""
    return QUALITY_LABELS.get(quality, quality)


def _quality_score(quality: str) -> int:
    """Get numeric score for sorting (higher = better)."""
    return QUALITY_ORDER.get(quality, 0)


# ─── Fetch catalog from HuggingFace ──────────────────────────────────────

async def fetch_voice_catalog() -> list[dict]:
    """
    Fetch the official Piper voice catalog from HuggingFace.
    
    Returns:
        List of dicts with keys: voice, language, speaker, quality, size_mb
    """
    global _catalog_cache, _catalog_cache_time
    
    # Return cached version if still fresh
    now = time.time()
    if _catalog_cache is not None and (now - _catalog_cache_time) < _CATALOG_CACHE_TTL:
        return _catalog_cache
    
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(VOICES_JSON_URL)
            response.raise_for_status()
            data = response.json()
        
        catalog = []
        for voice_key, voice_data in data.items():
            # Extract metadata
            lang_name = voice_data.get("language", {}).get("name_english", "Unknown")
            lang_code = voice_data.get("language", {}).get("code", "")
            # The speaker name is in the top-level "name" field
            speaker = voice_data.get("name", "Unknown")
            quality = voice_data.get("quality", "low")
            
            # Calculate size from the .onnx file in the dataset
            # The voices.json has a 'files' dict with full paths as keys
            # e.g. "ar/ar_JO/kareem/low/ar_JO-kareem-low.onnx"
            files = voice_data.get("files", {})
            size_bytes = 0
            for filepath, fileinfo in files.items():
                if filepath.endswith(".onnx"):
                    size_bytes = fileinfo.get("size_bytes", 0)
                    break
            size_mb = round(size_bytes / (1024 * 1024), 1) if size_bytes else 0
            
            catalog.append({
                "voice": voice_key,
                "language": f"{lang_name} ({lang_code})",
                "speaker": speaker,
                "quality": _map_quality(quality),
                "size_mb": size_mb,
            })
        
        # Sort: by language, then by quality (best first), then by speaker
        catalog.sort(key=lambda v: (v["language"], -_quality_score(v["quality"]), v["speaker"]))
        
        _catalog_cache = catalog
        _catalog_cache_time = now
        
        logger.info(f"Fetched Piper voice catalog: {len(catalog)} voices")
        return catalog
        
    except httpx.TimeoutException:
        logger.warning("Timeout fetching Piper voice catalog, using cache if available")
        if _catalog_cache is not None:
            return _catalog_cache
        return []
    except Exception as e:
        logger.error(f"Failed to fetch Piper voice catalog: {e}")
        if _catalog_cache is not None:
            return _catalog_cache
        return []


# ─── Get installed voices ────────────────────────────────────────────────

def get_model_dirs() -> list[str]:
    """Get list of directories to search for Piper models."""
    return [
        "/usr/share/piper/voices",
        os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "tts_models"),
        os.path.expanduser("~/.local/share/piper/voices"),
    ]


def get_installed_voices() -> list[str]:
    """
    Scan the filesystem for installed Piper voice models.
    
    Returns:
        List of voice names (e.g. ["es_ES-carlfm-x_low", ...])
    """
    installed = []
    for model_dir in get_model_dirs():
        if not model_dir or not os.path.isdir(model_dir):
            continue
        try:
            for f in os.listdir(model_dir):
                if f.endswith(".onnx"):
                    voice_name = f.replace(".onnx", "")
                    if voice_name not in installed:
                        installed.append(voice_name)
        except OSError as e:
            logger.warning(f"Cannot list {model_dir}: {e}")
    
    return sorted(installed)


# ─── Get full voice list (installed + available) ─────────────────────────

async def get_voices() -> dict:
    """
    Get the full voice list split into installed and available.
    
    Returns:
        dict with keys: installed (list), available (list)
    """
    catalog = await fetch_voice_catalog()
    installed_names = get_installed_voices()
    
    installed = []
    available = []
    
    for voice in catalog:
        if voice["voice"] in installed_names:
            installed.append(voice)
        else:
            available.append(voice)
    
    return {
        "installed": installed,
        "available": available,
    }


# ─── Install a voice ─────────────────────────────────────────────────────

def _hf_voice_to_url_path(voice_name: str) -> Optional[str]:
    """
    Convert a Piper voice name like 'es_ES-carlfm-x_low' to the HuggingFace path.
    
    Format: <lang>/<lang_region>/<speaker>/<quality>/<voice_name>
    Example: es/es_ES/carlfm/x_low/es_ES-carlfm-x_low
    """
    parts = voice_name.split("-")
    if len(parts) < 2:
        logger.warning(f"Cannot parse voice name '{voice_name}' for HuggingFace URL")
        return None
    
    lang_region = parts[0]  # es_ES
    lang = lang_region.split("_")[0]  # es
    
    rest = "-".join(parts[1:])
    rest_parts = rest.rsplit("-", 1)
    if len(rest_parts) != 2:
        logger.warning(f"Cannot parse speaker/quality from '{rest}'")
        return None
    
    speaker = rest_parts[0]
    quality = rest_parts[1]
    
    return f"{lang}/{lang_region}/{speaker}/{quality}/{voice_name}"


def install_voice(voice_name: str) -> bool:
    """
    Download and install a Piper voice model from HuggingFace.
    
    Args:
        voice_name: e.g. "es_ES-davefx-medium"
    
    Returns:
        True if installation succeeded
    """
    hf_path = _hf_voice_to_url_path(voice_name)
    if not hf_path:
        return False
    
    model_dir = "/usr/share/piper/voices"
    os.makedirs(model_dir, exist_ok=True)
    
    model_url = f"{PIPER_HF_BASE}/{hf_path}.onnx"
    config_url = f"{PIPER_HF_BASE}/{hf_path}.onnx.json"
    
    model_dest = os.path.join(model_dir, f"{voice_name}.onnx")
    config_dest = os.path.join(model_dir, f"{voice_name}.onnx.json")
    
    headers = ["-H", "User-Agent: Mozilla/5.0"]
    
    try:
        logger.info(f"Downloading Piper model: {model_url}")
        result = subprocess.run(
            ["curl", "-L", *headers, "-o", model_dest, model_url],
            capture_output=True, text=True, timeout=120,
        )
        if result.returncode != 0:
            logger.error(f"Failed to download model: {result.stderr[:200]}")
            return False
        
        logger.info(f"Downloading Piper config: {config_url}")
        subprocess.run(
            ["curl", "-L", *headers, "-o", config_dest, config_url],
            capture_output=True, text=True, timeout=30,
        )
        
        if os.path.exists(model_dest) and os.path.getsize(model_dest) > 1000:
            logger.info(f"Piper model installed: {model_dest} ({os.path.getsize(model_dest)} bytes)")
            return True
        else:
            logger.error(f"Downloaded model file is invalid: {model_dest}")
            return False
            
    except subprocess.TimeoutExpired:
        logger.error(f"Timeout downloading Piper model '{voice_name}'")
        return False
    except Exception as e:
        logger.error(f"Error downloading Piper model '{voice_name}': {e}")
        return False


# ─── Delete a voice ──────────────────────────────────────────────────────

def delete_voice(voice_name: str) -> bool:
    """
    Delete an installed Piper voice model from disk.
    
    Args:
        voice_name: e.g. "es_ES-davefx-medium"
    
    Returns:
        True if deletion succeeded
    """
    deleted_any = False
    for model_dir in get_model_dirs():
        if not model_dir or not os.path.isdir(model_dir):
            continue
        model_path = os.path.join(model_dir, f"{voice_name}.onnx")
        config_path = os.path.join(model_dir, f"{voice_name}.onnx.json")
        
        if os.path.exists(model_path):
            try:
                os.remove(model_path)
                logger.info(f"Deleted voice model: {model_path}")
                deleted_any = True
            except OSError as e:
                logger.error(f"Failed to delete {model_path}: {e}")
        
        if os.path.exists(config_path):
            try:
                os.remove(config_path)
                logger.info(f"Deleted voice config: {config_path}")
            except OSError as e:
                logger.error(f"Failed to delete {config_path}: {e}")
    
    return deleted_any
