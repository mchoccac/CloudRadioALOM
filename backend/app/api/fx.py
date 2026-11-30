"""
FX Settings API - DSP effects configuration endpoints.

Provides endpoints to get/set the DSP chain configuration,
including individual effect parameters.
"""

import json
import logging
from datetime import datetime
from typing import List, Dict, Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.engine.dsp_processor import get_dsp_chain
from app.auth.deps import get_current_station_id, require_permission, PERM_EDIT_DSP

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/settings/fx",
    tags=["fx"],
    dependencies=[Depends(require_permission(PERM_EDIT_DSP))],
)


async def _persist_dsp_enabled(session: AsyncSession, station_id: int, enabled: bool) -> None:
    from app.models.models import AppSetting
    from sqlalchemy import select
    str_val = "true" if enabled else "false"
    res = await session.execute(
        select(AppSetting).where(AppSetting.station_id == station_id, AppSetting.key == "dsp_enabled")
    )
    row = res.scalar_one_or_none()
    if row:
        row.value = str_val
    else:
        session.add(AppSetting(station_id=station_id, key="dsp_enabled", value=str_val, description="Enable master DSP chain"))
    await session.commit()


async def _load_dsp_enabled(session: AsyncSession, station_id: int, chain) -> bool:
    from app.models.models import AppSetting
    from sqlalchemy import select
    res = await session.execute(
        select(AppSetting).where(AppSetting.station_id == station_id, AppSetting.key == "dsp_enabled")
    )
    row = res.scalar_one_or_none()
    if row and row.value is not None:
        chain.enabled = str(row.value).lower() in ("true", "1", "yes")
    return bool(chain.enabled)


