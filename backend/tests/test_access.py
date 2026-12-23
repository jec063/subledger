from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import session
from app.main import app
from app.models import Invitation, Membership, User
from app.seed import seed
from tests.conftest import disposable, sign_in

ROOT = "/api/v1/organizations"
A = ROOT + "/f5b85039-8d7e-5ef6-b748-a3a88f90beea"
LOGIN = Callable[[str], TestClient]


@pytest.fixture
def login(http: TestClient, db: Session) -> LOGIN:
    seed(db)
    db.commit()

    def switch(name: str) -> TestClient:
        user = db.scalar(select(User).where(User.email == name + "@example.com"))
        assert user
        sign_in(http, db, user)
        return http

    return switch


def member_id(client: TestClient, role: str, path: str = A) -> str:
    return next(
        str(m["id"]) for m in client.get(path + "/members").json() if m["role"] == role
    )


def test_visibility_and_roles(login: LOGIN) -> None:
    assert login("guest").get(ROOT).json() == []
    member = login("member")
    rows = member.get(ROOT).json()
    assert [o["slug"] for o in rows] == ["harbour-analytics", "southern-cross-design"]
    assert member.get(ROOT + "?limit=1&offset=1").json() == rows[1:]
    assert member.get(ROOT + "?offset=2").json() == []
    vendor = member.post(A + "/vendors", json={"name": "Test"})
    assert vendor.status_code == 201
    assert (
        member.patch(
            A + "/vendors/" + vendor.json()["id"], json={"name": "Edited"}
        ).status_code
        == 200
    )
    assert (
        member.post(
            ROOT + "/" + rows[1]["id"] + "/vendors", json={"name": "Test"}
        ).status_code
        == 403
    )
    assert member.get(A + "/audit-events").status_code == 403
    assert member.patch(A, json={"name": "Bad"}).status_code == 403


def test_hidden_org(login: LOGIN) -> None:
    guest = login("guest")
    for suffix in (
        "",
        "/members",
        "/vendors",
        "/departments",
        "/invitations",
        "/audit-events",
    ):
        assert guest.get(A + suffix).status_code == 404
    assert guest.post(A + "/vendors", json={"name": "Test"}).status_code == 404


def test_viewer_denials(login: LOGIN) -> None:
    c = login("viewer")
    for kind in ("departments", "vendors"):
        path = A + "/" + kind
        records = c.get(path).json()
        assert records
        assert c.post(path, json={"name": "Bad"}).status_code == 403
        assert (
            c.patch(path + "/" + records[0]["id"], json={"name": "Bad"}).status_code
            == 403
        )
        assert c.get(path).json() == records
    for path in ("members", "audit-events", "invitations"):
        assert c.get(A + "/" + path).status_code == 403


def test_admin_limits(login: LOGIN) -> None:
    c = login("admin")
    owner = member_id(c, "OWNER")
    member = member_id(c, "MEMBER")
    assert c.patch(A, json={"name": "Updated"}).status_code == 200
    assert c.post(A + "/departments", json={"name": "Research"}).status_code == 201
    assert c.get(A + "/audit-events").status_code == 200
    assert c.delete(A + "/members/" + owner).status_code == 403
    assert c.patch(A + "/members/" + owner, json={"role": "VIEWER"}).status_code == 403
    assert c.patch(A + "/members/" + member, json={"role": "ADMIN"}).status_code == 403
    assert c.patch(A + "/members/" + member, json={"role": "VIEWER"}).status_code == 200
    assert (
        c.post(
            A + "/invitations", json={"email": "guest@example.com", "role": "ADMIN"}
        ).status_code
        == 403
    )
    assert (
        c.post(A + "/transfer-ownership", json={"membership_id": member}).status_code
        == 403
    )
    assert c.delete(A + "/members/" + member).status_code == 204
    assert login("member").get(A).status_code == 404


