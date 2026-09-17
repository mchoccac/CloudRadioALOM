"""
FastAPI dependencies for authentication and authorization.

Provides:
- get_current_user: Extracts and validates JWT from request
- require_permission(permission): Factory that returns a dependency
  checking if the current user has the specified permission.
"""
import logging
from typing import Optional

from fastapi import Depends, HTTPException, status, WebSocket
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.auth.jwt import decode_token, get_token_from_headers
from app.database import get_session
from app.models.models import User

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

async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    session: AsyncSession = Depends(get_session),
) -> Optional["User"]:
    """
    Extract and validate the current user from the JWT token.

    Returns the User object if valid, None if no token provided.
    Raises 401 if token is invalid or user not found.
    """
    if credentials is None:
        return None

    token = credentials.credentials
    payload = decode_token(token)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id = payload.get("sub")
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload",
        )

    try:
        user_id_int = int(user_id)
    except (ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid user ID in token",
        )

    result = await session.execute(select(User).where(User.id == user_id_int))
    user = result.scalar_one_or_none()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )

    return user


async def get_optional_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    session: AsyncSession = Depends(get_session),
) -> Optional["User"]:
    """
    Like get_current_user but returns None instead of raising 401
    when no token is provided. Useful for endpoints that work
    both authenticated and unauthenticated.
    """
    if credentials is None:
        return None

    token = credentials.credentials
    payload = decode_token(token)
    if payload is None:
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
    Validate a JWT token from a WebSocket query parameter.

    Used in websocket_endpoint to authenticate the connection.
    Returns the User if valid, None otherwise.
    """
    if not token:
        return None

    payload = decode_token(token)
    if payload is None:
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
