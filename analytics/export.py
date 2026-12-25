"""An explicit tenant, one session and a new destination are required."""

import argparse
import csv
import json
import sys
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from analytics.controls import reconcile, trials, validate
from analytics.extract import read
from analytics.schema import FIELDS, D, Dataset, Row, dictionary, typed
from analytics.workbook import publish
from app.db.session import engine


def flatten(t: Dataset, code: str) -> list[Row]:
    dims = {
        name: {x[name + "Key"]: x for x in t["Dim" + name]}
        for name in ("Department", "Vendor", "Subscription")
    }
    rows = []
    for r in t["FactContract"]:
        if r["Currency"] != code:
            continue
        merged = {**r, **t["DimOrganization"][0]}
        for name, dim in dims.items():
            merged.update(dim[r[name + "Key"]])
        rows.append({k: merged[k] for k in FIELDS["Browser"].split()})
    return rows


def csv_roundtrip(t: Dataset, folder: Path) -> Dataset:
    result: Dataset = {}
    for name, rows in t.items():
        path = folder / (name + ".csv")
        with path.open("w", encoding="utf-8", newline="") as out:
            writer = csv.DictWriter(out, FIELDS[name].split())
            writer.writeheader()
            writer.writerows(rows)
        with path.open(encoding="utf-8", newline="") as src:
            result[name] = [
                {k: typed(k, v) for k, v in r.items()} for r in csv.DictReader(src)
            ]
        if result[name] != rows:
            raise ValueError("CSV round trip mismatch")
    return result


def deliver(
    t: Dataset, expected: dict[tuple[str, str, str], D], folder: Path, code: str
) -> None:
    validate(t)
    if code not in {c["Currency"] for c in t["DimCurrency"]}:
        raise ValueError("Choose an exported currency")
    if folder.exists():
        raise FileExistsError("Use a new output directory")
    folder.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder.parent) as stage:
        work = Path(stage) / "report"
        csvdir = work / "csv"
        csvdir.mkdir(parents=True, mode=0o700)
        exported = csv_roundtrip(t, csvdir)
        exported["FactControl"] = reconcile(exported, expected)
        exported["Browser"] = flatten(exported, code)
        exported["ExceptionDemo"] = trials(t, expected)
        exported["Dictionary"] = dictionary()
        validate(exported)
        checked = csv_roundtrip(exported, csvdir)
        publish(checked, work)
        failed = sum(r["Status"] == "FAIL" for r in checked["FactControl"])
        log = {
            "status": "FAIL" if failed else "PASS",
            "failed": failed,
            "quickCurrency": code,
            "report": t["DimSnapshot"][0]["SnapshotDate"].isoformat(),
            "refresh": t["DimSnapshot"][0]["RefreshUTC"],
            "rows": {k: len(v) for k, v in checked.items()},
        }
        (work / "summary.json").write_text(json.dumps(log, indent=2) + "\n")
        if failed:
            diagnostic = folder.with_name(folder.name + "-failed.csv")
            with diagnostic.open("xb") as dest:
                dest.write((csvdir / "FactControl.csv").read_bytes())
            raise ValueError("Reconciliation failed, see sibling -failed.csv")
        work.rename(folder)
        print(json.dumps(log))


def main(token: str | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--organization", required=True)
    parser.add_argument("--reference-date", type=date.fromisoformat, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--quick-currency", required=True)
    args = parser.parse_args()
    if not 1901 <= args.reference_date.year <= 9900:
        parser.error("Use years 1901–9900")
    if token is None and sys.stdin.isatty():
        parser.error("Pipe an existing session from a secure source")
    try:
        with Session(engine) as db:
            t, expected = read(
                db,
                args.organization,
                args.reference_date,
                token or sys.stdin.readline().strip(),
            )
        deliver(t, expected, args.output, args.quick_currency)
    except (PermissionError, HTTPException):
        parser.error(
            "An active owner or admin session for the requested organization is required"
        )
    except SQLAlchemyError:
        parser.error("Database unavailable or reporting query failed")
    except (ValueError, FileExistsError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
