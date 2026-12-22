from uuid import uuid4

import pytest
from alembic.config import Config
from sqlalchemy import Engine, delete, func, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from alembic import command
from app.models import Department, Organization, Vendor
from app.seed import seed


def test_migration_round_trip(database: Engine) -> None:
    config = Config("alembic.ini")
    command.downgrade(config, "base")
    assert set(inspect(database).get_table_names()) == {"alembic_version"}
    command.upgrade(config, "head")
    command.check(config)
    inspector = inspect(database)
    assert set(inspector.get_table_names()) == {
        "alembic_version",
        "organizations",
        "departments",
        "vendors",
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
        (index,) = inspector.get_indexes(table)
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
