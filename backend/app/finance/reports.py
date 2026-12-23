"""Set-based PostgreSQL projections. All dynamic values are bound parameters."""

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.finance.calculations import money, monthly
from app.finance.schemas import Group, Projection, Renewal, Summary, Total

# A month in the bounded reporting window is a candidate if its distance
# from the original anchor is a positive multiple of the contract interval.
OCCURRENCES = """
WITH candidates AS (
 SELECT s.id, s.name, s.vendor_id, s.billing_frequency, s.currency, s.unit_price*s.quantity AS charge,
        s.start_date,s.end_date,s.cancellation_effective_date,
        CASE s.billing_frequency WHEN 'MONTHLY' THEN 1 WHEN 'QUARTERLY' THEN 3
             WHEN 'SEMIANNUAL' THEN 6 ELSE 12 END AS step,
        (extract(year from m)::int-extract(year from s.start_date)::int)*12
          +extract(month from m)::int-extract(month from s.start_date)::int AS distance
 FROM subscriptions s CROSS JOIN generate_series(
     date_trunc('month',CAST(:since AS timestamp)),
     date_trunc('month',CAST(:until AS timestamp)-interval '1 day'),interval '1 month') AS m
 WHERE s.organization_id=:org AND s.auto_renew AND s.start_date<:until
   AND (s.end_date IS NULL OR s.end_date>:since)
   AND (s.cancellation_effective_date IS NULL OR s.cancellation_effective_date>:since)
), dated AS (
 SELECT *, CAST(start_date+make_interval(months=>distance) AS date) AS due
 FROM candidates WHERE distance>0 AND distance % step=0
), occurrences AS (
 SELECT * FROM dated WHERE due>=:since AND due<:until
 AND (end_date IS NULL OR due<end_date)
 AND (cancellation_effective_date IS NULL OR due<cancellation_effective_date)
)
"""


def window(since: date, until: date | None, days: int | None) -> date:
    if until is not None and days is not None:
        raise HTTPException(422, "Choose either days or until")
    end = until or since + timedelta(days=days or 30)
    if not 1 <= (end - since).days <= 366:
        raise HTTPException(422, "Window must contain 1 to 366 days")
    return end


def occurrences(
    db: Session, org: UUID, since: date, until: date, limit: int, offset: int
) -> list[Renewal]:
    rows = db.execute(
        text(
            OCCURRENCES
            + "SELECT * FROM occurrences ORDER BY due,id LIMIT :limit OFFSET :offset"
        ),
        dict(org=org, since=since, until=until, limit=limit, offset=offset),
    )
    return [
        Renewal(
            subscription_id=r.id,
            vendor_id=r.vendor_id,
            billing_frequency=r.billing_frequency,
            name=r.name,
            currency=r.currency,
            renewal_date=r.due,
            amount=money(r.charge, r.currency),
        )
        for r in rows
    ]


STATUS = """CASE WHEN cancellation_effective_date<=:on_date THEN 'CANCELLED'
 WHEN end_date<=:on_date THEN 'EXPIRED' WHEN start_date>:on_date THEN 'SCHEDULED'
 WHEN cancellation_effective_date IS NOT NULL THEN 'CANCELLATION_SCHEDULED'
 ELSE 'ACTIVE' END"""

SPEND = f"""
WITH contracts AS (
 SELECT s.*, {STATUS} AS state,
    unit_price*quantity*CASE billing_frequency WHEN 'MONTHLY' THEN 12
      WHEN 'QUARTERLY' THEN 4 WHEN 'SEMIANNUAL' THEN 2 ELSE 1 END AS annual
 FROM subscriptions s WHERE organization_id=:org
)
SELECT c.currency,c.state,c.vendor_id,v.name AS vendor,c.department_id,d.name AS department,
 count(*) AS n,sum(c.annual) AS annual,
 sum(CASE WHEN c.pricing_model='PER_SEAT' THEN c.quantity ELSE 0 END) AS seats
FROM contracts c
JOIN vendors v ON v.organization_id=c.organization_id AND v.id=c.vendor_id
LEFT JOIN departments d ON d.organization_id=c.organization_id AND d.id=c.department_id
GROUP BY c.currency,c.state,c.vendor_id,v.name,c.department_id,d.name
"""
type Groups = dict[tuple[str, UUID | None, str], Decimal]


def groups(values: Groups) -> list[Group]:
    ordered = sorted(values, key=lambda k: (k[0], -values[k], k[2], str(k[1])))
    return [
        Group(
            currency=c,
            id=i,
            name=n,
            annualized_cost=money(values[c, i, n], c),
            monthly_equivalent=monthly(values[c, i, n], c),
        )
        for c, i, n in ordered
    ]


def summary(db: Session, org: UUID, on: date, until: date) -> Summary:
    annual: dict[str, Decimal] = defaultdict(Decimal)
    vendors: Groups = defaultdict(Decimal)
    departments: Groups = defaultdict(Decimal)
    total = active = cancelling = seats = count = 0
    for r in db.execute(text(SPEND), dict(org=org, on_date=on)):
        total += r.n
        if r.state not in ("ACTIVE", "CANCELLATION_SCHEDULED"):
            continue
        active += r.n
        if r.state == "CANCELLATION_SCHEDULED":
            cancelling += r.n
        seats += r.seats
        annual[r.currency] += r.annual
        vendors[r.currency, r.vendor_id, r.vendor] += r.annual
        departments[r.currency, r.department_id, r.department or "Unallocated"] += (
            r.annual
        )
    amounts = []
    query = (
        OCCURRENCES
        + "SELECT currency,sum(charge) AS amount,count(*) AS n FROM occurrences GROUP BY currency ORDER BY currency"
    )
    for r in db.execute(text(query), dict(org=org, since=on, until=until)):
        count += r.n
        amounts.append(
            Projection(currency=r.currency, amount=money(r.amount, r.currency))
        )
    return Summary(
        as_of=on,
        until=until,
        total_count=total,
        active_count=active,
        scheduled_cancellation_count=cancelling,
        purchased_seats=seats,
        upcoming_renewal_count=count,
        totals_by_currency=[
            Total(
                currency=c,
                annualized_cost=money(v, c),
                monthly_equivalent=monthly(v, c),
            )
            for c, v in sorted(annual.items())
        ],
        renewals_by_currency=amounts,
        by_vendor=groups(vendors),
        by_department=groups(departments),
    )


def breakdown(
    db: Session, org: UUID, on: date, dimension: str, limit: int, offset: int
) -> list[Group]:
    key = "vendor" if dimension == "vendor" else "department"
    sql = f"""SELECT currency,{key}_id AS id,coalesce({key},'Unallocated') AS name,
        sum(annual) AS cost FROM ({SPEND}) AS buckets
        WHERE state IN ('ACTIVE','CANCELLATION_SCHEDULED')
        GROUP BY currency,{key}_id,{key}
        ORDER BY currency,cost DESC,name,id LIMIT :limit OFFSET :offset"""
    return [
        Group(
            currency=r.currency,
            id=r.id,
            name=r.name,
            annualized_cost=money(r.cost, r.currency),
            monthly_equivalent=monthly(r.cost, r.currency),
        )
        for r in db.execute(
            text(sql), dict(org=org, on_date=on, limit=limit, offset=offset)
        )
    ]
