from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from app.integrations.service import LEASE, now, running
from app.models import Connection, Employee
from app.models import ExternalAccount as Account
from app.models import IdentityMapping as Mapping


class RunView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    kind: str
    status: str
    created_at: datetime
    completed_at: datetime | None
    received: int
    added: int
    updated: int
    unchanged: int
    missing: int
    error: str | None


class IntegrationView(BaseModel):
    id: UUID
    provider: str
    source: Literal["SYNTHETIC", "GITHUB_MEMBERSHIP"]
    name: str | None
    external_id: str
    status: str
    attempted_at: datetime | None
    synced_at: datetime | None
    retry_at: datetime | None
    accounts: int
    matched: int
    unmatched: int
    reviews: int
    stale: bool
    error: str | None


class AccountView(BaseModel):
    id: UUID
    external_id: str
    login: str
    account_type: str
    present: bool
    last_seen: datetime
    change: str
    employee: str | None
    employee_id: UUID | None
    mapping_id: UUID | None
    confirmed_login: str | None
    mapping_source: str | None
    review: str | None


class DirectoryPage(BaseModel):
    items: list[AccountView]
    total: int


def summary(db: Session, c: Connection) -> IntegrationView:
    count, matched, reviews = db.execute(
        select(
            func.count().filter(Account.present),
            func.count(Mapping.id).filter(Account.present),
            func.count().filter(reason.is_not(None)),
        )
        .select_from(Account)
        .outerjoin(Mapping, linked)
        .outerjoin(Employee, Employee.id == Mapping.employee_id)
        .where(Account.connection_id == c.id)
    ).one()
    active = running(db, c)
    stale = bool(c.synced_at and c.synced_at < now() - timedelta(hours=24))
    status, error = c.status, c.error
    if active:
        if active.created_at + LEASE <= now():
            status, error = "ATTENTION", "INTERRUPTED"
        else:
            status = "SYNCHRONIZING"
    return IntegrationView(
        id=c.id,
        source=c.source,
        provider=c.provider,
        name=c.name,
        external_id=c.external_id,
        status=status,
        attempted_at=c.attempted_at,
        synced_at=c.synced_at,
        retry_at=c.retry_at,
        accounts=count,
        matched=matched,
        unmatched=count - matched,
        reviews=reviews + int(stale) + int(status == "ATTENTION"),
        error=error,
        stale=stale,
    )


linked = and_(Mapping.account_id == Account.id, Mapping.revoked_at.is_(None))
reason = case(
    (and_(~Account.present, Mapping.id.is_not(None)), "NOT_OBSERVED"),
    (and_(Account.present, Employee.status == "DEPARTED"), "DEPARTED"),
    (and_(Account.present, Mapping.id.is_(None)), "UNMATCHED"),
    (Mapping.confirmed_login != Account.login, "RENAMED"),
    (and_(Account.change == "RETURNED", Mapping.id.is_not(None)), "RETURNED"),
)
Filter = Literal["all", "matched", "unmatched", "missing", "review", "changed"]


def directory(
    db: Session, c: Connection, search: str, focus: Filter, limit: int, offset: int
) -> DirectoryPage:
    q = (
        select(Account, Mapping, Employee.name, reason)
        .select_from(Account)
        .outerjoin(Mapping, linked)
        .outerjoin(Employee, Employee.id == Mapping.employee_id)
        .where(
            Account.connection_id == c.id, Account.organization_id == c.organization_id
        )
    )
    if search:
        q = q.where(
            Account.login.icontains(search, autoescape=True)
            | Employee.name.icontains(search, autoescape=True)
        )
    if focus != "all":
        q = q.where(
            {
                "matched": and_(Account.present, Mapping.id.is_not(None)),
                "unmatched": reason == "UNMATCHED",
                "missing": ~Account.present,
                "review": reason.is_not(None),
                "changed": Account.change != "UNCHANGED",
            }[focus]
        )
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    items = []
    for a, m, name, why in db.execute(
        q.order_by(func.lower(Account.login), Account.id).limit(limit).offset(offset)
    ):
        items.append(
            AccountView(
                id=a.id,
                external_id=a.external_id,
                login=a.login,
                account_type=a.account_type,
                present=a.present,
                last_seen=a.last_seen,
                change=a.change,
                employee=name,
                employee_id=m.employee_id if m else None,
                mapping_id=m.id if m else None,
                confirmed_login=m.confirmed_login if m else None,
                mapping_source=m.source if m else None,
                review=why,
            )
        )
    return DirectoryPage(items=items, total=total)
