"""
Authentication API routes.

Provides:
- POST /api/auth/login - Login with username/password
- POST /api/auth/refresh - Refresh access token
- GET  /api/auth/me - Get current user info
- POST /api/auth/lock - Lock the UI
- POST /api/auth/unlock - Unlock the UI (PIN or password)
- GET  /api/auth/status - Check if auth is required globally
"""
import logging
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.auth.jwt import (
    create_access_token,
    create_refresh_token,
    decode_token,
)
from app.auth.password import hash_password, verify_password_async
from app.auth.deps import get_current_user, get_optional_user, bearer_scheme, _get_user_from_token
from fastapi.security import HTTPAuthorizationCredentials
from app.database import get_session
from app.models.models import User, AppSetting
from app.models.schemas import (
    LoginRequest,
    LoginResponse,
    UserResponse,
    LockRequest,
    AuthStatusResponse,
)
from app.config import settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/status", response_model=AuthStatusResponse)
async def get_auth_status(
    user: User = Depends(get_optional_user),
    session: AsyncSession = Depends(get_session),
):
    """
    Check if authentication is required globally and if the current user is authenticated.
    """
    # Authentication is always required - no toggle option
    return AuthStatusResponse(
        auth_required=True,
        authenticated=user is not None,
        user=UserResponse.model_validate(user) if user else None,
    )


@router.post("/login", response_model=LoginResponse)
async def login(
    request: LoginRequest,
    session: AsyncSession = Depends(get_session),
):
    """
    Authenticate a user and return JWT tokens.

    Validates username/password against the database.
    Returns access_token (short-lived) and refresh_token (long-lived).
    """
    # Find user by username
    result = await session.execute(
        select(User).where(User.username == request.username)
    )
    user = result.scalar_one_or_none()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is disabled",
        )

    # Verify password
    if not await verify_password_async(request.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    # Create tokens
    access_token = create_access_token(
        user_id=user.id,
        username=user.username,
        is_admin=user.is_admin,
        full_access=user.full_access,
    )
    refresh_token = create_refresh_token(user_id=user.id)

    logger.info(f"User '{user.username}' (ID={user.id}) logged in successfully")

    return LoginResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=UserResponse.model_validate(user),
    )


@router.post("/refresh", response_model=LoginResponse)
async def refresh_token(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    session: AsyncSession = Depends(get_session),
):
    """
    Refresh the access token using a valid refresh token.

    The refresh token should be passed as Bearer token in the Authorization header.
    """
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
        )

    user = await _get_user_from_token(credentials.credentials, session, expected_type="refresh")
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is disabled",
        )

    access_token = create_access_token(
        user_id=user.id,
        username=user.username,
        is_admin=user.is_admin,
        full_access=user.full_access,
    )
    refresh_token = create_refresh_token(user_id=user.id)

    return LoginResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=UserResponse.model_validate(user),
    )


@router.get("/me", response_model=UserResponse)
async def get_me(
    user: User = Depends(get_current_user),
):
    """
    Get the currently authenticated user's information.
    """
    return UserResponse.model_validate(user)


@router.post("/lock")
async def lock_ui(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """
    Lock the UI for the current user.

    Sets is_locked=true on the user account.
    The frontend will show the LockScreen overlay.
    """
    user.is_locked = True
    await session.commit()
    logger.info(f"User '{user.username}' (ID={user.id}) locked the UI")
    return {"status": "locked", "username": user.username}


@router.post("/unlock")
async def unlock_ui(
    request: LockRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """
    Unlock the UI.

    Accepts either:
    - PIN: Quick unlock using the user's PIN code
    - Password: Any admin's password can unlock any locked session
    """
    if not user.is_locked:
        return {"status": "already_unlocked"}

    # Try PIN first
    if request.pin and user.pin_hash:
        if await verify_password_async(request.pin, user.pin_hash):
            user.is_locked = False
            await session.commit()
            logger.info(f"User '{user.username}' unlocked via PIN")
            return {"status": "unlocked", "method": "pin"}

    # Try password (user's own password or any admin's password)
    if request.password:
        # Check user's own password
        if await verify_password_async(request.password, user.password_hash):
            user.is_locked = False
            await session.commit()
            logger.info(f"User '{user.username}' unlocked via own password")
            return {"status": "unlocked", "method": "password"}

        # Check if any admin's password works (admin override)
        result = await session.execute(
            select(User).where(User.is_admin == True, User.is_active == True)
        )
        admins = result.scalars().all()
        for admin in admins:
            if await verify_password_async(request.password, admin.password_hash):
                user.is_locked = False
                await session.commit()
                logger.info(
                    f"User '{user.username}' unlocked by admin '{admin.username}'"
                )
                return {"status": "unlocked", "method": "admin_override"}

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Invalid PIN or password",
    )


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str


@router.post("/change-password")
async def change_password(
    body: ChangePasswordRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """
    Change the current user's password via JSON request body.

    Requires the old password for verification.
    """
    old_password = body.old_password
    new_password = body.new_password
    if not await verify_password_async(old_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Current password is incorrect",
        )

    if len(new_password) < 4:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be at least 4 characters",
        )

    user.password_hash = hash_password(new_password)
    await session.commit()
    logger.info(f"User '{user.username}' changed their password")
    return {"status": "ok", "message": "Password changed successfully"}
