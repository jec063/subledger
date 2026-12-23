from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.access import missing
from app.finance.calculations import costs, local_day, money, monthly, next_due
from app.finance.schemas import ContractOut, PlanOut, State
from app.models import (
    AuditEvent,
    Department,
    Membership,
    Organization,
    Plan,
    Subscription,
    Vendor,
)


def today(db: Session, member: Membership) -> date:
    return local_day(
        db.get_one(Organization, member.organization_id).timezone, datetime.now(UTC)
    )


def lookup[T: Plan | Subscription | Department | Vendor](
    db: Session, member: Membership, model: type[T], key: UUID
) -> T:
    row = db.scalar(
        select(model).where(
            model.organization_id == member.organization_id, model.id == key
        )
    )
    if not row:
        raise missing()
    return row


def state(row: Subscription, on: date) -> State:
    if row.cancellation_effective_date and row.cancellation_effective_date <= on:
        return "CANCELLED"
    if row.end_date and row.end_date <= on:
        return "EXPIRED"
    if row.start_date > on:
        return "SCHEDULED"
    return "CANCELLATION_SCHEDULED" if row.cancellation_effective_date else "ACTIVE"


def validate(db: Session, member: Membership, row: Subscription) -> None:
    if row.department_id:
        lookup(db, member, Department, row.department_id)
    if row.pricing_model == "FLAT_RATE" and row.quantity != 1:
        raise HTTPException(422, "Flat rate quantity must be one")
    if not row.auto_renew and not row.end_date:
        raise HTTPException(422, "A fixed term requires an end date")
    if row.end_date and row.end_date <= row.start_date:
        raise HTTPException(422, "End must follow start")


def fields(row: Plan | Subscription) -> dict[str, str | None]:
    names = ["name", "vendor_id", "pricing_model", "currency", "billing_frequency"]
    if isinstance(row, Plan):
        names += ["default_unit_price", "active"]
    else:
        names += [
            "plan_id",
            "department_id",
            "quantity",
            "minimum_seats",
            "reduction_policy",
            "start_date",
            "unit_price",
            "end_date",
            "auto_renew",
            "cancellation_effective_date",
        ]
    result: dict[str, str | None] = {}
    for name in names:
        value = getattr(row, name)
        result[name] = (
            money(value, row.currency)
            if isinstance(value, Decimal)
            else str(value)
            if value is not None
            else None
        )
    return result


def persist(
    db: Session,
    actor: Membership,
    row: Plan | Subscription,
    verb: str,
    before: dict[str, str | None] | None = None,
) -> None:
    kind = "plan" if isinstance(row, Plan) else "subscription"
    after = fields(row)
    old = before or {}
    changes = {
        k: {"before": old.get(k), "after": v}
        for k, v in after.items()
        if old.get(k) != v
    }
    db.add(row)
    try:
        db.flush()
        db.refresh(row)
        db.add(
            AuditEvent(
                organization_id=actor.organization_id,
                actor_user_id=actor.user_id,
                resource_type=kind,
                resource_id=row.id,
                action=f"{kind}.{verb}",
                changes=changes,
            )
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Conflicting financial record") from exc


def plan_out(row: Plan) -> PlanOut:
    return PlanOut.model_validate(
        {
            **{k: getattr(row, k) for k in PlanOut.model_fields},
            "default_unit_price": money(row.default_unit_price, row.currency),
        }
    )


def contract_out(row: Subscription, on: date) -> ContractOut:
    currency = row.currency
    period, annual = costs(row.unit_price, row.quantity, row.billing_frequency)
    stop = row.cancellation_effective_date or row.end_date
    return ContractOut.model_validate(
        {
            **{k: getattr(row, k) for k in ContractOut.model_fields if hasattr(row, k)},
            "status": state(row, on),
            "unit_price": money(row.unit_price, currency),
            "period_amount": money(period, currency),
            "annualized_cost": money(annual, currency),
            "monthly_equivalent": monthly(annual, currency),
            "next_renewal": next_due(row.start_date, row.billing_frequency, on, stop)
            if row.auto_renew
            else None,
        }
    )
