from collections.abc import Iterator
from uuid import uuid4

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from alembic import command
from app.auth import issue
from app.config import database_url
from app.db.session import session
from app.main import app
from app.models import User


@pytest.fixture(scope="session")
def database() -> Iterator[Engine]:
    yield from disposable()


def disposable() -> Iterator[Engine]:
    # Only the freshly generated database can be migrated or dropped here.
    admin = create_engine(database_url(), isolation_level="AUTOCOMMIT")
    name = "subledger_test_" + uuid4().hex
    url = admin.url.set(database=name)
    with admin.connect() as conn:
        conn.exec_driver_sql(f"CREATE DATABASE {name}")
        test_engine = create_engine(url)
        try:
            with pytest.MonkeyPatch.context() as env:
                env.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
                command.upgrade(Config("alembic.ini"), "head")
                yield test_engine
        finally:
            test_engine.dispose()
            conn.exec_driver_sql(f"DROP DATABASE {name}")
    admin.dispose()


@pytest.fixture
def db(database: Engine) -> Iterator[Session]:
    with database.connect() as conn:
        outer = conn.begin()
        with Session(
            conn, join_transaction_mode="create_savepoint", expire_on_commit=False
        ) as unit:
            yield unit
        outer.rollback()


@pytest.fixture
def http(db: Session) -> Iterator[TestClient]:
    app.dependency_overrides[session] = lambda: db
    try:
        with TestClient(app) as http:
            yield http
    finally:
        app.dependency_overrides.clear()


def sign_in(http: TestClient, db: Session, user: User) -> str:
    code = issue(db, user, login=True).access_token
    db.commit()
    result = http.post("/api/v1/auth/login", json={"code": code})
    assert result.status_code == 200
    token = str(result.json()["access_token"])
    http.headers["Authorization"] = "Bearer " + token
    return token


@pytest.fixture
def client(http: TestClient, db: Session) -> TestClient:
    user = User(email="test@example.com", display_name="Test")
    db.add(user)
    db.flush()
    sign_in(http, db, user)
    return http
