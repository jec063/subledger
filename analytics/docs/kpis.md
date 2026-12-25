# Finance KPI reference

The synthetic snapshot is dated 1 January 2027. Reporting uses current recorded terms at that reference date. These figures cannot reconstruct a historical invoice after a price or quantity edit. There are no historical payments, discounts, FX rates, taxes or cash ledger entries in this model.

| KPI | Derivation and finance use |
|---|---|
| Contracts | Distinct subscriptions across all states. Active includes a scheduled cancellation until its effective day. Expiry and cancellation are exclusive. |
| Annualized contract cost | Active unit price × billing quantity × periods per year. Factors are 12, 4, 2 and 1 for monthly, quarterly, semiannual and annual billing. A flat fee has quantity one. |
| Monthly equivalent | Divide the sum of exact annual amounts by 12, then round once. Useful for run-rate budgeting. AUD 2,008.13 × 12 gives 24,097.56, four cents short of the actual AUD 24,097.60 annualized amount. |
| Renewal commitments | Unit price × quantity per projected billing anniversary. Original calendar anchor, month-end clamp, auto-renew only, after initial purchase, before termination. Windows include day zero and exclude day 7, 30 or 90. Treat these as forecast charges. |
| Utilization | Sum assigned / sum purchased across active per-seat contracts. Free seats count. Flat fees have no seats. Exclude undefined denominators from conclusions. |
| Evidence coverage | (Recent + sufficiently evidenced inactive) / assigned. The window is 30 inclusive days. An observation over seven days old is stale. A positive signal can establish recent activity. Inactivity requires fresh coverage across the entire window. Unknown, stale, new and departed assignments stay distinct. |
| Open capacity | Unassigned × annual unit rate. Monthly equivalents divide aggregate amounts by 12. |
| Assigned review | Inactive and departed assignments priced at annual unit rates. The classifications are mutually exclusive and require human review. |
| Eligible reduction | For eligible renewable terms with a known minimum, purchased less the greater of minimum and assigned plus reserved, floored at zero. Multiply by annual unit rate. Fixed, blocked, cancelling and unknown terms are excluded. This is a subset of open value. No realized savings are claimed. |
| Eligible reduction % | Estimated eligible annual reduction / total active annual expenditure within the selected currency and filters. |
| Concentration | Top selected supplier annual spend / total selected supplier spend. Department shares use contract ownership. Average cost per purchased seat excludes flat contracts from the numerator. |
| Reconciliation | Analytical value less operational value. Compare whole counts exactly and Decimal money after half-up rounding to two digits, zero for JPY. Tolerance is zero. Each currency and grouping has its own check. A missing department reference is an error. A null source owner is a valid allocation bucket. |

## Reference checks

| Scope | Contracts / active | Annualized | Monthly | 90-day charges | Purchased / assigned | Eligible annual |
|---|---|---:|---:|---:|---|---:|
| AUD | 11 / 9 | 24097.60 | 2008.13 | 7969.40 | 58 / 47 | 1379.76 |
| JPY | 1 / 1 | 15000 | 1250 | 15000 | 0 / 0 | 0 |
| USD | 3 / 2 | 2928.00 | 244.00 | 796.00 | 12 / 10 | 288.00 |

Across all currencies the seed has 15 contracts, 12 active, 70 purchased seats, 57 assigned and 13 open. Utilization is 81.4% and coverage is 34/57 or 59.6%. Monetary measures require exactly one currency. AUD unallocated annual expenditure is 1,200.00. Annual open value is AUD 1,959.52, equivalent to 163.29 per month. The eligible estimate is AUD 114.98 per month. Expect blank ratios for zero denominators.
