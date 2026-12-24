from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Event
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.session import session
from app.integrations import service
from app.integrations.base import Directory
from app.integrations.demo import Demo
from app.main import app
from app.models import (
    Assignment,
    Connection,
    Employee,
    IdentityMapping,
    Membership,
    Observation,
    Subscription,
    SyncRun,
)
from app.seed import seed
from tests.conftest import disposable
from tests.test_licences import AN, AS, DAY, ORG, ROOT, login, person

BASE = ROOT + "/integrations"
DEMO = {"source": "SYNTHETIC"}
LIVE = {"source": "GITHUB_MEMBERSHIP"}


def create(c: TestClient) -> str:
    r = c.post(BASE + "/github", json=DEMO)
    assert r.status_code == 201, r.text
    return BASE + "/" + str(r.json()["id"])


@pytest.fixture
def owner(http: TestClient, db: Session) -> TestClient:
    seed(db, reference=DAY)
    login(db, http, "owner")
    return http


def test_identity_only_and_repeat_sync(owner: TestClient, db: Session) -> None:
    def snapshot() -> tuple[str, list[int | None]]:
        return owner.get(AN + AS).text, [
            db.scalar(select(func.count()).select_from(t))
            for t in (Assignment, Observation, Employee, Subscription)
        ]

    before = snapshot()
    path = create(owner)
    item = owner.get(path).json()
    assert item["source"] == "SYNTHETIC" and item["status"] == "DEMO"
    assert (item["accounts"], item["matched"], item["unmatched"]) == (16, 11, 5)
    assert owner.get(path + "/accounts?focus=missing").json()["total"] == 1
    runs = owner.get(path + "/sync-runs").json()
    assert runs[0]["missing"] == runs[0]["updated"] == runs[0]["added"] == 1
    assert runs[1]["status"] == "FAILED" and runs[2]["added"] == 16
    assert owner.post(path + "/verify").json()["status"] == "SUCCEEDED"
    run = owner.post(path + "/sync").json()
    assert (
        run["unchanged"] == 16 and run["missing"] == run["added"] == run["updated"] == 0
    )
    assert {
        a["review"] for a in owner.get(path + "/accounts?focus=review").json()["items"]
    } == {"RENAMED", "DEPARTED", "UNMATCHED"}
    assert snapshot() == before


def test_mapping_history_and_scope(owner: TestClient, db: Session) -> None:
    path = create(owner)
    item = owner.get(path + "/accounts?focus=unmatched&limit=1").json()["items"][0]
    body = {
        "employee_id": person(12),
        "account_id": item["id"],
        "expected_login": item["login"],
    }
    other = db.scalars(select(Employee).where(Employee.organization_id != ORG)).first()
    assert other
    for bad in ({"employee_id": str(other.id)}, {"account_id": str(uuid4())}):
        assert owner.post(path + "/mappings", json=body | bad).status_code == 404
    assert (
        owner.post(
            path + "/mappings", json=body | {"expected_login": "stale"}
        ).status_code
        == 409
    )
    r = owner.post(path + "/mappings", json=body)
    assert r.status_code == 201
    assert owner.post(path + "/mappings", json=body).status_code == 409
    assert (
        owner.get(path + "/accounts?search=" + item["login"]).json()["items"][0][
            "mapping_source"
        ]
        == "MANUAL"
    )
    assert owner.delete(path + "/mappings/" + r.json()["id"]).status_code == 204
    assert (
        db.scalars(
            select(IdentityMapping).where(IdentityMapping.id == UUID(r.json()["id"]))
        )
        .one()
        .revoked_at
    )
    history = owner.get(ROOT + "/audit-events").text
    assert (
        "mapping_created" in history
        and "mapping_removed" in history
        and item["login"] not in history
    )


