"""All data and source controls share one read-only, repeatable snapshot."""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from analytics.schema import MODEL, ROOT, D, Dataset, Row
from app.access import require
from app.auth import current
from app.finance.calculations import costs, next_due
from app.finance.reports import summary
from app.finance.service import state as status_on
from app.licences.report import eligibility, report
from app.models import Membership, Organization, Subscription


def read(
    db: Session, slug: str, day: date, token: str
) -> tuple[Dataset, dict[tuple[str, str, str], D]]:
    db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
    actor = current(
        db, HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    )
    membership = db.scalar(
        select(Membership)
        .join(Organization)
        .where(
            Organization.slug == slug, Membership.user_id == actor.id, Membership.active
        )
    )
    if not membership:
        raise PermissionError("No active membership")
    for permission in ("finance", "licences", "audit"):
        require(membership.role, permission)
    return extract(db, membership.organization_id, day)


def extract(
    db: Session, org: UUID, day: date
) -> tuple[Dataset, dict[tuple[str, str, str], D]]:
    end = day + timedelta(days=90)

    def sql(name: str) -> list[Row]:
        return [
            dict(r)
            for r in db.execute(
                text((ROOT / "sql" / (name + ".sql")).read_text()),
                dict(org=org, day=day),
            ).mappings()
        ]

    entity = db.get(Organization, org)
    assert entity
    source = summary(db, org, day, end)
    licence = report(db, org, day, "30", limit=source.total_count)
    seats = {x.id: x for x in licence.items}
    expected: dict[tuple[str, str, str], D] = {}

    def control(
        code: str, name: str, value: str | int, scope: str = "Portfolio"
    ) -> None:
        expected[code, name, scope] = D(value)

    rows = sql("controls")
    if (
        sum(r["contracts"] for r in rows) != source.total_count
        or sum(r["active"] for r in rows) != source.active_count
    ):
        raise ValueError("Operational counts disagree")
    codes = [r["currency"] for r in rows] or [entity.default_currency]
    for c in codes:
        for name in [
            "DuplicateContracts",
            "MissingReferences",
            "Contracts",
            "Active",
            "Annual",
            "Monthly",
            "Unallocated",
            "Renewals",
            "Charge",
            "Purchased",
            "Assigned",
            "Unassigned",
            "OpenAnnual",
            "OpenMonthly",
            "EligibleAnnual",
            "EligibleMonthly",
        ]:
            control(c, name, 0)
    for r in rows:
        control(r["currency"], "Contracts", r["contracts"])
        control(r["currency"], "Active", r["active"])
    for amount in source.totals_by_currency:
        control(amount.currency, "Annual", amount.annualized_cost)
        control(amount.currency, "Monthly", amount.monthly_equivalent)
    for group in source.by_vendor:
        control(group.currency, "Vendor", group.annualized_cost, str(group.id))
    for group in source.by_department:
        control(
            group.currency,
            "Department",
            group.annualized_cost,
            str(group.id or "UNALLOCATED"),
        )
        if not group.id:
            control(group.currency, "Unallocated", group.annualized_cost)
    for renewal in source.renewals_by_currency:
        control(renewal.currency, "Charge", renewal.amount)
    for code in codes:
        for metric, attr in (
            ("Purchased", "purchased"),
            ("Assigned", "assigned"),
            ("Unassigned", "unassigned"),
        ):
            control(
                code,
                metric,
                sum(getattr(i, attr) for i in seats.values() if i.currency == code),
            )
    for a in licence.amounts:
        for key, value in (
            ("OpenAnnual", a.unassigned_annual),
            ("OpenMonthly", a.unassigned_monthly),
            ("EligibleAnnual", a.eligible_annual),
            ("EligibleMonthly", a.eligible_monthly),
        ):
            control(a.currency, key, value)
    from app.finance.reports import occurrences

    events = occurrences(db, org, day, end, source.upcoming_renewal_count, 0)
    for code in codes:
        control(code, "Renewals", sum(x.currency == code for x in events))
    tables: Dataset = {name: [] for name in MODEL}
    employee_count = db.scalar(
        text(
            "SELECT count(*) FROM employees WHERE organization_id=:org AND start_date<=:day AND (end_date IS NULL OR end_date>:day)"
        ),
        dict(org=org, day=day),
    )
    tables["DimOrganization"] = [
        dict(
            OrganizationKey=str(org),
            Organization=entity.name,
            EmployeeCount=employee_count,
        )
    ]
    tables["DimSnapshot"] = [
        dict(
            SnapshotDate=day, RefreshUTC=datetime.now(UTC).isoformat(timespec="seconds")
        )
    ]
    tables["DimCurrency"] = [
        dict(Currency=c, Decimals=0 if c == "JPY" else 2) for c in codes
    ]
    for i in range(90):
        calendar_day = day + timedelta(days=i)
        tables["DimDate"].append(
            dict(
                DueDate=calendar_day,
                MonthStart=calendar_day.replace(day=1),
                DaysAhead=i,
            )
        )
    tables["AuditSummary"] = [
        dict(EventDate=x["event_day"], Action=x["action"], Events=x["events"])
        for x in sql("operations")
    ]
    vendors: dict[str, str] = {}
    departments = {"UNALLOCATED": "Unallocated"}
    for x in sql("contracts"):
        if (
            not x["vendor"]
            or not x["plan"]
            or (x["department_id"] and not x["department"])
        ):
            raise ValueError("Broken operational reference")
        v, d = str(x["vendor_id"]), str(x["department_id"] or "UNALLOCATED")
        vendors[v] = x["vendor"]
        if x["department"]:
            departments[d] = x["department"]
        key = str(x["id"])
        common = dict(
            OrganizationKey=str(org),
            SnapshotDate=day,
            Currency=x["currency"],
            SubscriptionKey=key,
            VendorKey=v,
            DepartmentKey=d,
        )
        start, stop = (
            x["start_date"],
            min(
                (t for t in (x["end_date"], x["cancellation_effective_date"]) if t),
                default=None,
            ),
        )
        contract = Subscription(
            **{col.name: x[col.name] for col in Subscription.__table__.columns}
        )
        state = status_on(contract, day)
        active = state in ("ACTIVE", "CANCELLATION_SCHEDULED")
        qty, price, freq = x["quantity"], x["unit_price"], x["billing_frequency"]
        tables["DimSubscription"].append(
            dict(
                SubscriptionKey=key,
                Contract=x["name"],
                PlanKey=str(x["plan_id"]),
                Plan=x["plan"],
                Frequency=freq,
                Pricing=x["pricing_model"],
                StartDate=start,
                EndDate=x["end_date"],
                CancelDate=x["cancellation_effective_date"],
            )
        )
        period, annual = costs(price, qty, freq)
        due = next_due(start, freq, day, stop) if x["auto_renew"] else None
        s = seats.get(x["id"])
        if bool(s) != (active and x["pricing_model"] == "PER_SEAT"):
            raise ValueError("Seat scope mismatch")
        bought, held, reserved = (qty, x["held"], x["reserved"]) if s else (0, 0, 0)
        rule = eligibility(contract, due) if s else "Outside inventory"
        eligible = (
            max(0, bought - max(held + reserved, x["minimum_seats"] or 1))
            if rule == "At renewal"
            else 0
        )
        rate = costs(price, 1, freq)[1]
        tables["FactContract"].append(
            dict(
                **common,
                State=state,
                Quantity=qty,
                UnitPrice=price,
                AnnualCost=annual if active else D(0),
                Purchased=bought,
                Assigned=held,
                Unassigned=bought - held,
                Recent=s.recent if s else 0,
                Inactive=s.inactive if s else 0,
                Unknown=s.unknown if s else 0,
                Stale=s.stale if s else 0,
                NewSeats=s.new if s else 0,
                Departed=s.departed if s else 0,
                Reserved=reserved,
                Eligible=eligible,
                MinimumSeats=x["minimum_seats"],
                Restriction=rule,
                OpenAnnual=rate * (bought - held),
                ReviewAnnual=rate * (s.review if s else 0),
                EligibleAnnual=rate * eligible,
            )
        )
        while due and due < end:
            tables["FactRenewal"].append(dict(**common, DueDate=due, Charge=period))
            due = next_due(start, freq, due + timedelta(days=1), stop)
    tables["DimDepartment"] = [
        dict(DepartmentKey=k, Department=n) for k, n in sorted(departments.items())
    ]
    tables["DimVendor"] = [
        dict(VendorKey=k, Vendor=n) for k, n in sorted(vendors.items())
    ]
    return tables, expected
