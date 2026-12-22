from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Record(Base):
    __abstract__ = True
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.clock_timestamp(),
    )


class Organization(Record):
    __tablename__ = "organizations"
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    default_currency: Mapped[str] = mapped_column(String(3), server_default="AUD")
    timezone: Mapped[str] = mapped_column(String(64), server_default="Australia/Sydney")
    __table_args__ = (
        CheckConstraint("name ~ '[^[:space:]]'", name="organization_name_present"),
        CheckConstraint("slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'", name="valid_slug"),
        CheckConstraint(
            "default_currency IN ('AUD','USD','NZD','EUR','GBP','CAD','JPY','SGD')",
            name="supported_currency",
        ),
        CheckConstraint("btrim(timezone) <> ''", name="timezone_present"),
    )


class Owned(Record):
    __abstract__ = True
    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT")
    )


class Department(Owned):
    __tablename__ = "departments"
    description: Mapped[str | None] = mapped_column(String(500))
    __table_args__ = (
        CheckConstraint(
            "name ~ '[^[:space:]]' AND name = btrim(name)", name="department_name_valid"
        ),
    )


class Vendor(Owned):
    __tablename__ = "vendors"
    website: Mapped[str | None] = mapped_column(String(2048))
    category: Mapped[str | None] = mapped_column(String(80))
    __table_args__ = (
        CheckConstraint(
            "name ~ '[^[:space:]]' AND name = btrim(name)", name="vendor_name_valid"
        ),
    )


for model in (Department, Vendor):
    Index(
        f"uq_{model.__tablename__}_org_name",
        model.organization_id,
        func.lower(model.name),
        unique=True,
    )
