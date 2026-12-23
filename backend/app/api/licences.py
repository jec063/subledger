from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.access import Licences, Read, audit, missing
from app.api.routes import Limit, Offset
from app.auth import DB
from app.finance.calculations import costs, money, monthly
from app.finance.schemas import Day, Quantity
from app.finance.service import fields, lookup, persist, state, today
from app.licences.report import (
    EVIDENCE,
    Reason,
    Report,
    Scenario,
    Threshold,
    params,
    preview,
    report,
)
from app.models import (
    Assignment,
    Department,
    Employee,
    Membership,
    Observation,
    Subscription,
)
from app.schemas import Currency, Input, Name

router = APIRouter(
    prefix="/api/v1/organizations/{organization_id}", tags=["Licence management"]
)


class Staff(Input):
    name: Name
    reference: Name
    work_email: EmailStr
    job_title: Name
    department_id: UUID | None = None
    status: Literal["ACTIVE", "ON_LEAVE"] = "ACTIVE"
    start_date: Day


class StaffEdit(Input):
    name: Name | None = None
    reference: Name | None = None
    work_email: EmailStr | None = None
    job_title: Name | None = None
    department_id: UUID | None = None
    status: Literal["ACTIVE", "ON_LEAVE"] | None = None


class Person(BaseModel):
    id: UUID
    name: str
    reference: str
    work_email: str
    job_title: str
    department_id: UUID | None
    status: str
    start_date: date
    end_date: date | None
    assigned: int = 0
    monthly_cost: dict[str, str] = {}


class Effective(Input):
    effective_on: Day


class Allocate(Effective):
    employee_id: UUID


class Departure(Effective):
    revoke_ids: list[UUID] = Field(default_factory=list, max_length=100)
    revoke_all: bool = False


class Evidence(Input):
    observed_on: Day
    coverage_start: Day
    coverage_end: Day
    last_activity: Day | None = None


class Seat(BaseModel):
    id: UUID
    subscription_id: UUID
    employee_id: UUID
    employee: str
    subscription: str
    currency: str
    monthly_cost: str
    annual_cost: str
    assigned_on: date
    revoked_on: date | None
    source: str
    current_seat: bool
    classification: Reason | None
    observed_on: date | None
    evidence_source: str | None
    coverage_start: date | None
    coverage_end: date | None
    last_activity: date | None


class Receipt(BaseModel):
    id: UUID
    released: int = 0


class Terms(Input):
    minimum_seats: Quantity | None
    reduction_policy: Literal["UNKNOWN", "BLOCKED", "RENEWAL"]


def conflict(detail: str) -> HTTPException:
    return HTTPException(409, detail)


def save(
    db: Session,
    actor: Membership,
    row: Employee | Assignment | Observation,
    action: str,
) -> None:
    try:
        db.add(row)
        db.flush()
        audit(db, actor.organization_id, actor.user_id, action, row.id)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise conflict(
            "Duplicate employee email, reference or overlapping assignment."
        ) from exc


def get[T: Employee | Assignment](
    db: Session, actor: Membership, model: type[T], key: UUID
) -> T:
    row = db.scalar(
        select(model).where(
            model.id == key, model.organization_id == actor.organization_id
        )
    )
    if not row:
        raise missing()
    return row


