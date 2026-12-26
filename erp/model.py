"""Build an opt-in extension of the existing project without changing its import requirements."""

import sys
from pathlib import Path
from shutil import copytree, ignore_patterns
from textwrap import indent
from uuid import NAMESPACE_URL, uuid5

ROOT = Path(__file__).resolve().parent


def build(target):
    copytree(
        ROOT.parent / "analytics/powerbi",
        target,
        ignore=ignore_patterns(".pbi", "*.localSettings.json"),
    )
    defs = target / "SubLedger.SemanticModel/definition"
    m = (ROOT / "bi/FactERP.m").read_text()
    dax = (ROOT / "bi/ERP.dax").read_text()

    def tag(key):
        return str(uuid5(NAMESPACE_URL, "subledger/erp/" + key))

    lines = ["table FactERP", "\tlineageTag: " + tag("FactERP")]
    for measure in dax.splitlines():
        name, expression = measure.split(" = ", 1)
        lines.extend(
            ["", f"\tmeasure '{name}' = {expression}", "\t\tlineageTag: " + tag(name)]
        )
        fmt = (
            "0.0%"
            if name.endswith(("share", "percent"))
            else "#,##0"
            if name.endswith("periods")
            else "#,##0.00"
        )
        lines.append("\t\tformatString: " + fmt)
    for kind, fields in [
        ("string", "org currency code supplier center ids"),
        ("dateTime", "bill ServiceMonth"),
        ("decimal", "actual expected variance tax outstanding"),
    ]:
        for k in fields.split():
            lines.extend(
                [
                    "",
                    f"\tcolumn '{k}'",
                    "\t\tdataType: " + kind,
                    "\t\tlineageTag: " + tag(k),
                    "\t\tsummarizeBy: none",
                    "\t\tsourceColumn: " + k,
                ]
            )
    lines.extend(
        [
            "",
            "\tpartition FactERP = m",
            "\t\tmode: import",
            "\t\tsource =",
            indent(m, "\t\t\t"),
        ]
    )
    (defs / "tables/FactERP.tmdl").write_text("\n".join(lines))
    with (defs / "model.tmdl").open("a") as f:
        f.write("\nref table FactERP\n")
    with (defs / "relationships.tmdl").open("a") as f:
        for k, dim in [
            ("org", "DimOrganization.OrganizationKey"),
            ("currency", "DimCurrency.Currency"),
        ]:
            f.write(
                f"\nrelationship {tag('link' + k)}\n\tfromColumn: FactERP.'{k}'\n\ttoColumn: {dim}\n\tcrossFilteringBehavior: oneDirection\n"
            )


if __name__ == "__main__":
    build(Path(sys.argv[1]))
