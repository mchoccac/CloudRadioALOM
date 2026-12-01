"""
REST API endpoints for application settings.

Provides CRUD operations for global settings (crossfade defaults, etc.)
and file type crossfade overrides.
"""

import logging
from pathlib import Path
from typing import Dict, Any, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.database import get_session
from app.models.models import AppSetting, FileType
from app.config import settings as app_settings
from app.engine.radio_engine import get_engine
from app.models.schemas import SilenceDetectorSettings
from app.auth.deps import get_current_user, get_current_station_id, require_permission, PERM_EDIT_SETTINGS, PERM_PLAYBACK_CONTROL

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/settings",
    tags=["Settings"],
    dependencies=[Depends(get_current_user)],
)


# ─── Schemas ────────────────────────────────────────────────────────────

class CrossfadeSettings(BaseModel):
    """Global crossfade settings."""
    enabled: bool = Field(default=True, description="Enable crossfade engine")
    fade_in_ms: int = Field(default=3000, ge=0, le=30000, description="Fade in duration in ms")
    fade_out_ms: int = Field(default=3000, ge=0, le=30000, description="Fade out duration in ms")
    mix_point_ms: int = Field(default=2500, ge=0, le=30000, description="Mix point (overlap) in ms")
    trigger_mix_at_db: float = Field(default=-14.0, ge=-60.0, le=0.0, description="Trigger mix at dB level")
    start_fade_out_on_mix: bool = Field(default=True, description="Start fade out at same time as mix")


class MicrophoneSettings(BaseModel):
    """Global microphone settings."""
    enabled: bool = Field(default=True, description="Enable microphone module")
    ducking_level: float = Field(default=0.2, ge=0.0, le=1.0, description="Music volume level when mic is active (0.0 to 1.0)")
    mic_amplifier: float = Field(default=1.0, ge=0.0, le=10.0, description="Microphone gain multiplier")
    push_to_talk: bool = Field(default=False, description="Use push-to-talk instead of toggle")
    bed_enabled: bool = Field(default=False, description="Play looping background bed music when mic is active")
    bed_filename: Optional[str] = Field(default=None, description="Relative or audio_dir path to looping bed file")
    bed_volume: float = Field(default=0.25, ge=0.0, le=1.0, description="Mic bed volume (0.0 to 1.0)")
    bed_fade_out_ms: int = Field(default=800, ge=0, le=5000, description="Mic bed fade-out duration when mic turns off")


class AutoIntroSettings(BaseModel):
    """Auto Intro sweeper overlay settings."""
    enabled: bool = Field(default=False, description="Enable automatic sweeper overlay on track intro_ms")
    sweeper_category: str = Field(default="Jingle", description="FileType or folder name for auto-intro sweepers")
    duck_volume: float = Field(default=0.35, ge=0.0, le=1.0, description="Music ducking volume during auto-intro")
    min_intro_ms: int = Field(default=3000, ge=500, le=60000, description="Minimum track intro_ms required")
    safety_margin_ms: int = Field(default=200, ge=0, le=2000, description="Safety margin before intro_ms ends")


class NetworkRelaySettings(BaseModel):
    """Network Relay settings."""
    relay_url: str = Field(default="http://stream.srg-ssr.ch/m/rsj/mp3_128", description="URL of the remote stream to relay")
    relay_mode: str = Field(default="NONE", description="Relay mode (NONE, GLOBAL, EVENT)")


class FileTypeUpdate(BaseModel):
    """Update a file type's crossfade overrides."""
    name: Optional[str] = None
    color_hex: Optional[str] = None
    amp_db: Optional[float] = None
    fade_in_ms: Optional[int] = Field(default=None, ge=-1, le=30000)
    fade_out_ms: Optional[int] = Field(default=None, ge=-1, le=30000)
    mix_point_ms: Optional[int] = Field(default=None, ge=-1, le=30000)
    override_previous_mix: Optional[bool] = None
    treat_as_music: Optional[bool] = None
    treat_as_voice: Optional[bool] = None


# ─── Crossfade Settings ────────────────────────────────────────────────

CROSSFADE_DEFAULTS = {
    "crossfade_enabled": "true",
    "crossfade_fade_in_ms": "3000",
    "crossfade_fade_out_ms": "3000",
    "crossfade_mix_point_ms": "2500",
    "crossfade_trigger_mix_at_db": "-14.0",
    "crossfade_start_fade_out_on_mix": "true",
}

CROSSFADE_DESCRIPTIONS = {
    "crossfade_enabled": "Enable crossfade engine",
    "crossfade_fade_in_ms": "Fade in duration in milliseconds",
    "crossfade_fade_out_ms": "Fade out duration in milliseconds",
    "crossfade_mix_point_ms": "Mix point (overlap) in milliseconds",
    "crossfade_trigger_mix_at_db": "Trigger mix at dB level",
    "crossfade_start_fade_out_on_mix": "Start fade out at same time as mix",
}

MIC_DEFAULTS = {
    "mic_enabled": "true",
    "mic_ducking_level": "0.2",
    "mic_amplifier": "1.0",
    "mic_push_to_talk": "false",
    "mic_bed_enabled": "false",
    "mic_bed_filename": "",
    "mic_bed_volume": "0.25",
    "mic_bed_fade_out_ms": "800",
}

MIC_DESCRIPTIONS = {
    "mic_enabled": "Enable microphone module",
    "mic_ducking_level": "Music volume level when mic is active (0.0 to 1.0)",
    "mic_amplifier": "Microphone gain multiplier",
    "mic_push_to_talk": "Use push-to-talk instead of toggle",
    "mic_bed_enabled": "Play looping background bed music when mic is active",
    "mic_bed_filename": "Audio file path for looping mic bed",
    "mic_bed_volume": "Mic bed volume (0.0 to 1.0)",
    "mic_bed_fade_out_ms": "Mic bed fade-out duration in ms",
}

AUTO_INTRO_DEFAULTS = {
    "auto_intro_enabled": "false",
    "auto_intro_sweeper_category": "Jingle",
    "auto_intro_duck_volume": "0.35",
    "auto_intro_min_intro_ms": "3000",
    "auto_intro_safety_margin_ms": "200",
}

RELAY_DEFAULTS = {
    "relay_url": "http://stream.srg-ssr.ch/m/rsj/mp3_128",
    "relay_mode": "NONE",
}

RELAY_DESCRIPTIONS = {
    "relay_url": "URL of the remote stream to relay",
    "relay_mode": "Relay mode (NONE, GLOBAL, EVENT)",
}


