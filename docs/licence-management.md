# Licence management and optimization

[Architecture and relationships](architecture.md#licence-inventory) · [Local startup](../README.md#start-from-a-fresh-checkout) · [Financial model](financial-model.md)

![Eligible renewal opportunities](screenshots/optimization.png)

## Interview demo

1. Start a fresh Compose project using the README seed and sign in as admin@example.com. Select Harbour Analytics, 1 January 2027 and 30 days. Overview still reports A$2,008.13 monthly, A$24,097.60 annualized and nine renewal occurrences.
2. Open Licences. Of 70 seats, 57 are assigned. Allocation is 81.4%. Evidence covers 34 of those 57 assignments, only 59.6%. A missing observation is a data gap.
3. Inspect Slack Collaboration. Open capacity is four seats at A$19.99 per month. Under Optimization, the minimum of 18 limits a reduction to two seats on 4 January. The preview moves from A$479.76 annualized at 18 seats to A$239.88 at 19. Close the dialog and check that spend is unchanged.
4. Open Employees and inspect Casey Ali, a departed employee with outstanding assignments. Review before revoking an internal seat. Offboard an active employee to demonstrate selective release. The external accounts still require provider-side action. Use Activity to inspect the changes.
5. Sign in as viewer@example.com. Harbour exposes aggregate reports only. Switching to Melbourne Digital Studio opens owner controls with separate employee and financial data.

## Data and permissions

An employee is a licence recipient with an organization-local reference, full display name, work email, job title, optional department, employment status and dates. A SubLedger user signs in, holds memberships and can act on records. The two identities are independent. Names are stored intact to support different naming conventions. Reference and email are trimmed and normalized to upper and lower case respectively. Unique constraints enforce both within a tenant. Search matches name, email or reference. Paging uses lowercased name and UUID. Substring search can scan the tenant.

| Capability | Owner | Admin | Member | Viewer |
|---|---|---|---|---|
| Aggregate inventory, costs and reviews | Yes | Yes | Yes | Yes |
| Employee data, assignments and evidence | Yes | Yes | — | — |
| Allocate, revoke, offboard or enter evidence | Yes | Yes | — | — |
| Record terms, preview a quantity or inspect audit history | Yes | Yes | — | — |

Roles come from active membership. FastAPI enforces them on every request. Missing membership or a foreign record returns 404, denied operations return 403. The React shell remounts on organization or role changes. Query keys contain the organization, resource and filters. Signing out clears the cache. The aggregate schema has no employee identifiers, email, assignment details or individual activity dates. Audit events identify the actor, action, resource and time. Employee edits omit personal field values. Term changes include the previous and new values.

## Capacity and concurrent writes

One active internal assignment consumes one purchased seat. Both contract and assignment intervals are start-inclusive and end-exclusive. Cancellation terminates current entitlement at the effective date even if the internal row remains open. Pending cancellation preserves access until that date and blocks reduction estimates. Flat-rate contracts never enter inventory. Free per-seat contracts count with zero value. Closing and reassigning on the same day is allowed. Records retain assignment source, dates and responsible user IDs. The database uses composite foreign keys, a partial unique index for open seats and a PostgreSQL range exclusion constraint for overlaps. The migration needs permission to install btree_gist or an existing installation.

The authorization dependency locks the organization with SELECT FOR UPDATE before checking membership on writes. Under PostgreSQL READ COMMITTED the next statement sees the previous writer's committed changes. Assignment, revocation, offboarding, seat terms, cancellation and quantity edits all acquire this lock first. Capacity checks and audit rows share the business transaction. One of two concurrent requests for the last seat commits and the second receives 409. A duplicate employee cannot bypass this through simultaneous requests. Failed writes roll back. This deliberately serializes unrelated edits in the same tenant, while different tenants can write concurrently. Direct SQL writers must observe this convention. The constraints alone cannot enforce a cross-row seat count.

New open assignments conservatively reserve capacity against later bookings. Reducing quantity checks outstanding reservations against the real organization clock and the contractual minimum. Recording a changed quantity reflects a contract amendment already agreed outside SubLedger. It does not execute a provider change. The scenario endpoint never writes. Date-selected allocation and offboarding operations use the displayed effective day. Employee status in the directory reflects the latest recorded state. A departure is terminal for new assignments. Unreleased seats stay visible for review. Leave does not revoke seats. The bulk option includes future open bookings, which close on their start day if necessary.

## Evidence rules

The default window is 30 inclusive calendar days ending on the reference date. Options are 30, 60 and 90. Only the latest observation dated on or before that date is considered, breaking ties by creation time and ID. Each record contains coverage boundaries, optional last activity, observation date, provenance and optional recording administrator. A later partial snapshot can replace an older full one for classification. No activity stream or productivity measure is stored.

| Priority | Class | Rule |
|---|---|---|
| 1 | DEPARTED_EMPLOYEE | Employment ended on or before the selected day |
| 2 | NEW_ASSIGNMENT | Assignment began after the start of the window |
| 3 | UNKNOWN | No eligible observation |
| 4 | STALE_EVIDENCE | Observation is more than seven days old |
| 5 | RECENTLY_ACTIVE | Fresh evidence contains activity inside the window |
| 6 | INACTIVE_CANDIDATE | Fresh observation covers the entire window with no activity inside it |
| 7 | UNKNOWN | Remaining incomplete coverage |

A positive signal can demonstrate recent activity with partial coverage. Absence requires full coverage through the last day. The classification suggests a review. It cannot establish business need or justify automatic revocation. Coverage is (recent + inactive candidates) / assigned. Departed, new, stale and unknown are excluded from the numerator. An undefined ratio returns null and displays a dash. Review count is departed plus inactive, with mutually exclusive precedence. SubLedger login history plays no part.

## Valuation

Annual unit cost is contracted unit price times billing periods per year. Aggregate exact annual Decimal amounts before dividing by 12. Round for presentation only, half up to currency minor units. Never sum different currencies. Department grouping uses the contract's cost owner, independent of individual employee departments.

- Allocation is assigned / purchased. Unassigned seats equal purchased minus assigned.
- Unassigned value multiplies open capacity by the annual unit cost. Monthly equivalents divide annual values by 12.
- Review value prices the mutually exclusive assigned review candidates. They remain assigned.
- Only an explicitly eligible auto-renewing contract with a known minimum, a next renewal, no fixed end and no pending cancellation qualifies. Maximum reduction equals purchased minus the greater of the minimum and assigned plus reserved seats, floored at zero. Unknown or blocked terms contribute no eligible estimate. The UI states why. No prorating, taxes, discounts, fees or price tiers are modeled.
- Eligible reduction is a subset of unassigned value. Do not add it to gross capacity or review value. Realized savings require contract and payment history beyond this model.

**Independent fixture.** At A$15 monthly for 20 seats, monthly cost is A$300 and annual cost is A$3,600. Sixteen assignments mean 80% allocation. Twelve recent, two inactive and two unknown produce 14/16 or 87.5% usable coverage. Four open seats cost A$60 per month or A$720 annually. The two inactive seats represent A$30 per month or A$360 annually for review. An 18-seat floor permits two open seats to be removed at renewal, a separate A$30 monthly or A$360 annual estimate. Proposed annual cost is A$3,240.

**Other cases.** One unassigned A$100 annual Figma seat has an A$8.33 monthly equivalent. Jira's free seats have no monetary value. The flat-rate JPY Dropbox contract stays in spending reports only. All USD amounts remain separate.

## Synthetic results

The reference seed adds 26 fictional employees per organization. A repeated run skips staff provisioning once a roster exists. Existing contract terms are preserved. These numbers require fresh seed data. Re-running the seed does not reset edits.

| Organization | Purchased | Assigned | Open | Allocation | Recent | Inactive | Unknown | Stale | New | Departed | Coverage |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Harbour Analytics | 70 | 57 | 13 | 81.4% | 20 | 14 | 10 | 4 | 4 | 5 | 59.6% |
| Southern Cross Design | 76 | 63 | 13 | 82.9% | 22 | 14 | 11 | 6 | 4 | 6 | 57.1% |
| Melbourne Digital Studio | 82 | 69 | 13 | 84.1% | 24 | 15 | 13 | 6 | 5 | 6 | 56.5% |

| Organization | Currency | Open monthly | Open annual | Eligible monthly | Eligible annual |
|---|---|---:|---:|---:|---:|
| Harbour Analytics | AUD | 163.29 | 1,959.52 | 114.98 | 1,379.76 |
| Southern Cross Design | AUD | 163.29 | 1,959.52 | 134.97 | 1,619.64 |
| Melbourne Digital Studio | AUD | 163.29 | 1,959.52 | 154.96 | 1,859.52 |
| Each organization separately | USD | 24.00 | 288.00 | 24.00 | 288.00 |

## API

Prefix all paths with /api/v1/organizations/{organization_id}. Use the existing bearer session. Swagger at /docs contains the generated request schemas. Lists accept limit and offset. Use as_of=2027-01-01 for the demonstration and days=30 for evidence.

| Method and path | Purpose |
|---|---|
| GET, POST /employees | Directory or create. Filters include search, status, department_id and available_for contract ID |
| GET, PATCH /employees/{id} | Inspect or edit a person |
| POST /employees/{id}/offboard | effective_on plus optional revoke_ids or revoke_all |
| GET /employees/{id}/assignments | Current seats, or history=true for closed records |
| GET, POST /subscriptions/{id}/assignments | List or assign via employee_id and effective_on |
| POST /assignments/{id}/revoke | Close the internal allocation on effective_on |
| POST /assignments/{id}/observations | Append manual evidence with observed_on, coverage_start, coverage_end and optional last_activity |
| PATCH /subscriptions/{id}/seat-terms | Record minimum_seats and reduction_policy (RENEWAL, UNKNOWN or BLOCKED) |
| GET /subscriptions/{id}/scenario | Preview proposed quantity at the selected date |
| GET /analytics/licence-utilization | Filter by currency, subscription_id, vendor_id, department_id, focus and days. Optional group_by=vendor or department |

The report returns full filtered totals, currency amounts, count and paginated items. A single PostgreSQL query aggregates by contract and evidence class. Python computes financial values and selects the requested page. The cost scales with matching contracts on the server. No employee roster is sent to the browser for portfolio totals. Use focus=opportunities, unassigned, review, renewing, missing or complete. The renewing filter covers the next 30 days including the reference date and excluding day 30.

Harbour totals excerpt from GET /analytics/licence-utilization?as_of=2027-01-01&days=30

```json
{"purchased":70,"assigned":57,"unassigned":13,"recent":20,"inactive":14,"unknown":10,"stale":4,"new":4,"departed":5,"usable":34,"review":19,"utilization":"81.4","coverage":"59.6"}
```

Slack preview with proposed=18 and as_of=2027-01-01

```json
{"proposed":18,"current_annual":"4797.60","proposed_annual":"4317.84","annual_difference":"479.76","monthly_difference":"39.98","eligible_on":"2027-01-04"}
```

## Integration handoff

Start with **GitHub organization membership** through a read-only GitHub App on a dedicated test organization. The [members endpoint](https://docs.github.com/en/rest/orgs/members#list-organization-members) supports installation tokens with organization Members read permission. A free test organization can demonstrate installation, paging, matching, retries and membership removal reconciliation. Membership alone cannot establish billable product seats or activity.

For paid Copilot Business or Enterprise organizations, assess the [Copilot seat list](https://docs.github.com/en/rest/copilot/copilot-user-management#list-all-copilot-seat-assignments-for-an-organization). GitHub documents read access through GitHub Copilot Business or Administration organization permissions. Prefer the narrower grant. Obtain explicit owner approval. Recheck preview status, plan access and telemetry coverage before use. Personal Copilot Free is insufficient for organization seat reporting. IDE telemetry settings can limit last_activity_at. A missing field must remain unknown.

Reuse organizations, employees, vendors, subscriptions, assignments, observations and audit events. Add a tenant-scoped provider connection, installation ID, provider organization and user IDs, product or SKU, external seat ID or stable composite key, import run ID and timestamps. Require reviewed mappings instead of matching solely by mutable email. Use short-lived installation tokens, minimal scopes, encrypted secret storage, pagination, idempotent reconciliation, rate-limit handling, retention controls and an audit trail. Extend the source constraints with a distinct provider source and required import reference. Keep live imports isolated from synthetic fixtures and manual entries. Do not infer removals from partial syncs. No provider connection or external revocation exists today.

## Verification and performance

Run the existing [disposable full-stack workflow](frontend.md#verification) on a fresh volume. It modifies assignments and employee status. The browser exercises the mobile last-seat flow, full capacity, revocation history, the renewal slider, employee evidence, offboarding and owner-to-viewer isolation. The PostgreSQL suite uses separate connections and a thread barrier for duplicate allocation, last-seat contention and a simultaneous quantity reduction. A migration test returns a populated database to revision 7f8f028843a6, snapshots the existing contracts, memberships and audit rows, upgrades again and checks that no employees appeared.

For a repeatable lightweight measurement, set DATABASE_URL to an isolated PostgreSQL instance with CREATEDB, enter backend and run `uv run python -m tests.measure_licences`. The script creates a temporary migrated database, adds 1,000 synthetic employees, assignments and observations to the portfolio, updates planner statistics, warms each endpoint and measures ten authenticated TestClient reads with a 25-row limit. It counts SQL statements through SQLAlchemy, including session and role checks. Harbour has 1,026 employees and 1,057 current assignments in this run.

| Endpoint | SQL statements | Median ms | Maximum ms |
|---|---:|---:|---:|
| Employees | 4 | 34.13 | 52.91 |
| Licence utilization | 3 | 47.37 | 125.81 |
| Contract assignments | 4 | 91.53 | 162.68 |

These timings describe one development machine. A preliminary run under concurrent test load before explicit ANALYZE recorded medians of 272.29, 633.02 and 125.39 ms in the same order. Multiple conditions changed between runs, so the difference cannot be attributed to a single optimization. There is no production throughput claim. Server-side contract aggregation, substring searches, sorting assignment names and organization-wide write locking warrant profiling at larger scale.

## Limits of date-based reporting

The reference day determines which contracts, assignments and observations apply. Contract prices, quantities, departments and employee profiles use the latest stored values. Changing terms can therefore change a report for an earlier date. These reports do not reconstruct historic invoices. Only calendar-day granularity is supported. Verify future bookings before changing a contract. The seven-day freshness policy and contract terms require review before real ingestion. Administrative evidence entry is available through the API. The dashboard reads the latest eligible observation. No real platform data was used.
