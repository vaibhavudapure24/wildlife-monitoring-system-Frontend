"""Authentication & RBAC Router (/auth/login, /auth/register, /auth/me, /auth/verify)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from api.dependencies import Principal, get_current_principal, require_admin
from database.database import get_db
from database.models import User
from schemas import LoginRequest, TokenResponse, UserCreate, UserOut
from services.auth_service import (
    JWT_EXPIRE_MINUTES,
    authenticate_user,
    create_access_token,
    hash_password,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/login", response_model=TokenResponse, summary="Obtain JWT access token")
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = authenticate_user(db, body.username, body.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password.",
        )
    token = create_access_token(subject=user.username, role=user.role, expires_minutes=JWT_EXPIRE_MINUTES)
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=JWT_EXPIRE_MINUTES * 60,
        role=user.role,
        username=user.username,
    )


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register_user(
    body: UserCreate,
    _admin: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    existing = db.query(User).filter(User.username == body.username).first()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username already exists.")
    if body.email:
        existing_email = db.query(User).filter(User.email == body.email).first()
        if existing_email is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already exists.")

    user = User(
        username=body.username,
        email=body.email,
        hashed_password=hash_password(body.password),
        role=body.role,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.get("/me")
def get_me(principal: Principal = Depends(get_current_principal)):
    return {
        "username": principal.username,
        "role": principal.role,
        "auth_method": principal.auth_method,
    }


@router.get("/verify")
def verify_credentials(principal: Principal = Depends(get_current_principal)):
    return {"authenticated": True, "username": principal.username, "role": principal.role}
