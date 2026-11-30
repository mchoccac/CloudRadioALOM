"""
Archive API Router - List and download stream archive recordings.

Endpoints:
    GET /api/archive/files       - List all archive files
    GET /api/archive/download/{filename} - Download an archive file
    POST /api/archive/toggle     - Start/stop the stream archiver
"""

import os
import re
import logging
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel

from app.config import settings
from app.database import get_session
from app.models.models import AppSetting
from app.services.stream_archiver import get_archiver, FORMAT_CONFIG
from app.engine.radio_engine import get_engine
from app.redis_client import get_redis
from app.auth.deps import get_current_user, get_current_station_id, require_permission, PERM_EDIT_SETTINGS

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/archive",
    tags=["archive"],
    dependencies=[Depends(get_current_user)],
)


class ArchiveToggleRequest(BaseModel):
    enabled: bool


@router.get("/cloud-status")
async def get_cloud_backup_status():
    """Check whether S3/MinIO cloud backup is configured."""
    from app.services.cloud_backup import get_s3_config, is_s3_configured
    cfg = get_s3_config()
    return {
        "configured": is_s3_configured(),
        "endpoint": cfg["endpoint"] if cfg["endpoint"] else None,
        "bucket": cfg["bucket"] if cfg["bucket"] else None,
    }