def test_owner_protection_and_transfer(login: LOGIN) -> None:
    c = login("owner")
    owner = member_id(c, "OWNER")
    member = member_id(c, "MEMBER")
    assert c.delete(A + "/members/" + owner).status_code == 403
    assert c.patch(A + "/members/" + member, json={"role": "OWNER"}).status_code == 422
    assert c.patch(A + "/members/" + member, json={"role": "ADMIN"}).status_code == 200
    assert (
        c.post(
            A + "/transfer-ownership", json={"membership_id": str(uuid4())}
        ).status_code
        == 404
    )
    assert (
        c.post(A + "/transfer-ownership", json={"membership_id": owner}).status_code
        == 409
    )
    assert (
        c.post(A + "/transfer-ownership", json={"membership_id": member}).status_code
        == 200
    )
    assert member_id(c, "OWNER") == member
    assert (
        c.post(A + "/transfer-ownership", json={"membership_id": owner}).status_code
        == 403
    )
    assert (
        c.get(A + "/audit-events").json()[0]["action"]
        == "membership.ownership_transferred"
    )


def test_cross_scope_member(login: LOGIN) -> None:
    c = login("admin")
    b = ROOT + "/" + c.get(ROOT).json()[1]["id"]
    foreign = member_id(c, "VIEWER", b)
    path = A + "/members/" + foreign
    assert c.get(path).status_code == 404
    assert c.patch(path, json={"role": "MEMBER"}).status_code == 404
    assert c.delete(path).status_code == 404
    assert c.get(b + "/members/" + foreign).json()["role"] == "VIEWER"


def invite(c: TestClient) -> str:
    result = c.post(
        A + "/invitations", json={"email": "Guest@example.com", "role": "MEMBER"}
    )
    assert result.status_code == 201
    return str(result.json()["id"])


def accept_path(i: str) -> str:
    return "/api/v1/me/invitations/" + i + "/accept"


def test_recipient_and_single_use(login: LOGIN) -> None:
    c = login("admin")
    i = invite(c)
    request = {"email": "guest@example.com", "role": "VIEWER"}
    assert c.post(A + "/invitations", json=request).status_code == 409
    assert c.post(accept_path(i)).status_code == 404
    assert c.get("/api/v1/me/invitations").json() == []
    c = login("guest")
    assert c.get("/api/v1/me/invitations").json()[0]["id"] == i
    assert c.post(accept_path(i)).json()["role"] == "MEMBER"
    assert c.get(A).status_code == 200
    assert c.post(accept_path(i)).status_code == 404
    assert login("owner").post(A + "/invitations", json=request).status_code == 409


def test_revocation_and_expiry(login: LOGIN, db: Session) -> None:
    c = login("owner")
    i = invite(c)
    assert c.delete(A + "/invitations/" + i).status_code == 204
    assert login("guest").post(accept_path(i)).status_code == 404
    j = invite(login("owner"))
    row = db.get(Invitation, UUID(j))
    assert row
    row.expires_at = datetime.now(UTC) - timedelta(hours=1)
    db.commit()
    assert c.get(A + "/invitations").json() == []
    assert login("guest").post(accept_path(j)).status_code == 404
    assert invite(login("owner")) != j


def test_lost_inviter_authority(login: LOGIN) -> None:
    i = invite(login("admin"))
    c = login("owner")
    assert c.delete(A + "/members/" + member_id(c, "ADMIN")).status_code == 204
    assert login("guest").post(accept_path(i)).status_code == 404


def test_audit_isolation_and_rollback(login: LOGIN) -> None:
    c = login("admin")
    uid = c.get("/api/v1/me").json()["id"]
    b = ROOT + "/" + c.get(ROOT).json()[1]["id"]
    for path in (A, b):
        assert (
            c.post(path + "/vendors", json={"name": "Secret input"}).status_code == 201
        )
    assert c.post(A + "/vendors", json={"name": "Secret input"}).status_code == 409
    assert c.patch(A, json={"name": "Edited"}).status_code == 200
    events = A + "/audit-events"
    first, second = c.get(events).json()
    assert first["action"] == "organization.updated"
    assert second["actor_user_id"] == uid
    assert second["organization_id"] == A.split("/")[-1]
    assert set(second) == {
        "id",
        "actor_user_id",
        "organization_id",
        "created_at",
        "action",
        "resource_type",
        "resource_id",
    }
    assert c.get(events + "?limit=1&offset=1").json() == [second]
    assert c.get(events + "?action=vendor.created").json() == [second]
    assert "Secret input" not in c.get(events).text