async def _get_setting(db: AsyncSession, key: str, station_id: int = 1) -> Optional[str]:
    """Get a setting value from the database for a given station."""
    result = await db.execute(
        select(AppSetting).where(AppSetting.station_id == station_id, AppSetting.key == key)
    )
    setting = result.scalar_one_or_none()
    if setting:
        return setting.value
    return None


async def _set_setting(db: AsyncSession, key: str, value: str, description: str = "", station_id: int = 1):
    """Set a setting value in the database (upsert) for a given station."""
    result = await db.execute(
        select(AppSetting).where(AppSetting.station_id == station_id, AppSetting.key == key)
    )
    setting = result.scalar_one_or_none()
    if setting:
        setting.value = value
    else:
        # Look up description from known defaults
        desc = (
            CROSSFADE_DESCRIPTIONS.get(key, "")
            or MIC_DESCRIPTIONS.get(key, "")
            or SILENCE_DESCRIPTIONS.get(key, "")
            or NORMALIZATION_DESCRIPTIONS.get(key, "")
            or description
        )
        setting = AppSetting(
            station_id=station_id,
            key=key,
            value=value,
            description=desc,
        )
        db.add(setting)


async def _get_settings_batch(db: AsyncSession, keys: List[str], station_id: int = 1) -> Dict[str, str]:
    """Fetch multiple settings in a single query to avoid N+1 round-trips."""
    if not keys:
        return {}
    result = await db.execute(
        select(AppSetting).where(AppSetting.station_id == station_id, AppSetting.key.in_(keys))
    )
    return {row.key: row.value for row in result.scalars().all()}


@router.get("/crossfade", response_model=CrossfadeSettings)
async def get_crossfade_settings(
    db: AsyncSession = Depends(get_session),
    station_id: int = Depends(get_current_station_id),
):
    """Get global crossfade settings."""
    result: Dict[str, Any] = {}
    stored = await _get_settings_batch(db, list(CROSSFADE_DEFAULTS.keys()), station_id=station_id)

    for key, default in CROSSFADE_DEFAULTS.items():
        val = stored.get(key, default)

        # Parse to correct type
        short_key = key.replace("crossfade_", "")
        if short_key in ("enabled", "start_fade_out_on_mix"):
            result[short_key] = val.lower() == "true"
        elif short_key == "trigger_mix_at_db":
            result[short_key] = float(val)
        else:
            result[short_key] = int(val)

    return CrossfadeSettings(**result)


# ─── Microphone Settings ───────────────────────────────────────────────

@router.get("/mic", response_model=MicrophoneSettings)
async def get_mic_settings(
    db: AsyncSession = Depends(get_session),
    station_id: int = Depends(get_current_station_id),
):
    """Get global microphone settings."""
    result: Dict[str, Any] = {}
    stored = await _get_settings_batch(db, list(MIC_DEFAULTS.keys()), station_id=station_id)

    for key, default in MIC_DEFAULTS.items():
        val = stored.get(key, default)

        short_key = key.replace("mic_", "")
        if short_key in ("enabled", "push_to_talk", "bed_enabled"):
            result[short_key] = val.lower() == "true"
        elif short_key in ("ducking_level", "bed_volume"):
            result[short_key] = float(val)
        elif short_key == "amplifier":
            result["mic_amplifier"] = float(val)
        elif short_key == "bed_fade_out_ms":
            result[short_key] = int(val)
        elif short_key == "bed_filename":
            result[short_key] = val or None
        else:
            result[short_key] = val

    return MicrophoneSettings(**result)


def _validate_bed_path(bed_filename: Optional[str]) -> Optional[str]:
    """Validate mic bed filename against Path Traversal."""
    if not bed_filename or not bed_filename.strip():
        return None
    cleaned = bed_filename.strip()
    if ".." in Path(cleaned).parts:
        raise HTTPException(status_code=400, detail="Invalid bed filename (path traversal rejected)")
    from app.config import settings as app_cfg
    base_dir = Path(app_cfg.audio_dir).resolve()
    candidate = Path(cleaned)
    resolved = candidate.resolve() if candidate.is_absolute() else (base_dir / candidate).resolve()
    try:
        resolved.relative_to(base_dir)
    except ValueError:
        raise HTTPException(status_code=400, detail="Bed file must reside inside AUDIO_DIR")
    return cleaned


