"""Ordered metadata drives export, checks, the Excel dictionary and Power Query."""

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
type Row = dict[str, Any]
type Dataset = dict[str, list[Row]]
D = Decimal
COMMON = "OrganizationKey SnapshotDate Currency SubscriptionKey VendorKey DepartmentKey"
SEATS = "Purchased Assigned Unassigned Recent Inactive Unknown Stale NewSeats Departed Reserved Eligible"
FIELDS = {
    "DimOrganization": "OrganizationKey Organization EmployeeCount",
    "DimSnapshot": "SnapshotDate RefreshUTC",
    "DimCurrency": "Currency Decimals",
    "DimVendor": "VendorKey Vendor",
    "DimDepartment": "DepartmentKey Department",
    "DimSubscription": "SubscriptionKey Contract PlanKey Plan Frequency Pricing StartDate EndDate CancelDate",
    "DimDate": "DueDate MonthStart DaysAhead",
    "FactContract": COMMON
    + " State Quantity UnitPrice AnnualCost "
    + SEATS
    + " MinimumSeats Restriction OpenAnnual ReviewAnnual EligibleAnnual",
    "FactRenewal": COMMON + " DueDate Charge",
    "FactControl": "OrganizationKey Organization SnapshotDate Currency Metric Scope SourceValue ModelValue Difference Tolerance Status Explanation",
    "AuditSummary": "EventDate Action Events",
    "Browser": "Organization SnapshotDate Currency Vendor Department Contract SubscriptionKey Frequency State AnnualCost "
    + SEATS
    + " OpenAnnual ReviewAnnual EligibleAnnual",
    "Dictionary": "TableName FieldName DataType Definition Source Transformation Nullable Unit Validation",
    "ExceptionDemo": "Scenario CheckName Expected Actual Outcome",
}
KEYS = {t: v.split()[:1] for t, v in FIELDS.items()}
KEYS.update(
    FactContract=["SnapshotDate", "SubscriptionKey"],
    FactRenewal=["SubscriptionKey", "DueDate"],
    FactControl=["Currency", "Metric", "Scope"],
    AuditSummary=["EventDate", "Action"],
    Browser=["SubscriptionKey"],
    Dictionary=["TableName", "FieldName"],
)
MODEL = list(FIELDS)[:10]
DATES = set(
    [
        "SnapshotDate",
        "DueDate",
        "StartDate",
        "EndDate",
        "CancelDate",
        "MonthStart",
        "EventDate",
    ]
)
INTS = set(
    SEATS.split()
    + ["Quantity", "MinimumSeats", "Events", "DaysAhead", "EmployeeCount", "Decimals"]
)
MONEY = set(
    [
        "UnitPrice",
        "AnnualCost",
        "Charge",
        "OpenAnnual",
        "ReviewAnnual",
        "EligibleAnnual",
        "SourceValue",
        "ModelValue",
        "Difference",
        "Tolerance",
    ]
)
NULLS = {"EndDate", "CancelDate", "MinimumSeats"}


def kind(field: str) -> str:
    return (
        "date"
        if field in DATES
        else "integer"
        if field in INTS
        else "decimal"
        if field in MONEY
        else "text"
    )


