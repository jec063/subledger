# Contract costs and dashboard API

SubLedger measures buyer commitments. A monthly equivalent makes contracts with different billing schedules comparable. A charge due on a date is a projection. Only a future payment ledger could establish actual cash expenditure.

## Arithmetic

PER_SEAT multiplies unit price by 1–1,000,000 purchased seats. FLAT_RATE charges the price once, requires quantity 1 and contributes zero seats. A plan supplies its model, currency, frequency and default price. A contract copies those terms and can override the price. Plan edits affect new purchases. Deactivation stops new purchases and preserves existing contracts.

| Frequency | Months between anchors | Annual multiplier |
|---|---:|---:|
| MONTHLY | 1 | 12 |
| QUARTERLY | 3 | 4 |
| SEMIANNUAL | 6 | 2 |
| ANNUAL | 12 | 1 |

Annualized cost equals full period amount times the annual multiplier. Monthly equivalent equals annualized cost divided by 12. These are run rates even if a contract ends next month. Individual contract responses show contractual rates in every state. Portfolio totals include only contracts in service.

Supply decimal strings with a leading zero for fractions. Integer part up to nine digits, minimum zero. AUD, USD, NZD, EUR, GBP, CAD and SGD accept up to two decimal places. JPY takes whole yen only. Negative values, scientific notation, JSON numbers and excess precision are invalid. PostgreSQL uses unconstrained NUMERIC with explicit scale and range checks to prevent implicit rounding on insert. Python Decimal avoids the binary approximation of amounts like 19.99. Output uses currency-scale strings with ROUND_HALF_UP at display time. Aggregate annual amounts before dividing. Three AUD 100 annual contracts each display 8.33 monthly, while the correct combined result is 300 / 12 = 25.00. Rounded subgroup monthly figures may differ from the overall figure by a minor unit.

Group by original currency even when the organization default differs. No currency conversion. An AUD 100 annual contract alongside USD 19.99 monthly yields AUD 8.33 and USD 19.99 monthly, with annual amounts AUD 100.00 and USD 239.88.

## Independent reconciliation

All three contracts started on 1 January 2026. The reporting interval includes 1 January 2027 and excludes 31 January 2027.

| AUD contract | Period | Annual | Monthly | Renewal in window |
|---|---:|---:|---:|---:|
| A, 10 × 20 monthly | 200 | 2400 | 200 | 200 |
| B, flat annual | 1200 | 1200 | 100 | 1200 |
| C, flat quarterly | 600 | 2400 | 200 | 600 |
| Total | | 6000 | 500 | 2000 |

A and B share a vendor and department, contributing 3600 annually. C belongs to a second vendor with unallocated department cost of 2400. Both dimensions reconcile to 6000. See test_manual_reconciliation in tests/test_finance.py.

## Calendar and lifecycle

Dates are organization-local. Without as_of, the API converts a UTC instant through the organization's IANA zone. Writes always use the real local date. Use YYYY-MM-DD for contract and query dates (1900 through 9900). The reference date changes the reporting clock only. It does not restore prior prices or membership.

- SCHEDULED precedes start_date. Service begins on start_date. A future contract may be cancelled before it starts.
- ACTIVE includes the start day. CANCELLATION_SCHEDULED is still in service before its cancellation day. The dashboard active count includes both. Filtering status=ACTIVE selects just the former.
- CANCELLED begins on cancellation_effective_date. EXPIRED begins on end_date. Both stop cost and projections immediately. The first stop wins. Cancellation must precede any term end. Immediate cancellation sends an empty object. Resume only withdraws an unexpired cancellation. Pending or closed contracts cannot be patched.
- With auto_renew false, end_date is required. The agreement still incurs recurring run rate until the exclusive end but produces no renewal events. With auto_renew true an optional end caps renewals. No separate invoice schedule is assumed.
- The start day is the contractual anchor. The first projected renewal is one full interval later. Add whole intervals to the original start and clamp to the last valid target day. January 30 and 31 can both land on February 28, then return to March 30 and 31. February 29 annual renewals use February 28 in non-leap years and return to 29 in leap years. February 28 itself remains day 28.
- Windows include as_of and exclude until. Specify days (1–366, default 30) or an exclusive until. Days 7, 30 and 90 are natural dashboard presets. Each occurrence counts separately, including free renewals. A scheduled contract can generate future renewals after starting. Initial purchases are excluded.
- Commercial terms are current snapshots. One subscription.updated audit entry can capture price, quantity, renewal settings, end date and allocation together. History explains edits but cannot reconstruct payments or full historical snapshots. No proration, taxes, discounts, refunds, invoices, foreign exchange or actual seat utilization.

