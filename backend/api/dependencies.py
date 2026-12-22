"""
Shared FastAPI security dependencies (JWT Bearer RBAC + X-API-Key dual compatibility).
"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from typing import Optional

from fastapi import Depends, HTTPException, Query, Security, WebSocket, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer

from services.auth_service import decode_access_token
from utils.config_loader import load_config

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class Principal:
    username: str
    role: str  # "admin" | "viewer"
    auth_method: str  # "jwt" | "api_key"


def get_expected_api_key() -> str:
    env_key = os.getenv("API_SECRET_KEY", "").strip()
    if env_key:
        return env_key
    try:
        cfg_key = str(load_config().get_path("api.api_key") or "").strip()
        if cfg_key:
            return cfg_key
    except Exception:
        pass
    return ""


def is_valid_api_key(key: Optional[str]) -> bool:
    expected = get_expected_api_key()
    if not key or not expected:
        return False
    return secrets.compare_digest(key, expected)


async def get_current_principal(
    api_key: Optional[str] = Security(api_key_header),
    api_key_query: Optional[str] = Query(None, alias="api_key"),
    bearer: Optional[HTTPAuthorizationCredentials] = Security(bearer_scheme),
) -> Principal:
    """
    Authenticate either via Authorization: Bearer <JWT> OR X-API-Key / ?api_key=.
    """
    if bearer is not None and bearer.credentials:
        payload = decode_access_token(bearer.credentials)
        if payload is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired Bearer JWT token.",
            )
        return Principal(
            username=str(payload.get("sub", "user")),
            role=str(payload.get("role", "viewer")).lower(),
            auth_method="jwt",
        )

    candidate = api_key or api_key_query
    if is_valid_api_key(candidate):
        return Principal(username="api_key_client", role="admin", auth_method="api_key")

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing or invalid authentication credentials (provide Bearer JWT or X-API-Key).",
    )


async def require_viewer(principal: Principal = Depends(get_current_principal)) -> Principal:
    if principal.role not in ("admin", "viewer"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions.")
    return principal


async def require_admin(principal: Principal = Depends(get_current_principal)) -> Principal:
    if principal.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin role required for this operation.",
        )
    return principal


async def verify_api_key(principal: Principal = Depends(get_current_principal)) -> str:
    """Backwards-compatible router dependency accepting both JWT and X-API-Key."""
    return principal.username


async def verify_ws_api_key(websocket: WebSocket) -> bool:
    """Validates WebSocket connection via ?api_key=, ?token=, X-API-Key, or Authorization Bearer."""
    q_key = websocket.query_params.get("api_key")
    q_token = websocket.query_params.get("token")
    h_key = websocket.headers.get("x-api-key")
    auth_hdr = websocket.headers.get("authorization", "")

    if is_valid_api_key(q_key or h_key):
        return True
    token = q_token or (auth_hdr[7:].strip() if auth_hdr.lower().startswith("bearer ") else None)
    if token and decode_access_token(token) is not None:
        return True
    return False


async def optional_auth(
    api_key: Optional[str] = Security(api_key_header),
    bearer: Optional[HTTPAuthorizationCredentials] = Security(bearer_scheme),
) -> Optional[str]:
    if bearer and bearer.credentials:
        payload = decode_access_token(bearer.credentials)
        if payload:
            return str(payload.get("sub"))
    if is_valid_api_key(api_key):
        return "api_key_client"
    return None
