from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, timedelta
from decimal import Decimal
from threading import Barrier
from uuid import UUID, uuid4, uuid5

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from alembic import command
from app.db.session import session
from app.licences.report import ratio, report
from app.main import app
from app.models import Assignment, AuditEvent, Employee, Observation, Subscription, User
from app.seed import seed
from tests.conftest import disposable, sign_in

ORG = UUID("f5b85039-8d7e-5ef6-b748-a3a88f90beea")
ROOT = "/api/v1/organizations/" + str(ORG)
DAY = date(2027, 1, 1)
AS = "?as_of=2027-01-01"
DATE = {"effective_on": str(DAY)}
STAFF = ROOT + "/employees"
AN = ROOT + "/analytics/licence-utilization"


def sid(vendor: str = "Slack", plan: str = "Collaboration") -> UUID:
    return uuid5(uuid5(uuid5(ORG, "vendor/" + vendor), "synthetic/" + plan), "contract")


def person(i: int) -> str:
    return str(uuid5(ORG, f"employee/{i}"))


S = ROOT + "/subscriptions/" + str(sid())
A = S + "/assignments"


def login(db: Session, http: TestClient, user: str = "admin") -> str:
    account = db.scalars(select(User).where(User.email == user + "@example.com")).one()
    return sign_in(http, db, account)


@pytest.fixture
def manager(db: Session, http: TestClient) -> TestClient:
    seed(db, reference=DAY)
    login(db, http)
    return http


def test_directory(manager: TestClient, db: Session) -> None:
    c = manager
    body = dict(
        name="Example Person",
        reference="ref-3",
        work_email="TEST@example.com",
        job_title="Analyst",
        start_date="2025-01-01",
    )
    res = c.post(STAFF, json=body)
    assert res.status_code == 201
    row = res.json()
    assert row["work_email"] == "test@example.com" and row["reference"] == "REF-3"
    assert (
        c.patch(
            STAFF + "/" + row["id"], json={"status": "ON_LEAVE", "job_title": "Lead"}
        ).json()["status"]
        == "ON_LEAVE"
    )
    assert (
        c.get(STAFF + "?search=REF-3&status=ON_LEAVE").json()[0]["job_title"] == "Lead"
    )
    other = c.get("/api/v1/organizations").json()[1]["id"]
    assert (
        c.post("/api/v1/organizations/" + other + "/employees", json=body).status_code
        == 201
    )
    foreign = c.get("/api/v1/organizations/" + other + "/departments").json()[0]["id"]
    assert (
        c.patch(STAFF + "/" + row["id"], json={"department_id": foreign}).status_code
        == 404
    )
    assert c.post(STAFF, json={**body, "reference": "new"}).status_code == 409
    assert "test@example.com" not in c.get(ROOT + "/audit-events").text


def test_allocation_and_history(manager: TestClient) -> None:
    c = manager
    data = dict(**DATE, employee_id=person(25))
    result = c.post(A, json=data)
    assert result.status_code == 201
    key = result.json()["id"]
    assert c.post(A, json=data).status_code == 409
    assert len(c.get(A + AS + "&limit=100").json()) == 17
    assert (
        c.post(ROOT + "/assignments/" + key + "/revoke", json=DATE).status_code == 200
    )
    assert len(c.get(A + AS).json()) == 16
    past = c.get(A + AS + "&history=true").json()
    assert any(x["id"] == key and not x["current_seat"] for x in past)
    assert c.post(A, json=data).status_code == 201


def test_capacity_minimum_and_closed_contracts(manager: TestClient) -> None:
    c = manager
    assert "Release 1" in c.patch(S, json={"quantity": 15}).json()["detail"]
    assert "minimum" in c.patch(S, json={"quantity": 17}).json()["detail"]
    body = dict(**DATE, employee_id=person(25))
    for vendor, plan in [
        ("Notion", "Archive"),
        ("Zoom", "Meetings"),
        ("GitHub", "Pilot"),
        ("Slack", "Temporary"),
        ("Salesforce", "CRM"),
    ]:
        assert (
            c.post(
                ROOT + "/subscriptions/" + str(sid(vendor, plan)) + "/assignments",
                json=body,
            ).status_code
            == 409
        )
    assert (
        c.post(S + "/cancel", json={"effective_date": "2099-01-01"}).status_code == 200
    )
    assert len(c.get(A + AS).json()) == 16
    assert c.get(A + "?as_of=2099-01-01").json() == []
    assert len(c.get(A + "?as_of=2099-01-01&history=true").json()) == 16


