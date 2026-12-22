from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import schemas as s
from app.access import Departments, Read, Settings, Vendors
from app.auth import Actor
from app.db.queries import page, scoped
from app.db.session import session
from app.models import Department, Membership, Organization, Vendor
from app.services import require_child, require_org, save

router = APIRouter(prefix="/api/v1/organizations")
DB = Annotated[Session, Depends(session)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


@router.post("", status_code=201, response_model=s.OrganizationOut)
def create_organization(
    db: DB, actor: Actor, body: s.OrganizationCreate
) -> Organization:
    return save(db, actor.id, Organization(**body.model_dump()))


@router.get("", response_model=list[s.OrganizationOut])
def list_organizations(
    db: DB, actor: Actor, limit: Limit = 25, offset: Offset = 0
) -> list[Organization]:
    return page(
        db,
        select(Organization)
        .join(Membership)
        .where(Membership.user_id == actor.id, Membership.active),
        Organization,
        limit,
        offset,
    )


@router.get("/{organization_id}", response_model=s.OrganizationOut)
def get_organization(member: Read, db: DB, organization_id: UUID) -> Organization:
    return require_org(db, organization_id)


@router.patch("/{organization_id}", response_model=s.OrganizationOut)
def update_organization(
    member: Settings, db: DB, organization_id: UUID, body: s.OrganizationPatch
) -> Organization:
    return save(db, member.user_id, require_org(db, organization_id), body)


@router.post(
    "/{organization_id}/departments", status_code=201, response_model=s.DepartmentOut
)
def create_department(
    member: Departments, db: DB, organization_id: UUID, body: s.DepartmentCreate
) -> Department:
    require_org(db, organization_id)
    return save(
        db,
        member.user_id,
        Department(organization_id=organization_id, **body.model_dump(mode="json")),
    )


@router.get("/{organization_id}/departments", response_model=list[s.DepartmentOut])
def list_departments(
    member: Read, db: DB, organization_id: UUID, limit: Limit = 25, offset: Offset = 0
) -> list[Department]:
    require_org(db, organization_id)
    return page(db, scoped(Department, organization_id), Department, limit, offset)


@router.get(
    "/{organization_id}/departments/{resource_id}", response_model=s.DepartmentOut
)
def get_department(
    member: Read, db: DB, organization_id: UUID, resource_id: UUID
) -> Department:
    return require_child(db, Department, organization_id, resource_id)


@router.patch(
    "/{organization_id}/departments/{resource_id}", response_model=s.DepartmentOut
)
def update_department(
    member: Departments,
    db: DB,
    organization_id: UUID,
    resource_id: UUID,
    body: s.DepartmentPatch,
) -> Department:
    return save(
        db,
        member.user_id,
        require_child(db, Department, organization_id, resource_id),
        body,
    )


@router.post("/{organization_id}/vendors", status_code=201, response_model=s.VendorOut)
def create_vendor(
    member: Vendors, db: DB, organization_id: UUID, body: s.VendorCreate
) -> Vendor:
    require_org(db, organization_id)
    return save(
        db,
        member.user_id,
        Vendor(organization_id=organization_id, **body.model_dump(mode="json")),
    )


@router.get("/{organization_id}/vendors", response_model=list[s.VendorOut])
def list_vendors(
    member: Read, db: DB, organization_id: UUID, limit: Limit = 25, offset: Offset = 0
) -> list[Vendor]:
    require_org(db, organization_id)
    return page(db, scoped(Vendor, organization_id), Vendor, limit, offset)


@router.get("/{organization_id}/vendors/{resource_id}", response_model=s.VendorOut)
def get_vendor(
    member: Read, db: DB, organization_id: UUID, resource_id: UUID
) -> Vendor:
    return require_child(db, Vendor, organization_id, resource_id)


@router.patch("/{organization_id}/vendors/{resource_id}", response_model=s.VendorOut)
def update_vendor(
    member: Vendors,
    db: DB,
    organization_id: UUID,
    resource_id: UUID,
    body: s.VendorPatch,
) -> Vendor:
    return save(
        db,
        member.user_id,
        require_child(db, Vendor, organization_id, resource_id),
        body,
    )
