from datetime import date, datetime, timedelta
from decimal import Decimal
from time import perf_counter
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Membership, Plan, Subscription, User
from app.seed import seed
from tests.conftest import sign_in

ROOT = "/api/v1/organizations"
A = ROOT + "/f5b85039-8d7e-5ef6-b748-a3a88f90beea"
REF = date(2027, 1, 1)
SUMMARY = "/analytics/summary?as_of=2027-01-01"


def post(c: TestClient, path: str, **body: Any) -> dict[str, Any]:
    response = c.post(path, json=body)
    assert response.status_code == 201, response.text
    return dict(response.json())


def setup(c: TestClient, slug: str = "test") -> tuple[str, str, str]:
    path = ROOT + "/" + post(c, ROOT, name="Synthetic", slug=slug)["id"]
    return (
        path,
        post(c, path + "/vendors", name="One")["id"],
        post(c, path + "/departments", name="Team")["id"],
    )


def plan(
    c: TestClient,
    path: str,
    vendor: str,
    name: str = "Plan",
    price: str = "100",
    freq: str = "ANNUAL",
    currency: str = "AUD",
    model: str = "FLAT_RATE",
) -> str:
    return str(
        post(
            c,
            path + "/plans",
            name=name,
            vendor_id=vendor,
            pricing_model=model,
            default_unit_price=price,
            currency=currency,
            billing_frequency=freq,
        )["id"]
    )


def contract(
    c: TestClient,
    path: str,
    vendor: str,
    pid: str,
    name: str = "Contract",
    start: str = "2026-01-01",
    **kw: Any,
) -> dict[str, Any]:
    return post(
        c,
        path + "/subscriptions",
        name=name,
        vendor_id=vendor,
        plan_id=pid,
        start_date=start,
        **kw,
    )


def test_manual_reconciliation(client: TestClient) -> None:
    c = client
    p, v, d = setup(c)
    assert c.get(p + SUMMARY).json()["totals_by_currency"] == []
    w = post(c, p + "/vendors", name="Two")["id"]
    a = contract(
        c,
        p,
        v,
        plan(c, p, v, "Seat", "20", "MONTHLY", "AUD", "PER_SEAT"),
        "A",
        quantity=10,
        department_id=d,
    )
    b = contract(c, p, v, plan(c, p, v, "Annual", "1200"), "B", department_id=d)
    q = contract(c, p, w, plan(c, p, w, "Quarter", "600", "QUARTERLY"), "C")
    assert [
        (r["period_amount"], r["monthly_equivalent"], r["annualized_cost"])
        for r in (a, b, q)
    ] == [
        ("200.00", "200.00", "2400.00"),
        ("1200.00", "100.00", "1200.00"),
        ("600.00", "200.00", "2400.00"),
    ]
    result = c.get(p + SUMMARY).json()
    assert result["totals_by_currency"] == [
        {
            "currency": "AUD",
            "monthly_equivalent": "500.00",
            "annualized_cost": "6000.00",
        }
    ]
    assert result["purchased_seats"] == 10
    assert result["renewals_by_currency"] == [{"currency": "AUD", "amount": "2000.00"}]
    for dimension in ("vendor", "department"):
        rows = c.get(
            p + "/analytics/spend-by-" + dimension + "?as_of=2027-01-01"
        ).json()
        assert rows == result["by_" + dimension]
        assert [r["annualized_cost"] for r in rows] == ["3600.00", "2400.00"]
    assert result["by_department"][1]["name"] == "Unallocated"
    assert sorted(
        r["amount"] for r in c.get(p + "/renewals?as_of=2027-01-01&days=7").json()
    ) == ["1200.00", "200.00", "600.00"]


def test_mixed_and_aggregate_rounding(client: TestClient) -> None:
    c = client
    p, v, _ = setup(c)
    pid = plan(c, p, v)
    for n in range(3):
        assert contract(c, p, v, pid, str(n))["monthly_equivalent"] == "8.33"
    contract(c, p, v, plan(c, p, v, "US", "19.99", "MONTHLY", "USD"))
    contract(c, p, v, plan(c, p, v, "JP", "1200", "ANNUAL", "JPY"))
    totals = c.get(p + SUMMARY).json()["totals_by_currency"]
    assert [
        (r["currency"], r["annualized_cost"], r["monthly_equivalent"]) for r in totals
    ] == [
        ("AUD", "300.00", "25.00"),
        ("JPY", "1200", "100"),
        ("USD", "239.88", "19.99"),
    ]


