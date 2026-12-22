"""Local operator commands. Access to the database is a trust boundary."""

import argparse
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import issue
from app.db.session import engine
from app.models import AuditEvent, Membership, Organization, User


def bootstrap(db: Session, org_id: UUID, user: User) -> None:
    org = db.get(Organization, org_id, with_for_update=True)
    if (
        not org
        or not user.active
        or db.scalar(select(Membership.id).where(Membership.organization_id == org_id))
    ):
        raise ValueError("Requires an unclaimed organization and active user")
    db.add(Membership(organization_id=org_id, user_id=user.id, role="OWNER"))
    db.add(
        AuditEvent(
            organization_id=org_id,
            actor_user_id=user.id,
            action="ownership.bootstrapped",
            resource_type="organization",
            resource_id=org_id,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("email")
    parser.add_argument("--bootstrap", type=UUID, metavar="ORGANIZATION_UUID")
    args = parser.parse_args()
    with Session(engine) as db, db.begin():
        user = db.scalar(
            select(User).where(User.email == args.email.lower(), User.active)
        )
        if not user:
            parser.error("No active local account")
        if args.bootstrap:
            bootstrap(db, args.bootstrap, user)
        else:
            print(issue(db, user, login=True).access_token)