@router.post("/cloud-sync", dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def trigger_cloud_backup_sync():
    """Sync local archive recordings to configured S3/MinIO bucket."""
    from app.services.cloud_backup import sync_archive_to_s3
    return await sync_archive_to_s3()


# ─── Helpers: read settings from DB/Redis ────────────────────────────────


async def _get_archive_enabled(db: AsyncSession, station_id: int = 1) -> bool:
    """Get archive enabled from DB, fallback to True."""
    result = await db.execute(
        select(AppSetting).where(
            AppSetting.station_id == station_id, AppSetting.key == "archive_enabled"
        )
    )
    setting = result.scalar_one_or_none()
    if setting and setting.value:
        return setting.value.lower() == "true"
    return True


async def _get_retention_days(db: AsyncSession, station_id: int = 1) -> int:
    """Get archive retention days from DB, fallback to 30."""
    result = await db.execute(
        select(AppSetting).where(
            AppSetting.station_id == station_id, AppSetting.key == "archive_retention_days"
        )
    )
    setting = result.scalar_one_or_none()
    if setting and setting.value:
        try:
            return int(setting.value)
        except ValueError:
            pass
    return 30


async def _get_archive_format(station_id: int = 1) -> str:
    """Get archive format from Redis, fallback to 'mp3'."""
    from app.services.redis_queue import archive_redis_key
    fmt = "mp3"
    try:
        redis = get_redis()
        if redis:
            val = await redis.get(archive_redis_key(station_id, "format"))
            if val:
                if isinstance(val, (bytes, bytearray)):
                    fmt = val.decode()
                else:
                    fmt = str(val)
    except Exception:
        pass
    return fmt


async def _get_archive_bitrate(station_id: int = 1) -> int:
    """Get archive bitrate from Redis, fallback to 128000."""
    from app.services.redis_queue import archive_redis_key
    bitrate = 128000
    try:
        redis = get_redis()
        if redis:
            val = await redis.get(archive_redis_key(station_id, "bitrate"))
            if val:
                bitrate = int(val)
    except Exception:
        pass
    return bitrate


async def _set_archive_enabled(db: AsyncSession, enabled: bool, station_id: int = 1):
    """Persist archive_enabled to DB and Redis."""
    from app.services.redis_queue import archive_redis_key
    str_val = "true" if enabled else "false"
    # Upsert DB
    result = await db.execute(
        select(AppSetting).where(
            AppSetting.station_id == station_id, AppSetting.key == "archive_enabled"
        )
    )
    setting = result.scalar_one_or_none()
    if setting:
        setting.value = str_val
    else:
        setting = AppSetting(
            station_id=station_id,
            key="archive_enabled",
            value=str_val,
            description="Enable stream recording",
        )
        db.add(setting)
    await db.commit()
    # Update Redis
    try:
        redis = get_redis()
        if redis:
            await redis.set(archive_redis_key(station_id, "enabled"), str_val)
    except Exception:
        pass


def _build_archive_pattern(fmt: str) -> str:
    """Build regex pattern for archive filenames with the given format."""
    ext = FORMAT_CONFIG.get(fmt, FORMAT_CONFIG["mp3"])[2]
    ext_escaped = ext.replace(".", r"\.")
    return rf"radio_archive_\d{{4}}-\d{{2}}-\d{{2}}_\d{{2}}-\d{{2}}-\d{{2}}{ext_escaped}"


# ─── Endpoints ───────────────────────────────────────────────────────────


@router.get("/files")
async def list_archive_files(
    station_id: int = Depends(get_current_station_id),
    db: AsyncSession = Depends(get_session),
):
    """List all archive recording files."""
    retention_days = await _get_retention_days(db, station_id=station_id)
    archive_fmt = await _get_archive_format(station_id=station_id)
    archive_bitrate = await _get_archive_bitrate(station_id=station_id)
    archive_enabled = await _get_archive_enabled(db, station_id=station_id)
    archive_dir = Path(settings.archive_dir)
    if not archive_dir.exists():
        return {
            "files": [],
            "total": 0,
            "total_size_mb": "0.00",
            "retention_days": retention_days,
            "archive_enabled": archive_enabled,
            "archive_format": archive_fmt,
            "archive_bitrate": archive_bitrate,
        }

    # Build pattern that matches any known format extension
    # Matches: radio_archive_2026-07-02_15-32-17_a1b2c3d4.mp3
    all_exts = "|".join(
        re.escape(cfg[2]) for cfg in FORMAT_CONFIG.values()
    )
    pattern = rf"radio_archive_\d{{4}}-\d{{2}}-\d{{2}}_\d{{2}}-\d{{2}}-\d{{2}}_[a-f0-9]{{8}}(?:{all_exts})"

    files = []
    total_size = 0

    for f in sorted(archive_dir.iterdir(), key=lambda x: x.name, reverse=True):
        if f.is_file() and re.match(pattern, f.name):
            size = f.stat().st_size
            if size == 0:
                continue  # Skip corrupt 0-byte files
            total_size += size
            # Parse date from filename: radio_archive_2026-07-02_11-00-00.mp3
            parts = f.stem.split("_")
            date_part = parts[2] if len(parts) > 2 else ""
            time_part = parts[3].replace("-", ":") if len(parts) > 3 else ""
            files.append({
                "filename": f.name,
                "date": date_part,
                "time": time_part,
                "size_bytes": size,
                "size_mb": f"{size / (1024*1024):.2f}",
                "url": f"/api/archive/download/{f.name}",
            })

    return {
        "files": files,
        "total": len(files),
        "total_size_mb": f"{total_size / (1024*1024):.2f}",
        "retention_days": retention_days,
        "archive_enabled": archive_enabled,
        "archive_format": archive_fmt,
        "archive_bitrate": archive_bitrate,
    }


@router.get("/download/{filename:path}")
async def download_archive_file(filename: str):
    """Download an archive recording file."""
    base_dir = Path(settings.archive_dir).resolve()
    target_path = (base_dir / filename).resolve()
    if not target_path.is_relative_to(base_dir) or target_path == base_dir:
        raise HTTPException(status_code=400, detail="Invalid filename")
    if not target_path.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(str(target_path), filename=target_path.name, media_type="audio/mpeg")


@router.post("/toggle", dependencies=[Depends(require_permission(PERM_EDIT_SETTINGS))])
async def toggle_archive(
    request: ArchiveToggleRequest,
    station_id: int = Depends(get_current_station_id),
    db: AsyncSession = Depends(get_session),
):
    """Start or stop the stream archiver."""
    archiver = get_archiver()
    engine = get_engine(station_id)

    if request.enabled:
        if archiver._running:
            return {"enabled": True, "message": "Archive already running"}
        archiver.start(engine)
        await _set_archive_enabled(db, True, station_id=station_id)
        logger.info("Stream archive toggled ON via API")
        return {"enabled": True, "message": "Archive started"}
    else:
        if not archiver._running:
            return {"enabled": False, "message": "Archive already stopped"}
        await archiver.stop()
        await _set_archive_enabled(db, False, station_id=station_id)
        logger.info("Stream archive toggled OFF via API")
        return {"enabled": False, "message": "Archive stopped"}