@router.get("")
async def get_fx_settings(
    station_id: int = Depends(get_current_station_id),
    session: AsyncSession = Depends(get_session),
):
    """Get the current DSP chain configuration."""
    try:
        chain = get_dsp_chain(station_id)
        dsp_enabled = await _load_dsp_enabled(session, station_id, chain)
        effects = chain.to_dict()

        return {
            "dsp_enabled": dsp_enabled,
            "effects": effects,
            "output_vu": -120.0,  # Will be updated in real-time by the engine
        }
    except Exception as e:
        logger.error(f"Error getting FX settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


async def _persist_dsp_chain(session: AsyncSession, chain, station_id: int = 1) -> None:
    from app.models.models import DSPConfigDB
    from sqlalchemy import select
    config_data = chain.to_dict()
    result = await session.execute(
        select(DSPConfigDB).where(DSPConfigDB.station_id == station_id).limit(1)
    )
    db_config = result.scalar_one_or_none()
    if db_config:
        db_config.config_json = json.dumps(config_data)
        db_config.updated_at = datetime.utcnow()
    else:
        session.add(DSPConfigDB(station_id=station_id, config_json=json.dumps(config_data)))
    await session.commit()


@router.put("")
async def update_fx_settings(
    config: Dict[str, Any],
    station_id: int = Depends(get_current_station_id),
    session: AsyncSession = Depends(get_session),
):
    """Update the DSP chain configuration."""
    try:
        chain = get_dsp_chain(station_id)

        if "dsp_enabled" in config:
            chain.enabled = bool(config["dsp_enabled"])
            await _persist_dsp_enabled(session, station_id, chain.enabled)

        if "effects" in config:
            chain.from_dict(config["effects"])
            await _persist_dsp_chain(session, chain, station_id)
            logger.info("FX settings updated and persisted [station=%s]", station_id)

        return {"status": "ok", "dsp_enabled": chain.enabled, "effects": chain.to_dict()}
    except Exception as e:
        logger.error(f"Error updating FX settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/toggle")
async def toggle_fx_master(
    body: Dict[str, Any],
    station_id: int = Depends(get_current_station_id),
    session: AsyncSession = Depends(get_session),
):
    """Toggle global DSP master bypass ON/OFF."""
    chain = get_dsp_chain(station_id)
    enabled = bool(body.get("enabled", not chain.enabled))
    chain.enabled = enabled
    await _persist_dsp_enabled(session, station_id, enabled)
    logger.info("DSP Master [station=%s] set to %s", station_id, "ON" if enabled else "OFF")
    return {"status": "ok", "dsp_enabled": enabled}


@router.put("/effect/{index}")
async def update_effect(
    index: int,
    config: Dict[str, Any],
    station_id: int = Depends(get_current_station_id),
    session: AsyncSession = Depends(get_session),
):
    """Update a specific effect by index."""
    try:
        chain = get_dsp_chain(station_id)
        effect = chain.get_effect(index)

        if effect is None:
            raise HTTPException(status_code=404, detail=f"Effect at index {index} not found")

        if "enabled" in config:
            chain.set_effect_enabled(index, config["enabled"])

        if "params" in config:
            effect.set_params(config["params"])

        await _persist_dsp_chain(session, chain, station_id)
        logger.info(f"FX effect {index} ({effect.name}) updated and persisted")
        return {"status": "ok", "effect": chain.to_dict()[index]}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating effect {index}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/effect/{index}/move")
async def move_effect(
    index: int,
    body: Dict[str, int],
    station_id: int = Depends(get_current_station_id),
    session: AsyncSession = Depends(get_session),
):
    """Move an effect to a new position."""
    try:
        to_index = body.get("to_index")
        if to_index is None:
            raise HTTPException(status_code=400, detail="to_index is required")

        chain = get_dsp_chain(station_id)
        if not chain.move_effect(index, to_index):
            raise HTTPException(status_code=400, detail="Invalid move indices")

        await _persist_dsp_chain(session, chain, station_id)
        logger.info(f"FX effect moved from {index} to {to_index} and persisted")
        return {"status": "ok", "effects": chain.to_dict()}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error moving effect: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/effect/{index}/reset")
async def reset_effect(
    index: int,
    station_id: int = Depends(get_current_station_id),
    session: AsyncSession = Depends(get_session),
):
    """Reset a single effect to its default parameters."""
    try:
        chain = get_dsp_chain(station_id)
        effect = chain.get_effect(index)

        if effect is None:
            raise HTTPException(status_code=404, detail=f"Effect at index {index} not found")

        # Re-create the effect to get defaults
        effect_classes = {
            "gain": __import__("app.engine.dsp_processor", fromlist=["GainEffect"]).GainEffect,
            "graphic_eq": __import__("app.engine.dsp_processor", fromlist=["GraphicEqualizerEffect"]).GraphicEqualizerEffect,
            "compressor": __import__("app.engine.dsp_processor", fromlist=["CompressorEffect"]).CompressorEffect,
            "multiband_compressor": __import__("app.engine.dsp_processor", fromlist=["MultibandCompressorEffect"]).MultibandCompressorEffect,
            "autoamp": __import__("app.engine.dsp_processor", fromlist=["AutoAmpEffect"]).AutoAmpEffect,
            "gap_killer": __import__("app.engine.dsp_processor", fromlist=["GapKillerEffect"]).GapKillerEffect,
        }

        cls = effect_classes.get(effect.name)
        if cls is None:
            raise HTTPException(status_code=400, detail=f"Unknown effect type: {effect.name}")

        default_effect = cls()
        effect._params = dict(default_effect._params)
        effect.reset()

        await _persist_dsp_chain(session, chain, station_id)

        logger.info(f"FX effect {index} ({effect.name}) reset to defaults and persisted to DB")
        return {"status": "ok", "effect": chain.to_dict()[index]}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error resetting effect {index}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/reset")
async def reset_fx(
    station_id: int = Depends(get_current_station_id),
    session: AsyncSession = Depends(get_session),
):
    """Reset all effects to default configuration."""
    try:
        chain = get_dsp_chain(station_id)
        chain._init_default_chain()
        chain.enabled = True

        await _persist_dsp_chain(session, chain, station_id)
        await _persist_dsp_enabled(session, station_id, True)
        logger.info("FX settings reset to defaults and persisted to DB")
        return {"status": "ok", "dsp_enabled": True, "effects": chain.to_dict()}
    except Exception as e:
        logger.error(f"Error resetting FX: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/presets")
async def list_broadcast_presets():
    """List available FM broadcast multiband presets."""
    from app.engine.dsp_processor import BROADCAST_PRESETS
    return {
        "presets": [
            {"name": name, "description": cfg["description"]}
            for name, cfg in BROADCAST_PRESETS.items()
        ]
    }


@router.post("/preset")
async def apply_broadcast_preset(
    body: Dict[str, str],
    station_id: int = Depends(get_current_station_id),
    session: AsyncSession = Depends(get_session),
):
    """Apply a named FM broadcast preset and persist to DB."""
    preset_name = body.get("preset", "").strip()
    if not preset_name:
        raise HTTPException(status_code=400, detail="preset is required")

    chain = get_dsp_chain(station_id)
    if not chain.apply_preset(preset_name):
        raise HTTPException(status_code=404, detail=f"Unknown preset: {preset_name}")

    await _persist_dsp_chain(session, chain, station_id)

    logger.info(f"Applied broadcast preset: {preset_name}")
    return {"status": "ok", "preset": preset_name, "effects": chain.to_dict()}