## Dashboard handoff

Use the README login helper and organization URL variables. Each request requires Authorization Bearer. Sign in as owner to write in Harbour. The member identity can inspect both Harbour and Southern Cross. Use viewer for Melbourne. The dashboard should request the summary once and use the same as_of for its lists.

```bash
login owner
api "$harbour/analytics/summary?as_of=2027-01-01&days=30"
api "$harbour/subscriptions?status=ACTIVE&currency=AUD&limit=25&offset=0&as_of=2027-01-01"
api "$harbour/analytics/spend-by-vendor?as_of=2027-01-01"
api "$harbour/analytics/spend-by-department?as_of=2027-01-01"
api "$harbour/renewals?as_of=2027-01-01&until=2027-01-08&limit=1"
```

Example response to the last request on the fixed demo

```json
[{"subscription_id":"3bb2e72a-bf50-58ee-9bd7-67b7d4fcbe27","name":"Notion Wiki","renewal_date":"2027-01-02","currency":"AUD","amount":"1200.00"}]
```

Example creation using the first available vendor and a new plan name

```bash
vendor=$(api "$harbour/vendors?limit=1" | jq -r '.[0].id')
plan=$(api --json "$(jq -n --arg v "$vendor" '{vendor_id:$v,name:"Example team",pricing_model:"PER_SEAT",default_unit_price:"20.00",currency:"AUD",billing_frequency:"MONTHLY"}')" "$harbour/plans" | jq -er .id)
api --json "$(jq -n --arg v "$vendor" --arg p "$plan" '{vendor_id:$v,plan_id:$p,name:"Example tools",quantity:10,start_date:"2027-01-01"}')" "$harbour/subscriptions"
```

| Resource | Query options | Stable order |
|---|---|---|
| plans | vendor_id, active | Lowercase name then UUID |
| subscriptions | as_of, vendor_id, department_id, currency, billing_frequency, status, search (literal case-insensitive substring), renew_within (days) | Lowercase name then UUID |
| subscriptions/{id} | as_of | Single record |
| analytics/summary | as_of, days or until | Single object including full breakdowns |
| analytics/spend-by-vendor and spend-by-department | as_of | Currency, annual descending, name, UUID |
| renewals | as_of, days or until | Date then subscription UUID |

Collection responses are arrays with limit 1–100 (default 25) and offset ≥ 0. No page total or client-selected sorting. Summary total_count includes all states. A missing department is labeled Unallocated with null id. Empty portfolios have zero counts and empty arrays. Vendors or currencies with no upcoming events may have no renewal row. Use decimal-string support in TypeScript, preserve ISO calendar dates without UTC conversion, and show each currency separately. No frontend, historical time series, actual payment or usage metrics are available.

## Query design and local measurement

PostgreSQL groups active costs using exact sums. Python combines those grouped rows into currency, vendor and department results. Renewal SQL evaluates only calendar months touching the requested interval. The list applies filters, ordering, limit and offset in SQL. No per-row vendor or department lookup occurs. The summary includes all groups and uses separate cost and projection statements, so concurrent edits may briefly yield different snapshots.

A single test_query_budget run on Linux x86_64, Python 3.12.14, PostgreSQL 17.12 Alpine and local FastAPI TestClient used 1,000 synthetic monthly flat contracts at AUD 19.99. A 25-row page at offset 500 took 16.34 ms across five SQL statements. The dated summary took 15.01 ms across four statements and returned AUD 239,880 annualized. Counts include request overhead and test savepoints. These are individual local observations, not capacity estimates. Reproduce with pytest -s -k query_budget on disposable PostgreSQL.
