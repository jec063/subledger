from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import DB, Actor
from app.models import AuditEvent, Membership, Organization

PERMISSIONS = {
    "VIEWER": {"read"},
    "MEMBER": {"read", "vendor"},
    "ADMIN": {
        "finance",
        "licences",
        "integrations",
        "read",
        "vendor",
        "department",
        "settings",
        "members",
        "audit",
    },
    "OWNER": {
        "finance",
        "licences",
        "integrations",
        "read",
        "vendor",
        "department",
        "settings",
        "members",
        "audit",
        "transfer",
        "configure_integrations",
        "admin",
    },
}


def missing() -> HTTPException:
    return HTTPException(404, "Resource not found")


def require(role: str, permission: str) -> None:
    if permission not in PERMISSIONS.get(role, set()):
        raise HTTPException(403, "Insufficient permissions")


def authorize(permission: str) -> Callable[..., Membership]:
    def check(
        organization_id: UUID, actor: Actor, db: DB, request: Request
    ) -> Membership:
        # Serialize writers before reading roles, including competing transfers.
        if request.method != "GET":
            db.scalar(
                select(Organization.id)
                .where(Organization.id == organization_id)
                .with_for_update()
            )
        member = db.scalar(
            select(Membership)
            .where(
                Membership.organization_id == organization_id,
                Membership.user_id == actor.id,
                Membership.active,
            )
            .execution_options(populate_existing=True)
        )
        if not member:
            raise missing()
        require(member.role, permission)
        return member

    return check


Read = Annotated[Membership, Depends(authorize("read"))]
Finance = Annotated[Membership, Depends(authorize("finance"))]
Settings = Annotated[Membership, Depends(authorize("settings"))]
Departments = Annotated[Membership, Depends(authorize("department"))]
Vendors = Annotated[Membership, Depends(authorize("vendor"))]
Manager = Annotated[Membership, Depends(authorize("members"))]
Owner = Annotated[Membership, Depends(authorize("transfer"))]
Auditor = Annotated[Membership, Depends(authorize("audit"))]


def audit(db: Session, org: UUID, actor: UUID, action: str, resource: UUID) -> None:
    db.add(
        AuditEvent(
            organization_id=org,
            actor_user_id=actor,
            action=action,
            resource_type=action.split(".")[0],
            resource_id=resource,
        )
    )


Licences = Annotated[Membership, Depends(authorize("licences"))]
IntegrationManager = Annotated[Membership, Depends(authorize("integrations"))]
IntegrationOwner = Annotated[Membership, Depends(authorize("configure_integrations"))]
