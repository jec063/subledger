from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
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
    UniqueConstraint(
        model.organization_id, model.id, name=f"uq_{model.__tablename__}_tenant_id"
    )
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
    changes: Mapped[dict[str, dict[str, str | None]] | None] = mapped_column(
        JSONB(none_as_null=True)
    )
    __tablename__ = "audit_events"
    actor_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(50))
    resource_type: Mapped[str] = mapped_column(String(32))
    resource_id: Mapped[UUID]
    __table_args__ = (Index("audit_page", "organization_id", "created_at", "id"),)


class Priced(Owned):
    __abstract__ = True
    vendor_id: Mapped[UUID]
    pricing_model: Mapped[str] = mapped_column(String(12))
    currency: Mapped[str] = mapped_column(String(3))
    billing_frequency: Mapped[str] = mapped_column(String(12))


class Plan(Priced):
    __tablename__ = "plans"
    default_unit_price: Mapped[Decimal] = mapped_column(Numeric())
    description: Mapped[str | None] = mapped_column(String(500))
    active: Mapped[bool] = mapped_column(server_default="true")
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "vendor_id"], ["vendors.organization_id", "vendors.id"]
        ),
        UniqueConstraint("organization_id", "vendor_id", "id", name="plan_vendor_key"),
        Index(
            "unique_plan",
            "organization_id",
            "vendor_id",
            text("lower(name)"),
            unique=True,
        ),
    )


class Subscription(Priced):
    minimum_seats: Mapped[int | None]
    reduction_policy: Mapped[str] = mapped_column(String(12), server_default="UNKNOWN")
    __tablename__ = "subscriptions"
    plan_id: Mapped[UUID]
    department_id: Mapped[UUID | None]
    unit_price: Mapped[Decimal] = mapped_column(Numeric())
    quantity: Mapped[int]
    start_date: Mapped[date]
    end_date: Mapped[date | None]
    auto_renew: Mapped[bool]
    cancellation_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    cancellation_effective_date: Mapped[date | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "vendor_id", "plan_id"],
            ["plans.organization_id", "plans.vendor_id", "plans.id"],
        ),
        ForeignKeyConstraint(
            ["organization_id", "department_id"],
            ["departments.organization_id", "departments.id"],
        ),
        CheckConstraint(
            "quantity BETWEEN 1 AND 1000000 AND (pricing_model='PER_SEAT' OR quantity=1)",
            name="contract_quantity",
        ),
        UniqueConstraint("organization_id", "id", name="contract_scope"),
        CheckConstraint(
            "minimum_seats IS NULL OR (pricing_model='PER_SEAT' AND minimum_seats BETWEEN 1 AND quantity)",
            name="seat_floor",
        ),
        CheckConstraint(
            "reduction_policy IN ('UNKNOWN','RENEWAL','BLOCKED')", name="seat_policy"
        ),
        CheckConstraint(
            "(end_date IS NULL OR end_date > start_date) AND (auto_renew OR end_date IS NOT NULL)",
            name="valid_term",
        ),
        CheckConstraint(
            "(cancellation_requested_at IS NULL) = (cancellation_effective_date IS NULL) AND (end_date IS NULL OR cancellation_effective_date < end_date)",
            name="valid_cancellation",
        ),
        Index("contract_vendor", "organization_id", "vendor_id", "plan_id"),
        Index("contract_department", "organization_id", "department_id"),
        Index("contract_start", "organization_id", "start_date"),
        Index("contract_name", "organization_id", text("lower(name)"), "id"),
    )


for table, price in (
    (Base.metadata.tables["plans"], "default_unit_price"),
    (Base.metadata.tables["subscriptions"], "unit_price"),
):
    for label, condition in {
        "name": "name ~ '[^[:space:]]'",
        "model": "pricing_model IN ('PER_SEAT','FLAT_RATE')",
        "frequency": "billing_frequency IN ('MONTHLY','QUARTERLY','SEMIANNUAL','ANNUAL')",
        "currency": "currency IN ('AUD','USD','NZD','EUR','GBP','CAD','JPY','SGD')",
        "price": f"{price} BETWEEN 0 AND 999999999.99 AND scale({price}) <= CASE WHEN currency='JPY' THEN 0 ELSE 2 END",
    }.items():
        CheckConstraint(condition, name=f"{table.name}_{label}", table=table)


class Employee(Owned):
    __tablename__ = "employees"
    reference: Mapped[str] = mapped_column(String(120))
    work_email: Mapped[str] = mapped_column(String(254))
    job_title: Mapped[str] = mapped_column(String(120))
    department_id: Mapped[UUID | None]
    status: Mapped[str] = mapped_column(String(12))
    start_date: Mapped[date]
    end_date: Mapped[date | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "department_id"],
            ["departments.organization_id", "departments.id"],
        ),
        UniqueConstraint("organization_id", "id", name="employee_scope"),
        UniqueConstraint("organization_id", "work_email", name="employee_email"),
        UniqueConstraint("organization_id", "reference", name="employee_ref"),
        CheckConstraint(
            "work_email=lower(btrim(work_email)) AND reference=upper(btrim(reference)) AND btrim(name)<>''",
            name="employee_normalized",
        ),
        CheckConstraint(
            "status IN ('ACTIVE','ON_LEAVE','DEPARTED') AND (status='DEPARTED')=(end_date IS NOT NULL) AND (end_date IS NULL OR end_date>start_date)",
            name="employment_term",
        ),
        Index("employee_page", "organization_id", text("lower(name)"), "id"),
        Index("department_roster", "organization_id", "department_id", "status"),
    )


