"""Rebuild totals from the exported grain. Never use source totals as inputs."""

from collections import defaultdict
from copy import deepcopy
from decimal import Decimal

from analytics.schema import COMMON, FIELDS, INTS, KEYS, MONEY, NULLS, D, Dataset, Row
from app.finance.calculations import costs, monthly


def validate(t: Dataset) -> None:
    for table, rows in t.items():
        seen = set()
        for r in rows:
            if set(r) != set(FIELDS[table].split()):
                raise ValueError("Column mismatch")
            key = tuple(r[k] for k in KEYS[table])
            if key in seen:
                raise ValueError("Duplicate key")
            seen.add(key)
            for k, v in r.items():
                if v is None and k in NULLS:
                    continue
                if (
                    v is None
                    or isinstance(v, str)
                    and (
                        not v.strip()
                        or v != v.strip()
                        or v.startswith(("=", "+", "-", "@"))
                    )
                ):
                    raise ValueError("Missing or unsafe field")
                if k in MONEY | INTS and (
                    not isinstance(v, (Decimal, int))
                    or not D(v).is_finite()
                    or k != "Difference"
                    and v < 0
                ):
                    raise ValueError("Invalid numeric value")
    dims = {
        KEYS[n][0]: {x[KEYS[n][0]]: x for x in t[n]} for n in t if n.startswith("Dim")
    }
    if len(t["DimOrganization"]) != 1 or len(t["DimSnapshot"]) != 1:
        raise ValueError("Ambiguous scope")
    if not set(dims["Currency"]) <= set(
        ["AUD", "USD", "NZD", "EUR", "GBP", "CAD", "JPY", "SGD"]
    ):
        raise ValueError("Currency")
    contracts = {x["SubscriptionKey"]: x for x in t["FactContract"]}
    if set(contracts) != set(dims["SubscriptionKey"]):
        raise ValueError("Contract scope")
    for r in t["FactContract"] + t["FactRenewal"] + t["FactControl"]:
        for k, lookup in dims.items():
            if k in r and r[k] not in lookup:
                raise ValueError("Missing " + k)
        if "SubscriptionKey" not in r:
            continue
        contract = contracts[r["SubscriptionKey"]]
        plan = dims["SubscriptionKey"][r["SubscriptionKey"]]
        period, annual = costs(
            contract["UnitPrice"], contract["Quantity"], plan["Frequency"]
        )
        if "DueDate" in r:
            if (
                any(contract[k] != r[k] for k in COMMON.split())
                or period != r["Charge"]
            ):
                raise ValueError("Renewal mismatch")
            continue
        active = r["State"] in ("ACTIVE", "CANCELLATION_SCHEDULED")
        if r["AnnualCost"] != (annual if active else 0):
            raise ValueError("Price or quantity")
        if r["Purchased"] != (
            r["Quantity"] if active and plan["Pricing"] == "PER_SEAT" else 0
        ):
            raise ValueError("Capacity")
        if r["Purchased"] != r["Assigned"] + r["Unassigned"] or r["Assigned"] != sum(
            r[k]
            for k in ("Recent", "Inactive", "Unknown", "NewSeats", "Stale", "Departed")
        ):
            raise ValueError("Seat balance")
        if r["Eligible"] > r["Unassigned"] or r["EligibleAnnual"] > r["OpenAnnual"]:
            raise ValueError("Excess reduction")


