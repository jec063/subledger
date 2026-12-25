# Finance analytics interview notes

Power BI is Microsoft's platform for shaping, modelling, visualizing and sharing data. A semantic model captures what each field means, how tables relate and how calculations respond to a selection. Think of a star schema as a set of keyed experimental observations. A dimension such as DimVendor describes the supplier. A fact records a measured event at a defined grain. FactContract records one subscription at the reporting date, while FactRenewal records one projected occurrence. The same supplier can filter both without multiplying rows.

Power Query M prepares typed data during import and refresh. DAX calculates results inside the model. A calculated column stores a value for each row at refresh. A measure is evaluated for the current filter context. For example, the M classification CapacityBand is fixed at import. Selecting AUD changes the purchased-seat measure from the all-currency 70 to 58. The ratio must divide summed counts, because averaging percentages gives a small contract the same weight as a large one.

Financial planning and analysis (FP&A) connects reporting to budgets, scenarios and decisions. Normalized cost supports a monthly budget. The renewal forecast tells a finance partner when commitments cluster. Estimated reductions guide contract negotiations, subject to minimums and seat availability. Reconciliation establishes whether the figures are sufficiently consistent to support those decisions. This model has no ERP payments or budget actuals.

## Five questions to practise

**1. How would you explain a four-cent annual discrepancy?**

The displayed AUD monthly equivalent is 2,008.13. Multiplying that rounded number by 12 loses four cents. I sum annual amounts first, then divide by 12 and round once for display. The annual control remains 24,097.60.

**2. Why keep renewals separate from subscriptions?**

A monthly subscription can renew three times within 90 days. Joining all three occurrences to its contract row and summing annual cost would triple the run rate. I use shared dimensions with single-direction filtering and separate facts.

**3. How did you test financial controls beyond a happy path?**

I changed a price and updated the corresponding annual and renewal amounts in a disposable copy. The row was internally consistent. The independent operational totals still caught the discrepancy. Moving a priced contract to the valid Unallocated member also changed department totals without changing overall spend.

**4. Why would a manager see only AUD 114.98 of monthly opportunity against AUD 163.29 open cost?**

Open capacity includes seats that contract terms prevent removing. Only eligible open seats above committed minimums and reservations contribute to a negotiation estimate. An inactive assignment also needs administrative review. Missing evidence cannot establish inactivity.

**5. What did you verify personally in the engineering environment?**

I ran the PostgreSQL and Python pipeline, compared it with the application API, checked workbook types and tested isolation. Microsoft libraries parsed the M and loaded the TMDL model definition. I would verify refresh, DAX totals, slicer behavior and layout in Power BI before claiming report results.

## Next increment

An isolated open-source ERPNext sandbox could provide synthetic purchase invoices, supplier identifiers, invoice lines and ledger postings. First define crosswalks for supplier, contract, currency, tax, service period, posting date and credits. Reconcile commitments to invoices and payment status at separate grains. A forecast alone cannot prove an invoice was paid. ERP connectivity remains outside this release.