DEFINITIONS = {
    "OrganizationKey": "Authorized organization UUID",
    "Organization": "Workspace name",
    "EmployeeCount": "Employees started and not departed at snapshot, including leave",
    "SnapshotDate": "Single reporting day",
    "RefreshUTC": "Extraction instant in UTC, ISO 8601",
    "Currency": "Contract currency code, no FX",
    "Decimals": "Currency minor digits",
    "VendorKey": "Contract supplier UUID",
    "Vendor": "Supplier name",
    "DepartmentKey": "Owner UUID or UNALLOCATED for a null owner",
    "Department": "Contract owner, independent of employee team",
    "SubscriptionKey": "Stable contract UUID",
    "Contract": "Contract display name",
    "PlanKey": "Vendor plan UUID",
    "Plan": "Catalogue plan name",
    "Pricing": "Flat rate or per seat",
    "Frequency": "Contract charge interval",
    "StartDate": "Original billing anchor",
    "EndDate": "Exclusive expiry",
    "CancelDate": "Exclusive cancellation effective day",
    "DueDate": "Projected charge day",
    "DaysAhead": "Due date less snapshot in days",
    "MonthStart": "First day of projected month",
    "State": "Current calendar status including pending cancellation",
    "Quantity": "Contracted billing units",
    "UnitPrice": "Price per unit per period",
    "AnnualCost": "Active unit price × quantity × periods per year, otherwise zero",
    "Purchased": "Active contracted per-seat units",
    "Assigned": "Open assignments on reporting day",
    "Unassigned": "Purchased less assigned",
    "Recent": "Recent positive evidence",
    "Inactive": "Full fresh coverage without recent activity",
    "Unknown": "No usable observation or incomplete coverage",
    "Stale": "Latest observation older than seven days",
    "NewSeats": "Assigned inside the evidence window",
    "Departed": "Assignments to departed employees",
    "Reserved": "Later bookings that limit reduction",
    "Eligible": "Open units removable at renewal under known terms",
    "MinimumSeats": "Recorded contractual floor",
    "Restriction": "Reduction eligibility or limiting condition",
    "OpenAnnual": "Annual price of unassigned capacity",
    "ReviewAnnual": "Annual value of inactive plus departed assignments",
    "EligibleAnnual": "Estimated annual reduction at renewal, a subset of open cost",
    "Charge": "Projected period charge, excluding initial purchase",
    "Metric": "Measure being checked",
    "Scope": "Portfolio or dimension key within currency",
    "SourceValue": "Operational control amount or count",
    "ModelValue": "Independent Python aggregation of exported rows",
    "Difference": "Model less source",
    "Tolerance": "Maximum absolute permitted difference",
    "Status": "PASS inside tolerance, FAIL otherwise",
    "Explanation": "Basis of the comparison",
    "EventDate": "UTC event day",
    "Action": "Allowlisted resource action category",
    "Events": "Count of operational audit entries",
    "Scenario": "Disposable corruption",
    "CheckName": "Validation rule",
    "Expected": "Expected disposition",
    "Actual": "Observed disposition",
    "Outcome": "Test result",
}


def dictionary() -> list[Row]:
    out = []
    for table, fields in FIELDS.items():
        if table == "Dictionary":
            continue
        for f in fields.split():
            source = {
                "FactControl": "Finance summary, licence report and SQL",
                "FactRenewal": "Contract billing calendar",
                "AuditSummary": "audit_events",
                "FactContract": "subscriptions and assignment aggregates",
                "ExceptionDemo": "Disposable contract copies",
                "Browser": "FactContract with dimensions",
                "DimOrganization": "organizations and employees",
                "DimSnapshot": "Run parameters",
                "DimDate": "90-day projection",
                "DimCurrency": "Contract currency policy",
                "DimVendor": "vendors",
                "DimDepartment": "departments",
                "DimSubscription": "subscriptions and plans",
            }[table]
            unit = (
                "metric units"
                if table == "FactControl" and f in MONEY
                else "contract currency"
                if f in MONEY
                else "seats"
                if f in SEATS.split()
                else kind(f)
            )
            rule = (
                "Unique composite member"
                if f in KEYS[table]
                else "Existing dimension"
                if f.endswith("Key") and table.startswith("Fact")
                else "Nonnegative"
                if f in (INTS | MONEY) - {"Difference"}
                else "Optional"
                if f in NULLS
                else "Required"
            )
            transform = (
                "Annual unit rate × "
                + {
                    "OpenAnnual": "open",
                    "ReviewAnnual": "review",
                    "EligibleAnnual": "eligible",
                }[f]
                + " seats"
                if f in ("OpenAnnual", "ReviewAnnual", "EligibleAnnual")
                else "30-day classification"
                if f in SEATS.split()[3:9]
                else "ISO date"
                if f in DATES
                else "Exact decimal"
                if f in MONEY
                else "Whole count"
                if f in INTS
                else "Stable text"
            )
            out.append(
                dict(
                    zip(
                        FIELDS["Dictionary"].split(),
                        [
                            table,
                            f,
                            kind(f),
                            DEFINITIONS[f],
                            source,
                            transform,
                            "Yes" if f in NULLS else "No",
                            unit,
                            rule,
                        ],
                        strict=True,
                    )
                )
            )
    return out


def typed(field: str, value: str) -> object:
    if not value and field in NULLS:
        return None
    if field in MONEY:
        return D(value)
    if field in INTS:
        return int(value)
    if field in DATES:
        return date.fromisoformat(value)
    return value