def reconcile(t: Dataset, expected: dict[tuple[str, str, str], D]) -> list[Row]:
    actual: defaultdict[tuple[str, str, str], D] = defaultdict(Decimal)
    for r in t["FactContract"]:
        c = r["Currency"]
        actual[c, "Contracts", "Portfolio"] += 1
        if r["State"] not in ("ACTIVE", "CANCELLATION_SCHEDULED"):
            continue
        actual[c, "Active", "Portfolio"] += 1
        actual[c, "Annual", "Portfolio"] += r["AnnualCost"]
        for k in (
            "Purchased",
            "Assigned",
            "Unassigned",
            "OpenAnnual",
            "EligibleAnnual",
        ):
            actual[c, k, "Portfolio"] += r[k]
        for k in ("Vendor", "Department"):
            actual[c, k, r[k + "Key"]] += r["AnnualCost"]
        if r["DepartmentKey"] == "UNALLOCATED":
            actual[c, "Unallocated", "Portfolio"] += r["AnnualCost"]
    for r in t["FactRenewal"]:
        actual[r["Currency"], "Renewals", "Portfolio"] += 1
        actual[r["Currency"], "Charge", "Portfolio"] += r["Charge"]
    vendors = {v["VendorKey"] for v in t["DimVendor"]}
    owners = {d["DepartmentKey"] for d in t["DimDepartment"]}
    for code in t["DimCurrency"]:
        c = code["Currency"]
        rows = [x for x in t["FactContract"] if x["Currency"] == c]
        actual[c, "DuplicateContracts", "Portfolio"] = D(
            len(rows) - len({x["SubscriptionKey"] for x in rows})
        )
        actual[c, "MissingReferences", "Portfolio"] = D(
            sum(
                x["VendorKey"] not in vendors or x["DepartmentKey"] not in owners
                for x in rows
            )
        )
        for prefix in ("", "Open", "Eligible"):
            actual[c, prefix + "Monthly", "Portfolio"] = D(
                monthly(actual[c, prefix + "Annual", "Portfolio"], c)
            )
    output: list[Row] = []
    for key in sorted(set(actual) | set(expected)):
        c, metric, scope = key
        baseline = expected.get(key, D(0))
        delta = actual.get(key, D(0)) - baseline
        valid = (
            delta == 0
            and key in expected
            and (metric not in ("Vendor", "Department") or key in actual)
        )
        output.append(
            dict(
                OrganizationKey=t["DimOrganization"][0]["OrganizationKey"],
                Organization=t["DimOrganization"][0]["Organization"],
                SnapshotDate=t["DimSnapshot"][0]["SnapshotDate"],
                Currency=c,
                Metric=metric,
                Scope=scope,
                SourceValue=baseline,
                ModelValue=actual[key],
                Difference=delta,
                Tolerance=D(0),
                Status="PASS" if valid else "FAIL",
                Explanation="Exact match after final rounding"
                if valid
                else "Inspect source scope, contract terms and joins",
            )
        )
    return output


def trials(t: Dataset, expected: dict[tuple[str, str, str], D]) -> list[Row]:
    output: list[Row] = []
    if not t["FactContract"]:
        return output
    for name in (
        "Duplicate contract",
        "Missing vendor",
        "Wrong quantity",
        "Wrong price",
        "Missing department",
        "Invalid currency",
        "Wrong renewal",
        "Balanced repricing",
        "Dropped allocation",
    ):
        copy = deepcopy(t)
        r = next(
            (
                x
                for x in copy["FactContract"]
                if x["AnnualCost"] and x["DepartmentKey"] != "UNALLOCATED"
            ),
            None,
        )
        if not r:
            continue
        if name == "Duplicate contract":
            copy["FactContract"].append(r)
        if name == "Missing vendor":
            r["VendorKey"] = "absent"
        if name == "Wrong quantity":
            r["Quantity"] += 1
        if name == "Wrong price":
            r["UnitPrice"] += 1
        if name == "Missing department":
            r["DepartmentKey"] = "absent"
        if name == "Invalid currency":
            r["Currency"] = "XXX"
        if name == "Wrong renewal":
            if not copy["FactRenewal"]:
                continue
            copy["FactRenewal"][0]["Charge"] += 1
        if name == "Balanced repricing":
            r["AnnualCost"] *= 2
            r["UnitPrice"] *= 2
            for event in copy["FactRenewal"]:
                if event["SubscriptionKey"] == r["SubscriptionKey"]:
                    event["Charge"] *= 2
        if name == "Dropped allocation":
            r["DepartmentKey"] = "UNALLOCATED"
            for event in copy["FactRenewal"]:
                if event["SubscriptionKey"] == r["SubscriptionKey"]:
                    event["DepartmentKey"] = "UNALLOCATED"
        try:
            validate(copy)
            check = "Source differences"
            detected = any(x["Status"] == "FAIL" for x in reconcile(copy, expected))
        except ValueError as exc:
            detected = True
            check = str(exc)
        if not detected:
            raise ValueError("Undetected control trial")
        output.append(
            dict(
                Scenario=name,
                CheckName=check,
                Expected="Rejected",
                Actual="Rejected",
                Outcome="PASS",
            )
        )
    return output
