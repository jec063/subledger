from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal as D
from pathlib import Path

import pytest
from analytics.controls import reconcile, trials, validate
from analytics.export import deliver
from analytics.extract import extract, read
from fastapi import HTTPException
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.auth import issue
from app.finance.reports import summary
from app.models import Observation, Organization, User
from app.seed import seed
from tests.conftest import disposable
from tests.test_licences import DAY, ORG, ROOT, login


def test_export_and_summary_api(db: Session, http: TestClient, tmp_path: Path) -> None:
    seed(db, reference=DAY)
    login(db, http, "owner")
    result = http.get(ROOT + "/analytics/summary?as_of=2027-01-01&days=90")
    assert result.status_code == 200
    source = result.json()
    t, e = extract(db, ORG, DAY)
    contracts = t["FactContract"]
    assert len(contracts) == source["total_count"] == 15
    assert (
        sum(r["State"] in ("ACTIVE", "CANCELLATION_SCHEDULED") for r in contracts)
        == source["active_count"]
        == 12
    )
    assert sum(r["Purchased"] for r in contracts) == source["purchased_seats"] == 70
    assert sum(r["Assigned"] for r in contracts) == 57
    assert sum(r["Recent"] + r["Inactive"] for r in contracts) == 34
    assert len(t["FactRenewal"]) == source["upcoming_renewal_count"] == 21
    assert len(t["DimDate"]) == 90 and t["DimDate"][-1]["DueDate"] == DAY + timedelta(
        days=89
    )
    for a in source["totals_by_currency"]:
        assert sum(
            r["AnnualCost"] for r in contracts if r["Currency"] == a["currency"]
        ) == D(a["annualized_cost"])
    assert e["AUD", "Annual", "Portfolio"] == D("24097.60")
    assert e["AUD", "Monthly", "Portfolio"] == D("2008.13")
    assert e["AUD", "OpenMonthly", "Portfolio"] == D("163.29")
    assert e["AUD", "EligibleAnnual", "Portfolio"] == D("1379.76")
    assert e["AUD", "EligibleMonthly", "Portfolio"] == D("114.98")
    assert e["JPY", "Annual", "Portfolio"] == 15000
    assert all(x["Status"] == "PASS" for x in reconcile(t, e))
    for folder in ("a", "b"):
        deliver(t, e, tmp_path / folder, "AUD")
    one = tmp_path / "a"
    for path in (one / "csv").glob("*.csv"):
        assert path.read_bytes() == (tmp_path / "b" / "csv" / path.name).read_bytes()
        assert b"@example.com" not in path.read_bytes()
    book = load_workbook(one / "SubLedger_Finance_Data.xlsx")
    assert book["DimDate"]["A2"].data_type == "d"
    assert book["FactContract"]["I2"].data_type == "n"
    assert len(book["FactRenewal"].tables) == 1 and book["FactRenewal"].max_row == 22
    quick = load_workbook(one / "SubLedger_Quick.xlsx")
    assert {r[2] for r in list(quick["Browser"].values)[1:]} == {"AUD"}
    with pytest.raises(FileExistsError):
        deliver(t, e, one, "AUD")


def test_session_scope_and_read_only() -> None:
    # A separate transaction is essential for SET TRANSACTION and visibility.
    with (
        contextmanager(disposable)() as database,
        Session(database, expire_on_commit=False) as real,
    ):
        seed(real, reference=DAY)
        real.commit()

        def token(user: str) -> str:
            u = real.scalars(
                select(User).where(User.email == user + "@example.com")
            ).one()
            value = issue(real, u, login=False).access_token
            real.commit()
            return value

        owner = token("owner")
        viewer = token("viewer")
        with Session(database) as query:
            data, _ = read(query, "harbour-analytics", DAY, owner)
            assert query.scalar(text("SHOW transaction_read_only")) == "on"
            assert all(x["OrganizationKey"] == str(ORG) for x in data["FactContract"])
        for slug, access in [
            ("southern-cross-design", owner),
            ("harbour-analytics", viewer),
            ("harbour-analytics", "invalid"),
        ]:
            with (
                Session(database) as query,
                pytest.raises((HTTPException, PermissionError)),
            ):
                read(query, slug, DAY, access)