@pytest.mark.parametrize(
    ("price", "code"),
    [
        ("-1", "AUD"),
        ("0.001", "USD"),
        ("1.00", "JPY"),
        ("1", "XXX"),
        ("NaN", "AUD"),
        ("1000000000", "EUR"),
        (19.99, "GBP"),
    ],
)
def test_invalid_prices(client: TestClient, price: object, code: str) -> None:
    p, v, _ = setup(client)
    assert (
        client.post(
            p + "/plans",
            json=dict(
                vendor_id=v,
                name="Invalid",
                pricing_model="FLAT_RATE",
                currency=code,
                billing_frequency="MONTHLY",
                default_unit_price=price,
            ),
        ).status_code
        == 422
    )


def test_invalid_terms(client: TestClient) -> None:
    p, v, _ = setup(client)
    pid = plan(client, p, v)
    for patch in (
        {"quantity": 2},
        {"quantity": 0},
        {"quantity": 1000001},
        {"quantity": True},
        {"auto_renew": False},
        {"end_date": "2026-01-01"},
        {"start_date": "2026-02-30"},
    ):
        assert (
            client.post(
                p + "/subscriptions",
                json={
                    "vendor_id": v,
                    "name": "X",
                    "plan_id": pid,
                    "start_date": "2026-01-01",
                    **patch,
                },
            ).status_code
            == 422
        )
    assert client.get(p + "/subscriptions").json() == []


def test_dates_and_search(client: TestClient) -> None:
    c = client
    p, v, d = setup(c)
    pid = plan(c, p, v, freq="MONTHLY")
    contract(c, p, v, pid, "Tool 30", "2027-01-30", department_id=d)
    contract(c, p, v, pid, "Tool 31", "2027-01-31")
    assert c.get(p + "/renewals?as_of=2027-01-01&until=2027-02-28").json() == []
    rows = c.get(p + "/renewals?as_of=2027-02-28&until=2027-04-01").json()
    assert [r["renewal_date"] for r in rows] == [
        "2027-02-28",
        "2027-02-28",
        "2027-03-30",
        "2027-03-31",
    ]
    assert c.get(p + "/renewals?as_of=2027-01-01&until=2027-01-01").status_code == 422
    assert c.get(p + "/renewals?days=0").status_code == 422
    assert c.get(p + SUMMARY + "&days=30&until=2027-03-01").status_code == 422
    query = (
        p
        + "/subscriptions?as_of=2027-02-28&search=tool&renew_within=7&status=ACTIVE&currency=AUD&billing_frequency=MONTHLY&vendor_id="
        + v
    )
    assert c.get(query + "&limit=1&offset=1").json()[0]["name"] == "Tool 31"
    assert len(c.get(query + "&department_id=" + d).json()) == 1
    assert c.get(p + "/subscriptions?status=INVALID").status_code == 422


def test_lifecycle(client: TestClient) -> None:
    c = client
    p, v, _ = setup(c)
    pid = plan(c, p, v, freq="MONTHLY")
    today = datetime.now(ZoneInfo("Australia/Sydney")).date()
    tomorrow = today + timedelta(days=1)
    fixed = contract(
        c,
        p,
        v,
        pid,
        "Fixed",
        today.isoformat(),
        end_date=tomorrow.isoformat(),
        auto_renew=False,
    )
    assert fixed["next_renewal"] is None
    path = p + "/subscriptions/" + fixed["id"]
    assert c.get(path + "?as_of=" + tomorrow.isoformat()).json()["status"] == "EXPIRED"
    scheduled = contract(c, p, v, pid, "Later", tomorrow.isoformat())
    assert scheduled["status"] == "SCHEDULED"
    assert (
        c.get(
            p + "/subscriptions/" + scheduled["id"] + "?as_of=" + tomorrow.isoformat()
        ).json()["status"]
        == "ACTIVE"
    )
    row = contract(c, p, v, pid, start=today.isoformat())
    path = p + "/subscriptions/" + row["id"]
    assert (
        c.post(path + "/cancel", json={"effective_date": tomorrow.isoformat()}).json()[
            "status"
        ]
        == "CANCELLATION_SCHEDULED"
    )
    assert (
        c.get(path + "?as_of=" + tomorrow.isoformat()).json()["status"] == "CANCELLED"
    )
    assert c.get(p + "/analytics/summary").json()["scheduled_cancellation_count"] == 1
    assert c.post(path + "/resume").json()["status"] == "ACTIVE"
    assert c.post(path + "/cancel", json={}).json()["status"] == "CANCELLED"
    assert c.post(path + "/resume").status_code == 409
    assert c.post(path + "/cancel", json={}).status_code == 409
    assert c.patch(path, json={"quantity": 1}).status_code == 409
    assert c.get(p + "/analytics/summary").json()["active_count"] == 1