def test_role_changes_and_disconnect(owner: TestClient, db: Session) -> None:
    path = create(owner)
    owner.headers.clear()
    assert owner.get(path).status_code == 401
    for role in ("viewer", "member"):
        login(db, owner, role)
        for url in (BASE, path, path + "/accounts", path + "/sync-runs"):
            assert owner.get(url).status_code == 403
        assert owner.post(path + "/sync").status_code == 403
    login(db, owner, "admin")
    assert owner.post(path + "/disconnect").status_code == 403
    assert owner.post(BASE + "/github", json=LIVE).status_code == 403
    assert owner.post(path + "/sync").json()["status"] == "SUCCEEDED"
    org = owner.get("/api/v1/organizations").json()[1]["id"]
    assert owner.get(path.replace(str(ORG), org)).status_code == 404
    user = owner.get("/api/v1/me").json()["id"]
    m = db.scalars(
        select(Membership).where(
            Membership.user_id == UUID(user), Membership.organization_id == ORG
        )
    ).one()
    m.active = False
    db.commit()
    assert owner.get(path).status_code == 404
    login(db, owner, "owner")
    assert owner.post(path + "/disconnect").status_code == 204
    assert owner.post(path + "/sync").status_code == 409
    assert create(owner) == path


def test_live_requires_external_binding(
    owner: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SL_GITHUB_TENANT", raising=False)
    assert owner.post(BASE + "/github", json=LIVE).status_code == 409
    r = owner.post(BASE + "/github", json=LIVE | {"installation": "sensitive"})
    assert r.status_code == 422 and "sensitive" not in r.text
    for k, v in {
        "TENANT": str(ORG),
        "ORG_ID": "1",
        "INSTALLATION_ID": "2",
        "APP_ID": "3",
        "KEY_FILE": "/absent/private.pem",
    }.items():
        monkeypatch.setenv("SL_GITHUB_" + k, v)
    path = BASE + "/" + owner.post(BASE + "/github", json=LIVE).json()["id"]
    assert owner.post(path + "/sync?simulate_failure=true").status_code == 409
    r = owner.post(path + "/verify")
    assert r.json()["error"] == "CONFIGURATION" and "private.pem" not in r.text
    monkeypatch.setenv("SL_GITHUB_ORG_ID", "4")
    assert owner.post(path + "/sync").json()["error"] == "BINDING"
    assert owner.get(path).json()["synced_at"] is None


def test_preserve_directory_on_provider_and_storage_failure(
    owner: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = create(owner)
    before = owner.get(path + "/accounts").text
    last = owner.get(path).json()["synced_at"]
    assert (
        owner.post(path + "/sync?simulate_failure=true").json()["error"]
        == "UNAVAILABLE"
    )
    assert owner.get(path + "/accounts").text == before
    original = service.reconcile

    def fail(db: Session, c: Connection, run: SyncRun, data: Directory) -> None:
        original(db, c, run, Directory("invalid", ()))
        raise SQLAlchemyError("private details")

    monkeypatch.setattr(service, "reconcile", fail)
    response = owner.post(path + "/sync")
    assert (
        response.json()["error"] == "STORAGE" and "private details" not in response.text
    )
    assert (
        owner.get(path + "/accounts").text == before
        and owner.get(path).json()["synced_at"] == last
    )


def test_simultaneous_imports(monkeypatch: pytest.MonkeyPatch) -> None:
    with contextmanager(disposable)() as engine:

        def independent() -> Iterator[Session]:
            with Session(engine, expire_on_commit=False) as db:
                yield db

        app.dependency_overrides[session] = independent
        try:
            with Session(engine) as db, TestClient(app) as a, TestClient(app) as b:
                seed(db, reference=DAY)
                token = login(db, a, "owner")
                b.headers["Authorization"] = "Bearer " + token
                path = create(a)
                entered, release = Event(), Event()
                original = Demo.fetch

                def slow(self: Demo, verify: bool) -> Directory:
                    entered.set()
                    assert release.wait(10)
                    return original(self, verify)

                monkeypatch.setattr(Demo, "fetch", slow)
                with ThreadPoolExecutor(1) as pool:
                    pending = pool.submit(a.post, path + "/sync")
                    assert entered.wait(10)
                    try:
                        assert b.get(path).json()["status"] == "SYNCHRONIZING"
                        assert b.post(path + "/sync").status_code == 409
                        assert b.post(path + "/disconnect").status_code == 409
                    finally:
                        release.set()
                    assert pending.result().json()["status"] == "SUCCEEDED"
        finally:
            app.dependency_overrides.clear()
