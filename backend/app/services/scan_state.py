"""
Persistent state and execution timestamps for background library scans.

Stores JSON state in AppSetting (station_id=1) so interrupted scans
(Full Library Scan, LUFS, BPM) can auto-resume after container restarts
and the UI can display when each scan last ran.
"""

import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy import select

from app.models.models import AppSetting

logger = logging.getLogger(__name__)

SCAN_LIBRARY_STATE_KEY = "scan_library_state"
SCAN_LUFS_STATE_KEY = "scan_lufs_state"
SCAN_BPM_STATE_KEY = "scan_bpm_state"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def get_scan_state(session_factory, key: str, station_id: int = 1) -> Dict[str, Any]:
    """Read persisted scan state dict from AppSetting."""
    if session_factory is None:
        return {}
    try:
        async with session_factory() as db:
            res = await db.execute(
                select(AppSetting).where(
                    AppSetting.station_id == station_id,
                    AppSetting.key == key,
                )
            )
            setting = res.scalar_one_or_none()
            if not setting or not setting.value:
                return {}
            data = json.loads(setting.value)
            return data if isinstance(data, dict) else {}
    except Exception as e:
        logger.warning(f"Failed to read scan state '{key}': {e}")
        return {}


async def _upsert_scan_state(
    session_factory, key: str, updater, station_id: int = 1
) -> Dict[str, Any]:
    """Atomically read-modify-write a JSON scan state entry in AppSetting."""
    if session_factory is None:
        return {}
    async with session_factory() as db:
        res = await db.execute(
            select(AppSetting).where(
                AppSetting.station_id == station_id,
                AppSetting.key == key,
            )
        )
        setting = res.scalar_one_or_none()
        current: Dict[str, Any] = {}
        if setting and setting.value:
            try:
                parsed = json.loads(setting.value)
                if isinstance(parsed, dict):
                    current = parsed
            except Exception:
                current = {}

        updated = updater(current)
        serialized = json.dumps(updated)
        if setting:
            setting.value = serialized
        else:
            db.add(
                AppSetting(
                    station_id=station_id,
                    key=key,
                    value=serialized,
                    description=f"Persistent state for {key}",
                )
            )
        await db.commit()
        return updated


async def mark_scan_started(
    session_factory,
    key: str,
    params: Optional[Dict[str, Any]] = None,
    *,
    preserve_started_at: bool = False,
    station_id: int = 1,
) -> Dict[str, Any]:
    """Mark a scan as active and record last_started_at (preserving last_completed_at)."""
    def _update(current: Dict[str, Any]) -> Dict[str, Any]:
        nxt = dict(current)
        if params:
            nxt.update(params)
        nxt["active"] = True
        if not (preserve_started_at and nxt.get("last_started_at")):
            nxt["last_started_at"] = _utc_now_iso()
        return nxt

    return await _upsert_scan_state(session_factory, key, _update, station_id=station_id)


async def mark_scan_stopped(
    session_factory, key: str, station_id: int = 1
) -> Dict[str, Any]:
    """Mark a scan as inactive without updating last_completed_at (e.g. on error)."""
    def _update(current: Dict[str, Any]) -> Dict[str, Any]:
        nxt = dict(current)
        nxt["active"] = False
        return nxt

    return await _upsert_scan_state(session_factory, key, _update, station_id=station_id)


async def mark_scan_completed(
    session_factory, key: str, station_id: int = 1
) -> Dict[str, Any]:
    """Mark a scan as inactive and record last_completed_at."""
    def _update(current: Dict[str, Any]) -> Dict[str, Any]:
        nxt = dict(current)
        nxt["active"] = False
        nxt["last_completed_at"] = _utc_now_iso()
        return nxt

    return await _upsert_scan_state(session_factory, key, _update, station_id=station_id)


async def mark_scan_stopped(
    session_factory, key: str, station_id: int = 1
) -> Dict[str, Any]:
    """Mark a scan as inactive without updating last_completed_at (e.g. on error)."""
    def _update(current: Dict[str, Any]) -> Dict[str, Any]:
        nxt = dict(current)
        nxt["active"] = False
        return nxt

    return await _upsert_scan_state(session_factory, key, _update, station_id=station_id)