def directory(
    db: Session,
    actor: Membership,
    on: date,
    limit: int,
    offset: int,
    search: str | None = None,
    status: str | None = None,
    department_id: UUID | None = None,
    key: UUID | None = None,
    available_for: UUID | None = None,
) -> list[Person]:
    org = actor.organization_id
    q = select(Employee).where(Employee.organization_id == org)
    if available_for:
        lookup(db, actor, Subscription, available_for)
        booked = select(Assignment.employee_id).where(
            Assignment.organization_id == org,
            Assignment.subscription_id == available_for,
            (Assignment.revoked_on.is_(None)) | (Assignment.revoked_on > on),
        )
        q = q.where(
            Employee.end_date.is_(None),
            Employee.start_date <= on,
            ~Employee.id.in_(booked),
        )
    if key:
        q = q.where(Employee.id == key)
    if search:
        q = q.where(
            or_(
                *(
                    field.icontains(search, autoescape=True)
                    for field in (
                        Employee.name,
                        Employee.work_email,
                        Employee.reference,
                    )
                )
            )
        )
    if status:
        q = q.where(Employee.status == status)
    if department_id:
        q = q.where(Employee.department_id == department_id)
    people = {
        e.id: Person.model_validate(e, from_attributes=True)
        for e in db.scalars(
            q.order_by(func.lower(Employee.name), Employee.id)
            .limit(limit)
            .offset(offset)
        )
    }
    if people:
        rows = db.execute(
            text(
                """SELECT employee_id,currency,billing_frequency,count(*) n,sum(unit_price) price FROM ("""
                + EVIDENCE
                + """) x WHERE current_seat AND employee_id=ANY(:ids) GROUP BY employee_id,currency,billing_frequency"""
            ),
            dict(**params(org, on, "30"), ids=list(people)),
        )
        totals: dict[tuple[UUID, str], Decimal] = {}
        for eid, code, freq, n, price in rows:
            people[eid].assigned += n
            totals[eid, code] = (
                totals.get((eid, code), Decimal(0)) + costs(price, 1, freq)[1]
            )
        for (eid, code), v in totals.items():
            people[eid].monthly_cost[code] = monthly(v, code)
    return list(people.values())


@router.get("/employees")
def employees(
    db: DB,
    actor: Licences,
    available_for: UUID | None = None,
    as_of: Day | None = None,
    search: Annotated[str | None, Query(max_length=120)] = None,
    status: Literal["ACTIVE", "ON_LEAVE", "DEPARTED"] | None = None,
    department_id: UUID | None = None,
    limit: Limit = 25,
    offset: Offset = 0,
) -> list[Person]:
    return directory(
        db,
        actor,
        as_of or today(db, actor),
        limit,
        offset,
        search,
        status,
        department_id,
        available_for=available_for,
    )


@router.get("/employees/{employee_id}")
def employee(
    db: DB, actor: Licences, employee_id: UUID, as_of: Day | None = None
) -> Person:
    rows = directory(db, actor, as_of or today(db, actor), 1, 0, key=employee_id)
    if not rows:
        raise missing()
    return rows[0]


def edit(
    db: Session, actor: Membership, row: Employee, body: Staff | StaffEdit
) -> Person:
    if body.department_id:
        lookup(db, actor, Department, body.department_id)
    values = body.model_dump(exclude_unset=isinstance(body, StaffEdit))
    if not values or any(v is None and k != "department_id" for k, v in values.items()):
        raise HTTPException(422, "Supply valid employee fields.")
    if row.end_date and "status" in values:
        raise conflict("Departed employees cannot be reactivated.")
    for k, v in values.items():
        if k == "department_id" and row.id and v != row.department_id:
            audit(
                db,
                actor.organization_id,
                actor.user_id,
                "employee.department_changed",
                row.id,
            )
        if k == "status" and row.id and v != row.status:
            audit(
                db,
                actor.organization_id,
                actor.user_id,
                "employee.status_changed",
                row.id,
            )
        setattr(row, k, v)
    row.reference = row.reference.upper()
    row.work_email = row.work_email.lower()
    if len(row.reference) > 120 or len(row.work_email) > 254:
        raise HTTPException(422, "Reference or email is too long")
    save(db, actor, row, "employee.updated" if row.id else "employee.created")
    return directory(db, actor, today(db, actor), 1, 0, key=row.id)[0]


@router.post("/employees", status_code=201)
def create(db: DB, actor: Licences, body: Staff) -> Person:
    return edit(db, actor, Employee(organization_id=actor.organization_id), body)


@router.patch("/employees/{employee_id}")
def update(db: DB, actor: Licences, employee_id: UUID, body: StaffEdit) -> Person:
    return edit(db, actor, get(db, actor, Employee, employee_id), body)


