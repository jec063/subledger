"""Refresh the data rows of versioned, preformatted Excel table templates."""

from copy import deepcopy
from datetime import date, datetime
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from openpyxl import load_workbook

from analytics.schema import FIELDS, ROOT, D, Dataset, Row

X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
ET.register_namespace("x", X[1:-1])
ET.register_namespace(
    "r", "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
)


def refresh(
    sheet: ET.Element,
    table: ET.Element,
    rows: list[Row],
    schema: dict[str, str] = FIELDS,
) -> None:
    data = sheet.find(X + "sheetData")
    assert data is not None
    header, prototype = list(data)
    fields = schema[table.attrib["name"]].split()
    if [cell.findtext(X + "v") for cell in header] != fields:
        raise ValueError("Template schema mismatch")
    if len(rows) > 1048575:
        raise ValueError("Too many Excel rows")
    data.remove(prototype)
    for number, row in enumerate(rows, 2):
        line = deepcopy(prototype)
        line.set("r", str(number))
        for field, cell in zip(fields, line, strict=True):
            cell.set("r", cell.attrib["r"][:-1] + str(number))
            value = row[field]
            del cell[:]
            if value is None:
                continue
            if isinstance(value, date):
                value = (value - date(1899, 12, 30)).days
            if isinstance(value, str):
                cell.set("t", "inlineStr")
                ET.SubElement(ET.SubElement(cell, X + "is"), X + "t").text = value
            else:
                if len(D(value).normalize().as_tuple().digits) > 15:
                    raise ValueError("Excel precision exceeded")
                ET.SubElement(cell, X + "v").text = str(value)
        data.append(line)
    ref = table.attrib["ref"][:-1] + str(1 + len(rows))
    table.set("ref", ref)
    for filt in table.findall(X + "autoFilter"):
        filt.set("ref", ref)


def verify(path: Path, t: Dataset, schema: dict[str, str] = FIELDS) -> None:
    book = load_workbook(path, data_only=True)
    for sheet in book:
        rows = t[sheet.title]
        if sheet.title not in sheet.tables or sheet.max_row != len(rows) + 1:
            raise ValueError("Excel table size")
        for row, values in zip(
            rows, sheet.iter_rows(min_row=2, values_only=True), strict=True
        ):
            for k, value in zip(schema[sheet.title].split(), values, strict=True):
                if isinstance(value, datetime):
                    value = value.date()
                if isinstance(value, float):
                    value = D(str(value))
                if value != row[k]:
                    raise ValueError(f"Excel round trip failed for {sheet.title}.{k}")
    book.close()


def publish(t: Dataset, folder: Path) -> None:
    for name, target in [
        ("Finance", "Finance_Data"),
        ("Reconciliation", "Reconciliation"),
        ("Quick", "Quick"),
    ]:
        path = folder / f"SubLedger_{target}.xlsx"
        fill(ROOT / "templates" / (name + ".xlsx"), path, t, FIELDS)


def fill(template: Path, path: Path, t: Dataset, schema: dict[str, str]) -> None:
    """Refresh and verify a structured template against its own data dictionary."""
    with (
        ZipFile(template) as original,
        ZipFile(path, "w", ZIP_DEFLATED) as output,
    ):
        replacements = {}
        for i in range(1, 100):
            tab = f"xl/tables/table{i}.xml"
            if tab not in original.namelist():
                break
            part = f"xl/worksheets/sheet{i}.xml"
            sheet = ET.fromstring(original.read(part))
            table = ET.fromstring(original.read(tab))
            refresh(sheet, table, t[table.attrib["name"]], schema)
            for key, xml in ((part, sheet), (tab, table)):
                replacements[key] = ET.tostring(
                    xml, encoding="utf-8", xml_declaration=True
                )
        for file in original.namelist():
            output.writestr(file, replacements.get(file, original.read(file)))
    verify(path, t, schema)
