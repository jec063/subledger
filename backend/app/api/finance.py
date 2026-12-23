from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select, text

from app.access import Finance, Read, missing
from app.api.routes import Limit, Offset
from app.auth import DB
from app.db.queries import page, scoped
from app.finance import reports
from app.finance import schemas as s
from app.finance.calculations import price
from app.finance.service import (
    contract_out,
    fields,
    lookup,
    persist,
    plan_out,
    state,
    today,
    validate,
)
from app.models import Assignment, Plan, Subscription, Vendor
from app.schemas import Currency

router = APIRouter(
    prefix="/api/v1/organizations/{organization_id}", tags=["Financial contracts"]
)
Days = Annotated[int, Query(ge=1, le=366)]


@router.post("/plans", status_code=201)
def create_plan(db: DB, actor: Finance, body: s.PlanCreate) -> s.PlanOut:
    lookup(db, actor, Vendor, body.vendor_id)
    row = Plan(
        organization_id=actor.organization_id,
        **body.model_dump(exclude={"default_unit_price"}),
        default_unit_price=price(body.default_unit_price, body.currency),
    )
    persist(db, actor, row, "created")
    return plan_out(row)


@router.get("/plans")
def plans(
    db: DB,
    actor: Read,
    vendor_id: UUID | None = None,
    active: bool | None = None,
    limit: Limit = 25,
    offset: Offset = 0,
) -> list[s.PlanOut]:
    query = scoped(Plan, actor.organization_id)
    if vendor_id:
        query = query.where(Plan.vendor_id == vendor_id)
    if active is not None:
        query = query.where(Plan.active == active)
    return [plan_out(r) for r in page(db, query, Plan, limit, offset)]


@router.get("/plans/{plan_id}")
def plan(db: DB, actor: Read, plan_id: UUID) -> s.PlanOut:
    return plan_out(lookup(db, actor, Plan, plan_id))


@router.patch("/plans/{plan_id}")
def edit_plan(db: DB, actor: Finance, plan_id: UUID, body: s.PlanPatch) -> s.PlanOut:
    row = lookup(db, actor, Plan, plan_id)
    before = fields(row)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(row, k, price(v, row.currency) if k == "default_unit_price" else v)
    persist(db, actor, row, "updated", before)
    return plan_out(row)


@router.post("/subscriptions", status_code=201)
def create_subscription(
    db: DB, actor: Finance, body: s.ContractCreate
) -> s.ContractOut:
    selected = lookup(db, actor, Plan, body.plan_id)
    if selected.vendor_id != body.vendor_id:
        raise missing()
    if not selected.active:
        raise HTTPException(409, "Plan is inactive")
    unit = (
        selected.default_unit_price
        if body.unit_price is None
        else price(body.unit_price, selected.currency)
    )
    row = Subscription(
        organization_id=actor.organization_id,
        **body.model_dump(exclude={"unit_price"}),
        unit_price=unit,
        currency=selected.currency,
        pricing_model=selected.pricing_model,
        billing_frequency=selected.billing_frequency,
    )
    validate(db, actor, row)
    on = today(db, actor)
    persist(db, actor, row, "created")
    return contract_out(row, on)


@router.get("/subscriptions")
def subscriptions(
    db: DB,
    actor: Read,
    as_of: s.Day | None = None,
    vendor_id: UUID | None = None,
    department_id: UUID | None = None,
    currency: Currency | None = None,
    billing_frequency: s.Frequency | None = None,
    status: s.State | None = None,
    search: Annotated[str, Query(min_length=1, max_length=120)] | None = None,
    renew_within: Days | None = None,
    limit: Limit = 25,
    offset: Offset = 0,
) -> list[s.ContractOut]:
    on = as_of or today(db, actor)
    q = scoped(Subscription, actor.organization_id)
    if vendor_id:
        q = q.where(Subscription.vendor_id == vendor_id)
    if department_id:
        q = q.where(Subscription.department_id == department_id)
    if currency:
        q = q.where(Subscription.currency == currency)
    if billing_frequency:
        q = q.where(Subscription.billing_frequency == billing_frequency)
    if search:
        q = q.where(Subscription.name.icontains(search, autoescape=True))
    if status:
        q = q.where(
            text(reports.STATUS + " = :state").bindparams(on_date=on, state=status)
        )
    if renew_within:
        q = q.where(
            Subscription.id.in_(
                text(reports.OCCURRENCES + "SELECT id FROM occurrences").bindparams(
                    org=actor.organization_id,
                    since=on,
                    until=reports.window(on, None, renew_within),
                )
            )
        )
    return [contract_out(r, on) for r in page(db, q, Subscription, limit, offset)]


