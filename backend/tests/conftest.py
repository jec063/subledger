from collections.abc import Iterator
from uuid import uuid4

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from alembic import command
from app.config import database_url
from app.db.session import session
from app.main import app


@pytest.fixture(scope="session")
def database() -> Iterator[Engine]:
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
def client(db: Session) -> Iterator[TestClient]:
    app.dependency_overrides[session] = lambda: db
    try:
        with TestClient(app) as http:
            yield http
    finally:
        app.dependency_overrides.clear()