def test_price_history_and_rollback(client: TestClient, db: Session) -> None:
    c = client
    p, v, d = setup(c)
    pid = plan(c, p, v, price="12", model="PER_SEAT")
    row = contract(c, p, v, pid, start="2020-01-01")
    path = p + "/subscriptions/" + row["id"]
    assert (
        c.patch(p + "/plans/" + pid, json={"default_unit_price": "15"}).status_code
        == 200
    )
    assert c.get(path).json()["unit_price"] == "12.00"
    result = c.patch(
        path,
        json={
            "unit_price": "14",
            "quantity": 4,
            "department_id": d,
            "end_date": "2099-01-01",
            "auto_renew": False,
        },
    )
    assert result.json()["period_amount"] == "56.00"
    assert c.get(p + SUMMARY).json()["upcoming_renewal_count"] == 0
    events = p + "/audit-events?resource_type=subscription"
    log = c.get(events).json()
    assert log[0]["changes"]["unit_price"] == {"before": "12.00", "after": "14.00"}
    assert log[0]["changes"]["quantity"]["after"] == "4"
    assert log[0]["actor_user_id"] == c.get("/api/v1/me").json()["id"]
    db.execute(
        text(
            "ALTER TABLE audit_events ADD CONSTRAINT simulated CHECK (action <> 'subscription.updated') NOT VALID"
        )
    )
    db.commit()
    assert c.patch(path, json={"unit_price": "17"}).status_code == 409
    assert c.get(path).json()["unit_price"] == "14.00"
    assert c.get(events).json() == log


def switch(c: TestClient, db: Session, account: str) -> None:
    user = db.scalar(select(User).where(User.email == account + "@example.com"))
    assert user
    sign_in(c, db, user)


def test_roles_and_isolation(http: TestClient, db: Session) -> None:
    c = http
    seed(db, reference=REF)
    db.commit()
    assert c.get(A + SUMMARY).status_code == 401
    switch(c, db, "admin")
    b = ROOT + "/" + c.get(ROOT).json()[1]["id"]
    plan_row = c.get(A + "/plans").json()[0]
    vendor = plan_row["vendor_id"]
    plan_url = A + "/plans/" + plan_row["id"]
    row = c.get(A + "/subscriptions").json()[0]
    item = A + "/subscriptions/" + row["id"]
    assert c.patch(plan_url, json={"active": False}).status_code == 200
    assert (
        c.post(
            A + "/subscriptions",
            json={
                "vendor_id": vendor,
                "plan_id": plan_row["id"],
                "start_date": "2027-01-01",
                "name": "Inactive",
            },
        ).status_code
        == 409
    )
    assert c.patch(plan_url, json={"active": True}).status_code == 200
    assert c.get(b + "/subscriptions/" + row["id"]).status_code == 404
    assert c.get(b + "/plans/" + plan_row["id"]).status_code == 404
    assert c.get(b + "/subscriptions?vendor_id=" + vendor).json() == []
    assert c.get(b + SUMMARY).json()["purchased_seats"] == 76
    assert c.get(A + SUMMARY).json()["purchased_seats"] == 70
    for account in ("viewer", "member"):
        switch(c, db, account)
        for suffix in (
            "/plans",
            "/subscriptions",
            "/renewals",
            SUMMARY,
            "/analytics/spend-by-department",
            "/analytics/spend-by-vendor",
        ):
            assert c.get(A + suffix).status_code == 200
        assert c.patch(plan_url, json={"name": "Bad"}).status_code == 403
        assert c.patch(item, json={"unit_price": "0"}).status_code == 403
        assert c.post(item + "/cancel", json={}).status_code == 403
        assert c.get(item).json()["unit_price"] == row["unit_price"]
    user_id = UUID(c.get("/api/v1/me").json()["id"])
    db.execute(
        update(Membership).where(Membership.user_id == user_id).values(active=False)
    )
    db.commit()
    assert c.get(A + SUMMARY).status_code == 404
    switch(c, db, "guest")
    for suffix in ("/plans", "/subscriptions", "/renewals", SUMMARY):
        assert c.get(A + suffix).status_code == 404
    switch(c, db, "viewer")
    db.execute(
        update(User).where(User.email == "viewer@example.com").values(active=False)
    )
    db.commit()
    assert c.get(A + SUMMARY).status_code == 401


