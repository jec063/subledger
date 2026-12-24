from uuid import uuid4

import pytest
from alembic.config import Config
from sqlalchemy import Engine, delete, func, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from alembic import command
from app.auth import issue
from app.models import Department, Membership, Organization, User, Vendor
from app.operator import bootstrap
from app.seed import seed


def test_migration_round_trip(database: Engine) -> None:
    config = Config("alembic.ini")
    command.downgrade(config, "base")
    assert set(inspect(database).get_table_names()) == {"alembic_version"}
    command.upgrade(config, "4f7c9da449bb")
    with database.begin() as conn:
        conn.exec_driver_sql(
            "INSERT INTO organizations(name,slug) VALUES ('Legacy','legacy')"
        )
        for table in ("departments", "vendors"):
            conn.exec_driver_sql(
                f"INSERT INTO {table}(name,organization_id) SELECT 'Legacy',id FROM organizations"
            )
    command.upgrade(config, "head")
    command.check(config)
    with database.connect() as conn:
        for table in ("organizations", "departments", "vendors"):
            assert (
                conn.exec_driver_sql(f"SELECT name FROM {table}").scalar_one()
                == "Legacy"
            )
        assert (
            conn.exec_driver_sql("SELECT count(*) FROM memberships").scalar_one() == 0
        )
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    inspector = inspect(database)
    assert set(inspector.get_table_names()) == {
        "alembic_version",
        "credentials",
        "users",
        "memberships",
        "invitations",
        "audit_events",
        "organizations",
        "departments",
        "vendors",
        "plans",
        "subscriptions",
        "employees",
        "assignments",
        "usage_observations",
        "integration_connections",
        "external_accounts",
        "identity_mappings",
        "sync_runs",
    }
    assert {c["name"] for c in inspector.get_check_constraints("organizations")} == {
        "organization_name_present",
        "valid_slug",
        "supported_currency",
        "timezone_present",
    }
    for table in ("departments", "vendors"):
        (fk,) = inspector.get_foreign_keys(table)
        assert fk["referred_table"] == "organizations"
        assert fk["options"]["ondelete"] == "RESTRICT"
        (index,) = [
            i
            for i in inspector.get_indexes(table)
            if not i.get("duplicates_constraint")
        ]
        assert index["unique"] and index["column_names"][0] == "organization_id"


def test_constraint_rollback(db: Session) -> None:
    db.add(Organization(name="First", slug="one"))
    db.flush()
    db.add(Organization(name="Conflict", slug="one"))
    with pytest.raises(IntegrityError, match="UniqueViolation"):
        db.commit()
    db.rollback()
    assert db.scalar(select(Organization)) is None
    db.add(Organization(name="Unsupported", slug="two", default_currency="ZZZ"))
    with pytest.raises(IntegrityError, match="CheckViolation"):
        db.flush()


@pytest.mark.parametrize("model", [Department, Vendor])
def test_referential_integrity(
    db: Session, model: type[Department] | type[Vendor]
) -> None:
    db.add(model(name="Orphan", organization_id=uuid4()))
    with pytest.raises(IntegrityError, match="ForeignKeyViolation"):
        db.flush()
    db.rollback()
    org = Organization(name="Parent", slug="parent")
    db.add(org)
    db.flush()
    db.add(model(name="Linked", organization_id=org.id))
    db.flush()
    with pytest.raises(IntegrityError, match="ForeignKeyViolation"):
        db.execute(delete(Organization).where(Organization.id == org.id))


def test_seed(db: Session) -> None:
    seed(db)
    db.commit()
    vendor = db.scalars(select(Vendor)).first()
    assert vendor
    vendor.category = "Edited"
    db.commit()
    seed(db)
    db.expire_all()
    assert vendor.category == "Edited"
    assert [
        db.scalar(select(func.count()).select_from(m))
        for m in (Organization, Department, Vendor)
    ] == [3, 18, 30]


def test_seed_skips_unrelated_slug(db: Session) -> None:
    org = Organization(name="Unrelated", slug="harbour-analytics")
    db.add(org)
    db.flush()
    seed(db)
    db.refresh(org)
    assert org.name == "Unrelated"
    for model in (Department, Vendor):
        assert db.scalar(select(model).where(model.organization_id == org.id)) is None


def test_owner_check_at_commit(db: Session) -> None:
    db.add(Organization(name="Unowned", slug="unowned"))
    db.flush()
    with pytest.raises(IntegrityError, match="Organization requires an owner"):
        db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


def test_bootstrap_legacy(database: Engine) -> None:
    config = Config("alembic.ini")
    command.downgrade(config, "4f7c9da449bb")
    with database.begin() as conn:
        oid = conn.exec_driver_sql(
            "INSERT INTO organizations(name,slug) VALUES ('Legacy','legacy') RETURNING id"
        ).scalar_one()
    command.upgrade(config, "head")
    try:
        with Session(database) as db:
            seed(db, claim_demo=True)
            db.flush()
            user = db.scalars(select(User)).first()
            assert user
            assert not db.scalar(
                select(Membership).where(Membership.organization_id == oid)
            )
            bootstrap(db, oid, user)
            db.flush()
            with pytest.raises(ValueError):
                bootstrap(db, oid, user)
            assert (
                db.scalar(
                    select(Membership.role).where(Membership.organization_id == oid)
                )
                == "OWNER"
            )
    finally:
        with database.begin() as conn:
            conn.execute(delete(Organization).where(Organization.id == oid))


def test_prompt_two_upgrade(database: Engine) -> None:
    config = Config("alembic.ini")
    command.downgrade(config, "04695250b351")
    with Session(database) as unit, unit.begin():
        seed(unit)
        user = unit.scalars(select(User)).first()
        org = unit.scalars(select(Organization)).first()
        assert user and org
        issue(unit, user, login=True)
        unit.execute(
            text("""INSERT INTO audit_events(organization_id,actor_user_id,resource_type,resource_id,action)
        VALUES(:org,:actor,'organization',:org,'organization.updated')"""),
            {"org": org.id, "actor": user.id},
        )

    def snapshot() -> list[list[tuple[object, ...]]]:
        with database.connect() as conn:
            return [
                [
                    tuple(row)
                    for row in conn.exec_driver_sql(f"SELECT * FROM {name} ORDER BY 1")
                ]
                for name in (
                    "organizations",
                    "users",
                    "credentials",
                    "memberships",
                    "departments",
                    "vendors",
                    "audit_events",
                )
            ]

    try:
        before = snapshot()
        command.upgrade(config, "head")
        after = snapshot()
        assert before[:-1] == after[:-1]
        assert before[-1] == [r[:-1] for r in after[-1]]
        command.downgrade(config, "04695250b351")
        assert snapshot() == before
    finally:
        command.downgrade(config, "base")
        command.upgrade(config, "head")