def test_offboard_rollback_and_bulk_audit(manager: TestClient) -> None:
    c = manager
    url = STAFF + "/" + person(0)
    seats = c.get(url + "/assignments" + AS).json()
    assert len(seats) == 6
    before = c.get(ROOT + "/audit-events").json()
    assert (
        c.post(
            url + "/offboard",
            json={**DATE, "revoke_ids": [seats[0]["id"], str(uuid4())]},
        ).status_code
        == 409
    )
    assert c.get(url + AS).json()["status"] == "ACTIVE"
    assert c.get(ROOT + "/audit-events").json() == before
    assert (
        c.post(url + "/offboard", json={**DATE, "revoke_ids": [seats[0]["id"]]}).json()[
            "released"
        ]
        == 1
    )
    assert c.get(url + AS).json()["assigned"] == 5
    assert all(
        r["classification"] == "DEPARTED_EMPLOYEE"
        for r in c.get(url + "/assignments" + AS).json()
    )
    assert c.post(A, json={**DATE, "employee_id": person(0)}).status_code == 409
    assert (
        c.post(
            STAFF + "/" + person(1) + "/offboard", json={**DATE, "revoke_all": True}
        ).json()["released"]
        == 6
    )
    actions = [e["action"] for e in c.get(ROOT + "/audit-events").json()]
    assert (
        actions.count("assignment.revoked") == 7
        and actions.count("employee.offboarded") == 2
    )
    assert c.get(STAFF + "/" + person(4) + AS).json()["assigned"] > 0


def test_privacy_and_scope(manager: TestClient, db: Session) -> None:
    c = manager
    other = c.get("/api/v1/organizations").json()[1]["id"]
    foreign = c.get("/api/v1/organizations/" + other + "/employees").json()[0]["id"]
    assert c.post(A, json={**DATE, "employee_id": foreign}).status_code == 404
    assert c.get(STAFF + "/" + foreign).status_code == 404
    for role in ("member", "viewer"):
        login(db, c, role)
        for path in (STAFF, A, STAFF + "/" + person(0), S + "/scenario?proposed=18"):
            assert c.get(path).status_code == 403
        assert c.post(A, json={**DATE, "employee_id": person(20)}).status_code == 403
        result = c.get(AN + AS)
        assert (
            result.status_code == 200
            and "employee_id" not in result.text
            and "example.com" not in result.text
            and "last_activity" not in result.text
        )
    login(db, c, "guest")
    assert c.get(AN).status_code == 404


def test_evidence_precedence_and_time(manager: TestClient) -> None:
    c = manager
    rows = c.get(A + AS).json()
    assert {r["classification"] for r in rows} == {
        "NEW_ASSIGNMENT",
        "UNKNOWN",
        "DEPARTED_EMPLOYEE",
        "STALE_EVIDENCE",
        "RECENTLY_ACTIVE",
        "INACTIVE_CANDIDATE",
    }
    assert not any(
        r["classification"] == "INACTIVE_CANDIDATE"
        for r in c.get(A + AS + "&days=90").json()
    )
    key = next(r["id"] for r in rows if r["employee_id"] == person(7))
    url = ROOT + "/assignments/" + key + "/observations"
    assert (
        c.post(
            url,
            json=dict(
                coverage_start="2026-12-03",
                coverage_end="2027-01-02",
                observed_on="2027-01-02",
            ),
        ).status_code
        == 201
    )

    def status(on: str) -> str:
        return str(
            next(
                r["classification"]
                for r in c.get(A + "?as_of=" + on).json()
                if r["id"] == key
            )
        )

    assert status("2027-01-01") == "UNKNOWN"
    assert status("2027-01-02") == "INACTIVE_CANDIDATE"
    assert status("2027-01-03") == "UNKNOWN"
    assert status("2027-01-10") == "STALE_EVIDENCE"


