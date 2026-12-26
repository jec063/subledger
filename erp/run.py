"""One atomic extract and validated report. Never overwrite a prior export."""

import argparse
import csv
import json
import logging
import os
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

import psycopg
from analytics.workbook import fill

from .connector import SQL, Reader, sync

REPORTS = [
    "monthly",
    "suppliers",
    "centers",
    "ageing",
    "variance",
    "balances",
    "invoices",
    "payments",
    "controls",
    "exceptions",
]


def report(db, folder):
    db.execute((SQL / "report.sql").read_text())
    if db.execute("select * from finance.references_missing").fetchone():
        raise ValueError("Missing source reference")
    data = {}
    schema = {}
    for name in REPORTS:
        cur = db.execute("select * from finance." + name + " order by 1,2,3,4")
        fields = [c.name for c in cur.description]
        schema[name] = " ".join(fields)
        data[name] = []
        with (folder / (name + ".csv")).open("w", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(fields)
            for row in cur:
                values = [str(v) if isinstance(v, UUID) else v for v in row]
                if any(
                    isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@"))
                    for v in values
                ):
                    raise ValueError("Unsafe cell")
                data[name].append(dict(zip(fields, values, strict=True)))
                writer.writerow(values)
        with (folder / (name + ".csv")).open(newline="") as file:
            expected = [
                [str(v) if v is not None else "" for v in row.values()]
                for row in data[name]
            ]
            if list(csv.reader(file)) != [fields, *expected]:
                raise ValueError("CSV mismatch")
    if not data["invoices"]:
        raise ValueError("Empty extraction")
    fill(SQL.parent / "Reporting.xlsx", folder / "ERP.xlsx", data, schema)
    return {k: len(v) for k, v in data.items()}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("destination", type=Path)
    p.add_argument("--full", action="store_true")
    a = p.parse_args()
    dest = a.destination.absolute()
    if dest.exists():
        raise FileExistsError(dest)
    os.umask(0o077)
    dest.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    r = Reader(os.environ["ERP_URL"], os.environ["ERP_TOKEN"])
    with closing(r.client), TemporaryDirectory(dir=dest.parent) as work:
        folder = Path(work)
        with psycopg.connect(os.environ["ERP_DSN"]) as db:
            changes = sync(db, r, a.full)
            counts = report(db, folder)
            staged = dict(
                db.execute(
                    "select kind,count(*) from landing.document group by kind"
                ).fetchall()
            )
            info = json.dumps(
                {
                    "get_requests": r.calls,
                    "changed": changes,
                    "staged": staged,
                    "rows": counts,
                },
                indent=2,
            )
            (folder / "summary.json").write_text(info)
        folder.rename(dest)
        print(info)


if __name__ == "__main__":
    main()