def seats(
    db: Session,
    actor: Membership,
    key: UUID,
    by_employee: bool,
    on: date,
    history: bool,
    days: Threshold,
    limit: int,
    offset: int,
) -> list[Seat]:
    if by_employee:
        get(db, actor, Employee, key)
    else:
        lookup(db, actor, Subscription, key)
    column = "employee_id" if by_employee else "subscription_id"
    query = (
        "SELECT * FROM ("
        + EVIDENCE
        + ") x WHERE "
        + column
        + "=:key AND (:history OR current_seat) ORDER BY employee,subscription,assigned_on DESC,id LIMIT :n OFFSET :skip"
    )
    data = db.execute(
        text(query),
        dict(
            **params(actor.organization_id, on, days),
            key=key,
            history=history,
            n=limit,
            skip=offset,
        ),
    )
    result = []
    for r in data.mappings():
        annual = costs(r["unit_price"], 1, r["billing_frequency"])[1]
        result.append(
            Seat.model_validate(
                {
                    **r,
                    "classification": r["classification"]
                    if r["current_seat"]
                    else None,
                    "monthly_cost": monthly(annual, r["currency"]),
                    "annual_cost": money(annual, r["currency"]),
                }
            )
        )
    return result


@router.get("/employees/{employee_id}/assignments")
def employee_seats(
    db: DB,
    actor: Licences,
    employee_id: UUID,
    as_of: Day | None = None,
    history: bool = False,
    days: Threshold = "30",
    limit: Limit = 25,
    offset: Offset = 0,
) -> list[Seat]:
    return seats(
        db,
        actor,
        employee_id,
        True,
        as_of or today(db, actor),
        history,
        days,
        limit,
        offset,
    )


@router.get("/subscriptions/{subscription_id}/assignments")
def subscription_seats(
    db: DB,
    actor: Licences,
    subscription_id: UUID,
    as_of: Day | None = None,
    history: bool = False,
    days: Threshold = "30",
    limit: Limit = 25,
    offset: Offset = 0,
) -> list[Seat]:
    return seats(
        db,
        actor,
        subscription_id,
        False,
        as_of or today(db, actor),
        history,
        days,
        limit,
        offset,
    )


@router.post("/subscriptions/{subscription_id}/assignments", status_code=201)
def assign(db: DB, actor: Licences, subscription_id: UUID, body: Allocate) -> Receipt:
    s = lookup(db, actor, Subscription, subscription_id)
    e = get(db, actor, Employee, body.employee_id)
    on = body.effective_on
    if e.end_date or on < e.start_date:
        raise conflict("Employee is outside active employment.")
    if (
        s.pricing_model != "PER_SEAT"
        or state(s, on) not in ("ACTIVE", "CANCELLATION_SCHEDULED")
        or state(s, today(db, actor)) in ("EXPIRED", "CANCELLED")
    ):
        raise conflict("An active per-seat contract is required.")
    # Reserve across the entire open interval, including later bookings.
    used = (
        db.scalar(
            select(func.count())
            .select_from(Assignment)
            .where(
                Assignment.organization_id == actor.organization_id,
                Assignment.subscription_id == s.id,
                (Assignment.revoked_on.is_(None)) | (Assignment.revoked_on > on),
            )
        )
        or 0
    )
    if used >= s.quantity:
        raise conflict("No seats available. Refresh capacity or release a seat.")
    row = Assignment(
        organization_id=actor.organization_id,
        employee_id=e.id,
        subscription_id=s.id,
        assigned_on=on,
        assigned_by=actor.user_id,
        source="MANUAL",
    )
    save(db, actor, row, "assignment.created")
    return Receipt(id=row.id)


def release(db: Session, actor: Membership, row: Assignment, on: date) -> None:
    if row.revoked_on or on < row.assigned_on:
        raise conflict("Assignment already closed or date precedes assignment.")
    row.revoked_on = on
    row.revoked_by = actor.user_id
    audit(db, actor.organization_id, actor.user_id, "assignment.revoked", row.id)


@router.post("/assignments/{assignment_id}/revoke")
def revoke(db: DB, actor: Licences, assignment_id: UUID, body: Effective) -> Receipt:
    row = get(db, actor, Assignment, assignment_id)
    release(db, actor, row, body.effective_on)
    db.commit()
    return Receipt(id=row.id, released=1)


