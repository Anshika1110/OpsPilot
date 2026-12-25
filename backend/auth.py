"""Application accounts, server-side sessions, and API authorization."""
import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pwdlib import PasswordHash
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .database import get_db
from .models import User, UserSession

Role = Literal["viewer", "agent", "admin"]
password_hasher = PasswordHash.recommended()
_dummy_hash = password_hasher.hash("not-a-real-account-password")
bearer = HTTPBearer(auto_error=False)
router = APIRouter()
SESSION_LIFETIME = timedelta(hours=8)
LOCKOUT = timedelta(minutes=15)
MAX_FAILURES = 5


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def normalize_username(value: str) -> str:
    value = value.strip().lower()
    if not re.fullmatch(r"[a-z0-9_.-]{3,64}", value):
        raise ValueError("Use 3–64 letters, numbers, dots, underscores or hyphens")
    return value


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=1024)

    @field_validator("username")
    @classmethod
    def normalize(cls, value):
        return normalize_username(value)


class UserCreate(LoginInput):
    password: str = Field(min_length=12, max_length=1024)
    role: Role


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=12, max_length=1024)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    username: str
    role: Role
    active: bool
    must_change_password: bool


class LoginOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserOut


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    unauthorized = HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"})
    if not credentials or credentials.scheme.lower() != "bearer":
        raise unauthorized
    session = db.get(UserSession, token_digest(credentials.credentials))
    if session is None:
        raise unauthorized
    expires = session.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires <= now_utc():
        raise unauthorized
    user = db.get(User, session.user_id)
    if user is None or not user.active or user.role not in ("viewer", "agent", "admin"):
        raise unauthorized
    return user


def require_roles(*roles: str):
    def check(user: User = Depends(current_user)) -> User:
        if user.must_change_password:
            raise HTTPException(403, "Change your password before continuing")
        if user.role not in roles:
            raise HTTPException(403, "Insufficient permissions")
        return user
    return check


@router.post("/auth/login", response_model=LoginOut)
def login(payload: LoginInput, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    user = db.scalar(select(User).where(User.username == payload.username).with_for_update())
    valid = password_hasher.verify(payload.password, user.password_hash if user else _dummy_hash)
    locked_until = user.locked_until if user else None
    if locked_until is not None and locked_until.tzinfo is None:
        locked_until = locked_until.replace(tzinfo=timezone.utc)
    locked = locked_until is not None and locked_until > now_utc()
    if not user or not user.active or locked or not valid:
        if user and user.active and not locked and not valid:
            if locked_until is not None and locked_until <= now_utc():
                user.failed_attempts = 0
                user.locked_until = None
            user.failed_attempts += 1
            if user.failed_attempts >= MAX_FAILURES:
                user.locked_until = now_utc() + LOCKOUT
            db.commit()
        raise HTTPException(401, "Invalid credentials or account unavailable")
    user.failed_attempts = 0
    user.locked_until = None
    db.execute(delete(UserSession).where(UserSession.expires_at <= now_utc()))
    token = secrets.token_urlsafe(32)
    db.add(UserSession(token_hash=token_digest(token), user_id=user.id, expires_at=now_utc() + SESSION_LIFETIME))
    db.commit()
    return LoginOut(access_token=token, user=UserOut.model_validate(user))


@router.get("/auth/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user


@router.post("/auth/logout", status_code=204)
def logout(credentials: HTTPAuthorizationCredentials = Depends(bearer), user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.execute(delete(UserSession).where(UserSession.token_hash == token_digest(credentials.credentials)))
    db.commit()


@router.post("/auth/change-password", status_code=204)
def change_password(payload: PasswordChange, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not password_hasher.verify(payload.current_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    if payload.current_password == payload.new_password:
        raise HTTPException(400, "Choose a different password")
    user.password_hash = password_hasher.hash(payload.new_password)
    user.must_change_password = False
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    db.commit()


@router.get("/admin/users", response_model=list[UserOut])
def list_users(user: User = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    return list(db.scalars(select(User).order_by(User.username)))


@router.post("/admin/users", response_model=UserOut, status_code=201)
def create_user(payload: UserCreate, user: User = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    new_user = User(id=str(uuid4()), username=payload.username, password_hash=password_hasher.hash(payload.password), role=payload.role, active=True, must_change_password=True, failed_attempts=0)
    db.add(new_user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Username is already in use")
    return new_user


@router.post("/admin/users/{user_id}/disable", status_code=204)
def disable_user(user_id: str, user: User = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    if user_id == user.id:
        raise HTTPException(409, "You cannot disable your own account")
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(404, "User not found")
    target.active = False
    db.execute(delete(UserSession).where(UserSession.user_id == target.id))
    db.commit()