def test_membership_unique_and_seed(login: LOGIN, db: Session) -> None:
    c = login("owner")
    assert c.delete(A + "/members/" + member_id(c, "VIEWER")).status_code == 204
    seed(db, claim_demo=True)
    db.flush()
    assert [
        db.scalar(select(func.count()).select_from(m)) for m in (User, Membership)
    ] == [5, 7]
    assert login("viewer").get(A).status_code == 404
    row = db.scalars(select(Membership)).first()
    assert row
    db.add(
        Membership(
            organization_id=row.organization_id, user_id=row.user_id, role="MEMBER"
        )
    )
    with pytest.raises(IntegrityError, match="UniqueViolation"):
        db.flush()


def test_audit_failure_rolls_back(login: LOGIN, db: Session) -> None:
    c = login("owner")
    db.execute(
        text(
            "ALTER TABLE audit_events ADD CONSTRAINT simulate_failure CHECK (action <> 'vendor.created')"
        )
    )
    db.commit()
    before = c.get(A + "/vendors").json()
    assert c.post(A + "/vendors", json={"name": "Rollback"}).status_code == 422
    assert c.get(A + "/vendors").json() == before
    assert c.get(A + "/audit-events").json() == []


@pytest.fixture
def separate_database() -> Iterator[Engine]:
    yield from disposable()


def test_parallel_transfers(separate_database: Engine) -> None:
    def request_session() -> Iterator[Session]:
        with Session(separate_database, expire_on_commit=False) as unit:
            yield unit

    barrier = Barrier(2)
    app.dependency_overrides[session] = request_session
    try:
        with Session(separate_database) as db, TestClient(app) as c:
            seed(db)
            db.commit()
            owner = db.scalar(select(User).where(User.email == "owner@example.com"))
            assert owner
            token = sign_in(c, db, owner)
            # Initialize the route schema before concurrent first use.
            assert (
                c.post(
                    A + "/transfer-ownership", json={"membership_id": str(uuid4())}
                ).status_code
                == 404
            )
            targets = [member_id(c, role) for role in ("MEMBER", "VIEWER")]

            def transfer_to(target: str) -> int:
                with TestClient(app) as peer:
                    barrier.wait(timeout=10)
                    return peer.post(
                        A + "/transfer-ownership",
                        json={"membership_id": target},
                        headers={"Authorization": "Bearer " + token},
                    ).status_code

            with ThreadPoolExecutor(max_workers=2) as pool:
                assert sorted(pool.map(transfer_to, targets)) == [200, 403]
            owners = [m for m in c.get(A + "/members").json() if m["role"] == "OWNER"]
            assert len(owners) == 1 and owners[0]["id"] in targets
            assert len(c.get(A + "/audit-events").json()) == 1
    finally:
        app.dependency_overrides.clear()


def test_only_own_active_roles(login: LOGIN) -> None:
    c = login("member")
    rows = c.get("/api/v1/me/memberships").json()
    assert {r["role"] for r in rows} == {"MEMBER", "VIEWER"}
    assert all(set(r) == {"role", "organization_id"} for r in rows)
    assert c.get("/api/v1/me/memberships?limit=1&offset=1").json() == rows[1:]
    assert login("guest").get("/api/v1/me/memberships").json() == []
    owner = login("owner")
    assert owner.get(A + "/members").json()[0]["display_name"]
    owner.delete(A + "/members/" + member_id(owner, "MEMBER"))
    assert [
        r["role"] for r in login("member").get("/api/v1/me/memberships").json()
    ] == ["VIEWER"]


def test_renewal_context(login: LOGIN, db: Session) -> None:
    from datetime import date

    seed(db, reference=date(2027, 1, 1))
    db.commit()
    c = login("owner")
    row = c.get(A + "/renewals?as_of=2027-01-01").json()[0]
    contract = c.get(A + "/subscriptions/" + row["subscription_id"]).json()
    for key in ("vendor_id", "billing_frequency"):
        assert row[key] == contract[key]