def test_exception_cases_and_no_partial_publish(db: Session, tmp_path: Path) -> None:
    seed(db, reference=DAY)
    t, e = extract(db, ORG, DAY)
    assert len(trials(t, e)) == 9
    assert all(r["Outcome"] == "PASS" for r in trials(t, e))
    e["AUD", "Annual", "Portfolio"] += D("0.01")
    with pytest.raises(ValueError, match="Reconciliation failed"):
        deliver(t, e, tmp_path / "invalid", "AUD")
    assert not (tmp_path / "invalid").exists()
    assert "FAIL" in (tmp_path / "invalid-failed.csv").read_text()


def test_empty_directory_and_missing_observations(db: Session, tmp_path: Path) -> None:
    org = Organization(name="Empty", slug="empty-report")
    db.add(org)
    db.flush()
    empty, controls = extract(db, org.id, DAY)
    assert empty["FactContract"] == empty["FactRenewal"] == []
    deliver(empty, controls, tmp_path / "empty", "AUD")
    seed(db, reference=DAY)
    db.execute(delete(Observation).where(Observation.organization_id == ORG))
    t, e = extract(db, ORG, DAY)
    assert all(x["Inactive"] == x["Recent"] == 0 for x in t["FactContract"])
    assert sum(x["Unknown"] for x in t["FactContract"]) > 0
    assert any(
        r["MinimumSeats"] == 18 and r["Eligible"] == 2 for r in t["FactContract"]
    )
    validate(t)
    assert not any(r["Difference"] for r in reconcile(t, e))


def test_window_and_contract_boundaries(db: Session) -> None:
    seed(db, reference=DAY)
    t, e = extract(db, ORG, DAY)
    for days in (7, 30, 90):
        due = [r for r in t["FactRenewal"] if r["DueDate"] < DAY + timedelta(days=days)]
        source = summary(db, ORG, DAY, DAY + timedelta(days=days))
        assert len(due) == source.upcoming_renewal_count
        for p in source.renewals_by_currency:
            assert sum(r["Charge"] for r in due if r["Currency"] == p.currency) == D(
                p.amount
            )


def test_project_bindings_and_query_copies() -> None:
    """Catch drift in report field references without pretending to run Power BI."""
    import json
    import re

    from analytics.schema import MODEL, ROOT

    project = ROOT / "powerbi"
    model = project / "SubLedger.SemanticModel" / "definition"
    report = project / "SubLedger.Report" / "definition"
    tables = {name: (model / "tables" / f"{name}.tmdl").read_text() for name in MODEL}
    for name, table in tables.items():
        source = (project / "power-query" / f"{name}.m").read_text().strip()
        assert source == table.split("source =\n")[-1].replace("\t\t\t", "").strip()
    for line in (project / "measures" / "Finance.dax").read_text().splitlines():
        if line and not line.startswith("//"):
            measure, expression = line.split(" = ", 1)
            assert f"measure '{measure}' = {expression}\n" in tables["FactContract"]
    pages = json.loads((report / "pages/pages.json").read_text())["pageOrder"]
    assert len(set(pages)) == 6
    for page in pages:
        visuals = list((report / "pages" / page).glob("visuals/*/visual.json"))
        assert visuals
        for path in visuals:
            visual = json.loads(path.read_text())
            pos = visual["position"]
            assert (
                0 <= pos["x"] <= 1280 - pos["width"]
                and 0 <= pos["y"] <= 720 - pos["height"]
            )
            for role in visual["visual"]["query"]["queryState"].values():
                for projection in role["projections"]:
                    ((kind, field),) = projection["field"].items()
                    table = tables[field["Expression"]["SourceRef"]["Entity"]]
                    assert re.search(
                        rf"\b{kind.lower()} '{re.escape(field['Property'])}'", table
                    )
