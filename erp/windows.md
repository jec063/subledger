# Verify SubLedger in Power BI Desktop on Windows

Use current Microsoft Power BI Desktop on Windows. This exercise verifies the local PBIP, M refresh, relationships, DAX and report rendering. It requires no publishing. The source has passed offline structural checks. Native execution is pending.

## Prepare one input folder

1. Extract the full Windows verification ZIP to a short local path such as `C:\SubLedger`. Keep the `PowerBI` and `run` folders together. If building from Git, run `python3 -m erp.model erp/output/PowerBI`, copy the contents of `analytics/sample-data` into `run`, create `run/erp` and copy `erp/sample-data/variance.csv` into it.
2. Confirm `run/SubLedger_Finance_Data.xlsx`, `run/csv` and `run/erp/variance.csv` exist. The base workbook is the 1 January 2027 contract snapshot. The ERP comparison covers January through June. The separate ERP workbook is supporting evidence.
3. The default SourceFolder is `C:\SubLedger\run`. For another directory, edit the SourceFolder string in `PowerBI/SubLedger.SemanticModel/definition/expressions.tmdl` without a final slash or change it under Transform data → Manage parameters. Leave UseCsv false for the Excel base. The ERP table always reads CSV.

## Run the checks

1. Enable project, TMDL and PBIR options under File → Options → Preview features if the installed build offers them. Restart if prompted. Open `PowerBI/SubLedger.pbip`. Record the Desktop version and any diagnostics.
2. In Transform data refresh previews, then Close & Apply and Refresh. Confirm 15 FactContract rows, 21 FactRenewal rows, 69 FactControl rows and 20 FactERP rows. Inspect bill as a date and monetary fields as fixed decimals. Repeat with UseCsv true and compare totals.
3. In Model view confirm 11 tables, 18 active single-direction relationships and 54 measures. DimOrganization and DimCurrency filter FactERP. The 90-day renewal calendar and original vendor and department dimensions do not filter this table.
4. Render all six supplied pages. Select AUD separately on each page. The base cards should show 24,097.60 annualised, 2,008.13 monthly and 7,969.40 for 90-day renewals. The source and analytical annual amounts should agree. Clear currency to test the blank monetary guard. Counts can still display.
5. Add a temporary page for the extension. Select AUD from DimCurrency. Add cards for ERP contracted (12,198.80), ERP net invoiced (12,338.80), ERP variance (+140.00), ERP GST (120.00) and ERP payable (3,269.60). Set display units to None. Check the ERP workbook and PostgreSQL exports. Overdue payables of 2,459.60 come from the balances table in the workbook and are outside the PBIP measures.
6. Build a matrix with FactERP.ServiceMonth and FactERP.supplier. Filter to Slack. February should show 799.60 invoiced against 399.80 expected. March should show zero against 399.80. A May posting has an incorrect July service reference. Keep July visible to reconcile the portfolio. Use monthly.csv for posting-month totals. Verify the following code in DAX query view and compare the result to the cards.

```dax
EVALUATE
CALCULATETABLE(
    ROW("Contracted", [ERP contracted], "Invoiced", [ERP net invoiced],
        "Variance", [ERP variance], "Open", [ERP payable]),
    DimCurrency[Currency] = "AUD"
)
```

## Evidence and troubleshooting

Capture the version, successful refresh, Power Query types, Model view, query output, six rendered pages and the Slack matrix. Include reporting date and currency. Crop names, local file paths, credentials and tenant identifiers. Save a private copy separately. Never publish to web.

If import fails, check folder nesting, Desktop build, file access and Data source settings. Use a private privacy level. For missing fields, compare the original CSV headers and Excel table names. For a wrong amount, clear vendor and month filters, check AUD and verify the snapshot and service-month grain. Record the exact error if project metadata is rejected. A manual rebuild is a separate exercise.
