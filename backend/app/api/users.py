"""
User management API routes (admin only).

Provides CRUD operations for users:
- GET    /api/users - List all users
- POST   /api/users - Create a new user
- GET    /api/users/{id} - Get user by ID
- PUT    /api/users/{id} - Update user
- DELETE /api/users/{id} - Delete user (except ID=1)
"""
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.auth.password import hash_password_async
from app.auth.deps import require_permission, PERM_MANAGE_USERS
from app.database import get_session
from app.models.models import User
from app.models.schemas import UserCreate, UserUpdate, UserResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/users", tags=["users"])


def _apply_user_permissions(user: User, permissions) -> None:
    """Apply granular permissions from a UserPermissions schema to a User model."""
    if permissions is None:
        return
    user.manage_users = permissions.manage_users
    user.edit_settings = permissions.edit_settings
    user.edit_dsp = permissions.edit_dsp
    user.manage_library = permissions.manage_library
    user.manage_playlists = permissions.manage_playlists
    user.manage_cartwall = permissions.manage_cartwall
    user.manage_scheduler = permissions.manage_scheduler
    user.playback_control = permissions.playback_control
    user.edit_queue = permissions.edit_queue
    user.use_mic = permissions.use_mic
    user.run_now_scheduler = permissions.run_now_scheduler


@router.get("", response_model=list[UserResponse])
async def list_users(
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(PERM_MANAGE_USERS)),
):
    """List all active users."""
    result = await session.execute(
        select(User).order_by(User.id)
    )
    users = result.scalars().all()
    return [UserResponse.model_validate(u) for u in users]


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def create_user(
    request: UserCreate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(PERM_MANAGE_USERS)),
):
    """Create a new user."""
    # Check if username already exists
    result = await session.execute(
        select(User).where(User.username == request.username)
    )
    if result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Username '{request.username}' already exists",
        )

    user = User(
        username=request.username,
        password_hash=await hash_password_async(request.password),
        pin_hash=await hash_password_async(request.pin) if request.pin else "",
        is_admin=request.is_admin,
        full_access=request.full_access,
        is_default=request.is_default,
    )

    # Apply granular permissions
    _apply_user_permissions(user, request.permissions)

    session.add(user)
    await session.commit()
    await session.refresh(user)

    logger.info(
        f"User '{user.username}' (ID={user.id}) created by '{current_user.username}'"
    )

    return UserResponse.model_validate(user)


@router.get("/{user_id}", response_model=UserResponse)
async def get_user(
    user_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(PERM_MANAGE_USERS)),
):
    """Get a user by ID."""
    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return UserResponse.model_validate(user)


@router.put("/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: int,
    request: UserUpdate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(PERM_MANAGE_USERS)),
):
    """Update a user. Cannot modify the Master Admin (ID=1) without special checks."""
    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    # Master Admin (ID=1) protection
    if user.id == 1:
        # Only allow updating certain fields for Master Admin
        if request.username is not None and request.username != user.username:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cannot change the Master Admin's username",
            )
        if request.is_admin is not None and request.is_admin != user.is_admin:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cannot change the Master Admin's admin status",
            )
        if request.full_access is not None and request.full_access != user.full_access:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cannot change the Master Admin's full_access status",
            )
        if request.is_active is not None and not request.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cannot disable the Master Admin account",
            )

    # Update fields
    if request.username is not None:
        # Check uniqueness
        existing = await session.execute(
            select(User).where(User.username == request.username, User.id != user_id)
        )
        if existing.scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Username '{request.username}' already exists",
            )
        user.username = request.username

    if request.password is not None and request.password != "":
        user.password_hash = await hash_password_async(request.password)
        
    if request.pin is not None:
        user.pin_hash = await hash_password_async(request.pin) if request.pin else ""

    if request.is_admin is not None:
        user.is_admin = request.is_admin
    if request.full_access is not None:
        user.full_access = request.full_access
    if request.is_default is not None:
        user.is_default = request.is_default
    if request.is_active is not None:
        user.is_active = request.is_active

    # Apply granular permissions
    if request.permissions is not None:
        _apply_user_permissions(user, request.permissions)

    await session.commit()
    await session.refresh(user)

    logger.info(f"User '{user.username}' (ID={user.id}) updated by '{current_user.username}'")

    return UserResponse.model_validate(user)


@router.delete("/{user_id}")
async def delete_user(
    user_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(require_permission(PERM_MANAGE_USERS)),
):
    """Delete a user. Cannot delete the Master Admin (ID=1)."""
    if user_id == 1:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot delete the Master Admin (ID=1)",
        )

    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    await session.delete(user)
    await session.commit()

    logger.info(
        f"User '{user.username}' (ID={user.id}) deleted by '{current_user.username}'"
    )

    return {"status": "ok", "deleted_id": user_id}
