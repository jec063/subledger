# Mac exercise in Power BI Service

Use an approved work or school account at [Power BI Service](https://app.powerbi.com/). Check the account licence and My workspace permissions first. Personal use may be available with Fabric Free. Stop if access would require payment, a trial or unauthorised storage. Keep the synthetic files private. An ordinary Excel report cannot verify the Desktop project.

1. Download the Mac exercise bundle and extract it. Open ERP.xlsx in a spreadsheet viewer and inspect the monthly, ageing and exceptions tables. If browser access is unavailable, the CSVs, notebook HTML and workbook are usable offline.
2. In My workspace choose New item → Semantic model → Excel, or the equivalent Get data → Excel workbook flow. Import ERP.xlsx. If only organisational OneDrive or SharePoint is offered, use only a permitted private location. The tenant may restrict model editing. Do not create a public sharing link.
3. Check that monthly has six rows. Keep the exported summary tables disconnected. Confirm month is a date and expected, actual, paid, variance and balance are numeric. Filter the currency to AUD. Avoid summing running_variance over months.
4. Create a report with cards for Sum of monthly[expected], Sum of monthly[actual] and Sum of monthly[variance]. Expected figures are AUD 12,198.80, 12,338.80 and +140.00. For editing-enabled models, create this separate measure.

```dax
Posting variance = SUM('monthly'[actual]) - SUM('monthly'[expected])
```

5. Use a clustered column chart with month, expected and actual. February exceeds commitments by 399.80 and March falls short by 399.80. Inspect the separate variance table filtered to Slack to identify service periods. Use an ageing bar chart with age and Sum of balance. Exclude Current and Closed to show overdue AUD 2,459.60. The unfiltered open amount is 3,269.60.
6. Save privately. Capture the currency, monthly cards, chart, ageing totals and service-period comparison with Shift–Command–4. Crop account details. Label these as browser-built Excel visuals. If charts show counts, check numeric types and aggregation. If the workbook opens in Excel, return to the semantic model import flow.

Use Windows Desktop to open the PBIP, execute its local-file Power Query steps and DAX measures, inspect all relationships and render the six authored pages. Browser-created cards verify only this separate exercise.
