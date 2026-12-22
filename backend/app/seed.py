"""Insert synthetic Australian demo directories without modifying existing rows."""

from uuid import NAMESPACE_URL, uuid5

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.session import engine
from app.models import Department, Organization, Vendor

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


def seed(db: Session) -> None:
    for name, zone in ORGS.items():
        slug = name.lower().replace(" ", "-")
        oid = uuid5(NAMESPACE_URL, f"https://subledger.example/synthetic/{slug}")
        db.execute(
            insert(Organization)
            .values(id=oid, name=name, slug=slug, timezone=zone)
            .on_conflict_do_nothing()
        )
        org = db.get(Organization, oid)
        if not org or org.slug != slug:
            continue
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


if __name__ == "__main__":
    with Session(engine) as db, db.begin():
        seed(db)
    print("Synthetic demonstration seed complete.")
