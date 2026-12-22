from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.auth import digest, issue
from app.main import app
from app.models import Credential, User
from tests.conftest import sign_in


@pytest.fixture
def account(db: Session) -> User:
    user = User(email="login@example.com", display_name="Login")
    db.add(user)
    db.flush()
    return user


def test_login_logout(http: TestClient, account: User, db: Session) -> None:
    code = issue(db, account, login=True).access_token
    db.commit()
    assert (
        http.get("/api/v1/me", headers={"Authorization": "Bearer " + code}).status_code
        == 401
    )
    result = http.post("/api/v1/auth/login", json={"code": code})
    assert result.status_code == 200 and result.headers["cache-control"] == "no-store"
    assert http.post("/api/v1/auth/login", json={"code": code}).status_code == 401
    token = result.json()["access_token"]
    assert db.get(Credential, token) is None
    assert db.get(Credential, digest(token))
    http.headers["Authorization"] = "Bearer " + token
    assert http.get("/api/v1/me").json() == {
        "id": str(account.id),
        "email": account.email,
        "display_name": "Login",
    }
    assert http.post("/api/v1/auth/logout").status_code == 204
    assert http.get("/api/v1/me").status_code == 401


def test_anonymous_and_invalid(http: TestClient) -> None:
    for path, methods in app.openapi()["paths"].items():
        if path in {"/health", "/ready", "/api/v1/auth/login"}:
            continue
        for operation in methods.values():
            assert operation["security"] == [{"HTTPBearer": []}]
    for headers in ({}, {"Authorization": "Bearer nonsense"}, {"X-User-ID": "owner"}):
        assert http.get("/api/v1/organizations", headers=headers).status_code == 401
    assert (
        http.post("/api/v1/organizations", json={"name": "X", "slug": "x"}).status_code
        == 401
    )
    assert http.post("/api/v1/auth/login", json={"code": "wrong"}).status_code == 401


def test_expired_credentials(http: TestClient, account: User, db: Session) -> None:
    for login in (True, False):
        raw = issue(db, account, login=login).access_token
        db.flush()
        row = db.get(Credential, digest(raw))
        assert row
        row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
        if login:
            assert (
                http.post("/api/v1/auth/login", json={"code": raw}).status_code == 401
            )
        else:
            assert (
                http.get(
                    "/api/v1/me", headers={"Authorization": "Bearer " + raw}
                ).status_code
                == 401
            )


def test_disabled_account(http: TestClient, account: User, db: Session) -> None:
    sign_in(http, db, account)
    code = issue(db, account, login=True).access_token
    account.active = False
    db.commit()
    assert http.get("/api/v1/me").status_code == 401
    assert http.post("/api/v1/auth/login", json={"code": code}).status_code == 401
