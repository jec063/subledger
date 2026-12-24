from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid5

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.access import PERMISSIONS, audit, missing
from app.integrations.base import Directory, Failure, Provider
from app.integrations.demo import Demo
from app.integrations.github import GitHub, settings
from app.models import (
    Connection,
    Employee,
    ExternalAccount,
    IdentityMapping,
    Membership,
    Organization,
    SyncRun,
    User,
)

LEASE = timedelta(minutes=5)


def now() -> datetime:
    return datetime.now(UTC)


def connection(db: Session, org: UUID, key: UUID) -> Connection:
    row = db.scalar(
        select(Connection)
        .where(Connection.organization_id == org, Connection.id == key)
        .execution_options(populate_existing=True)
    )
    if not row:
        raise missing()
    return row


def provider(c: Connection) -> Provider:
    if c.source == "SYNTHETIC":
        return Demo()
    binding = settings(c.organization_id)
    if (str(binding.org), str(binding.installation)) != (
        c.external_id,
        c.installation_id,
    ):
        raise Failure("BINDING")
    return GitHub(binding)


def running(db: Session, c: Connection) -> SyncRun | None:
    return db.scalar(
        select(SyncRun)
        .where(SyncRun.connection_id == c.id, SyncRun.status == "RUNNING")
        .execution_options(populate_existing=True)
    )


def finish(
    db: Session, c: Connection, run: SyncRun, error: Failure | None = None
) -> None:
    run.completed_at = now()
    run.status = "FAILED" if error else "SUCCEEDED"
    run.error = c.error = error.category if error else None
    c.retry_at = error.retry_at if error else None
    c.status = (
        "ATTENTION" if error else ("DEMO" if c.source == "SYNTHETIC" else "CONNECTED")
    )
    if not error and run.kind == "SYNC":
        c.synced_at = run.completed_at
    audit(
        db,
        c.organization_id,
        run.requested_by,
        "integration." + run.kind.lower() + "_" + run.status.lower(),
        run.id,
    )
    db.flush()


def idle(db: Session, c: Connection) -> None:
    active = running(db, c)
    if active:
        if active.created_at + LEASE > now():
            raise HTTPException(409, "A directory operation is already running.")
        finish(db, c, active, Failure("INTERRUPTED"))


def start(db: Session, c: Connection, user: UUID, kind: str) -> SyncRun:
    idle(db, c)
    if c.status == "DISCONNECTED":
        raise HTTPException(409, "Reconnect before synchronizing.")
    if c.retry_at and c.retry_at > now():
        raise HTTPException(429, "Wait until the provider retry time.")
    run = SyncRun(
        organization_id=c.organization_id,
        connection_id=c.id,
        kind=kind,
        requested_by=user,
    )
    db.add(run)
    db.flush()
    c.attempted_at = run.created_at
    audit(
        db,
        c.organization_id,
        user,
        "integration." + kind.lower() + "_requested",
        run.id,
    )
    return run


def reconcile(db: Session, c: Connection, run: SyncRun, data: Directory) -> None:
    c.name = data.name
    if run.kind == "VERIFY":
        return
    stamp = now()
    old = {
        a.external_id: a
        for a in db.scalars(
            select(ExternalAccount).where(ExternalAccount.connection_id == c.id)
        )
    }
    run.received = len(data.accounts)
    for member in data.accounts:
        row = old.pop(member.key, None)
        if not row:
            row = ExternalAccount(
                organization_id=c.organization_id,
                connection_id=c.id,
                external_id=member.key,
                change="NEW",
            )
            db.add(row)
            run.added += 1
        elif (
            not row.present
            or row.login != member.login
            or row.account_type != member.kind
        ):
            row.change = (
                "RETURNED"
                if not row.present
                else ("RENAMED" if row.login != member.login else "UPDATED")
            )
            run.updated += 1
        else:
            row.change = "UNCHANGED"
            run.unchanged += 1
        row.login = member.login
        row.account_type = member.kind
        row.present = True
        row.last_seen = stamp
        row.last_run_id = run.id
    for row in old.values():
        if row.present:
            row.present = False
            row.change = "NOT_OBSERVED"
            run.missing += 1
        else:
            row.change = "UNCHANGED"
    db.flush()


def synchronize(
    db: Session, c: Connection, user: UUID, kind: str, simulate_failure: bool = False
) -> SyncRun:
    if simulate_failure and c.source != "SYNTHETIC":
        raise HTTPException(409, "Only available for the demonstration.")
    run = start(db, c, user, kind)
    org, key, run_id = c.organization_id, c.id, run.id
    db.commit()  # Durable lease. Do not hold the tenant lock during network I/O.
    error = None
    result = None
    try:
        adapter = Demo("outage") if simulate_failure else provider(c)
        result = adapter.fetch(kind == "VERIFY")
    except Failure as exc:
        error = exc
    except Exception:
        # Third-party exceptions can contain credentials. Never expose their text.
        error = Failure("PROVIDER_ERROR")
    db.scalar(select(Organization.id).where(Organization.id == org).with_for_update())
    c = connection(db, org, key)
    active = running(db, c)
    if active is None or active.id != run_id:
        raise HTTPException(409, "Operation superseded.")
    role = db.scalar(
        select(Membership.role)
        .join(User, User.id == Membership.user_id)
        .where(
            User.active,
            Membership.organization_id == org,
            Membership.user_id == user,
            Membership.active,
        )
    )
    if not role or "integrations" not in PERMISSIONS[role]:
        finish(db, c, active, Failure("ACCESS_CHANGED"))
        db.commit()
        raise HTTPException(403, "Access changed.")
    if active.created_at + LEASE <= now():
        error = Failure("INTERRUPTED")
    if result and not error:
        try:
            with db.begin_nested():
                reconcile(db, c, active, result)
        except SQLAlchemyError:
            error = Failure("STORAGE")
    finish(db, c, active, error)
    db.commit()
    return active


def add_mapping(
    db: Session,
    account: ExternalAccount,
    employee: UUID,
    actor: UUID,
    source: str = "MANUAL",
) -> IdentityMapping:
    row = IdentityMapping(
        organization_id=account.organization_id,
        account_id=account.id,
        employee_id=employee,
        confirmed_login=account.login,
        confirmed_by=actor,
        source=source,
    )
    db.add(row)
    db.flush()
    audit(db, account.organization_id, actor, "integration.mapping_created", row.id)
    return row


def bootstrap(db: Session, c: Connection, user: UUID) -> None:
    """Seed known fictional employee IDs only, never match by name."""
    initial = start(db, c, user, "SYNC")
    reconcile(db, c, initial, Demo("initial").fetch(False))
    finish(db, c, initial)
    for i in (0, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11):
        eid = uuid5(c.organization_id, f"employee/{i}")
        if db.scalar(
            select(Employee.id).where(
                Employee.organization_id == c.organization_id, Employee.id == eid
            )
        ):
            account = db.scalars(
                select(ExternalAccount).where(
                    ExternalAccount.connection_id == c.id,
                    ExternalAccount.external_id == str(1000 + i),
                )
            ).one()
            add_mapping(db, account, eid, user, "SYNTHETIC")
    finish(db, c, start(db, c, user, "SYNC"), Failure("UNAVAILABLE"))
    latest = start(db, c, user, "SYNC")
    reconcile(db, c, latest, Demo().fetch(False))
    finish(db, c, latest)
