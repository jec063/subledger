"""Default tests use fixtures. ERP_LIVE=1 adds a read-only ERPNext integration test."""

import json
import os
from datetime import datetime
from uuid import uuid4

import httpx
import psycopg
import pytest
from erp.connector import SQL, Reader, sync, validate
from erp.model import build
from erp.scenario import COMPANY, ORG, USER, schedule


def doc(kind="Supplier", name="One", **extra):
    return dict(
        doctype=kind,
        name=name,
        modified="2027-01-10 12:00:00",
        company=COMPANY,
        **extra,
    )


def test_retry_and_pages(monkeypatch):
    calls = []

    def serve(req):
        calls.append(req)
        assert req.method == "GET"
        if len(calls) == 1:
            return httpx.Response(429)
        if req.url.params:
            assert "modified" in req.url.params["filters"]
            data = [{"name": "One"}] if req.url.params["limit_start"] == "0" else []
        else:
            data = doc()
        return httpx.Response(200, json={"data": data})

    monkeypatch.setattr("time.sleep", lambda _: None)
    reader = Reader("http://localhost", "fixture:key", httpx.MockTransport(serve))
    assert list(reader.documents("Supplier", datetime(2027, 1, 1), 1)) == [doc()]
    assert reader.calls == 4


def test_duplicate():
    def serve(req):
        return httpx.Response(
            200, json={"data": [{"name": "One"}] * 2 if req.url.params else doc()}
        )

    with pytest.raises(ValueError, match="Duplicate"):
        list(
            Reader(
                "http://localhost", "fixture:key", httpx.MockTransport(serve)
            ).documents("Supplier")
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("company", "Other"),
        ("debit", "NaN"),
        ("credit", "1.234"),
        ("account_currency", "USD"),
    ],
)
def test_reject(field, value):
    row = doc("GL Entry", posting_date="2027-01-01", debit=1, credit=0)
    row[field] = value
    with pytest.raises(ValueError):
        validate("GL Entry", row)


@pytest.fixture
def db():
    with psycopg.connect(os.environ["ERP_TEST_DSN"], autocommit=True) as admin:
        name = "erp_test_" + uuid4().hex
        admin.execute("create database " + name)
        try:
            with psycopg.connect(os.environ["ERP_TEST_DSN"], dbname=name) as conn:
                yield conn
        finally:
            admin.execute("drop database " + name)


def test_idempotent(db):
    def serve(req):
        if "method" in req.url.path:
            return httpx.Response(200, json={"message": USER})
        data = []
        if req.url.path.endswith("Supplier"):
            data = [{"name": "One"}]
        if req.url.path.endswith("One"):
            data = doc()
        return httpx.Response(200, json={"data": data})

    r = Reader("http://localhost", "fixture:key", httpx.MockTransport(serve))
    assert sync(db, r)["Supplier"] == 1
    assert not any(sync(db, r).values())
    r.url = "http://localhost:8001"
    with pytest.raises(ValueError, match="Site"):
        sync(db, r)


def test_gl_and_references(db):
    db.execute((SQL / "stage.sql").read_text())
    db.execute((SQL / "report.sql").read_text())
    db.execute("insert into landing.binding values(true,%s,%s,'test')", (ORG, COMPANY))

    def add(d):
        db.execute(
            "insert into landing.document(org,kind,id,modified,body) values(%s,%s,%s,%s,%s)",
            (ORG, d["doctype"], d["name"], d["modified"], json.dumps(d)),
        )

    add(
        doc(
            "Purchase Invoice",
            docstatus=1,
            currency="AUD",
            supplier="Missing",
            credit_to="AP",
            grand_total=110,
            net_total=100,
            items=[{"item_code": "test", "expense_account": "Expense"}],
        )
    )
    assert (
        db.execute("select count(*) from finance.references_missing").fetchone()[0] >= 3
    )
    for name, account, dr, cr in [
        ("A", "AP", 0, 110),
        ("B", "Expense", 100, 0),
        ("C", "Tax", 10, 0),
    ]:
        add(
            doc(
                "GL Entry",
                name,
                account=account,
                voucher_type="Purchase Invoice",
                voucher_no="One",
                is_cancelled=0,
                debit=dr,
                credit=cr,
            )
        )
    assert db.execute("select result from finance.controls").fetchone() == ("PASS",)
    db.execute("delete from landing.document where id='C'")
    assert db.execute(
        "select count(*) from finance.exceptions where category='Ledger mismatch'"
    ).fetchone() == (1,)


def test_model(tmp_path):
    build(tmp_path / "model")
    f = tmp_path / "model/SubLedger.SemanticModel/definition"
    assert (f / "relationships.tmdl").read_text().count("relationship ") == 18
    assert (f / "tables/FactERP.tmdl").read_text().count("measure ") == 9
    assert len(schedule()) == 18


@pytest.mark.skipif(
    os.environ.get("ERP_LIVE") != "1", reason="Dedicated ERPNext lab required"
)
def test_live_erpnext(db, tmp_path):
    """Fresh database, real REST reads and an isolated PostgreSQL fault injection."""
    from decimal import Decimal

    from erp.run import report

    r = Reader(os.environ["ERP_URL"], os.environ["ERP_TOKEN"])
    with r.client:
        first = sync(db, r, full=True)
        assert first["Purchase Invoice"] == 20 and first["Payment Entry"] == 13
        assert first["GL Entry"] > 0
        counts = report(db, tmp_path)
        assert counts["controls"] == 33
        assert db.execute(
            "select count(*) from finance.controls where result='FAIL'"
        ).fetchone() == (0,)
        assert db.execute(
            "select sum(expected),sum(actual),sum(paid) from finance.monthly"
        ).fetchone() == tuple(map(Decimal, ["12198.8", "12338.8", "9189.2"]))
        assert db.execute(
            "select sum(outstanding), sum(outstanding) filter(where due<date '2027-06-30') from finance.balances"
        ).fetchone() == (Decimal("3269.6"), Decimal("2459.6"))
        flags = {
            x for (x,) in db.execute("select distinct category from finance.exceptions")
        }
        assert flags == {
            "Missing invoice",
            "Unexpected charge",
            "Duplicate invoice",
            "Incorrect amount",
            "Contract price",
            "Missing allocation",
            "Partial payment",
            "Overdue",
            "Incorrect period",
            "Unmatched supplier",
        }
        assert not any(sync(db, r).values())
        print("REST requests including incremental replay", r.calls, first, counts)
        with db.transaction(force_rollback=True):
            db.execute(
                "delete from landing.document where kind='GL Entry' and id=(select min(id) from landing.document where kind='GL Entry')"
            )
            assert db.execute(
                "select count(*) from finance.exceptions where category='Ledger mismatch'"
            ).fetchone() == (1,)
        assert db.execute(
            "select count(*) from finance.controls where result='PASS'"
        ).fetchone() == (33,)
