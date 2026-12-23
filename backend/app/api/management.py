from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, EmailStr
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.access import Auditor, Manager, Owner, audit, missing, require
from app.api.routes import Limit, Offset
from app.auth import DB, Actor
from app.models import AuditEvent, Invitation, Membership, Organization, User
from app.schemas import Input

router = APIRouter(prefix="/api/v1")
ORG = "/organizations/{organization_id}"


class RoleChange(Input):
    role: Literal["ADMIN", "MEMBER", "VIEWER"]


class Invite(RoleChange):
    email: EmailStr


class Transfer(Input):
    membership_id: UUID


class MemberOut(BaseModel):
    id: UUID
    user_id: UUID
    organization_id: UUID
    role: str
    active: bool


class InviteOut(BaseModel):
    id: UUID
    organization_id: UUID
    recipient_id: UUID
    invited_by: UUID
    role: str
    expires_at: datetime
    created_at: datetime


class EventOut(BaseModel):
    changes: dict[str, dict[str, str | None]] | None = None
    id: UUID
    organization_id: UUID
    actor_user_id: UUID
    action: str
    resource_type: str
    resource_id: UUID
    created_at: datetime


def target(db: Session, org: UUID, member_id: UUID) -> Membership:
    row = db.scalar(
        select(Membership).where(
            Membership.organization_id == org,
            Membership.id == member_id,
            Membership.active,
        )
    )
    if not row:
        raise missing()
    return row


def manageable(actor: Membership, role: str) -> None:
    if role == "OWNER":
        raise HTTPException(403, "Use ownership transfer")
    if role == "ADMIN":
        require(actor.role, "admin")


class TeamMember(MemberOut):
    display_name: str


@router.get(ORG + "/members")
def members(
    db: DB, actor: Manager, limit: Limit = 25, offset: Offset = 0
) -> list[TeamMember]:
    query = (
        select(Membership, User.display_name)
        .join(User)
        .where(Membership.organization_id == actor.organization_id, Membership.active)
        .order_by(Membership.created_at, Membership.id)
        .limit(limit)
        .offset(offset)
    )
    return [
        TeamMember(
            **MemberOut.model_validate(row, from_attributes=True).model_dump(),
            display_name=name,
        )
        for row, name in db.execute(query)
    ]


@router.get(ORG + "/members/{member_id}", response_model=MemberOut)
def member(db: DB, actor: Manager, member_id: UUID) -> Membership:
    return target(db, actor.organization_id, member_id)


@router.patch(ORG + "/members/{member_id}", response_model=MemberOut)
def change_role(
    db: DB, actor: Manager, member_id: UUID, body: RoleChange
) -> Membership:
    row = target(db, actor.organization_id, member_id)
    manageable(actor, row.role)
    manageable(actor, body.role)
    row.role = body.role
    audit(db, row.organization_id, actor.user_id, "membership.role_changed", row.id)
    db.commit()
    return row


@router.delete(ORG + "/members/{member_id}", status_code=204)
def remove(db: DB, actor: Manager, member_id: UUID) -> None:
    row = target(db, actor.organization_id, member_id)
    manageable(actor, row.role)
    row.active = False
    audit(db, row.organization_id, actor.user_id, "membership.removed", row.id)
    db.commit()


@router.post(ORG + "/transfer-ownership", response_model=MemberOut)
def transfer(db: DB, actor: Owner, body: Transfer) -> Membership:
    row = target(db, actor.organization_id, body.membership_id)
    if row.id == actor.id or not db.scalar(
        select(User.active).where(User.id == row.user_id).with_for_update()
    ):
        raise HTTPException(409, "Ineligible recipient")
    actor.role = "ADMIN"
    db.flush()
    row.role = "OWNER"
    audit(
        db,
        row.organization_id,
        actor.user_id,
        "membership.ownership_transferred",
        row.id,
    )
    db.commit()
    return row


def open_invites() -> Select[tuple[Invitation]]:
    return select(Invitation).where(
        Invitation.accepted_at.is_(None), Invitation.revoked_at.is_(None)
    )


def outstanding() -> Select[tuple[Invitation]]:
    return (
        open_invites()
        .where(Invitation.expires_at > func.clock_timestamp())
        .order_by(Invitation.created_at, Invitation.id)
    )


