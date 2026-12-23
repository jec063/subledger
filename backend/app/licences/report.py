"""Aggregate evidence inside PostgreSQL, then value contracts at exact annual rates."""

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import column, select, text
from sqlalchemy.orm import Session

from app.finance.calculations import costs, money, monthly, next_due
from app.models import Assignment, Department, Subscription, Vendor

Threshold = Literal["30", "60", "90"]
Reason = Literal[
    "RECENTLY_ACTIVE",
    "INACTIVE_CANDIDATE",
    "UNKNOWN",
    "STALE_EVIDENCE",
    "NEW_ASSIGNMENT",
    "DEPARTED_EMPLOYEE",
]
# Inclusive coverage through the reporting day. A recent positive signal
# needs less coverage than a conclusion based on absence of activity.
EVIDENCE = """
SELECT a.id,a.subscription_id,a.employee_id,a.assigned_on,a.revoked_on,a.source,
 e.name employee,s.name subscription,s.currency,s.unit_price,s.billing_frequency,
 o.observed_on,o.last_activity,o.source evidence_source,o.coverage_start,o.coverage_end,
 (a.revoked_on IS NULL OR a.revoked_on>:day) AND s.start_date<=:day AND
 (s.end_date IS NULL OR s.end_date>:day) AND
 (s.cancellation_effective_date IS NULL OR s.cancellation_effective_date>:day) AS current_seat,
 CASE WHEN e.end_date<=:day THEN 'DEPARTED_EMPLOYEE'
 WHEN a.assigned_on>:since THEN 'NEW_ASSIGNMENT'
 WHEN o.observed_on IS NULL THEN 'UNKNOWN'
 WHEN o.observed_on<:fresh THEN 'STALE_EVIDENCE'
 WHEN o.last_activity>=:since THEN 'RECENTLY_ACTIVE'
 WHEN o.coverage_start<=:since AND o.coverage_end>=:day THEN 'INACTIVE_CANDIDATE'
 ELSE 'UNKNOWN' END AS classification
FROM assignments a
JOIN employees e ON e.id=a.employee_id AND e.organization_id=a.organization_id
JOIN subscriptions s ON s.id=a.subscription_id AND s.organization_id=a.organization_id
LEFT JOIN LATERAL (
 SELECT * FROM usage_observations u WHERE u.organization_id=a.organization_id
 AND u.assignment_id=a.id AND u.observed_on<=:day
 ORDER BY u.observed_on DESC,u.created_at DESC,u.id DESC LIMIT 1
) o ON true
WHERE a.organization_id=:org AND a.assigned_on<=:day
"""


def params(org: UUID, day: date, days: Threshold) -> dict[str, object]:
    return dict(
        org=org,
        day=day,
        since=day - timedelta(days=int(days) - 1),
        fresh=day - timedelta(days=7),
    )