def test_relational_guards(client: TestClient, db: Session) -> None:
    c = client
    p, v, d = setup(c)
    b, w, foreign = setup(c, "other")
    pid = plan(c, p, v)
    remote = plan(c, b, w)
    sibling = post(c, p + "/vendors", name="Sibling")["id"]
    model = contract(c, p, v, pid, department_id=d)
    for changes in (
        {"vendor_id": w},
        {"department_id": foreign},
        {"plan_id": remote},
        {"vendor_id": sibling},
    ):
        body = {
            "name": "Invalid",
            "vendor_id": v,
            "plan_id": pid,
            "start_date": "2026-01-01",
            **changes,
        }
        assert c.post(p + "/subscriptions", json=body).status_code == 404
        with (
            pytest.raises(IntegrityError, match="ForeignKeyViolation"),
            db.begin_nested(),
        ):
            db.execute(
                update(Subscription)
                .where(Subscription.id == UUID(model["id"]))
                .values(**{k: UUID(value) for k, value in changes.items()})
            )
    for values in (
        {"quantity": 2},
        {"unit_price": Decimal("0.001")},
        {"unit_price": Decimal("-1")},
        {"currency": "XXX"},
    ):
        with pytest.raises(IntegrityError, match="CheckViolation"), db.begin_nested():
            db.execute(update(Subscription).values(**values))
    assert len(c.get(p + "/subscriptions").json()) == 1


def test_seed_and_windows(db: Session, http: TestClient) -> None:
    seed(db, reference=REF)
    db.commit()
    seed(db, reference=date(2030, 1, 1))
    db.commit()
    assert db.scalar(select(func.count()).select_from(Subscription)) == 45
    assert db.scalar(select(func.count()).select_from(Plan)) == 45
    switch(http, db, "owner")
    summary = http.get(A + SUMMARY).json()
    assert summary["total_count"] == 15 and summary["active_count"] == 12
    assert (
        summary["purchased_seats"] == 70
        and summary["scheduled_cancellation_count"] == 1
    )
    assert summary["totals_by_currency"][0] == {
        "currency": "AUD",
        "annualized_cost": "24097.60",
        "monthly_equivalent": "2008.13",
    }
    assert summary["renewals_by_currency"] == [
        {"currency": "AUD", "amount": "3389.80"},
        {"currency": "USD", "amount": "444.00"},
    ]
    for days in (7, 30, 90):
        events = http.get(
            A + f"/renewals?as_of=2027-01-01&days={days}&limit=100"
        ).json()
        assert (
            len(events)
            == http.get(A + SUMMARY + f"&days={days}").json()["upcoming_renewal_count"]
        )
        assert len(events) == len(
            {(e["subscription_id"], e["renewal_date"]) for e in events}
        )
        if days == 7:
            assert len(events) == 4


def test_query_budget(client: TestClient, db: Session, database: Engine) -> None:
    c = client
    p, v, _ = setup(c)
    pid = plan(c, p, v, freq="MONTHLY", price="19.99")
    db.execute(
        text("""INSERT INTO subscriptions
        (organization_id,vendor_id,plan_id,name,pricing_model,quantity,unit_price,currency,billing_frequency,start_date,auto_renew)
        SELECT organization_id,vendor_id,id,'Tool '||n,pricing_model,1,default_unit_price,currency,billing_frequency,'2026-01-01',true
        FROM plans CROSS JOIN generate_series(1,1000) n WHERE id=:pid"""),
        {"pid": pid},
    )
    db.commit()
    statements = []

    def record(*args: object) -> None:
        statements.append(str(args[2]))

    event.listen(database, "before_cursor_execute", record)
    try:
        for endpoint in ("/subscriptions?limit=25&offset=500", SUMMARY):
            statements.clear()
            start = perf_counter()
            response = c.get(p + endpoint)
            elapsed = perf_counter() - start
            print(f"{endpoint} {len(statements)} statements, {elapsed * 1000:.2f} ms")
            assert response.status_code == 200
            if endpoint == SUMMARY:
                assert response.json()["total_count"] == 1000
                assert (
                    response.json()["totals_by_currency"][0]["annualized_cost"]
                    == "239880.00"
                )
            else:
                assert len(response.json()) == 25
                assert any("LIMIT" in sql and "OFFSET" in sql for sql in statements)
            assert 0 < len(statements) <= 7
    finally:
        event.remove(database, "before_cursor_execute", record)
