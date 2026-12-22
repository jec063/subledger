from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import queries
from app.models import Organization, Owned, Record
from app.schemas import Patch


def require_org(db: Session, organization_id: UUID) -> Organization:
    org = queries.organization(db, organization_id)
    if org is None:
        raise HTTPException(404, "Organization not found")
    return org


def require_child[T: Owned](
    db: Session, model: type[T], organization_id: UUID, resource_id: UUID
) -> T:
    row = db.scalar(
        queries.scoped(model, organization_id).where(model.id == resource_id)
    )
    if row is None:
        raise HTTPException(404, f"{model.__name__} not found")
    return row


def save[T: Record](db: Session, row: T, patch: Patch | None = None) -> T:
    if patch:
        for key, value in patch.model_dump(mode="json", exclude_unset=True).items():
            setattr(row, key, value)
    db.add(row)
    try:
        db.flush()
        db.refresh(row)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        match getattr(exc.orig, "sqlstate", None):
            case "23505":
                raise HTTPException(
                    409, "Organization slug or scoped name already exists"
                ) from exc
            case "23503":
                raise HTTPException(404, "Organization not found") from exc
            case _:
                raise HTTPException(422, "Invalid record") from exc
    return row
