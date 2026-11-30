"""
FastAPI dependencies for authentication and authorization.

Provides:
- get_current_user: Extracts and validates JWT from request
- require_permission(permission): Factory that returns a dependency
  checking if the current user has the specified permission.
"""
import logging
from typing import Optional

from fastapi import Depends, HTTPException, Query, Request, status, WebSocket
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.auth.jwt import decode_token, get_token_from_headers
from app.database import get_session
from app.models.models import StationDB, User, UserStationDB

logger = logging.getLogger(__name__)

# FastAPI's HTTPBearer extracts the token from Authorization header
bearer_scheme = HTTPBearer(auto_error=False)


# ─── Permission strings ────────────────────────────────────────────────

# Settings
PERM_MANAGE_USERS = "manage_users"
PERM_EDIT_SETTINGS = "edit_settings"
PERM_EDIT_DSP = "edit_dsp"

# Content
PERM_MANAGE_LIBRARY = "manage_library"
PERM_MANAGE_PLAYLISTS = "manage_playlists"
PERM_MANAGE_CARTWALL = "manage_cartwall"
PERM_MANAGE_SCHEDULER = "manage_scheduler"

# Cabina (Playback & UI)
PERM_PLAYBACK_CONTROL = "playback_control"
PERM_EDIT_QUEUE = "edit_queue"
PERM_USE_MIC = "use_mic"
PERM_RUN_NOW_SCHEDULER = "run_now_scheduler"

# Map permission strings to User model attributes
PERMISSION_ATTR_MAP = {
    PERM_MANAGE_USERS: "manage_users",
    PERM_EDIT_SETTINGS: "edit_settings",
    PERM_EDIT_DSP: "edit_dsp",
    PERM_MANAGE_LIBRARY: "manage_library",
    PERM_MANAGE_PLAYLISTS: "manage_playlists",
    PERM_MANAGE_CARTWALL: "manage_cartwall",
    PERM_MANAGE_SCHEDULER: "manage_scheduler",
    PERM_PLAYBACK_CONTROL: "playback_control",
    PERM_EDIT_QUEUE: "edit_queue",
    PERM_USE_MIC: "use_mic",
    PERM_RUN_NOW_SCHEDULER: "run_now_scheduler",
}


# ─── Current User Extraction ───────────────────────────────────────────

async def _get_user_from_token(
    token: str,
    session: AsyncSession,
    expected_type: str = "access",
) -> Optional["User"]:
    """Decode JWT, verify token type, and load active User from DB."""
    payload = decode_token(token)
    if payload is None or payload.get("type") != expected_type:
        return None

    user_id = payload.get("sub")
    if user_id is None:
        return None

    try:
        user_id_int = int(user_id)
    except (ValueError, TypeError):
        return None

    result = await session.execute(select(User).where(User.id == user_id_int))
    return result.scalar_one_or_none()


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    session: AsyncSession = Depends(get_session),
) -> "User":
    """
    Extract and validate the current user from the JWT access token.

    Raises 401 if no token or invalid token, 403 if user is disabled.
    """
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = await _get_user_from_token(credentials.credentials, session, expected_type="access")
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is disabled",
        )

    return user


async def get_optional_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    session: AsyncSession = Depends(get_session),
) -> Optional["User"]:
    """
    Like get_current_user but returns None instead of raising 401
    when no token is provided or token is invalid.
    """
    if credentials is None:
        return None

    user = await _get_user_from_token(credentials.credentials, session, expected_type="access")
    if user is None or not user.is_active:
        return None
    return user


# ─── Permission Checker ────────────────────────────────────────────────

def require_permission(permission: str):
    """
    Factory that returns a FastAPI dependency.

    Usage:
        @router.post("/play")
        async def play(user: User = Depends(require_permission("playback_control"))):
            ...

    The dependency:
    1. Extracts the current user via get_current_user
    2. Checks if user has full_access OR the specific permission
    3. Raises 403 if neither is true
    """
    async def _check_permission(
        user: User = Depends(get_current_user),
    ) -> User:
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required",
            )

        # full_access bypasses all permission checks
        if user.full_access:
            return user

        attr_name = PERMISSION_ATTR_MAP.get(permission)
        if attr_name is None:
            logger.warning(f"Unknown permission: {permission}")
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Unknown permission: {permission}",
            )

        has_perm = getattr(user, attr_name, False)
        if not has_perm:
            logger.warning(
                f"User {user.username} (ID={user.id}) denied: missing {permission}"
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required permission: {permission}",
            )

        return user

    return _check_permission


# ─── WebSocket Token Validation ────────────────────────────────────────

async def validate_ws_token(token: Optional[str], session: AsyncSession) -> Optional["User"]:
    """
    Validate a JWT access token from a WebSocket query parameter.

    Used in websocket_endpoint to authenticate the connection.
    Returns the active User if valid, None otherwise.
    """
    if not token:
        return None

    user = await _get_user_from_token(token, session, expected_type="access")
    if user is None or not user.is_active:
        return None
    return user


def user_has_permission(user: Optional["User"], permission: str) -> bool:
    """
    Check if a user has a specific permission (for WebSocket command validation).

    Used in _handle_ws_message to check permissions for each action.
    """
    if user is None:
        return False
    if user.full_access:
        return True

    attr_name = PERMISSION_ATTR_MAP.get(permission)
    if attr_name is None:
        return False

    return getattr(user, attr_name, False)


# ─── Multi-Station Resolution & RBAC ───────────────────────────────────

async def user_has_station_access(
    user: Optional["User"],
    station_id: int,
    session: AsyncSession,
) -> bool:
    """
    Check if a user has access to a given station_id.

    - Admins / full_access users have access to all stations.
    - Operators with explicit UserStationDB rows are restricted to those stations.
    - Operators with zero UserStationDB rows default to station_id=1 for backward compatibility.
    """
    if user is None:
        return True
    if user.is_admin or user.full_access:
        return True

    res = await session.execute(
        select(UserStationDB.station_id).where(UserStationDB.user_id == user.id)
    )
    assigned_ids = {row[0] for row in res.fetchall()}
    if not assigned_ids:
        return station_id == 1
    return station_id in assigned_ids


async def get_current_station_id(
    request: Request,
    station_id: Optional[int] = Query(default=None),
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    session: AsyncSession = Depends(get_session),
) -> int:
    """
    Resolve active station_id from ?station_id= -> X-Station-ID header -> default 1.
    Verifies station existence and per-station RBAC if authenticated.
    """
    sid: Optional[int] = station_id
    if sid is None:
        raw_hdr = request.headers.get("X-Station-ID")
        if raw_hdr is not None and raw_hdr.strip() != "":
            try:
                sid = int(raw_hdr.strip())
            except ValueError:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid X-Station-ID header",
                )
    if sid is None:
        sid = 1

    st_res = await session.execute(select(StationDB.id).where(StationDB.id == sid))
    if st_res.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Station {sid} not found",
        )

    if credentials is not None:
        user = await _get_user_from_token(credentials.credentials, session, expected_type="access")
        if user is not None and user.is_active:
            allowed = await user_has_station_access(user, sid, session)
            if not allowed:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Access denied to station {sid}",
                )

    return sid