@router.post(ORG + "/invitations", status_code=201, response_model=InviteOut)
def invite(db: DB, actor: Manager, body: Invite) -> Invitation:
    manageable(actor, body.role)
    org = actor.organization_id
    uid = db.scalar(
        select(User.id).where(User.email == body.email.lower(), User.active)
    )
    if not uid:
        raise missing()
    if db.scalar(
        select(Membership.id).where(
            Membership.organization_id == org,
            Membership.user_id == uid,
            Membership.active,
        )
    ):
        raise HTTPException(409, "Already a member")
    now = datetime.now(UTC)
    prior = db.scalar(
        open_invites().where(
            Invitation.organization_id == org, Invitation.recipient_id == uid
        )
    )
    if prior:
        if prior.expires_at > now:
            raise HTTPException(409, "Already invited")
        prior.revoked_at = now
        db.flush()
    row = Invitation(
        organization_id=org,
        recipient_id=uid,
        role=body.role,
        invited_by=actor.user_id,
        expires_at=now + timedelta(days=2),
    )
    db.add(row)
    db.flush()
    audit(db, org, actor.user_id, "invitation.created", row.id)
    db.commit()
    return row


@router.get(ORG + "/invitations", response_model=list[InviteOut])
def invitations(
    db: DB, actor: Manager, limit: Limit = 25, offset: Offset = 0
) -> list[Invitation]:
    return list(
        db.scalars(
            outstanding()
            .where(Invitation.organization_id == actor.organization_id)
            .limit(limit)
            .offset(offset)
        )
    )


@router.delete(ORG + "/invitations/{invite_id}", status_code=204)
def revoke(db: DB, actor: Manager, invite_id: UUID) -> None:
    row = db.scalar(
        outstanding().where(
            Invitation.organization_id == actor.organization_id,
            Invitation.id == invite_id,
        )
    )
    if not row:
        raise missing()
    manageable(actor, row.role)
    row.revoked_at = datetime.now(UTC)
    audit(db, row.organization_id, actor.user_id, "invitation.revoked", row.id)
    db.commit()


@router.get("/me/invitations", response_model=list[InviteOut])
def inbox(
    db: DB, actor: Actor, limit: Limit = 25, offset: Offset = 0
) -> list[Invitation]:
    return list(
        db.scalars(
            outstanding()
            .where(Invitation.recipient_id == actor.id)
            .limit(limit)
            .offset(offset)
        )
    )


@router.post("/me/invitations/{invite_id}/accept", response_model=MemberOut)
def accept(db: DB, actor: Actor, invite_id: UUID) -> Membership:
    org = db.scalar(
        select(Organization.id)
        .join(Invitation)
        .where(Invitation.id == invite_id, Invitation.recipient_id == actor.id)
        .with_for_update(of=Organization)
    )
    if not org:
        raise missing()
    row = db.scalar(
        outstanding().where(
            Invitation.id == invite_id,
            Invitation.recipient_id == actor.id,
            Invitation.organization_id == org,
        )
    )
    if not row:
        raise missing()
    issuer = db.scalar(
        select(Membership)
        .join(User)
        .where(
            Membership.organization_id == org,
            Membership.user_id == row.invited_by,
            Membership.active,
            User.active,
        )
    )
    if (
        not issuer
        or issuer.role not in {"ADMIN", "OWNER"}
        or (row.role == "ADMIN" and issuer.role != "OWNER")
    ):
        raise missing()
    recipient = db.scalar(
        select(Membership).where(
            Membership.organization_id == org, Membership.user_id == actor.id
        )
    )
    if recipient and recipient.active:
        raise HTTPException(409, "Already a member")
    if not recipient:
        recipient = Membership(organization_id=org, user_id=actor.id)
        db.add(recipient)
    recipient.active = True
    recipient.role = row.role
    row.accepted_at = datetime.now(UTC)
    audit(db, org, actor.id, "invitation.accepted", row.id)
    db.commit()
    return recipient


@router.get(
    ORG + "/audit-events",
    response_model=list[EventOut],
    response_model_exclude_none=True,
)
def events(
    db: DB,
    actor: Auditor,
    action: str | None = None,
    resource_type: str | None = None,
    limit: Limit = 25,
    offset: Offset = 0,
) -> list[AuditEvent]:
    query = select(AuditEvent).where(
        AuditEvent.organization_id == actor.organization_id
    )
    if action:
        query = query.where(AuditEvent.action == action)
    if resource_type:
        query = query.where(AuditEvent.resource_type == resource_type)
    return list(
        db.scalars(
            query.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )


class OwnRole(BaseModel):
    organization_id: UUID
    role: Literal["OWNER", "ADMIN", "MEMBER", "VIEWER"]


@router.get("/me/memberships", response_model=list[OwnRole])
def own_memberships(
    db: DB, actor: Actor, limit: Limit = 25, offset: Offset = 0
) -> list[Membership]:
    return list(
        db.scalars(
            select(Membership)
            .where(Membership.user_id == actor.id, Membership.active)
            .order_by(Membership.organization_id)
            .limit(limit)
            .offset(offset)
        )
    )
