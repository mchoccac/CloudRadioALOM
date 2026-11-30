"""
Multi-Station CRUD & Lifecycle Management API (/api/stations/*).
"""

import re
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import get_optional_user, require_permission, PERM_EDIT_SETTINGS
from app.database import get_session, seed_station_settings
from app.engine.engine_registry import get_engine_registry
from app.engine.radio_engine import get_engine
from app.models.models import StationDB, User, UserStationDB
from app.services.hls_streamer import get_hls_streamer

router = APIRouter(prefix="/api/stations", tags=["stations"])

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}[a-z0-9]?$")


class StationCreate(BaseModel):
    slug: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=1, max_length=128)
    description: str = ""
    genre: str = "Various"
    logo_url: str = ""
    icecast_mount: Optional[str] = None
    hls_enabled: bool = False
    is_active: bool = True


class StationUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=128)
    description: Optional[str] = None
    genre: Optional[str] = None
    logo_url: Optional[str] = None
    icecast_mount: Optional[str] = None
    hls_enabled: Optional[bool] = None
    is_active: Optional[bool] = None


class StationUsersAssign(BaseModel):
    user_ids: List[int]
    role: str = "operator"


def _serialize_station(st: StationDB) -> dict:
    engine = get_engine(st.id)
    status_data = engine.get_status()
    current_title = status_data.track_name or f"{status_data.artist} - {status_data.title}".strip(" -")
    return {
        "id": st.id,
        "slug": st.slug,
        "name": st.name,
        "description": st.description,
        "genre": st.genre,
        "logo_url": st.logo_url,
        "icecast_mount": st.icecast_mount,
        "hls_enabled": st.hls_enabled,
        "is_active": st.is_active,
        "created_at": st.created_at.isoformat() if st.created_at else None,
        "runtime": {
            "state": status_data.state.value if hasattr(status_data.state, "value") else str(status_data.state),
            "is_playing": str(status_data.state) == "playing" or getattr(status_data.state, "value", "") == "playing",
            "current_track": current_title,
            "hls_active": get_hls_streamer(st.id).is_active(),
            "running": get_engine_registry().is_station_running(st.id),
        },
    }


@router.get("")
async def list_stations(
    user: Optional[User] = Depends(get_optional_user),
    session: AsyncSession = Depends(get_session),
):
    """List stations accessible to the current user."""
    res = await session.execute(select(StationDB).order_by(StationDB.id.asc()))
    stations = res.scalars().all()

    if user is not None and not (user.is_admin or user.full_access):
        asgn_res = await session.execute(
            select(UserStationDB.station_id).where(UserStationDB.user_id == user.id)
        )
        assigned_ids = {r[0] for r in asgn_res.fetchall()}
        if assigned_ids:
            stations = [s for s in stations if s.id in assigned_ids]
        else:
            stations = [s for s in stations if s.id == 1]

    return [_serialize_station(s) for s in stations]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_station(
    payload: StationCreate,
    user: User = Depends(require_permission(PERM_EDIT_SETTINGS)),
    session: AsyncSession = Depends(get_session),
):
    """Create a new station, seed its default settings, and optionally start its runtime."""
    slug = payload.slug.strip().lower()
    if not SLUG_RE.match(slug):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Slug must contain only lowercase letters, numbers, and hyphens",
        )

    existing = await session.execute(select(StationDB).where(StationDB.slug == slug))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Station slug '{slug}' already exists",
        )

    mount = payload.icecast_mount or f"/{slug}"
    if not mount.startswith("/"):
        mount = f"/{mount}"

    station = StationDB(
        slug=slug,
        name=payload.name.strip(),
        description=payload.description,
        genre=payload.genre,
        logo_url=payload.logo_url,
        icecast_mount=mount,
        hls_enabled=payload.hls_enabled,
        is_active=payload.is_active,
    )
    session.add(station)
    await session.flush()

    await seed_station_settings(session, station.id)
    await session.commit()
    await session.refresh(station)

    if station.is_active:
        await get_engine_registry().start_station(station.id, slug=station.slug)
    if station.hls_enabled:
        get_hls_streamer(station.id).update_settings({"hls_enabled": True})

    return _serialize_station(station)


@router.get("/{station_id}")
async def get_station(
    station_id: int,
    session: AsyncSession = Depends(get_session),
):
    station = await session.get(StationDB, station_id)
    if not station:
        raise HTTPException(status_code=404, detail="Station not found")
    return _serialize_station(station)


@router.put("/{station_id}")
async def update_station(
    station_id: int,
    payload: StationUpdate,
    user: User = Depends(require_permission(PERM_EDIT_SETTINGS)),
    session: AsyncSession = Depends(get_session),
):
    station = await session.get(StationDB, station_id)
    if not station:
        raise HTTPException(status_code=404, detail="Station not found")

    if payload.name is not None:
        station.name = payload.name.strip()
    if payload.description is not None:
        station.description = payload.description
    if payload.genre is not None:
        station.genre = payload.genre
    if payload.logo_url is not None:
        station.logo_url = payload.logo_url
    if payload.icecast_mount is not None:
        m = payload.icecast_mount.strip()
        station.icecast_mount = m if m.startswith("/") else f"/{m}"
    if payload.hls_enabled is not None:
        station.hls_enabled = payload.hls_enabled
        get_hls_streamer(station.id).update_settings({"hls_enabled": payload.hls_enabled})
    if payload.is_active is not None:
        station.is_active = payload.is_active

    await session.commit()
    await session.refresh(station)
    return _serialize_station(station)


@router.delete("/{station_id}")
async def delete_station(
    station_id: int,
    user: User = Depends(require_permission(PERM_EDIT_SETTINGS)),
    session: AsyncSession = Depends(get_session),
):
    if station_id == 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot delete the default station (id=1)",
        )
    station = await session.get(StationDB, station_id)
    if not station:
        raise HTTPException(status_code=404, detail="Station not found")

    await get_engine_registry().stop_station(station_id)
    await session.delete(station)
    await session.commit()
    return {"status": "deleted", "id": station_id}


@router.post("/{station_id}/start")
async def start_station(
    station_id: int,
    user: User = Depends(require_permission(PERM_EDIT_SETTINGS)),
    session: AsyncSession = Depends(get_session),
):
    station = await session.get(StationDB, station_id)
    if not station:
        raise HTTPException(status_code=404, detail="Station not found")
    station.is_active = True
    await session.commit()
    await get_engine_registry().start_station(station.id, slug=station.slug)
    return _serialize_station(station)


@router.post("/{station_id}/stop")
async def stop_station(
    station_id: int,
    user: User = Depends(require_permission(PERM_EDIT_SETTINGS)),
    session: AsyncSession = Depends(get_session),
):
    station = await session.get(StationDB, station_id)
    if not station:
        raise HTTPException(status_code=404, detail="Station not found")
    await get_engine_registry().stop_station(station.id)
    station.is_active = False
    await session.commit()
    return _serialize_station(station)


@router.put("/{station_id}/users")
async def assign_station_users(
    station_id: int,
    payload: StationUsersAssign,
    user: User = Depends(require_permission(PERM_EDIT_SETTINGS)),
    session: AsyncSession = Depends(get_session),
):
    station = await session.get(StationDB, station_id)
    if not station:
        raise HTTPException(status_code=404, detail="Station not found")

    await session.execute(
        delete(UserStationDB).where(UserStationDB.station_id == station_id)
    )
    for uid in payload.user_ids:
        session.add(
            UserStationDB(user_id=uid, station_id=station_id, role=payload.role)
        )
    await session.commit()
    return {"status": "ok", "station_id": station_id, "user_ids": payload.user_ids}