def test_independent_twenty_seat_example(manager: TestClient, db: Session) -> None:
    slack = db.get_one(Subscription, sid())
    sample = Subscription(
        organization_id=ORG,
        name="Independent",
        unit_price=Decimal("15"),
        quantity=20,
        start_date=date(2025, 1, 1),
        plan_id=slack.plan_id,
        vendor_id=slack.vendor_id,
        currency="AUD",
        billing_frequency="MONTHLY",
        pricing_model="PER_SEAT",
        auto_renew=True,
        minimum_seats=18,
        reduction_policy="RENEWAL",
    )
    db.add(sample)
    db.flush()
    for i in range(16):
        a = Assignment(
            organization_id=ORG,
            assigned_on=date(2026, 1, 1),
            source="SYNTHETIC",
            employee_id=UUID(person(i + 3)),
            subscription_id=sample.id,
        )
        db.add(a)
        db.flush()
        if i < 14:
            db.add(
                Observation(
                    organization_id=ORG,
                    assignment_id=a.id,
                    observed_on=DAY,
                    coverage_start=DAY - timedelta(days=60),
                    coverage_end=DAY,
                    last_activity=DAY if i < 12 else None,
                    source="SYNTHETIC",
                )
            )
    db.commit()
    r = manager.get(AN + AS + "&subscription_id=" + str(sample.id)).json()
    t = r["totals"]
    assert [
        t[k]
        for k in (
            "purchased",
            "assigned",
            "unassigned",
            "recent",
            "inactive",
            "unknown",
            "usable",
            "utilization",
            "coverage",
        )
    ] == [20, 16, 4, 12, 2, 2, 14, "80.0", "87.5"]
    assert r["amounts"] == [
        dict(
            currency="AUD",
            contracted_monthly="300.00",
            contracted_annual="3600.00",
            unassigned_monthly="60.00",
            unassigned_annual="720.00",
            review_monthly="30.00",
            review_annual="360.00",
            eligible_monthly="30.00",
            eligible_annual="360.00",
        )
    ]
    assert r["items"][0]["eligible_seats"] == 2
    url = ROOT + "/subscriptions/" + str(sample.id) + "/scenario" + AS + "&proposed="
    assert manager.get(url + "17").status_code == 409
    assert manager.get(url + "18").json()["proposed_annual"] == "3240.00"
    assert db.get_one(Subscription, sample.id).quantity == 20


def test_currency_and_rollups(manager: TestClient, db: Session) -> None:
    assert ratio(0, 0) is None
    r = manager.get(AN + AS + "&group_by=vendor").json()
    assert sum(x["assigned"] for x in r["groups"]) == 57
    assert r["totals"]["purchased"] == 70
    assert [(x["currency"], x["unassigned_annual"]) for x in r["amounts"]] == [
        ("AUD", "1959.52"),
        ("USD", "288.00"),
    ]
    rows = {x["vendor"]: x for x in r["items"]}
    assert "Notion" not in rows
    assert rows["Figma"]["amounts"]["unassigned_monthly"] == "8.33"
    assert rows["Jira"]["amounts"]["unassigned_annual"] == "0.00"
    assert rows["Figma"]["eligible_seats"] == 0
    assert (
        manager.patch(
            S + "/seat-terms", json={"minimum_seats": 19, "reduction_policy": "RENEWAL"}
        ).status_code
        == 200
    )
    seed(db, reference=DAY)
    db.commit()
    assert (
        report(db, ORG, DAY, "30", subscription_id=sid()).items[0].eligible_seats == 1
    )
    assert db.scalar(select(func.count()).select_from(Employee)) == 78
    assert "seat_terms_changed" in manager.get(ROOT + "/audit-events").text


