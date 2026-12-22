"""
Authentication & RBAC service (JWT HS256 + password hashing + API key dual support).

Supports both:
- Standard OAuth2/Bearer JWT tokens with `admin` and `viewer` roles.
- Legacy `X-API-Key` header / query param for backwards compatibility with the frontend.
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import json
import os
import secrets
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from database.models import User
from utils.logger import get_logger

logger = get_logger(__name__)

JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "720"))


def get_jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET_KEY") or os.getenv("API_SECRET_KEY") or ""
    if secret:
        return secret
    raise RuntimeError("JWT_SECRET_KEY or API_SECRET_KEY must be set in environment.")


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def hash_password(password: str) -> str:
    """Hash a password with scrypt and a random 16-byte salt."""
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt${base64.b64encode(salt).decode('ascii')}${base64.b64encode(derived).decode('ascii')}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored scrypt hash."""
    try:
        scheme, salt_b64, hash_b64 = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
        derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=len(expected))
        return hmac.compare_digest(derived, expected)
    except Exception:
        return False


def create_access_token(subject: str, role: str, expires_minutes: int = JWT_EXPIRE_MINUTES) -> str:
    """Create a signed HS256 JWT token."""
    now = int(dt.datetime.now(dt.timezone.utc).timestamp())
    payload = {
        "sub": subject,
        "role": role,
        "iat": now,
        "exp": now + max(expires_minutes, 1) * 60,
    }
    try:
        import jwt as pyjwt  # type: ignore

        return pyjwt.encode(payload, get_jwt_secret(), algorithm=JWT_ALGORITHM)
    except ImportError:
        header_b64 = _b64url_encode(json.dumps({"alg": JWT_ALGORITHM, "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
        payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        signature = hmac.new(get_jwt_secret().encode("utf-8"), signing_input, hashlib.sha256).digest()
        return f"{header_b64}.{payload_b64}.{_b64url_encode(signature)}"


def decode_access_token(token: str) -> Optional[Dict[str, Any]]:
    """Decode and validate an HS256 JWT token. Returns payload dict or None."""
    try:
        import jwt as pyjwt  # type: ignore

        return pyjwt.decode(token, get_jwt_secret(), algorithms=[JWT_ALGORITHM])
    except ImportError:
        try:
            parts = token.split(".")
            if len(parts) != 3:
                return None
            header_b64, payload_b64, sig_b64 = parts
            signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
            expected_sig = hmac.new(get_jwt_secret().encode("utf-8"), signing_input, hashlib.sha256).digest()
            actual_sig = _b64url_decode(sig_b64)
            if not hmac.compare_digest(actual_sig, expected_sig):
                return None
            payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
            now = int(dt.datetime.now(dt.timezone.utc).timestamp())
            if int(payload.get("exp", 0)) < now:
                return None
            return payload
        except Exception:
            return None
    except Exception:
        return None


def authenticate_user(db: Session, username: str, password: str) -> Optional[User]:
    user = db.query(User).filter(User.username == username, User.is_active == True).first()
    if user is None:
        return None
    if not verify_password(password, user.hashed_password):
        return None
    return user


def ensure_default_users(db: Session) -> None:
    """
    Seed default admin/viewer users if `users` table is empty and
    `ADMIN_DEFAULT_PASSWORD` is configured in the environment.
    """
    if db.query(User).count() > 0:
        return

    admin_pw = os.getenv("ADMIN_DEFAULT_PASSWORD", "").strip()
    viewer_pw = os.getenv("VIEWER_DEFAULT_PASSWORD", "").strip()
    if not admin_pw:
        logger.info("ADMIN_DEFAULT_PASSWORD not set; skipping automatic user bootstrap.")
        return

    db.add(User(username="admin", email="admin@wildlife.local", hashed_password=hash_password(admin_pw), role="admin"))
    if viewer_pw:
        db.add(User(username="viewer", email="viewer@wildlife.local", hashed_password=hash_password(viewer_pw), role="viewer"))
    db.commit()
