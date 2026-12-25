# SubLedger Power BI project

This is a source project for import mode. It contains a PBIP entry, six PBIR pages and a TMDL semantic model. No PBIX is supplied. Model deserialization and JSON schema checks do not execute the queries, compile the measures or render the report.

## Open on Windows

1. Use a current Power BI Desktop build. Enable the project, PBIR and TMDL preview options in File → Options and settings → Options → Preview features if your version exposes them. Restart after changes.
2. Keep the report, semantic model and SubLedger.pbip together. Copy the contents of [sample-data](../sample-data) or a generated run into C:\SubLedger\run or change the SourceFolder parameter in SubLedger.SemanticModel/definition/expressions.tmdl before opening. Supply the enclosing directory without a trailing slash. Keep the workbook name and csv subfolder intact. Set UseCsv to true for CSV mode. No personal path or credentials are stored.
3. Open SubLedger.pbip. Check source permissions and parameter values under Transform data → Manage parameters. Refresh. If prompted for local file privacy, choose an appropriate private setting. Check that the 10 imported model tables have the row counts in summary.json. Do not assume a successful file open proves the data loaded.
4. Review the [16 relationships](../README.md#model-and-grain) in Model view. Mark DimDate on DueDate if needed. Format day-level fields as dates. Select AUD on each page, then USD and JPY separately. Check raw field summarization, slicer interaction, card display units, title truncation, chart ordering, currency rounding and table scroll. Apply [the theme](theme/SubLedger.json) through View → Themes if necessary.
5. Compare the [reference controls](../docs/kpis.md) and test the no-currency case. The annual control compares the DAX aggregation to the imported operational source. The detailed control table compares the two exported values. Do not present a detailed control as independent DAX recomputation. Save a separate verified copy locally. Keep credentials and model caches outside Git.

### Manual fallback

If a Desktop build rejects project metadata, use an empty Desktop report. Create SourceFolder and UseCsv as parameters using the corresponding expressions in [power-query](power-query). Create one blank query for each of the ten remaining .m files. Name it after its file stem and paste the complete M expression in Advanced Editor. Close and Apply. Recreate the relationships, then add [the measures](measures/Finance.dax) in order on FactContract, one at a time. Hide raw money columns in report view. Input should come from one successful run. The M functions explicitly select and type the schema, trim strings, normalize empty values, validate required fields, nonnegative monetary inputs, supported currencies and composite keys, and classify capacity. Python validates references, prepares the snapshot and reconciles the outputs before spreadsheet refresh. M checks do not replace those controls.

For an optional authorized Desktop PostgreSQL connection use Get Data → PostgreSQL database, a private host and a DBA-provisioned read-only role limited to tenant-scoped reporting views. The [connector](https://learn.microsoft.com/en-us/power-query/connectors/postgresql) needs network access from Desktop. This stack does not expose PostgreSQL to the public. No direct Power BI role or views are provisioned. Do not use the database owner or bypass the application authorization check. Prefer the export path unless the same isolation has been enforced and tested by a DBA. Private network Service refresh can require an approved gateway.

## Canvas guide

Six 1280 × 720 pages use the same organization, reporting date and currency selection. Currency guidance in the header shows the selected code or asks for one. Start with one currency. Open capacity and eligible reductions overlap.

| Page | Finance decision | Intended interaction |
|---|---|---|
| Executive financial overview | Compare recurring annual and monthly rates with 90-day commitments, eligible value and control status | Filter by supplier or owner and inspect the occurrence table. The annual control is portfolio-wide. |
| Department analysis | Identify cost owners and missing allocations | Select a department and inspect its contracts, share and seat counts. |
| Vendor analysis | Evaluate concentration, frequencies and renewal exposure | Compare rank and share by supplier, then select one to see contract details. |
| Licence optimization | Quantify spare seats subject to commercial limits | Compare usage evidence, assigned reviews, minimums and eligible amounts. |
| Renewal forecast | Plan 7, 30 and 90-day commitments | Select a projected month or vendor to inspect occurrence dates. |
| Financial control and data quality | Confirm refresh, annual tie-out, variance and exception counts | Inspect metric and scope. Check DuplicateContracts and MissingReferences. A structurally invalid export stops before refresh. |

## Specification and verification record

- Microsoft Learn [PBIP](https://learn.microsoft.com/en-us/power-bi/developer/projects/projects-overview), [PBIR](https://learn.microsoft.com/en-us/power-bi/developer/projects/projects-report), [semantic model folders](https://learn.microsoft.com/en-us/power-bi/developer/projects/projects-dataset) and [TMDL](https://learn.microsoft.com/en-us/analysis-services/tmdl/tmdl-overview).
- All project JSON documents were checked against the published schemas addressed by their $schema properties, including external references. Both theme copies were checked against [Microsoft's 2.160 theme schema](https://github.com/microsoft/powerbi-desktop-samples/blob/main/Report%20Theme%20JSON%20Schema/reportThemeSchema-2.160.json). Total checked was 84, including 71 visual containers.
- Microsoft.AnalysisServices 19.120.4 on .NET 8 loaded the model with TmdlSerializer.DeserializeDatabaseFromFolder. All 12 standalone M files passed Microsoft's powerquery-parser syntax check. See [validation evidence](../docs/model-validation.txt). The M partitions and measure declarations are also present in TMDL. Keep the standalone copies in sync when editing.
- Power BI Desktop requires Windows. Neither Desktop nor an authenticated Service session was used. Engine results, semantic refresh, report opening, rendering, UI compatibility and post-import financial accuracy remain unverified.
