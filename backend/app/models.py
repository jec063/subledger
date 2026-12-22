from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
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


class IdentityRow(Base):
    __abstract__ = True
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class User(IdentityRow):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(254), unique=True)
    display_name: Mapped[str] = mapped_column(String(120))
    active: Mapped[bool] = mapped_column(server_default="true")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.clock_timestamp(),
    )
    __table_args__ = (
        CheckConstraint(
            "email=lower(btrim(email)) AND email<>''", name="normalized_email"
        ),
    )


class Credential(Base):
    __tablename__ = "credentials"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    purpose: Mapped[str] = mapped_column(String(10))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    __table_args__ = (
        CheckConstraint("purpose IN ('login','session')", name="valid_purpose"),
    )


class TenantRow(IdentityRow):
    __abstract__ = True
    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT")
    )


class Membership(TenantRow):
    __tablename__ = "memberships"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    role: Mapped[str] = mapped_column(String(10))
    active: Mapped[bool] = mapped_column(server_default="true")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.clock_timestamp(),
    )
    __table_args__ = (
        UniqueConstraint("organization_id", "user_id", name="one_membership"),
        CheckConstraint(
            "role IN ('OWNER','ADMIN','MEMBER','VIEWER') AND (role <> 'OWNER' OR active)",
            name="valid_member",
        ),
        Index(
            "unique_owner",
            "organization_id",
            unique=True,
            postgresql_where=text("role='OWNER'"),
        ),
    )


class Invitation(TenantRow):
    __tablename__ = "invitations"
    recipient_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    invited_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    role: Mapped[str] = mapped_column(String(10))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint(
            "role IN ('ADMIN','MEMBER','VIEWER')", name="valid_invite_role"
        ),
        CheckConstraint(
            "accepted_at IS NULL OR revoked_at IS NULL", name="one_outcome"
        ),
        Index(
            "open_invite",
            "organization_id",
            "recipient_id",
            unique=True,
            postgresql_where=text("accepted_at IS NULL AND revoked_at IS NULL"),
        ),
    )


class AuditEvent(TenantRow):
    __tablename__ = "audit_events"
    actor_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(50))
    resource_type: Mapped[str] = mapped_column(String(32))
    resource_id: Mapped[UUID]
    __table_args__ = (Index("audit_page", "organization_id", "created_at", "id"),)