@router.put("/mic", response_model=MicrophoneSettings, dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def update_mic_settings(
    settings: MicrophoneSettings,
    db: AsyncSession = Depends(get_session),
    station_id: int = Depends(get_current_station_id),
):
    """Update global microphone settings."""
    validated_bed = _validate_bed_path(settings.bed_filename)
    mapping = {
        "enabled": "mic_enabled",
        "ducking_level": "mic_ducking_level",
        "mic_amplifier": "mic_amplifier",
        "push_to_talk": "mic_push_to_talk",
        "bed_enabled": "mic_bed_enabled",
        "bed_filename": "mic_bed_filename",
        "bed_volume": "mic_bed_volume",
        "bed_fade_out_ms": "mic_bed_fade_out_ms",
    }

    result: Dict[str, Any] = {}

    for attr_name, db_key in mapping.items():
        val = validated_bed if attr_name == "bed_filename" else getattr(settings, attr_name)
        result[attr_name] = val

        if isinstance(val, bool):
            str_val = "true" if val else "false"
        elif val is None:
            str_val = ""
        else:
            str_val = str(val)

        await _set_setting(db, db_key, str_val, station_id=station_id)

    await db.commit()

    engine = get_engine(station_id)
    engine.update_mic_settings(result)

    return MicrophoneSettings(**result)


# ─── Auto Intro Settings ───────────────────────────────────────────────

@router.get("/auto-intro", response_model=AutoIntroSettings)
async def get_auto_intro_settings(db: AsyncSession = Depends(get_session)):
    """Get Auto Intro sweeper overlay settings."""
    stored = await _get_settings_batch(db, list(AUTO_INTRO_DEFAULTS.keys()))
    return AutoIntroSettings(
        enabled=stored.get("auto_intro_enabled", "false").lower() == "true",
        sweeper_category=stored.get("auto_intro_sweeper_category", "Jingle"),
        duck_volume=float(stored.get("auto_intro_duck_volume", "0.35")),
        min_intro_ms=int(stored.get("auto_intro_min_intro_ms", "3000")),
        safety_margin_ms=int(stored.get("auto_intro_safety_margin_ms", "200")),
    )


@router.put("/auto-intro", response_model=AutoIntroSettings, dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def update_auto_intro_settings(
    payload: AutoIntroSettings,
    db: AsyncSession = Depends(get_session),
):
    """Update Auto Intro sweeper overlay settings."""
    mapping = {
        "auto_intro_enabled": "true" if payload.enabled else "false",
        "auto_intro_sweeper_category": payload.sweeper_category,
        "auto_intro_duck_volume": str(payload.duck_volume),
        "auto_intro_min_intro_ms": str(payload.min_intro_ms),
        "auto_intro_safety_margin_ms": str(payload.safety_margin_ms),
    }
    for k, v in mapping.items():
        await _set_setting(db, k, v)
    await db.commit()

    get_engine().update_auto_intro_settings(payload.model_dump())
    return payload


# ─── Network Relay Settings ─────────────────────────────────────────────

@router.get("/relay", response_model=NetworkRelaySettings)
async def get_relay_settings(db: AsyncSession = Depends(get_session)):
    """Get network relay settings."""
    result: Dict[str, Any] = {}
    
    for key, default in RELAY_DEFAULTS.items():
        val = await _get_setting(db, key)
        if val is None:
            val = default
        
        result[key] = val
    
    return NetworkRelaySettings(**result)


@router.put("/relay", response_model=NetworkRelaySettings, dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def update_relay_settings(
    settings: NetworkRelaySettings,
    db: AsyncSession = Depends(get_session),
):
    """Update network relay settings."""
    if settings.relay_url:
        from app.services.metadata_dispatcher import validate_webhook_url
        if not validate_webhook_url(settings.relay_url):
            raise HTTPException(status_code=400, detail="Invalid or unsafe relay URL")

    await _set_setting(db, "relay_url", settings.relay_url)
    await _set_setting(db, "relay_mode", settings.relay_mode)
    await db.commit()
    
    # Update engine
    engine = get_engine()
    
    if settings.relay_mode != "NONE":
        engine.set_relay_url(settings.relay_url)
    engine.set_relay_mode(settings.relay_mode)
    
    return settings


@router.put("/crossfade", response_model=CrossfadeSettings, dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def update_crossfade_settings(
    settings: CrossfadeSettings,
    db: AsyncSession = Depends(get_session),
    station_id: int = Depends(get_current_station_id),
):
    """Update global crossfade settings."""
    mapping = {
        "enabled": "crossfade_enabled",
        "fade_in_ms": "crossfade_fade_in_ms",
        "fade_out_ms": "crossfade_fade_out_ms",
        "mix_point_ms": "crossfade_mix_point_ms",
        "trigger_mix_at_db": "crossfade_trigger_mix_at_db",
        "start_fade_out_on_mix": "crossfade_start_fade_out_on_mix",
    }

    for field, key in mapping.items():
        value = getattr(settings, field)
        if isinstance(value, bool):
            str_val = "true" if value else "false"
        else:
            str_val = str(value)
        await _set_setting(db, key, str_val, station_id=station_id)

    await db.commit()

    # Update the engine with new crossfade settings in real-time
    try:
        engine = get_engine(station_id)
        engine.set_crossfade_settings(
            fade_in_ms=settings.fade_in_ms,
            fade_out_ms=settings.fade_out_ms,
            mix_point_ms=settings.mix_point_ms,
            trigger_mix_at_db=settings.trigger_mix_at_db,
            start_fade_out_on_mix=settings.start_fade_out_on_mix,
            enabled=settings.enabled,
        )
    except Exception as e:
        logger.warning(f"Could not update engine crossfade settings: {e}")

    # Return updated settings
    return await get_crossfade_settings(db, station_id=station_id)


# ─── File Type Crossfade Overrides ──────────────────────────────────────

@router.get("/file-types/{file_type_id}", response_model=dict)
async def get_file_type(file_type_id: str, db: AsyncSession = Depends(get_session)):
    """Get a file type with its crossfade overrides."""
    result = await db.execute(select(FileType).where(FileType.id == file_type_id))
    ft = result.scalar_one_or_none()
    if not ft:
        raise HTTPException(status_code=404, detail="File type not found")
    
    return {
        "id": ft.id,
        "name": ft.name,
        "identifier": ft.identifier,
        "color_hex": ft.color_hex,
        "amp_db": ft.amp_db,
        "fade_in_ms": ft.fade_in_ms,
        "fade_out_ms": ft.fade_out_ms,
        "mix_point_ms": ft.mix_point_ms,
        "override_previous_mix": ft.override_previous_mix,
        "treat_as_music": ft.treat_as_music,
        "treat_as_voice": ft.treat_as_voice,
    }


# ─── Silence Detector Settings ──────────────────────────────────────────

SILENCE_DEFAULTS = {
    "silence_enabled": "false",
    "silence_length_sec": "120",
    "silence_threshold_db": "-70.0",
    "silence_action": "play_next_track",
    "silence_aux_playlist_id": "",
    "silence_always_load_aux_if_empty": "false",
    "silence_shuffle_aux_before_insert": "false",
    "silence_detect_when_paused": "false",
    "silence_detect_when_stopped": "false",
}

SILENCE_DESCRIPTIONS = {
    "silence_enabled": "Enable silence detection",
    "silence_length_sec": "Length of silence in seconds before triggering action",
    "silence_threshold_db": "Silence threshold in dB",
    "silence_action": "Action on silence: play_next_track, repeat_playlist, load_auxiliary_playlist",
    "silence_aux_playlist_id": "Auxiliary playlist ID to load when silence detected",
    "silence_always_load_aux_if_empty": "Always load auxiliary playlist if main playlist is empty",
    "silence_shuffle_aux_before_insert": "Shuffle the auxiliary playlist before inserting",
    "silence_detect_when_paused": "Detect silence also when player is paused",
    "silence_detect_when_stopped": "Detect silence also when player is stopped",
}


@router.get("/silence-detector", response_model=SilenceDetectorSettings)
async def get_silence_settings(db: AsyncSession = Depends(get_session)):
    """Get silence detector settings."""
    result: Dict[str, Any] = {}
    
    for key, default in SILENCE_DEFAULTS.items():
        val = await _get_setting(db, key)
        if val is None:
            val = default
        
        short_key = key.replace("silence_", "")
        if short_key in ("enabled", "always_load_aux_if_empty", "shuffle_aux_before_insert", "detect_when_paused", "detect_when_stopped"):
            result[short_key] = val.lower() == "true"
        elif short_key == "threshold_db":
            result[short_key] = float(val)
        elif short_key == "length_sec":
            result[short_key] = int(val)
        else:
            result[short_key] = val
    
    # Convert empty string aux_playlist_id to None
    if not result.get("aux_playlist_id"):
        result["aux_playlist_id"] = None
    
    return SilenceDetectorSettings(**result)


@router.put("/silence-detector", response_model=SilenceDetectorSettings, dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def update_silence_settings(
    settings: SilenceDetectorSettings,
    db: AsyncSession = Depends(get_session),
):
    """Update silence detector settings."""
    mapping = {
        "enabled": "silence_enabled",
        "length_sec": "silence_length_sec",
        "threshold_db": "silence_threshold_db",
        "action": "silence_action",
        "aux_playlist_id": "silence_aux_playlist_id",
        "always_load_aux_if_empty": "silence_always_load_aux_if_empty",
        "shuffle_aux_before_insert": "silence_shuffle_aux_before_insert",
        "detect_when_paused": "silence_detect_when_paused",
        "detect_when_stopped": "silence_detect_when_stopped",
    }
    
    for field, key in mapping.items():
        value = getattr(settings, field)
        if isinstance(value, bool):
            str_val = "true" if value else "false"
        elif value is None:
            str_val = ""
        else:
            str_val = str(value)
        await _set_setting(db, key, str_val)
    
    await db.commit()
    
    # Update engine in real-time
    try:
        engine = get_engine()
        engine.set_silence_settings(settings.model_dump())
    except Exception as e:
        logger.warning(f"Could not update engine silence settings: {e}")
    
    return await get_silence_settings(db)


# ─── UI Settings (collapse state, etc.) ──────────────────────────────────

class UISettings(BaseModel):
    """UI layout settings that persist across sessions."""
    cartwall_collapsed: bool = Field(default=False, description="Cart Wall panel collapsed state")
    scheduler_collapsed: bool = Field(default=False, description="Scheduler panel collapsed state")
    waveform_enabled: bool = Field(default=True, description="Enable waveform display")
    waveform_style: str = Field(default="neon_stems", description="Waveform visualizer style")
    vu_meter_style: str = Field(default="digital_led", description="VU Meter visualizer style")
    theme: str = Field(default="dark", description="Studio UI theme: dark | light")
    language: str = Field(default="en", description="UI language: es | en")
    tour_completed: bool = Field(default=False, description="Whether Getting Started tour was completed")
    split_workspace: bool = Field(default=False, description="Split workspace view state")
    panel_left_w: int = Field(default=320, ge=240, le=600, description="Left panel width in pixels")
    panel_right_w: int = Field(default=330, ge=260, le=600, description="Right panel width in pixels")


UI_DEFAULTS = {
    "ui_cartwall_collapsed": "false",
    "ui_scheduler_collapsed": "false",
    "ui_waveform_enabled": "true",
    "ui_waveform_style": "neon_stems",
    "ui_vu_meter_style": "digital_led",
    "ui_theme": "dark",
    "ui_language": "en",
    "ui_tour_completed": "false",
    "ui_split_workspace": "false",
    "ui_panel_left_w": "320",
    "ui_panel_right_w": "330",
}

UI_DESCRIPTIONS = {
    "ui_cartwall_collapsed": "Cart Wall panel collapsed state",
    "ui_scheduler_collapsed": "Scheduler panel collapsed state",
    "ui_waveform_enabled": "Enable waveform display",
    "ui_waveform_style": "Waveform visualizer style",
    "ui_vu_meter_style": "VU Meter visualizer style",
    "ui_theme": "Studio UI theme (dark/light)",
    "ui_language": "Studio UI language (es/en)",
    "ui_tour_completed": "Getting Started tour completion state",
    "ui_split_workspace": "Split workspace view state",
    "ui_panel_left_w": "Left panel width in pixels",
    "ui_panel_right_w": "Right panel width in pixels",
}


@router.get("/ui", response_model=UISettings)
async def get_ui_settings(
    db: AsyncSession = Depends(get_session),
    station_id: int = Depends(get_current_station_id),
):
    """Get UI layout settings."""
    result: Dict[str, Any] = {}
    for key, default in UI_DEFAULTS.items():
        val = await _get_setting(db, key, station_id=station_id)
        if val is None:
            val = default
        short_key = key.replace("ui_", "")
        if short_key in ["cartwall_collapsed", "scheduler_collapsed", "waveform_enabled", "tour_completed", "split_workspace"]:
            result[short_key] = val.lower() == "true"
        elif short_key in ["panel_left_w", "panel_right_w"]:
            try:
                result[short_key] = int(val)
            except (TypeError, ValueError):
                result[short_key] = int(default)
        else:
            result[short_key] = val
    return UISettings(**result)


@router.put("/ui", response_model=UISettings)
async def update_ui_settings(
    settings: dict,
    db: AsyncSession = Depends(get_session),
    station_id: int = Depends(get_current_station_id),
):
    """Update UI layout settings. Only updates fields that are provided."""
    mapping = {
        "cartwall_collapsed": "ui_cartwall_collapsed",
        "scheduler_collapsed": "ui_scheduler_collapsed",
        "waveform_enabled": "ui_waveform_enabled",
        "waveform_style": "ui_waveform_style",
        "vu_meter_style": "ui_vu_meter_style",
        "theme": "ui_theme",
        "language": "ui_language",
        "tour_completed": "ui_tour_completed",
        "split_workspace": "ui_split_workspace",
        "panel_left_w": "ui_panel_left_w",
        "panel_right_w": "ui_panel_right_w",
    }
    for field, key in mapping.items():
        if field in settings:
            value = settings[field]
            if isinstance(value, bool):
                await _set_setting(db, key, "true" if value else "false", station_id=station_id)
            else:
                await _set_setting(db, key, str(value), station_id=station_id)
    await db.commit()
    return await get_ui_settings(db, station_id=station_id)


# ─── Archive Enabled Settings ────────────────────────────────────────────


@router.get("/archive-enabled")
async def get_archive_enabled(db: AsyncSession = Depends(get_session)):
    """Get whether stream recording is enabled."""
    val = await _get_setting(db, "archive_enabled")
    if val is None:
        val = "true"
    return {"enabled": val.lower() == "true"}


class ArchiveEnabledUpdate(BaseModel):
    enabled: bool = Field(default=True, description="Enable stream recording")


@router.put("/archive-enabled", dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def update_archive_enabled(
    update: ArchiveEnabledUpdate,
    db: AsyncSession = Depends(get_session),
):
    """Update whether stream recording is enabled."""
    str_val = "true" if update.enabled else "false"
    await _set_setting(db, "archive_enabled", str_val)
    await db.commit()

    # Also update Redis so the archiver picks it up immediately
    try:
        from app.redis_client import get_redis
        redis = get_redis()
        if redis:
            await redis.set("archive_enabled", str_val)
    except Exception as e:
        logger.warning(f"Could not update Redis archive_enabled: {e}")

    return {"enabled": update.enabled}


# ─── Archive Retention Settings ──────────────────────────────────────────

ARCHIVE_RETENTION_DEFAULTS = {
    "archive_retention_days": "30",
}

ARCHIVE_RETENTION_DESCRIPTIONS = {
    "archive_retention_days": "Number of days to keep stream archive recordings",
}


@router.get("/archive-retention")
async def get_archive_retention(db: AsyncSession = Depends(get_session)):
    """Get archive retention days."""
    val = await _get_setting(db, "archive_retention_days")
    if val is None:
        val = "30"
    return {"retention_days": int(val)}


class ArchiveRetentionUpdate(BaseModel):
    retention_days: int = Field(default=30, ge=1, le=365, description="Retention days for archive files")


@router.put("/archive-retention", dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def update_archive_retention(
    update: ArchiveRetentionUpdate,
    db: AsyncSession = Depends(get_session),
):
    """Update archive retention days."""
    await _set_setting(db, "archive_retention_days", str(update.retention_days))
    await db.commit()

    # Also update Redis so the cleanup worker picks it up immediately
    try:
        from app.redis_client import get_redis
        redis = get_redis()
        if redis:
            await redis.set("archive_retention_days", str(update.retention_days))
    except Exception as e:
        logger.warning(f"Could not update Redis archive retention: {e}")

    return {"retention_days": update.retention_days}


# ─── Archive Format Settings ─────────────────────────────────────────────


@router.get("/archive-format")
async def get_archive_format():
    """Get archive encoding format."""
    fmt = "mp3"
    try:
        from app.redis_client import get_redis
        redis = get_redis()
        if redis:
            val = await redis.get("archive_format")
            if val:
                if isinstance(val, (bytes, bytearray)):
                    fmt = val.decode()
                else:
                    fmt = str(val)
    except Exception:
        pass
    return {"format": fmt}


class ArchiveFormatUpdate(BaseModel):
    format: str = Field(default="mp3", pattern="^(mp3|aac|ogg)$", description="Archive encoding format")


@router.put("/archive-format", dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def update_archive_format(
    update: ArchiveFormatUpdate,
    db: AsyncSession = Depends(get_session),
):
    """Update archive encoding format and restart archiver immediately."""
    fmt = update.format
    await _set_setting(db, "archive_format", fmt)
    await db.commit()

    # Update Redis so the archiver picks it up
    try:
        from app.redis_client import get_redis
        redis = get_redis()
        if redis:
            await redis.set("archive_format", fmt)
    except Exception as e:
        logger.warning(f"Could not update Redis archive format: {e}")

    # Restart archiver with new format immediately
    from app.services.stream_archiver import get_archiver
    archiver = get_archiver()
    if archiver._running:
        await archiver.restart()

    return {"format": fmt}


# ─── Archive Bitrate Settings ────────────────────────────────────────────


@router.get("/archive-bitrate")
async def get_archive_bitrate():
    """Get archive encoding bitrate."""
    bitrate = 128000
    try:
        from app.redis_client import get_redis
        redis = get_redis()
        if redis:
            val = await redis.get("archive_bitrate")
            if val:
                bitrate = int(val)
    except Exception:
        pass
    return {"bitrate": bitrate}


class ArchiveBitrateUpdate(BaseModel):
    bitrate: int = Field(default=128000, ge=32000, le=320000, description="Bitrate in bps (e.g. 128000 = 128k)")


@router.put("/archive-bitrate", dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def update_archive_bitrate(
    update: ArchiveBitrateUpdate,
    db: AsyncSession = Depends(get_session),
):
    """Update archive encoding bitrate and restart archiver immediately."""
    bitrate = update.bitrate
    await _set_setting(db, "archive_bitrate", str(bitrate))
    await db.commit()

    # Update Redis so the archiver picks it up
    try:
        from app.redis_client import get_redis
        redis = get_redis()
        if redis:
            await redis.set("archive_bitrate", str(bitrate))
    except Exception as e:
        logger.warning(f"Could not update Redis archive bitrate: {e}")

    # Restart archiver with new bitrate immediately
    from app.services.stream_archiver import get_archiver
    archiver = get_archiver()
    if archiver._running:
        await archiver.restart()

    return {"bitrate": bitrate}


# ─── LUFS Normalization Settings ─────────────────────────────────────────

NORMALIZATION_DEFAULTS = {
    "normalization_target_lufs": "-16.0",
}

NORMALIZATION_DESCRIPTIONS = {
    "normalization_target_lufs": "Target LUFS level for EBU R128 normalization (-24.0 to -10.0)",
}


class NormalizationSettings(BaseModel):
    """LUFS normalization target level."""
    target_lufs: float = Field(default=-16.0, ge=-24.0, le=-10.0, description="Target LUFS level")


@router.get("/normalization", response_model=NormalizationSettings)
async def get_normalization_settings(db: AsyncSession = Depends(get_session)):
    """Get LUFS normalization target level."""
    val = await _get_setting(db, "normalization_target_lufs")
    if val is None:
        val = NORMALIZATION_DEFAULTS["normalization_target_lufs"]
    return NormalizationSettings(target_lufs=float(val))


@router.put("/normalization", response_model=NormalizationSettings, dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def update_normalization_settings(
    settings: NormalizationSettings,
    db: AsyncSession = Depends(get_session),
):
    """Update LUFS normalization target level and apply in real-time."""
    await _set_setting(db, "normalization_target_lufs", str(settings.target_lufs))
    await db.commit()

    # Override the runtime config so the engine picks it up immediately
    app_settings.target_lufs = settings.target_lufs

    # Also update Redis so the engine can read it on restart
    try:
        from app.redis_client import get_redis
        redis = get_redis()
        if redis:
            await redis.set("normalization_target_lufs", str(settings.target_lufs))
    except Exception as e:
        logger.warning(f"Could not update Redis normalization target: {e}")

    return settings


# ─── Icecast Broadcast Settings ────────────────────────────────────────

from app.models.schemas import IcecastSettings

@router.get("/icecast", response_model=IcecastSettings)
async def get_icecast_settings(db: AsyncSession = Depends(get_session)):
    """Get global Icecast settings."""
    result: Dict[str, Any] = {}
    default_settings = {
        "broadcast_enabled": "false",
        "icecast_host": "icecast",
        "icecast_port": "8000",
        "icecast_mount": "/live",
        "icecast_password": "hackme",
        "icecast_bitrate": "128",
        "icecast_name": "Cloud Radio ALOM",
        "icecast_description": "Automated Web Radio",
        "icecast_genre": "Various",
        "icecast_url": "http://localhost:3000",
        "icecast_public": "false",
        "icecast_format": "mp3"
    }
    
    for key, default in default_settings.items():
        val = await _get_setting(db, key)
        if val is None:
            val = default
        
        if key in ("broadcast_enabled", "icecast_public"):
            result[key] = str(val).lower() == "true"
        elif key in ("icecast_port", "icecast_bitrate"):
            result[key] = int(val)
        else:
            result[key] = str(val)
            
    return IcecastSettings(**result)

@router.put("/icecast", dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def update_icecast_settings(
    settings: IcecastSettings,
    db: AsyncSession = Depends(get_session)
):
    """Update global Icecast settings."""
    engine = get_engine()
    settings_dict = settings.model_dump()
    
    for key, value in settings_dict.items():
        if isinstance(value, bool):
            str_val = "true" if value else "false"
        else:
            str_val = str(value)
        await _set_setting(db, key, str_val, f"Icecast setting: {key}")
        
    await db.commit()
    
    if engine and hasattr(engine, 'icecast_client'):
        engine.icecast_client.update_settings(settings_dict)
        
    return {"status": "ok"}


# ─── Volume Settings ─────────────────────────────────────────────────────

VOLUME_DEFAULTS = {
    "volume": "0.8",
}

VOLUME_DESCRIPTIONS = {
    "volume": "Playback volume level (0.0 to 1.0)",
}


class VolumeSettings(BaseModel):
    """Playback volume level."""
    volume: float = Field(default=0.8, ge=0.0, le=1.0, description="Volume level 0.0 to 1.0")


@router.get("/volume", response_model=VolumeSettings)
async def get_volume_settings(db: AsyncSession = Depends(get_session)):
    """Get playback volume setting.
    
    If no volume setting exists in the database yet, it will be created
    automatically with the default value (0.8 = 80%).
    """
    val = await _get_setting(db, "volume")
    if val is None:
        # Create the setting in DB so it persists and appears in the table
        await _set_setting(
            db, "volume",
            VOLUME_DEFAULTS["volume"],
            VOLUME_DESCRIPTIONS["volume"],
        )
        await db.commit()
        val = VOLUME_DEFAULTS["volume"]
        logger.info("Created default volume setting in database: 0.8")
    return VolumeSettings(volume=float(val))


@router.put("/volume", response_model=VolumeSettings, dependencies=[Depends(require_permission(PERM_PLAYBACK_CONTROL))])
async def update_volume_settings(
    settings: VolumeSettings,
    db: AsyncSession = Depends(get_session),
):
    """Update playback volume and apply in real-time."""
    await _set_setting(db, "volume", str(settings.volume))
    await db.commit()

    # Update engine in real-time
    try:
        engine = get_engine()
        engine.set_volume(settings.volume)
    except Exception as e:
        logger.warning(f"Could not update engine volume: {e}")

    # Also update Redis so the engine can read it on restart
    try:
        from app.redis_client import get_redis
        redis = get_redis()
        if redis:
            await redis.set("engine_volume", str(settings.volume))
    except Exception as e:
        logger.warning(f"Could not update Redis volume: {e}")

    return settings


# ─── Generic Settings (key/value) ────────────────────────────────────────

class StudioControllerConfig(BaseModel):
    hotkeys: Dict[str, str] = Field(
        default_factory=lambda: {
            "Space": "play_pause",
            "KeyN": "next",
            "KeyS": "stop",
            "KeyM": "mic_toggle",
        }
    )
    midi: Dict[str, str] = Field(default_factory=dict)  # e.g. {"note:60": "cart_1", "cc:64": "mic_toggle"}
    midi_enabled: bool = True
    hotkeys_enabled: bool = True


@router.get("/controllers")
async def get_controller_settings(db: AsyncSession = Depends(get_session)):
    """Get Studio Controller (Web MIDI + Global Hotkeys) mappings."""
    import json
    val = await _get_setting(db, "studio_controllers")
    if not val:
        return StudioControllerConfig().model_dump()
    try:
        return StudioControllerConfig(**json.loads(val)).model_dump()
    except Exception:
        return StudioControllerConfig().model_dump()


@router.put("/controllers", dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def update_controller_settings(
    config: StudioControllerConfig,
    db: AsyncSession = Depends(get_session),
):
    """Save Studio Controller (Web MIDI + Global Hotkeys) mappings."""
    import json
    payload = config.model_dump()
    await _set_setting(
        db,
        "studio_controllers",
        json.dumps(payload),
        "Web MIDI and keyboard hotkey mappings",
    )
    await db.commit()
    return payload


@router.post("/reset-all", dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def reset_all_settings(
    station_id: int = Depends(get_current_station_id),
    db: AsyncSession = Depends(get_session),
):
    """Restore factory defaults for all 9 studio settings modules for the active station."""
    import json
    from app.database import DEFAULT_SETTINGS
    from app.models.models import DSPConfigDB, TimeTempConfig
    from app.engine.dsp_processor import DSPChain, get_dsp_chain
    from app.redis_client import get_redis
    from app.services.redis_queue import autodj_enabled_key, autodj_min_queue_key

    # 1. Reset DEFAULT_SETTINGS + UI waveform/VU + auto-intro + studio controllers
    for key, (val, desc) in DEFAULT_SETTINGS.items():
        await _set_setting(db, key, val, desc, station_id=station_id)

    extra_defaults = {
        "crossfade_enabled": ("true", "Enable crossfade engine"),
        "mic_enabled": ("true", "Enable microphone module"),
        "dsp_enabled": ("true", "Enable master DSP chain"),
        "ui_waveform_enabled": ("true", "Enable waveform display"),
        "ui_waveform_style": ("neon_stems", "Waveform display style"),
        "ui_vu_meter_style": ("digital_led", "VU meter display style"),
        "auto_intro_enabled": ("false", "Enable Auto Intro overlay"),
        "auto_intro_sweeper_category": ("Jingle", "Sweeper category for Auto Intro"),
        "auto_intro_duck_volume": ("0.35", "Music ducking volume during Auto Intro"),
        "studio_controllers": (json.dumps(StudioControllerConfig().model_dump()), "Web MIDI and keyboard hotkey mappings"),
    }
    for key, (val, desc) in extra_defaults.items():
        await _set_setting(db, key, val, desc, station_id=station_id)

    # 2. Reset DSP FX chain
    fresh_dsp = DSPChain()
    dsp_chain = get_dsp_chain(station_id)
    dsp_chain.from_dict(fresh_dsp.to_dict())
    dsp_chain.enabled = True
    dsp_res = await db.execute(select(DSPConfigDB).where(DSPConfigDB.station_id == station_id).limit(1))
    dsp_row = dsp_res.scalar_one_or_none()
    if dsp_row:
        dsp_row.config_json = json.dumps(fresh_dsp.to_dict())

    # 3. Reset Time & Temperature Announcer
    tt_res = await db.execute(select(TimeTempConfig).where(TimeTempConfig.station_id == station_id).limit(1))
    tt_row = tt_res.scalar_one_or_none()
    if tt_row:
        tt_row.units = "metric"
        tt_row.lang = "es"
        tt_row.enabled = True
        tt_row.template = "It is %H%:%M% and the temperature is %T% degrees"
        tt_row.tts_speed = 1.0
        tt_row.tts_noise_scale = 0.667
        tt_row.tts_noise_w = 0.8
        tt_row.tts_length_scale = 1.0
        tt_row.bed_filepath = None
        tt_row.bed_volume = 0.3
        tt_row.ducking_level = 0.2
        tt_row.fade_duration_ms = 200

    await db.commit()

    # 4. Reset Redis Auto-DJ & Archive encoding keys
    try:
        redis = get_redis()
        if redis:
            from app.services.redis_queue import (
                autodj_clock_key,
                autodj_sep_key,
                archive_redis_key,
            )
            await redis.set(autodj_enabled_key(station_id), "0")
            await redis.set(autodj_min_queue_key(station_id), "3")
            await redis.set(autodj_clock_key(station_id), "A,B,A,C")
            await redis.set(autodj_sep_key(station_id, "artist_sep_min"), "30")
            await redis.set(autodj_sep_key(station_id, "title_sep_min"), "120")
            await redis.set(autodj_sep_key(station_id, "genre_sep_min"), "15")
            await redis.set(autodj_sep_key(station_id, "bpm_sep_min"), "0")
            await redis.set(autodj_sep_key(station_id, "bpm_tolerance"), "10.0")
            await redis.set(archive_redis_key(station_id, "enabled"), "true")
            await redis.set(archive_redis_key(station_id, "format"), "mp3")
            await redis.set(archive_redis_key(station_id, "bitrate"), "128000")
    except Exception as exc:
        logger.warning("Could not reset Redis keys during reset-all: %s", exc)

    # 5. Sync RadioEngine runtime
    engine = get_engine(station_id)
    engine.set_crossfade_settings(
        fade_in_ms=3000,
        fade_out_ms=3000,
        mix_point_ms=2500,
        trigger_mix_at_db=-14.0,
        start_fade_out_on_mix=True,
        enabled=True,
    )
    engine.update_mic_settings({
        "enabled": True,
        "ducking_level": 0.2,
        "mic_amplifier": 1.0,
        "push_to_talk": False,
        "bed_enabled": False,
        "bed_filename": None,
        "bed_volume": 0.25,
        "bed_fade_out_ms": 500,
    })
    engine.set_silence_settings({
        "enabled": False,
        "length_sec": 120,
        "threshold_db": -70.0,
        "action": "play_next_track",
    })

    return {"status": "ok", "station_id": station_id}


# ─── Global Studio Modules Switchboard ───────────────────────────────────

MODULE_IDS = (
    "auto_dj",
    "crossfade",
    "microphone",
    "silence_detector",
    "fx_dsp",
    "waveform",
    "stream_recordings",
    "studio_controllers",
    "time_temp",
)


class ModuleToggleBody(BaseModel):
    enabled: bool


async def _read_modules_state(db: AsyncSession, station_id: int) -> Dict[str, bool]:
    """Read current ON/OFF state of all 9 studio modules from PostgreSQL & Redis."""
    import json
    from app.models.models import TimeTempConfig
    from app.engine.dsp_processor import get_dsp_chain
    from app.redis_client import get_redis
    from app.services.redis_queue import autodj_enabled_key

    keys = [
        "auto_dj_enabled",
        "crossfade_enabled",
        "mic_enabled",
        "silence_enabled",
        "dsp_enabled",
        "ui_waveform_enabled",
        "archive_enabled",
        "studio_controllers",
    ]
    stored = await _get_settings_batch(db, keys, station_id=station_id)

    # 1. Auto-DJ (Redis primary, PG mirror fallback)
    auto_dj_on = stored.get("auto_dj_enabled", "false").lower() in ("true", "1")
    try:
        redis = get_redis()
        if redis:
            r_val = await redis.get(autodj_enabled_key(station_id))
            if r_val is not None:
                if isinstance(r_val, (bytes, bytearray)):
                    r_val = r_val.decode()
                auto_dj_on = str(r_val) in ("1", "true", "True")
    except Exception:
        pass

    # 2. Crossfade
    crossfade_on = stored.get("crossfade_enabled", "true").lower() == "true"

    # 3. Microphone
    mic_on = stored.get("mic_enabled", "true").lower() == "true"

    # 4. Silence Detector
    silence_on = stored.get("silence_enabled", "false").lower() == "true"

    # 5. FX - DSP
    chain = get_dsp_chain(station_id)
    dsp_on = stored.get("dsp_enabled", "true" if chain.enabled else "false").lower() == "true"

    # 6. Waveform Display
    waveform_on = stored.get("ui_waveform_enabled", "true").lower() == "true"

    # 7. Stream Recordings
    archive_on = stored.get("archive_enabled", "true").lower() == "true"

    # 8. Studio Controllers (active if either hotkeys or midi is enabled)
    ctrl_on = True
    raw_ctrl = stored.get("studio_controllers")
    if raw_ctrl:
        try:
            ctrl_data = json.loads(raw_ctrl)
            ctrl_on = bool(ctrl_data.get("hotkeys_enabled", True) or ctrl_data.get("midi_enabled", False))
        except json.JSONDecodeError:
            pass

    # 9. Time & Temperature Announcer
    tt_res = await db.execute(select(TimeTempConfig).where(TimeTempConfig.station_id == station_id).limit(1))
    tt_row = tt_res.scalar_one_or_none()
    time_temp_on = bool(tt_row.enabled) if tt_row else True

    return {
        "auto_dj": auto_dj_on,
        "crossfade": crossfade_on,
        "microphone": mic_on,
        "silence_detector": silence_on,
        "fx_dsp": dsp_on,
        "waveform": waveform_on,
        "stream_recordings": archive_on,
        "studio_controllers": ctrl_on,
        "time_temp": time_temp_on,
    }


async def _apply_module_toggle(
    db: AsyncSession,
    station_id: int,
    module_id: str,
    enabled: bool,
) -> None:
    """Apply and persist ON/OFF state for a single studio module."""
    import json
    from app.models.models import TimeTempConfig
    from app.engine.dsp_processor import get_dsp_chain
    from app.redis_client import get_redis
    from app.services.redis_queue import autodj_enabled_key, archive_redis_key
    from app.services.stream_archiver import get_archiver

    str_val = "true" if enabled else "false"
    engine = get_engine(station_id)

    if module_id == "auto_dj":
        await _set_setting(db, "auto_dj_enabled", str_val, "Auto-DJ enabled", station_id=station_id)
        try:
            redis = get_redis()
            if redis:
                await redis.set(autodj_enabled_key(station_id), "1" if enabled else "0")
        except Exception:
            pass
    elif module_id == "crossfade":
        await _set_setting(db, "crossfade_enabled", str_val, "Enable crossfade engine", station_id=station_id)
        cf = await get_crossfade_settings(db, station_id=station_id)
        engine.set_crossfade_settings(
            fade_in_ms=cf.fade_in_ms,
            fade_out_ms=cf.fade_out_ms,
            mix_point_ms=cf.mix_point_ms,
            trigger_mix_at_db=cf.trigger_mix_at_db,
            start_fade_out_on_mix=cf.start_fade_out_on_mix,
            enabled=enabled,
        )
    elif module_id == "microphone":
        await _set_setting(db, "mic_enabled", str_val, "Enable microphone module", station_id=station_id)
        engine.update_mic_settings({"enabled": enabled})
    elif module_id == "silence_detector":
        await _set_setting(db, "silence_enabled", str_val, "Enable silence detection", station_id=station_id)
        engine.set_silence_settings({"enabled": enabled})
    elif module_id == "fx_dsp":
        await _set_setting(db, "dsp_enabled", str_val, "Enable master DSP chain", station_id=station_id)
        chain = get_dsp_chain(station_id)
        chain.enabled = enabled
    elif module_id == "waveform":
        await _set_setting(db, "ui_waveform_enabled", str_val, "Enable waveform display", station_id=station_id)
    elif module_id == "stream_recordings":
        await _set_setting(db, "archive_enabled", str_val, "Enable stream recording", station_id=station_id)
        try:
            redis = get_redis()
            if redis:
                await redis.set(archive_redis_key(station_id, "enabled"), str_val)
        except Exception:
            pass
        archiver = get_archiver()
        if enabled and not archiver._running:
            archiver.start(engine)
        elif not enabled and archiver._running:
            await archiver.stop()
    elif module_id == "studio_controllers":
        raw = await _get_setting(db, "studio_controllers", station_id=station_id)
        try:
            cfg = json.loads(raw) if raw else StudioControllerConfig().model_dump()
        except json.JSONDecodeError:
            cfg = StudioControllerConfig().model_dump()
        cfg["hotkeys_enabled"] = enabled
        cfg["midi_enabled"] = enabled
        await _set_setting(
            db,
            "studio_controllers",
            json.dumps(cfg),
            "Web MIDI and keyboard hotkey mappings",
            station_id=station_id,
        )
    elif module_id == "time_temp":
        tt_res = await db.execute(select(TimeTempConfig).where(TimeTempConfig.station_id == station_id).limit(1))
        tt_row = tt_res.scalar_one_or_none()
        if tt_row:
            tt_row.enabled = enabled
        else:
            db.add(TimeTempConfig(station_id=station_id, enabled=enabled))


@router.get("/modules")
async def get_modules_status(
    station_id: int = Depends(get_current_station_id),
    db: AsyncSession = Depends(get_session),
):
    """Get ON/OFF status for all 9 studio modules."""
    modules = await _read_modules_state(db, station_id)
    return {"station_id": station_id, "modules": modules}


@router.put("/modules/{module_id}", dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def toggle_single_module(
    module_id: str,
    body: ModuleToggleBody,
    station_id: int = Depends(get_current_station_id),
    db: AsyncSession = Depends(get_session),
):
    """Enable or disable a single studio module in real time."""
    if module_id not in MODULE_IDS:
        raise HTTPException(status_code=404, detail=f"Unknown module: {module_id}")
    await _apply_module_toggle(db, station_id, module_id, body.enabled)
    await db.commit()
    modules = await _read_modules_state(db, station_id)
    return {"status": "ok", "module": module_id, "enabled": body.enabled, "modules": modules}


@router.post("/modules/toggle-all", dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def toggle_all_modules(
    body: ModuleToggleBody,
    station_id: int = Depends(get_current_station_id),
    db: AsyncSession = Depends(get_session),
):
    """Enable or disable all 9 studio modules globally."""
    for mod_id in MODULE_IDS:
        await _apply_module_toggle(db, station_id, mod_id, body.enabled)
    await db.commit()
    modules = await _read_modules_state(db, station_id)
    return {"status": "ok", "enabled": body.enabled, "modules": modules}


class GenericSettingUpdate(BaseModel):
    """Update a single setting by key."""
    value: str


@router.get("/{key}")
async def get_setting(key: str, db: AsyncSession = Depends(get_session)):
    """Get a single setting by key."""
    val = await _get_setting(db, key)
    if val is None:
        raise HTTPException(status_code=404, detail=f"Setting '{key}' not found")
    return {"key": key, "value": val}


@router.put("/{key}", dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def update_setting(
    key: str,
    update: GenericSettingUpdate,
    db: AsyncSession = Depends(get_session),
):
    """Update a single setting by key (upsert)."""
    await _set_setting(db, key, update.value)
    await db.commit()
    return {"key": key, "value": update.value}


@router.put("/file-types/{file_type_id}", response_model=dict, dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def update_file_type(
    file_type_id: str,
    update: FileTypeUpdate,
    db: AsyncSession = Depends(get_session),
):
    """Update a file type's crossfade overrides."""
    result = await db.execute(select(FileType).where(FileType.id == file_type_id))
    ft = result.scalar_one_or_none()
    if not ft:
        raise HTTPException(status_code=404, detail="File type not found")
    
    update_data = update.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(ft, key, value)
    
    await db.commit()
    await db.refresh(ft)
    
    return {
        "id": ft.id,
        "name": ft.name,
        "identifier": ft.identifier,
        "color_hex": ft.color_hex,
        "amp_db": ft.amp_db,
        "fade_in_ms": ft.fade_in_ms,
        "fade_out_ms": ft.fade_out_ms,
        "mix_point_ms": ft.mix_point_ms,
        "override_previous_mix": ft.override_previous_mix,
        "treat_as_music": ft.treat_as_music,
        "treat_as_voice": ft.treat_as_voice,
    }
