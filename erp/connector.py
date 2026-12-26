"""Frappe v1 GET-only reader for one isolated site per PostgreSQL warehouse."""

import json
import logging
import time
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx

from .scenario import COMPANY, ORG, TYPES, USER, schedule

SQL = Path(__file__).parent / "sql"
SHARED = {"Supplier", "Item"}
MONEY = {
    "Purchase Invoice": [
        "net_total",
        "grand_total",
        "total_taxes_and_charges",
        "outstanding_amount",
    ],
    "Payment Entry": ["paid_amount", "received_amount"],
    "Purchase Order": ["grand_total"],
    "GL Entry": ["debit", "credit"],
}


def validate(kind, row):
    if row["doctype"] != kind or not row["name"]:
        raise ValueError("Identity")
    datetime.fromisoformat(row["modified"])
    if kind not in SHARED and row["company"] != COMPANY:
        raise ValueError("Company")
    if row.get("currency", "AUD") != "AUD" or any(
        row.get(k, "AUD") != "AUD"
        for k in [
            "account_currency",
            "paid_from_account_currency",
            "paid_to_account_currency",
        ]
    ):
        raise ValueError("Currency")
    if kind in MONEY:
        date.fromisoformat(
            row["transaction_date" if kind == "Purchase Order" else "posting_date"]
        )
        for k in MONEY[kind]:
            v = Decimal(str(row[k]))
            if not v.is_finite() or abs(v) >= 10**14 or v != v.quantize(Decimal(".01")):
                raise ValueError(k)
        if kind in ("Purchase Invoice", "Purchase Order") and (
            not row["supplier"]
            or len(row["items"]) != 1
            or not row["items"][0]["item_code"]
        ):
            raise ValueError("Expected one contract per document")
        if kind == "Purchase Invoice":
            if Decimal(str(row["items"][0]["net_amount"])) != Decimal(
                str(row["net_total"])
            ):
                raise ValueError("Line amount")
            date.fromisoformat(row["bill_no"].split("/")[1])
            if not row["is_return"]:
                date.fromisoformat(row["due_date"])
        if kind == "Payment Entry" and (
            len(row["references"]) != 1
            or row["references"][0]["reference_doctype"] != "Purchase Invoice"
            or Decimal(str(row["references"][0]["allocated_amount"]))
            != Decimal(str(row["paid_amount"]))
        ):
            raise ValueError("Payment allocation")


class Reader:
    def __init__(self, url, token, transport=None):
        u = urlsplit(url)
        if (
            u.hostname not in ("localhost", "127.0.0.1")
            or u.scheme not in ("http", "https")
            or u.username is not None
            or u.password is not None
            or u.path
            or u.query
            or u.fragment
            or token.count(":") != 1
            or not all(token.split(":"))
        ):
            raise ValueError("Use a loopback lab and a reader token")
        self.url = url
        self.client = httpx.Client(
            base_url=url,
            headers={"Authorization": "token " + token, "Accept": "application/json"},
            timeout=15,
            transport=transport,
            trust_env=False,
        )
        self.calls = 0

    def get(self, path, **params):
        for attempt in range(4):
            self.calls += 1
            try:
                r = self.client.get("/api/" + path, params=params)
                if r.status_code not in (429, 500, 502, 503, 504):
                    r.raise_for_status()
                    return json.loads(r.text, parse_float=Decimal)
            except httpx.TransportError:
                if attempt == 3:
                    raise
            if attempt < 3:
                time.sleep(0.25 * 2**attempt)
        raise RuntimeError("Frappe retry limit")

    def documents(self, kind, since=None, size=20):
        filters = [] if kind in SHARED else [["company", "=", COMPANY]]
        if since:
            filters.append(["modified", ">=", str(since)])
        seen = set()
        path = "resource/" + quote(kind, safe="")
        while True:
            page = self.get(
                path,
                filters=json.dumps(filters),
                order_by="name asc",
                limit_start=len(seen),
                limit_page_length=size,
            )["data"]
            for rec in page:
                key = rec["name"]
                if key in seen:
                    raise ValueError("Duplicate API identity")
                seen.add(key)
                row = self.get(path + "/" + quote(key, safe=""))["data"]
                if row["name"] != key:
                    raise ValueError("Mismatched document")
                validate(kind, row)
                yield row
            if len(page) < size:
                break


def sync(db, reader, full=False):
    if reader.get("method/frappe.auth.get_logged_user")["message"] != USER:
        raise PermissionError("Reader required")
    db.execute((SQL / "stage.sql").read_text())
    db.execute("lock table landing.binding in exclusive mode")
    db.execute(
        "insert into landing.binding(org,company,origin) values(%s,%s,%s) on conflict do nothing",
        (ORG, COMPANY, reader.url),
    )
    if not db.execute(
        "select 1 from landing.binding where org=%s and company=%s and origin=%s",
        (ORG, COMPANY, reader.url),
    ).fetchone():
        raise ValueError("Site mismatch")
    if full:
        db.execute("delete from landing.document where org=%s", (ORG,))
    db.execute("delete from landing.schedule where org=%s", (ORG,))
    for r in schedule():
        db.execute(
            "insert into landing.schedule values(%s,%s,%s,%s,%s,%s,%s,%s)",
            tuple(r.values()),
        )
    counts = {}
    for kind in TYPES:
        since = None
        if kind not in ("Purchase Invoice", "GL Entry"):
            since = db.execute(
                "select max(modified)-interval '1 minute' from landing.document where org=%s and kind=%s",
                (ORG, kind),
            ).fetchone()[0]
        n = 0
        for row in reader.documents(kind, since):
            n += db.execute(
                """insert into landing.document(org,kind,id,modified,body) values(%s,%s,%s,%s,%s::jsonb)
     on conflict(org,kind,id) do update set body=excluded.body,modified=excluded.modified,extracted=excluded.extracted
     where excluded.modified>=document.modified and document.body is distinct from excluded.body""",
                (ORG, kind, row["name"], row["modified"], json.dumps(row, default=str)),
            ).rowcount
        counts[kind] = n
        logging.getLogger(__name__).info(
            json.dumps(
                {"kind": kind, "changed": n, "cumulative_requests": reader.calls}
            )
        )
    return counts
