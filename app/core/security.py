"""Authentication and authorization helpers."""

from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.core.config import Settings, get_settings

bearer_scheme = HTTPBearer(auto_error=False)


class AuthenticatedUser(BaseModel):
    """Represents the authenticated caller (admin or viewer)."""

    user_id: str
    role: str  # "admin" | "user"


def create_access_token(user_id: str, role: str = "user", settings: Optional[Settings] = None) -> str:
    """Create a signed JWT token for API authentication."""
    cfg = settings or get_settings()
    expire = datetime.now(timezone.utc) + timedelta(minutes=cfg.access_token_expire_minutes)
    payload = {"sub": user_id, "role": role, "exp": expire}
    return jwt.encode(payload, cfg.jwt_secret_key, algorithm=cfg.jwt_algorithm)


def _decode_jwt(token: str, settings: Settings) -> AuthenticatedUser:
    try:
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
        user_id = payload.get("sub")
        role = payload.get("role", "user")
        if not user_id:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token subject")
        return AuthenticatedUser(user_id=str(user_id), role=str(role))
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token") from exc


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
    x_user_id: Optional[str] = Header(default=None, alias="X-User-Id"),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedUser:
    """Authenticate either an admin (API key / admin JWT) or a playback user."""
    if x_api_key and x_api_key == settings.admin_api_key:
        return AuthenticatedUser(user_id="admin", role="admin")

    if credentials and credentials.credentials:
        return _decode_jwt(credentials.credentials, settings)

    # Allow explicit user header in development mode for player POC
    if settings.app_env == "development" and x_user_id:
        return AuthenticatedUser(user_id=x_user_id, role="user")

    if settings.app_env == "development":
        return AuthenticatedUser(user_id="anonymous-dev-user", role="user")

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required",
    )


def require_admin(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedUser:
    """Enforce admin-only access for upload, processing, retry, and analytics endpoints."""
    if x_api_key:
        if x_api_key == settings.admin_api_key:
            return AuthenticatedUser(user_id="admin", role="admin")
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid admin API key")

    if credentials and credentials.credentials:
        user = _decode_jwt(credentials.credentials, settings)
        if user.role != "admin":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin privileges required")
        return user

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Admin authentication required (X-API-Key or Bearer admin JWT)",
    )
