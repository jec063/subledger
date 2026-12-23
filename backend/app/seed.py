"""Insert synthetic Australian demo directories without modifying existing rows."""

import argparse
from datetime import date
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.session import engine
from app.finance.demo import portfolio
from app.licences.demo import staff
from app.models import Department, Membership, Organization, User, Vendor

ORGS = {
    "Harbour Analytics": "Australia/Sydney",
    "Southern Cross Design": "Australia/Brisbane",
    "Melbourne Digital Studio": "Australia/Melbourne",
}
DEPARTMENTS = [
    "Engineering",
    "Finance",
    "Marketing",
    "Sales",
    "Operations",
    "Human Resources",
]
VENDORS = {
    "Slack": "Communication",
    "GitHub": "Engineering",
    "Zoom": "Meetings",
    "Notion": "Knowledge",
    "Microsoft 365": "Productivity",
    "Salesforce": "CRM",
    "HubSpot": "Marketing",
    "Jira": "Project management",
    "Dropbox": "Storage",
    "Figma": "Design",
}


ROLES = [
    {"owner": "OWNER", "admin": "ADMIN", "member": "MEMBER", "viewer": "VIEWER"},
    {"admin": "OWNER", "member": "VIEWER"},
    {"viewer": "OWNER"},
]


def seed(
    db: Session, *, claim_demo: bool = False, reference: date | None = None
) -> None:
    ids = {}
    for key in ("owner", "admin", "member", "viewer", "guest"):
        uid = uuid5(NAMESPACE_URL, "https://subledger.example/accounts/" + key)
        email = key + "@example.com"
        db.execute(
            insert(User)
            .values(id=uid, email=email, display_name="Demo " + key.title())
            .on_conflict_do_nothing()
        )
        if not db.scalar(select(User.id).where(User.id == uid, User.email == email)):
            raise ValueError("Conflicting synthetic identity")
        ids[key] = uid
    for (name, zone), roles in zip(ORGS.items(), ROLES, strict=True):
        slug = name.lower().replace(" ", "-")
        oid = uuid5(NAMESPACE_URL, f"https://subledger.example/synthetic/{slug}")
        created = db.scalar(
            insert(Organization)
            .values(id=oid, name=name, slug=slug, timezone=zone)
            .on_conflict_do_nothing()
            .returning(Organization.id)
        )
        org = db.get(Organization, oid, with_for_update=True)
        if not org or org.slug != slug:
            continue
        if reference and db.scalar(
            select(Membership.id).where(Membership.organization_id == oid)
        ):
            portfolio(db, oid, reference, list(ORGS).index(name))
            staff(db, oid, reference, list(ORGS).index(name), DEPARTMENTS)
            continue
        if not created and not claim_demo:
            continue
        if db.scalar(select(Membership.id).where(Membership.organization_id == oid)):
            continue
        for key, role in roles.items():
            db.add(Membership(organization_id=oid, user_id=ids[key], role=role))
        for department in DEPARTMENTS:
            db.execute(
                insert(Department)
                .values(
                    id=uuid5(oid, "department/" + department),
                    organization_id=oid,
                    name=department,
                )
                .on_conflict_do_nothing()
            )
        for vendor, category in VENDORS.items():
            db.execute(
                insert(Vendor)
                .values(
                    id=uuid5(oid, "vendor/" + vendor),
                    organization_id=oid,
                    name=vendor,
                    category=category,
                )
                .on_conflict_do_nothing()
            )

        if reference:
            portfolio(db, oid, reference, list(ORGS).index(name))
            staff(db, oid, reference, list(ORGS).index(name), DEPARTMENTS)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--claim-demo",
        action="store_true",
        help="Assign roles to unclaimed Prompt 1 synthetic IDs",
    )
    parser.add_argument(
        "--reference-date",
        type=date.fromisoformat,
        help="Insert synthetic contracts anchored to YYYY-MM-DD",
    )
    args = parser.parse_args()
    with Session(engine) as db, db.begin():
        seed(db, claim_demo=args.claim_demo, reference=args.reference_date)
    print("Synthetic demonstration seed complete.")
