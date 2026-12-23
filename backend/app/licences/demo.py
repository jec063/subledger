"""Fictional staff and evidence for the reserved demo organizations only."""

from datetime import date, timedelta
from uuid import UUID, uuid5

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Assignment, Employee, Observation, Subscription

NAMES = """Avery Chen
Blair West
Casey Ali
Drew Lin
Ellis Jones
Frankie Bell
Grace Park
Harper Nguyen
Indigo Kim
Jules Evans
Kit Shah
Leo Quinn
Maya Brooks
Noah Patel
Olive Reed
Parker Lane
Quinn Davis
Remy Murphy
Sasha Tran
Taylor James
Uma Cole
Vera Diaz
Will Yu
Xavier Taylor
Yasmin Ford
Zoe Hall""".splitlines()


def staff(
    db: Session, org: UUID, day: date, office: int, departments: list[str]
) -> None:
    if db.scalar(select(Employee.id).where(Employee.organization_id == org).limit(1)):
        return
    ids = []
    for i in range(len(NAMES)):
        eid = uuid5(org, f"employee/{i}")
        ids.append(eid)
        name = (
            NAMES[i].split()[0] + " " + NAMES[(i + office * 5) % len(NAMES)].split()[1]
        )
        db.add(
            Employee(
                id=eid,
                organization_id=org,
                reference=f"SL-{i + 1:03}",
                name=name,
                work_email=f"staff{office}.{i + 1}@example.com",
                job_title=[
                    "Software engineer",
                    "Finance analyst",
                    "Brand designer",
                    "Account manager",
                    "Operations lead",
                    "People partner",
                ][i % 6],
                department_id=uuid5(org, "department/" + departments[i % 6]),
                status="DEPARTED" if i == 2 else "ON_LEAVE" if i == 4 else "ACTIVE",
                start_date=day - timedelta(days=730),
                end_date=day - timedelta(days=2) if i == 2 else None,
            )
        )
    db.flush()
    for vendor, plan, count in [
        ("Slack", "Collaboration", 16),
        ("GitHub", "Team", 10),
        ("Microsoft 365", "Office", 19),
        ("Salesforce", "CRM", 6),
        ("Jira", "Agile", 4),
        ("Figma", "Design", 2),
    ]:
        sid = uuid5(
            uuid5(uuid5(org, "vendor/" + vendor), "synthetic/" + plan), "contract"
        )
        s = db.get(Subscription, sid)
        if (
            not s
            or s.organization_id != org
            or s.start_date > day - timedelta(days=5)
            or s.pricing_model != "PER_SEAT"
            or (s.end_date and s.end_date <= day)
            or s.cancellation_effective_date
        ):
            continue
        for i in range(min(s.quantity, count + office)):
            aid = uuid5(sid, f"assignment/{i}")
            start = max(s.start_date, day - timedelta(days=4 if i == 5 else 120))
            db.add(
                Assignment(
                    id=aid,
                    organization_id=org,
                    subscription_id=sid,
                    employee_id=ids[i],
                    source="SYNTHETIC",
                    assigned_on=start,
                )
            )
            if i % 10 in (4, 7) or i == 5:
                continue
            observed = day - timedelta(days=12 if i % 10 == 6 else 0)
            if observed < start:
                continue
            db.flush()
            db.add(
                Observation(
                    id=uuid5(aid, "snapshot"),
                    organization_id=org,
                    assignment_id=aid,
                    observed_on=observed,
                    coverage_start=start,
                    coverage_end=observed,
                    last_activity=None
                    if i % 10 in (1, 2, 8)
                    else observed - timedelta(days=1),
                    source="SYNTHETIC",
                )
            )
