# First private Power BI report on a Mac

This is a guided verification exercise. No Microsoft account was accessed during development. Tenant interfaces and permissions vary. Do not upload anything to a university or employer tenant without permission. No payment or trial is needed to use the local files.

## Check access

1. Open [Power BI Service](https://app.powerbi.com/) in a [supported browser](https://learn.microsoft.com/en-us/power-bi/fundamentals/power-bi-browsers) such as current Safari or Chrome. Sign in with an approved Microsoft work or school identity. A consumer Microsoft address alone normally cannot sign up. If access is blocked, stop and ask the tenant administrator. The workbooks and CSVs remain usable offline.
2. Open your profile picture and check the account, organization and license, under View account or Subscriptions if needed. [Fabric Free](https://learn.microsoft.com/en-us/power-bi/fundamentals/service-features-license-type) supports personal creation in My workspace when enabled. Distribution, collaboration or another workspace can require Pro, PPU or qualifying capacity. Decline upgrades, trial prompts and public links.
3. Select **My workspace** in the approved tenant. Keep the report private. Administrators can still govern tenant content. Use the synthetic sample only.

## First report in the browser

4. Choose **New item → Semantic model → Excel**. Some versions show **New → Semantic model** or **Get data → Excel workbook**. Import SubLedger_Quick.xlsx, choose the Browser table if prompted, then Create. Use the local upload option in the import dialog only if available. If only organizational OneDrive or SharePoint is offered, use a permitted private folder or stop. Avoid the separate Upload workbook option. Microsoft no longer supports scheduled refresh of locally uploaded workbooks. See [Excel import](https://learn.microsoft.com/en-us/power-bi/connect-data/service-excel-workbook-files) and [report creation](https://learn.microsoft.com/en-us/power-bi/create-reports/service-report-create-new).
5. Find the new semantic model. Open it and check that Browser shows 11 AUD contracts in the Harbour sample. Verify AnnualCost is numeric, SnapshotDate a date and SubscriptionKey text. The quick file contains one currency and one row per contract. There are no renewal lines or source comparisons in this file.
6. If authorized, open the model, switch to **Editing**, select Browser and choose **New measure**. Paste the following one at a time, excluding the code fences.

```dax
Quick Annual = IF(HASONEVALUE(Browser[Currency]) && HASONEVALUE(Browser[SnapshotDate]), SUM(Browser[AnnualCost]))
```

```dax
Quick Monthly = ROUND(DIVIDE([Quick Annual], 12), IF(SELECTEDVALUE(Browser[Currency])="JPY",0,2))
```

7. Next to the semantic model choose **… → Create report**. Insert a Card and drag Quick Annual into the value field. Turn display units to None and select two decimal places for AUD. If editing is disabled, choose Sum of AnnualCost on the single-currency quick file only. Expect 24,097.60. Quick Monthly should show 2,008.13.
8. Add a clustered bar chart with Vendor on the category axis and Quick Annual as the value. Sort by annual amount descending. Duplicate it, then replace Vendor with Department. Set the title to Annual cost by contract owner. Select Unallocated to check AUD 1,200. Clear the selection afterward. Add a Currency slicer and enable Single select. Keep the currency visible.

## Build the dimensional report when permitted

9. Import SubLedger_Finance_Data.xlsx as a separate semantic model using the same Excel flow. Choose the seven Dim tables and three Fact tables. If the web experience brings in every table, leave Dictionary and AuditSummary disconnected and hidden. Confirm date and numeric types and disable automatic summarization of keys. Do not import Browser alongside the facts.
10. Open **Editing → Manage relationships**. Remove incorrect automatic joins. For each line in the [diagram](../README.md#model-and-grain), select the dimension and fact columns shown. Use active one-to-many, single direction from dimension to fact. The 16 relationships include only one DueDate link, to FactRenewal. Never link facts together. Importing Excel does not automatically install this project's TMDL, M, DAX or report pages.
11. Use **New measure** on FactContract and add the definitions in [Finance.dax](../powerbi/measures/Finance.dax) in order, one expression per measure. Skip comment lines. Format percentages as percentage with one decimal place. Use two decimals for AUD and USD and no minor units when displaying JPY. Check [web model editing prerequisites](https://learn.microsoft.com/en-us/power-bi/transform-model/service-edit-data-models). Editing requires write access, a supported model and tenant permission. If unavailable, keep the quick report and complete the dimensional project on an authorized Windows desktop.
12. Add the organization, snapshot and DimCurrency.Currency slicers. Choose AUD. Build cards for Monthly Equivalent Cost and Annualized Contract Cost. Use DimVendor.Vendor and DimDepartment.Department on the charts. Monetary totals should be blank without a unique currency. Counts change with currency. To verify 70 seats across the portfolio, clear the currency filter temporarily on a separate counts page.
13. Add **Financial control**. Use cards for Source System Total, Analytical Model Total, Reconciliation Difference, Reconciliation Status and Exception Count. Put FactControl.Metric, Scope, Status, Control Source, Control Model and Control Variance in a table. At AUD expect 24,097.60 on both annual cards and zero difference. Check MissingReferences and DuplicateContracts. Compare [reference figures](kpis.md) and the controls workbook. Repeat for USD and JPY. Investigate missing values, filters, type changes and unexpected joins before treating discrepancies as source errors.
14. Choose Save as and keep the report in My workspace. Do not publish to web or use Share. Capture just the report canvas with Shift–Command–4. Include currency, reporting date and the synthetic-data label. Crop account, tenant and navigation details. Only describe screenshots as Power BI after personally opening and verifying the report.

The Service cannot directly open the local PBIP project as a Desktop file. A Windows environment with recent [Power BI Desktop](https://learn.microsoft.com/en-us/power-bi/fundamentals/desktop-get-the-desktop) is the remaining step for native project verification. No Windows purchase is requested.