@router.get("/subscriptions/{subscription_id}")
def subscription(
    db: DB, actor: Read, subscription_id: UUID, as_of: s.Day | None = None
) -> s.ContractOut:
    return contract_out(
        lookup(db, actor, Subscription, subscription_id), as_of or today(db, actor)
    )


@router.patch("/subscriptions/{subscription_id}")
def edit_subscription(
    db: DB, actor: Finance, subscription_id: UUID, body: s.ContractPatch
) -> s.ContractOut:
    row = lookup(db, actor, Subscription, subscription_id)
    on = today(db, actor)
    if row.cancellation_effective_date or state(row, on) == "EXPIRED":
        raise HTTPException(409, "Contract is closed or pending cancellation")
    if body.quantity is not None and body.quantity < row.quantity:
        booked = (
            db.scalar(
                select(func.count())
                .select_from(Assignment)
                .where(
                    Assignment.organization_id == actor.organization_id,
                    Assignment.subscription_id == row.id,
                    (Assignment.revoked_on.is_(None)) | (Assignment.revoked_on > on),
                )
            )
            or 0
        )
        if body.quantity < booked:
            raise HTTPException(
                409,
                f"Release {booked - body.quantity} assignment(s) first, including future reservations.",
            )
        if body.quantity < (row.minimum_seats or 1):
            raise HTTPException(409, f"Contract minimum is {row.minimum_seats} seats.")
    before = fields(row)
    with db.no_autoflush:
        for k, v in body.model_dump(exclude_unset=True).items():
            setattr(row, k, price(v, row.currency) if k == "unit_price" else v)
        validate(db, actor, row)
        if row.end_date and row.end_date <= on:
            raise HTTPException(422, "Use cancellation to close a contract")
    persist(db, actor, row, "updated", before)
    return contract_out(row, on)


@router.post("/subscriptions/{subscription_id}/cancel")
def cancel(
    db: DB, actor: Finance, subscription_id: UUID, body: s.Cancel
) -> s.ContractOut:
    row = lookup(db, actor, Subscription, subscription_id)
    on = today(db, actor)
    if row.cancellation_effective_date or state(row, on) == "EXPIRED":
        raise HTTPException(409, "Contract already ending or closed")
    effective = body.effective_date or on
    if effective < on or (row.end_date and effective >= row.end_date):
        raise HTTPException(422, "Invalid cancellation date")
    before = fields(row)
    row.cancellation_effective_date = effective
    row.cancellation_requested_at = datetime.now(UTC)
    persist(
        db,
        actor,
        row,
        "cancelled" if effective == on else "cancellation_scheduled",
        before,
    )
    return contract_out(row, on)


@router.post("/subscriptions/{subscription_id}/resume")
def resume(db: DB, actor: Finance, subscription_id: UUID) -> s.ContractOut:
    row = lookup(db, actor, Subscription, subscription_id)
    on = today(db, actor)
    if not row.cancellation_effective_date or row.cancellation_effective_date <= on:
        raise HTTPException(409, "Only pending cancellation can be withdrawn")
    before = fields(row)
    row.cancellation_requested_at = None
    row.cancellation_effective_date = None
    persist(db, actor, row, "cancellation_withdrawn", before)
    return contract_out(row, on)


@router.get("/analytics/summary")
def dashboard(
    db: DB,
    actor: Read,
    as_of: s.Day | None = None,
    until: s.Day | None = None,
    days: Days | None = None,
) -> s.Summary:
    on = as_of or today(db, actor)
    return reports.summary(
        db, actor.organization_id, on, reports.window(on, until, days)
    )


@router.get("/renewals")
def renewals(
    db: DB,
    actor: Read,
    as_of: s.Day | None = None,
    until: s.Day | None = None,
    days: Days | None = None,
    limit: Limit = 25,
    offset: Offset = 0,
) -> list[s.Renewal]:
    on = as_of or today(db, actor)
    return reports.occurrences(
        db, actor.organization_id, on, reports.window(on, until, days), limit, offset
    )


@router.get("/analytics/spend-by-vendor")
def vendor_spend(
    db: DB,
    actor: Read,
    as_of: s.Day | None = None,
    limit: Limit = 25,
    offset: Offset = 0,
) -> list[s.Group]:
    return reports.breakdown(
        db, actor.organization_id, as_of or today(db, actor), "vendor", limit, offset
    )


@router.get("/analytics/spend-by-department")
def department_spend(
    db: DB,
    actor: Read,
    as_of: s.Day | None = None,
    limit: Limit = 25,
    offset: Offset = 0,
) -> list[s.Group]:
    return reports.breakdown(
        db,
        actor.organization_id,
        as_of or today(db, actor),
        "department",
        limit,
        offset,
    )
