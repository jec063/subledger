from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.models import Organization, Owned, Record


def scoped[T: Owned](model: type[T], organization_id: UUID) -> Select[tuple[T]]:
    return select(model).where(model.organization_id == organization_id)


def page[T: Record](
    db: Session, query: Select[tuple[T]], model: type[T], limit: int, offset: int
) -> list[T]:
    return list(
        db.scalars(
            query.order_by(func.lower(model.name), model.id).limit(limit).offset(offset)
        )
    )


def organization(db: Session, organization_id: UUID) -> Organization | None:
    return db.get(Organization, organization_id)
