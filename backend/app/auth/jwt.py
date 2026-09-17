"""
JWT token creation and verification using python-jose.

Supports:
- Access tokens (short-lived, for API auth)
- Refresh tokens (longer-lived, for renewing access)
- Token extraction from headers, cookies, or query params (WebSocket)
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

from jose import JWTError, jwt

from app.config import settings


def create_access_token(
    user_id: int,
    username: str,
    is_admin: bool,
    full_access: bool,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """
    Create a JWT access token for the given user.

    The token includes user claims so we don't need to query the DB
    on every request just to check permissions (though we still verify
    the user exists periodically).
    """
    if expires_delta is None:
        expires_delta = timedelta(minutes=settings.jwt_expire_minutes)

    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "username": username,
        "is_admin": is_admin,
        "full_access": full_access,
        "iat": now,
        "exp": now + expires_delta,
        "type": "access",
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def create_refresh_token(user_id: int, expires_delta: Optional[timedelta] = None) -> str:
    """
    Create a refresh token (longer-lived) for renewing access tokens.
    """
    if expires_delta is None:
        expires_delta = timedelta(days=30)

    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + expires_delta,
        "type": "refresh",
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> Optional[dict]:
    """
    Decode and validate a JWT token.

    Returns the payload dict if valid, None otherwise.
    """
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
        )
        return payload
    except JWTError:
        return None


def get_token_from_headers(authorization: Optional[str]) -> Optional[str]:
    """
    Extract Bearer token from Authorization header.
    Returns None if header is missing or malformed.
    """
    if not authorization:
        return None
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return parts[1]