@router.post("/employees/{employee_id}/offboard")
def offboard(db: DB, actor: Licences, employee_id: UUID, body: Departure) -> Receipt:
    e = get(db, actor, Employee, employee_id)
    on = body.effective_on
    if e.end_date or on <= e.start_date:
        raise conflict(
            "Departure must follow the start date and can only be recorded once."
        )
    if body.revoke_all and body.revoke_ids:
        raise HTTPException(422, "Choose selected or all.")
    rows = list(
        db.scalars(
            select(Assignment).where(
                Assignment.organization_id == actor.organization_id,
                Assignment.employee_id == e.id,
                Assignment.revoked_on.is_(None),
            )
        )
    )
    selected = [r for r in rows if body.revoke_all or r.id in body.revoke_ids]
    if not body.revoke_all and len(selected) != len(body.revoke_ids):
        raise conflict("Selection changed. Review assignments again.")
    for r in selected:
        release(db, actor, r, max(on, r.assigned_on))
    e.end_date = on
    e.status = "DEPARTED"
    if selected:
        audit(db, actor.organization_id, actor.user_id, "assignment.bulk_revoked", e.id)
    save(db, actor, e, "employee.offboarded")
    return Receipt(id=e.id, released=len(selected))


@router.post("/assignments/{assignment_id}/observations", status_code=201)
def observe(db: DB, actor: Licences, assignment_id: UUID, body: Evidence) -> Receipt:
    a = get(db, actor, Assignment, assignment_id)
    if (
        not a.assigned_on
        <= body.coverage_start
        <= body.coverage_end
        <= body.observed_on
        or (
            body.last_activity
            and not body.coverage_start <= body.last_activity <= body.coverage_end
        )
        or (a.revoked_on and body.coverage_end >= a.revoked_on)
    ):
        raise HTTPException(422, "Invalid coverage or activity date.")
    o = Observation(
        organization_id=actor.organization_id,
        assignment_id=a.id,
        source="MANUAL",
        recorded_by=actor.user_id,
        **body.model_dump(),
    )
    save(db, actor, o, "observation.recorded")
    return Receipt(id=o.id)


@router.patch("/subscriptions/{subscription_id}/seat-terms")
def terms(db: DB, actor: Licences, subscription_id: UUID, body: Terms) -> Receipt:
    s = lookup(db, actor, Subscription, subscription_id)
    if s.pricing_model != "PER_SEAT" or (body.minimum_seats or 1) > s.quantity:
        raise conflict("Check contracted quantity and pricing model.")
    if body.reduction_policy == "RENEWAL" and body.minimum_seats is None:
        raise HTTPException(422, "Specify the agreed minimum.")
    before = fields(s)
    s.minimum_seats = body.minimum_seats
    s.reduction_policy = body.reduction_policy
    persist(db, actor, s, "seat_terms_changed", before)
    return Receipt(id=s.id)


@router.get("/analytics/licence-utilization")
def analytics(
    db: DB,
    actor: Read,
    as_of: Day | None = None,
    days: Threshold = "30",
    vendor_id: UUID | None = None,
    department_id: UUID | None = None,
    currency: Currency | None = None,
    subscription_id: UUID | None = None,
    focus: Literal[
        "unassigned", "review", "complete", "missing", "renewing", "opportunities"
    ]
    | None = None,
    group_by: Literal["vendor", "department"] | None = None,
    limit: Limit = 25,
    offset: Offset = 0,
) -> Report:
    return report(
        db,
        actor.organization_id,
        as_of or today(db, actor),
        days,
        limit,
        offset,
        vendor_id,
        department_id,
        currency,
        subscription_id,
        focus,
        group_by,
    )


@router.get("/subscriptions/{subscription_id}/scenario")
def scenario(
    db: DB,
    actor: Licences,
    subscription_id: UUID,
    proposed: Annotated[int, Query(ge=1, le=1000000)],
    as_of: Day | None = None,
) -> Scenario:
    s = lookup(db, actor, Subscription, subscription_id)
    rows = report(
        db, actor.organization_id, as_of or today(db, actor), "30", subscription_id=s.id
    ).items
    if not rows:
        raise conflict("Active per-seat contract required.")
    return preview(s, rows[0], proposed)