def test_database_rejects_overlap(manager: TestClient, db: Session) -> None:
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(
            Assignment(
                organization_id=ORG,
                employee_id=UUID(person(0)),
                subscription_id=sid(),
                assigned_on=DAY - timedelta(days=6),
                revoked_on=DAY,
                revoked_by=db.scalars(select(User.id)).first(),
                source="SYNTHETIC",
            )
        )
        db.flush()


def test_competing_writers() -> None:
    with contextmanager(disposable)() as engine:

        def api_session() -> Iterator[Session]:
            with Session(engine, expire_on_commit=False) as db:
                yield db

        app.dependency_overrides[session] = api_session
        try:
            with Session(engine) as db, TestClient(app) as c:
                seed(db, reference=DAY)
                db.commit()
                token = login(db, c)
                assert c.get(A + AS).status_code == 200

                def race(kind: str) -> list[int]:
                    barrier = Barrier(2)

                    def run(i: int) -> int:
                        with TestClient(app) as peer:
                            headers = {"Authorization": "Bearer " + token}
                            barrier.wait(timeout=10)
                            if kind == "reduce" and i:
                                return peer.patch(
                                    S, json={"quantity": 18}, headers=headers
                                ).status_code
                            eid = person(
                                20
                                if kind == "duplicate"
                                else (21 + i if kind == "last" else 24)
                            )
                            return peer.post(
                                A, json=dict(**DATE, employee_id=eid), headers=headers
                            ).status_code

                    with ThreadPoolExecutor(2) as pool:
                        codes = sorted(pool.map(run, [0, 1]))
                        print(kind, codes)
                        return codes

                assert race("duplicate") == [201, 409]
                assert c.patch(S, json={"quantity": 18}).status_code == 200
                assert race("last") == [201, 409]
                assert c.patch(S, json={"quantity": 19}).status_code == 200
                assert race("reduce") in ([200, 409], [201, 409])
                assert len(c.get(A + AS).json()) == c.get(S + AS).json()["quantity"]
        finally:
            app.dependency_overrides.clear()


def test_upgrade_from_four() -> None:
    with contextmanager(disposable)() as engine:
        with Session(engine) as db:
            seed(db, reference=DAY)
            db.add(
                AuditEvent(
                    organization_id=ORG,
                    actor_user_id=db.scalars(select(User.id)).first(),
                    action="subscription.updated",
                    resource_type="subscription",
                    resource_id=sid(),
                )
            )
            db.commit()
        config = Config("alembic.ini")
        command.downgrade(config, "7f8f028843a6")

        def snapshot() -> list[list[tuple[object, ...]]]:
            with engine.connect() as conn:
                return [
                    [
                        tuple(r)
                        for r in conn.execute(
                            text("SELECT " + cols + " FROM " + table + " ORDER BY id")
                        )
                    ]
                    for table, cols in [
                        (
                            "subscriptions",
                            "id,unit_price,quantity,currency,billing_frequency,start_date,end_date",
                        ),
                        ("memberships", "*"),
                        ("audit_events", "*"),
                    ]
                ]

        before = snapshot()
        command.upgrade(config, "head")
        assert snapshot() == before
        with Session(engine) as db:
            assert not db.scalar(select(Employee.id)) and not db.scalar(
                select(Assignment.id)
            )
        command.check(config)


def test_future_booking_and_available_employees(manager: TestClient) -> None:
    c = manager
    assert (
        c.post(
            A, json={"effective_on": "2027-01-02", "employee_id": person(25)}
        ).status_code
        == 201
    )
    choices = c.get(STAFF + AS + "&available_for=" + str(sid())).json()
    assert len(choices) == 9
    assert not {person(25), person(0)}.intersection(r["id"] for r in choices)
    assert (
        c.patch(
            S + "/seat-terms", json={"minimum_seats": 1, "reduction_policy": "RENEWAL"}
        ).status_code
        == 200
    )
    r = c.get(AN + AS + "&subscription_id=" + str(sid())).json()["items"][0]
    assert (r["unassigned"], r["reserved"], r["eligible_seats"]) == (4, 1, 3)