def ratio(n: int, d: int) -> str | None:
    return (
        str((Decimal(n) * 100 / d).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
        if d
        else None
    )


class Counts(BaseModel):
    purchased: int = 0
    assigned: int = 0
    unassigned: int = 0
    recent: int = 0
    inactive: int = 0
    unknown: int = 0
    stale: int = 0
    new: int = 0
    departed: int = 0
    usable: int = 0
    review: int = 0
    utilization: str | None = None
    coverage: str | None = None

    def finish(self) -> None:
        self.usable = self.recent + self.inactive
        self.review = self.inactive + self.departed
        self.unassigned = self.purchased - self.assigned
        self.utilization = ratio(self.assigned, self.purchased)
        self.coverage = ratio(self.usable, self.assigned)


class Amounts(BaseModel):
    currency: str
    contracted_monthly: str
    contracted_annual: str
    unassigned_monthly: str
    unassigned_annual: str
    review_monthly: str
    review_annual: str
    eligible_monthly: str
    eligible_annual: str


def amounts(code: str, values: list[Decimal]) -> Amounts:
    fields: dict[str, str] = {}
    for key, value in zip(
        ("contracted", "unassigned", "review", "eligible"), values, strict=True
    ):
        fields[key + "_monthly"] = monthly(value, code)
        fields[key + "_annual"] = money(value, code)
    return Amounts(currency=code, **fields)


class Inventory(Counts):
    id: UUID
    name: str
    vendor: str
    vendor_id: UUID
    department_id: UUID | None
    currency: str
    next_renewal: date | None
    minimum_seats: int | None
    reduction_policy: str
    restriction: str
    reserved: int
    eligible_seats: int
    eligible_on: date | None
    amounts: Amounts
    action: str


class Rollup(Counts):
    id: UUID | None
    name: str


class Report(BaseModel):
    as_of: date
    days: int
    totals: Counts
    amounts: list[Amounts]
    items: list[Inventory]
    count: int
    groups: list[Rollup] = Field(default_factory=list)


def aggregate(target: Counts, row: Counts) -> None:
    for key in (
        "purchased",
        "assigned",
        "recent",
        "inactive",
        "unknown",
        "stale",
        "new",
        "departed",
    ):
        setattr(target, key, getattr(target, key) + getattr(row, key))
    target.finish()


def eligibility(s: Subscription, due: date | None) -> str:
    if not s.auto_renew or s.end_date:
        return "Fixed term"
    if s.cancellation_effective_date:
        return "Cancellation scheduled"
    if s.reduction_policy == "BLOCKED":
        return "Reduction restricted"
    if s.reduction_policy != "RENEWAL" or s.minimum_seats is None:
        return "Unknown eligibility"
    if not due:
        return "No renewal"
    return "At renewal"


def report(
    db: Session,
    org: UUID,
    day: date,
    days: Threshold,
    limit: int = 25,
    offset: int = 0,
    vendor_id: UUID | None = None,
    department_id: UUID | None = None,
    currency: str | None = None,
    subscription_id: UUID | None = None,
    focus: str | None = None,
    group_by: str | None = None,
) -> Report:

    query = (
        select(Subscription, Vendor.name, Department.name)
        .join(Vendor, Vendor.id == Subscription.vendor_id)
        .outerjoin(Department, Department.id == Subscription.department_id)
        .where(
            Subscription.organization_id == org,
            Subscription.pricing_model == "PER_SEAT",
            Subscription.start_date <= day,
            (Subscription.end_date.is_(None)) | (Subscription.end_date > day),
            (Subscription.cancellation_effective_date.is_(None))
            | (Subscription.cancellation_effective_date > day),
        )
    )
    if vendor_id:
        query = query.where(Subscription.vendor_id == vendor_id)
    if department_id:
        query = query.where(Subscription.department_id == department_id)
    if currency:
        query = query.where(Subscription.currency == currency)
    if subscription_id:
        query = query.where(Subscription.id == subscription_id)
    # One snapshot for both quantities and assigned counts.
    counts = (
        text(
            """SELECT subscription_id,count(*) assigned,
 count(*) FILTER(WHERE classification='RECENTLY_ACTIVE') recent,
 count(*) FILTER(WHERE classification='INACTIVE_CANDIDATE') inactive,
 count(*) FILTER(WHERE classification='STALE_EVIDENCE') stale,
 count(*) FILTER(WHERE classification='UNKNOWN') unknown,
 count(*) FILTER(WHERE classification='NEW_ASSIGNMENT') new,
 count(*) FILTER(WHERE classification='DEPARTED_EMPLOYEE') departed
 FROM ("""
            + EVIDENCE
            + """) x WHERE current_seat GROUP BY subscription_id"""
        )
        .columns(
            *[
                column(k)
                for k in (
                    "subscription_id",
                    "assigned",
                    "recent",
                    "inactive",
                    "stale",
                    "unknown",
                    "new",
                    "departed",
                )
            ]
        )
        .subquery()
    )
    # Future bookings are not currently assigned but must not be sold twice.
    from sqlalchemy import func

    reservations = (
        select(func.count())
        .select_from(Assignment)
        .where(
            Assignment.organization_id == org,
            Assignment.subscription_id == Subscription.id,
            Assignment.assigned_on > day,
            (Assignment.revoked_on.is_(None))
            | (Assignment.revoked_on > Assignment.assigned_on),
        )
        .scalar_subquery()
    )
    if focus == "opportunities":
        query = query.order_by((Subscription.reduction_policy == "RENEWAL").desc())
    query = (
        query.outerjoin(counts, counts.c.subscription_id == Subscription.id)
        .add_columns(*list(counts.c)[1:], reservations.label("reserved"))
        .order_by(Subscription.name, Subscription.id)
    )
    result = Report(
        as_of=day, days=int(days), totals=Counts(), amounts=[], count=0, items=[]
    )
    sums: dict[str, list[Decimal]] = {}
    groups: dict[UUID | None, Rollup] = {}
    for record in db.execute(query, params(org, day, days)):
        s: Subscription = record[0]
        vendor = str(record[1])
        c = Counts(
            purchased=s.quantity,
            **{
                k: record._mapping[k] or 0
                for k in (
                    "assigned",
                    "recent",
                    "inactive",
                    "stale",
                    "unknown",
                    "new",
                    "departed",
                )
            },
        )
        c.finish()
        reserved = int(record._mapping["reserved"])
        due = (
            next_due(
                s.start_date,
                s.billing_frequency,
                day,
                s.cancellation_effective_date or s.end_date,
            )
            if s.auto_renew
            else None
        )
        gap = c.assigned - c.usable
        if focus and not {
            "unassigned": c.unassigned,
            "review": c.review,
            "missing": gap,
            "complete": not gap and c.assigned,
            "renewing": due and (due - day).days < 30 and c.unassigned,
            "opportunities": c.unassigned or c.review or gap,
        }.get(focus):
            continue
        aggregate(result.totals, c)
        if group_by:
            key, name = (
                (s.vendor_id, vendor)
                if group_by == "vendor"
                else (s.department_id, record[2] or "Unallocated")
            )
            aggregate(groups.setdefault(key, Rollup(id=key, name=name)), c)
        rule = eligibility(s, due)
        eligible = (
            max(0, s.quantity - max(c.assigned + reserved, s.minimum_seats or 1))
            if rule == "At renewal"
            else 0
        )
        unit = costs(s.unit_price, 1, s.billing_frequency)[1]
        vals = [unit * n for n in (c.purchased, c.unassigned, c.review, eligible)]
        sums[s.currency] = [
            a + b
            for a, b in zip(sums.get(s.currency, [Decimal(0)] * 4), vals, strict=True)
        ]
        if offset <= result.count < offset + limit:
            action = (
                "Check departed staff access"
                if c.departed
                else "Confirm ongoing need"
                if c.inactive
                else "Review renewal quantity"
                if eligible
                else "Verify contract terms"
                if c.unassigned
                else "Refresh evidence"
                if gap
                else "No action suggested"
            )
            result.items.append(
                Inventory(
                    **c.model_dump(),
                    id=s.id,
                    name=s.name,
                    vendor=vendor,
                    vendor_id=s.vendor_id,
                    department_id=s.department_id,
                    currency=s.currency,
                    next_renewal=due,
                    minimum_seats=s.minimum_seats,
                    reduction_policy=s.reduction_policy,
                    restriction=rule,
                    reserved=reserved,
                    eligible_seats=eligible,
                    eligible_on=due if eligible else None,
                    amounts=amounts(s.currency, vals),
                    action=action,
                )
            )
        result.count += 1
    result.amounts = [amounts(code, v) for code, v in sorted(sums.items())]
    result.groups = sorted(groups.values(), key=lambda x: x.name)[
        offset : offset + limit
    ]
    return result


class Scenario(BaseModel):
    proposed: int
    current_annual: str
    proposed_annual: str
    annual_difference: str
    monthly_difference: str
    eligible_on: date | None


def preview(s: Subscription, row: Inventory, proposed: int) -> Scenario:
    if not row.purchased - row.eligible_seats <= proposed <= row.purchased:
        raise HTTPException(
            409,
            "Outside the eligible range. Check assignments, minimum and renewal terms.",
        )
    unit = costs(s.unit_price, 1, s.billing_frequency)[1]
    diff = unit * (row.purchased - proposed)
    return Scenario(
        proposed=proposed,
        current_annual=row.amounts.contracted_annual,
        proposed_annual=money(unit * proposed, s.currency),
        annual_difference=money(diff, s.currency),
        monthly_difference=monthly(diff, s.currency),
        eligible_on=row.eligible_on,
    )
