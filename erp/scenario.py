"""Fixed Australian training portfolio, derived from the published reference snapshot."""

import csv
from datetime import date
from decimal import Decimal
from pathlib import Path

COMPANY = "Harbour Analytics"
ORG = "f5b85039-8d7e-5ef6-b748-a3a88f90beea"
DATA = Path(__file__).resolve().parent.parent / "analytics/sample-data/csv"
TYPES = (
    "Supplier",
    "Item",
    "Cost Center",
    "Account",
    "Purchase Order",
    "Purchase Invoice",
    "Payment Entry",
    "GL Entry",
)
USER = "reader@harbour.example.com"


def rows(name):
    with (DATA / f"{name}.csv").open() as f:
        return list(csv.DictReader(f))


def schedule():
    contracts = {r["SubscriptionKey"]: r for r in rows("Browser")}
    expected = []
    for r in rows("FactRenewal"):
        if r["Currency"] != "AUD" or not Decimal(r["Charge"]):
            continue
        c = contracts[r["SubscriptionKey"]]
        if r["OrganizationKey"] != ORG or c["Organization"] != COMPANY:
            raise ValueError("Wrong portfolio")
        d = date.fromisoformat(r["DueDate"])
        dates = [d]
        if c["State"] == "ACTIVE" and c["Frequency"] in ("MONTHLY", "QUARTERLY"):
            dates.append(d.replace(month=d.month + 3))
        for day in dates:
            expected.append(
                {
                    "org": ORG,
                    "code": "SL-" + r["SubscriptionKey"][:8],
                    "contract": r["SubscriptionKey"],
                    "supplier": c["Vendor"],
                    "center": c["Department"],
                    "bill": day,
                    "amount": Decimal(r["Charge"]),
                    "currency": "AUD",
                }
            )
    return sorted(expected, key=lambda x: x["bill"])


def purchases():
    for e in schedule():
        day = e["bill"]
        if day == date(2027, 3, 4):
            continue
        price = e["amount"]
        if day == date(2027, 4, 21):
            price += 45
        yield e, price, "base"
        if day == date(2027, 2, 4):
            yield e, price, "duplicate"
        if day == date(2027, 1, 30):
            yield (
                dict(e, code="SL-extra", supplier="Harbour Add-ons"),
                Decimal(95),
                "extra",
            )
