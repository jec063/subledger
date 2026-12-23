"""Entirely synthetic prices and contract schedules for reserved demo UUIDs."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid5

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.finance.calculations import MONTHS, anniversary
from app.models import Plan, Subscription

# Vendor, fictional plan, department, currency, price, seats (0 = flat), cadence, days to anchor
PORTFOLIO = [
    ("Slack", "Collaboration", "Engineering", "AUD", "19.99", 20, "MONTHLY", 3),
    ("GitHub", "Team", "Engineering", "USD", "12", 12, "MONTHLY", 8),
    ("Zoom", "Meetings", "Sales", "AUD", "600", 0, "QUARTERLY", 15),
    ("Notion", "Wiki", None, "AUD", "1200", 0, "ANNUAL", 1),
    ("Microsoft 365", "Office", "Operations", "AUD", "90", 24, "SEMIANNUAL", 42),
    ("Salesforce", "CRM", "Sales", "AUD", "135", 6, "MONTHLY", 20),
    ("HubSpot", "Campaigns", "Marketing", "USD", "300", 0, "QUARTERLY", 6),
    ("Jira", "Agile", "Engineering", "AUD", "0", 5, "MONTHLY", 10),
    ("Dropbox", "Archive", None, "JPY", "15000", 0, "ANNUAL", 68),
    ("Figma", "Design", "Marketing", "AUD", "100", 3, "ANNUAL", 29),
    ("Zoom", "Webinars", "Human Resources", "AUD", "80", 0, "MONTHLY", 4),
    ("Slack", "Temporary", "Sales", "AUD", "9", 8, "MONTHLY", 5),
    ("GitHub", "Pilot", "Engineering", "USD", "8", 4, "MONTHLY", 12),
    ("Dropbox", "Backup", "Finance", "AUD", "400", 0, "ANNUAL", 35),
    ("Notion", "Archive", "Finance", "AUD", "25", 0, "MONTHLY", 2),
]


def portfolio(db: Session, org: UUID, reference: date, office: int) -> None:
    for i, (vendor, name, team, currency, amount, seats, frequency, days) in enumerate(
        PORTFOLIO
    ):
        key = uuid5(org, "vendor/" + vendor)
        pid = uuid5(key, "synthetic/" + name)
        terms = dict(
            organization_id=org,
            vendor_id=key,
            currency=currency,
            pricing_model="PER_SEAT" if seats else "FLAT_RATE",
            billing_frequency=frequency,
        )
        unit = Decimal(amount)
        db.execute(
            insert(Plan)
            .values(**terms, id=pid, name=name, default_unit_price=unit)
            .on_conflict_do_nothing()
        )
        start = anniversary(
            reference + timedelta(days=days + office), -2 * MONTHS[frequency]
        )
        cancel = (
            reference + timedelta(days=10 if i == 10 else -1) if i in (10, 11) else None
        )
        end = (
            reference + timedelta(days=35 if i == 13 else -1) if i in (13, 14) else None
        )
        db.execute(
            insert(Subscription)
            .values(
                **terms,
                id=uuid5(pid, "contract"),
                plan_id=pid,
                name=f"{vendor} {name}",
                unit_price=unit,
                quantity=seats + office if seats else 1,
                minimum_seats={0: 18, 1: 8, 4: 16}.get(i),
                reduction_policy="RENEWAL"
                if i in (0, 1, 4)
                else "BLOCKED"
                if i == 5
                else "UNKNOWN",
                department_id=uuid5(org, "department/" + team) if team else None,
                start_date=reference + timedelta(days=12) if i == 12 else start,
                end_date=end,
                auto_renew=end is None,
                cancellation_effective_date=cancel,
                cancellation_requested_at=datetime.combine(
                    reference - timedelta(days=3), datetime.min.time(), UTC
                )
                if cancel
                else None,
            )
            .on_conflict_do_nothing()
        )
