"""Opaque, server-side credentials. Only trusted operators can issue login codes."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, SecretStr
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db.session import session
from app.models import Credential, User

DB = Annotated[Session, Depends(session)]
Bearer = Annotated[
    HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
]
router = APIRouter(prefix="/api/v1")


class Account(BaseModel):
    id: UUID
    email: str
    display_name: str


class Login(BaseModel):
    code: SecretStr


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def issue(db: Session, user: User, *, login: bool) -> Token:
    raw = secrets.token_urlsafe(32)
    expires = datetime.now(UTC) + timedelta(minutes=5 if login else 30)
    db.execute(delete(Credential).where(Credential.expires_at <= func.now()))
    db.add(
        Credential(
            user_id=user.id,
            digest=digest(raw),
            purpose="login" if login else "session",
            expires_at=expires,
        )
    )
    return Token(access_token=raw, expires_at=expires)


def denied() -> HTTPException:
    return HTTPException(
        401, "Invalid or expired credential", headers={"WWW-Authenticate": "Bearer"}
    )


@router.post("/auth/login")
def login(db: DB, body: Login, response: Response) -> Token:
    uid = db.scalar(
        delete(Credential)
        .where(
            Credential.digest == digest(body.code.get_secret_value()),
            Credential.purpose == "login",
            Credential.expires_at > func.clock_timestamp(),
        )
        .returning(Credential.user_id)
    )
    user = db.get(User, uid) if uid else None
    if not user or not user.active:
        raise denied()
    token = issue(db, user, login=False)
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return token


def current(db: DB, auth: Bearer) -> User:
    if not auth:
        raise denied()
    user = db.scalar(
        select(User)
        .join(Credential)
        .where(
            Credential.digest == digest(auth.credentials),
            Credential.purpose == "session",
            Credential.expires_at > func.clock_timestamp(),
            User.active,
        )
    )
    if user is None:
        raise denied()
    return user


Actor = Annotated[User, Depends(current)]


@router.get("/me", response_model=Account)
def me(actor: Actor) -> User:
    return actor


@router.post("/auth/logout", status_code=204)
def logout(db: DB, actor: Actor, auth: Bearer) -> None:
    if auth:
        db.execute(
            delete(Credential).where(
                Credential.digest == digest(auth.credentials),
                Credential.user_id == actor.id,
            )
        )
        db.commit()