class Assignment(TenantRow):
    __tablename__ = "assignments"
    employee_id: Mapped[UUID]
    subscription_id: Mapped[UUID]
    assigned_on: Mapped[date]
    revoked_on: Mapped[date | None]
    assigned_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    revoked_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    source: Mapped[str] = mapped_column(String(12))
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["employees.organization_id", "employees.id"],
        ),
        ForeignKeyConstraint(
            ["organization_id", "subscription_id"],
            ["subscriptions.organization_id", "subscriptions.id"],
        ),
        UniqueConstraint("organization_id", "id", name="assignment_scope"),
        CheckConstraint(
            "source IN ('MANUAL','SYNTHETIC') AND (revoked_on IS NULL)=(revoked_by IS NULL) AND (revoked_on IS NULL OR revoked_on>=assigned_on)",
            name="assignment_term",
        ),
        Index(
            "seat_history",
            "organization_id",
            "subscription_id",
            "assigned_on",
            "revoked_on",
        ),
        Index("employee_history", "organization_id", "employee_id", "assigned_on"),
        Index(
            "open_seat",
            "subscription_id",
            "employee_id",
            unique=True,
            postgresql_where=text("revoked_on IS NULL"),
        ),
    )


class Observation(TenantRow):
    __tablename__ = "usage_observations"
    assignment_id: Mapped[UUID]
    observed_on: Mapped[date]
    coverage_start: Mapped[date]
    coverage_end: Mapped[date]
    last_activity: Mapped[date | None]
    source: Mapped[str] = mapped_column(String(12))
    recorded_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "assignment_id"],
            ["assignments.organization_id", "assignments.id"],
        ),
        CheckConstraint(
            "source IN ('MANUAL','SYNTHETIC') AND coverage_start<=coverage_end AND coverage_end<=observed_on AND (last_activity IS NULL OR last_activity BETWEEN coverage_start AND coverage_end)",
            name="observation_term",
        ),
        Index(
            "last_evidence",
            "organization_id",
            "assignment_id",
            "observed_on",
            "created_at",
        ),
    )


class Connection(TenantRow):
    __tablename__ = "integration_connections"
    provider: Mapped[str] = mapped_column(default="GITHUB")
    source: Mapped[str]
    external_id: Mapped[str]
    installation_id: Mapped[str]
    name: Mapped[str | None]
    status: Mapped[str] = mapped_column(default="CONFIGURED")
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None]
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "provider", "source"),
        CheckConstraint("source IN ('SYNTHETIC','GITHUB_MEMBERSHIP')"),
        CheckConstraint(
            "status IN ('CONFIGURED','CONNECTED','DEMO','ATTENTION','DISCONNECTED')"
        ),
        Index(
            "bound_installation",
            "provider",
            "installation_id",
            unique=True,
            postgresql_where=text("source='GITHUB_MEMBERSHIP'"),
        ),
    )


class SyncRun(TenantRow):
    __tablename__ = "sync_runs"
    connection_id: Mapped[UUID]
    requested_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str]
    status: Mapped[str] = mapped_column(default="RUNNING")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    received: Mapped[int] = mapped_column(default=0)
    added: Mapped[int] = mapped_column(default=0)
    updated: Mapped[int] = mapped_column(default=0)
    unchanged: Mapped[int] = mapped_column(default=0)
    missing: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "connection_id"],
            ["integration_connections.organization_id", "integration_connections.id"],
        ),
        UniqueConstraint("organization_id", "connection_id", "id"),
        CheckConstraint(
            "kind IN ('SYNC','VERIFY') AND status IN ('RUNNING','SUCCEEDED','FAILED')"
        ),
        Index(
            "one_running",
            "connection_id",
            unique=True,
            postgresql_where=text("status='RUNNING'"),
        ),
        Index("sync_history", "connection_id", "created_at", "id"),
    )


class ExternalAccount(TenantRow):
    __tablename__ = "external_accounts"
    connection_id: Mapped[UUID]
    external_id: Mapped[str]
    login: Mapped[str]
    account_type: Mapped[str]
    present: Mapped[bool] = mapped_column(default=True)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_run_id: Mapped[UUID]
    change: Mapped[str]
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "connection_id", "last_run_id"],
            ["sync_runs.organization_id", "sync_runs.connection_id", "sync_runs.id"],
        ),
        UniqueConstraint("connection_id", "external_id"),
        UniqueConstraint("organization_id", "id"),
        Index("external_directory", "connection_id", text("lower(login)"), "id"),
    )


class IdentityMapping(TenantRow):
    __tablename__ = "identity_mappings"
    account_id: Mapped[UUID]
    employee_id: Mapped[UUID]
    source: Mapped[str]
    confirmed_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    confirmed_login: Mapped[str]
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "account_id"],
            ["external_accounts.organization_id", "external_accounts.id"],
        ),
        ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["employees.organization_id", "employees.id"],
        ),
        CheckConstraint("source IN ('MANUAL','SYNTHETIC')"),
        Index(
            "one_current_mapping",
            "account_id",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
        ),
        Index("mapped_employee", "organization_id", "employee_id"),
    )
