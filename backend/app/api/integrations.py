from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.access import IntegrationManager, IntegrationOwner, audit, missing
from app.api.routes import Limit, Offset
from app.auth import DB
from app.integrations.base import Failure
from app.integrations.github import settings
from app.integrations.review import (
    DirectoryPage,
    Filter,
    IntegrationView,
    RunView,
    directory,
    summary,
)
from app.integrations.service import (
    add_mapping,
    bootstrap,
    connection,
    idle,
    now,
    synchronize,
)
from app.models import Connection, Employee, ExternalAccount, IdentityMapping, SyncRun
from app.schemas import Input

router = APIRouter(
    prefix="/api/v1/organizations/{organization_id}/integrations",
    tags=["GitHub membership"],
)


class Configure(Input):
    source: Literal["GITHUB_MEMBERSHIP", "SYNTHETIC"]


class Confirm(Input):
    employee_id: UUID
    account_id: UUID
    expected_login: str


@router.get("")
def integrations(db: DB, m: IntegrationManager) -> list[IntegrationView]:
    return [
        summary(db, c)
        for c in db.scalars(
            select(Connection)
            .where(Connection.organization_id == m.organization_id)
            .order_by(Connection.source)
        )
    ]


@router.post("/github", status_code=201)
def configure(db: DB, m: IntegrationOwner, body: Configure) -> IntegrationView:
    org = m.organization_id
    external, installation = "demo-" + str(org), "demo"
    if body.source == "GITHUB_MEMBERSHIP":
        try:
            binding = settings(org)
        except Failure:
            raise HTTPException(
                409, "Set the server-side GitHub App binding for this workspace first."
            ) from None
        external, installation = str(binding.org), str(binding.installation)
    c = db.scalar(
        select(Connection).where(
            Connection.organization_id == org, Connection.source == body.source
        )
    )
    if c:
        if c.status != "DISCONNECTED" or c.external_id != external:
            raise HTTPException(
                409, "Connection already exists or the organization has changed."
            )
        c.status = "CONFIGURED"
        c.installation_id = installation
        c.error = None
    else:
        c = Connection(
            organization_id=org,
            provider="GITHUB",
            source=body.source,
            installation_id=installation,
            external_id=external,
            created_by=m.user_id,
        )
        db.add(c)
        db.flush()
        if body.source == "SYNTHETIC":
            bootstrap(db, c, m.user_id)
    audit(db, org, m.user_id, "integration.configured", c.id)
    result = summary(db, c)
    db.commit()
    return result


@router.get("/{key}")
def detail(db: DB, m: IntegrationManager, key: UUID) -> IntegrationView:
    return summary(db, connection(db, m.organization_id, key))


@router.post("/{key}/verify")
def verify(db: DB, m: IntegrationManager, key: UUID) -> RunView:
    return RunView.model_validate(
        synchronize(db, connection(db, m.organization_id, key), m.user_id, "VERIFY")
    )


@router.post("/{key}/sync")
def sync(
    db: DB, m: IntegrationManager, key: UUID, simulate_failure: bool = False
) -> RunView:
    return RunView.model_validate(
        synchronize(
            db,
            connection(db, m.organization_id, key),
            m.user_id,
            "SYNC",
            simulate_failure,
        )
    )


@router.get("/{key}/sync-runs")
def history(
    db: DB, m: IntegrationManager, key: UUID, limit: Limit = 25, offset: Offset = 0
) -> list[RunView]:
    c = connection(db, m.organization_id, key)
    return [
        RunView.model_validate(r)
        for r in db.scalars(
            select(SyncRun)
            .where(SyncRun.connection_id == c.id)
            .order_by(SyncRun.created_at.desc(), SyncRun.id.desc())
            .limit(limit)
            .offset(offset)
        )
    ]


@router.get("/{key}/accounts")
def accounts(
    db: DB,
    m: IntegrationManager,
    key: UUID,
    limit: Limit = 25,
    offset: Offset = 0,
    search: Annotated[str, Query(max_length=120)] = "",
    focus: Filter = "all",
) -> DirectoryPage:
    return directory(
        db, connection(db, m.organization_id, key), search.strip(), focus, limit, offset
    )


def editable(db: Session, org: UUID, key: UUID) -> Connection:
    c = connection(db, org, key)
    idle(db, c)
    if c.status == "DISCONNECTED":
        raise HTTPException(409, "This integration is disconnected.")
    return c


@router.post("/{key}/mappings", status_code=201)
def confirm(db: DB, m: IntegrationManager, key: UUID, body: Confirm) -> dict[str, UUID]:
    c = editable(db, m.organization_id, key)
    account = db.scalar(
        select(ExternalAccount).where(
            ExternalAccount.id == body.account_id, ExternalAccount.connection_id == c.id
        )
    )
    employee = db.scalar(
        select(Employee).where(
            Employee.id == body.employee_id,
            Employee.organization_id == c.organization_id,
        )
    )
    if not account or not employee:
        raise missing()
    if not account.present or account.login != body.expected_login:
        raise HTTPException(409, "Review the current membership before confirming.")
    if db.scalar(
        select(IdentityMapping.id).where(
            IdentityMapping.account_id == account.id,
            IdentityMapping.revoked_at.is_(None),
        )
    ):
        raise HTTPException(409, "Remove the existing mapping first.")
    row = add_mapping(db, account, employee.id, m.user_id)
    db.commit()
    return {"id": row.id}


@router.delete("/{key}/mappings/{mapping_id}", status_code=204)
def remove(db: DB, m: IntegrationManager, key: UUID, mapping_id: UUID) -> None:
    c = editable(db, m.organization_id, key)
    mapping = db.scalar(
        select(IdentityMapping)
        .join(ExternalAccount, ExternalAccount.id == IdentityMapping.account_id)
        .where(
            ExternalAccount.connection_id == c.id,
            IdentityMapping.id == mapping_id,
            IdentityMapping.revoked_at.is_(None),
        )
    )
    if not mapping:
        raise missing()
    mapping.revoked_at = now()
    mapping.revoked_by = m.user_id
    audit(db, c.organization_id, m.user_id, "integration.mapping_removed", mapping.id)
    db.commit()


@router.post("/{key}/disconnect", status_code=204)
def disconnect(db: DB, m: IntegrationOwner, key: UUID) -> None:
    c = editable(db, m.organization_id, key)
    c.status = "DISCONNECTED"
    c.error = None
    audit(db, c.organization_id, m.user_id, "integration.disconnected", c.id)
    db.commit()
