# Using and explaining SubLedger

[Start the stack](../README.md#start-from-a-fresh-checkout) with Docker Compose v2. Alembic runs at API startup. The reference seed creates 45 fictional contracts across three organizations. Use a fresh database for the exact figures below. Seeding again leaves existing contracts alone.

## A two-minute walkthrough

1. Sign in as admin@example.com. Point out **Demo · 1 Jan 2027**, the 30-day window and the distinction between portfolio counts and AUD costs.
2. Change the reporting currency to USD, then JPY. Return to AUD, select Slack in the vendor chart and inspect Collaboration. The link opens a filtered list. Select the contract name for terms.
3. In Renewals, select 7 days. Notion Wiki costs A$100 per month on an equivalent basis, but the projected charge on 2 January is A$1,200 for a full year. Set Through to 4 January and select AUD only to see two occurrences.
4. On a disposable copy, open Overview and add a Slack Collaboration contract called Demo workspace. Choose Engineering, ten seats at A$20 each, starting 1 January 2026. Review and confirm. Monthly spend increases from A$2,008.13 to A$2,208.13 and Slack and Engineering each rise from A$399.80 to A$599.80. Edit it to twelve seats at A$25. Its annual cost becomes A$3,600. Schedule a future cancellation, withdraw it and inspect Activity. An immediate cancellation uses the real local date. The record stays in the ledger.
5. Switch to Southern Cross Design. The same person is an owner there. Sign out and issue a fresh code for viewer@example.com. Compare read-only Harbour with owner access in Melbourne Digital Studio.

## Screens

| View | What to demonstrate |
|---|---|
| Sign-in | Single-use code, local operator help, validation and expired session feedback |
| Overview | Date, currency and renewal window, counts, ranked vendor drill-down with monthly and annual values, department proportions and upcoming charges |
| Subscriptions | Debounced search, vendor, department, status, currency, billing and renewal filters, URL state and previous/next pages |
| Contract detail | Terms, dates, seats, prices, period and recurring costs, create/edit review and cancellation controls |
| Renewals | Dated list, relative labels, 7/30/90 days or inclusive custom end, currency restriction and expected charges |
| Vendors and departments | Search, edit, create, separate monthly values by currency, related contracts, plan creation and repricing under Vendors |
| Team and inbox | Active members, permitted role changes, removal confirmation, pending invitations, revoke and accept. Existing accounts only. The inbox identifies a prospective tenant by ID prefix because the API withholds its directory before acceptance. |
| Activity | Actor, timestamp, resource and exact action filters, paging and expandable financial changes |
| Settings | Organization name, time zone and default currency. The current reporting selection lasts until workspace change or sign-in. |

![Subscription register](screenshots/subscriptions.png)

<details><summary>Phone layout</summary>

<img src="screenshots/overview-390.png" alt="Phone overview with stacked charts, renewal dates and charges" width="390">

</details>

## Interview notes

**How does a request travel through the app?** React Router selects a page inside the workspace shell in App.tsx. Reports.tsx handles analytics, Subscriptions.tsx handles the register and details, and Management.tsx handles directories and administration. Shared UI includes a native modal dialog, error boundary, skeleton, date controls and pager. Vite proxies relative /api calls to the one FastAPI service. The typed fetch client in api.tsx supplies bearer headers, query parameters, cancellation signals and HTTP error translation.

**What does TypeScript catch?** Generated OpenAPI types make a renamed field such as monthly_equivalent a compile error wherever a typed summary is consumed. Regenerate with npm run schema from frontend while the local API is running. Static typing cannot validate a live response by itself. React Hook Form and Zod give early input feedback. Pydantic and database constraints enforce valid writes.

**How do workspaces stay separate?** The identity query joins /me, /organizations and /me/memberships for the current account. The shell is keyed by organization and role. Switching remounts it at Overview, dropping editors, filters and pagination. TanStack Query identifies a read by organization ID, resource, parameters and pagination strategy. A late response from Harbour can only populate its own key. Active queries have a 30-second freshness window. The server checks membership on every request, including after another administrator changes access.

**Who can make changes?** Owners and admins manage finances, settings, departments and ordinary team members. Only owners manage admins. Members also maintain vendors. Viewers can inspect finances. Hiding controls helps users understand their role. FastAPI enforces the rules even for direct HTTP requests. Ownership transfer remains an API operation.

**Where are credentials kept?** An operator creates a five-minute code. The API consumes it once and returns a 30-minute bearer session. The app keeps it in memory and clears queries on sign-out, timeout or an authenticated 401. Sign-out also requests server invalidation. A reload loses the token while the server session can remain valid until expiry. Local operators are trusted. There is no unrestricted code issuer in the browser.

**Where is the financial logic?** PostgreSQL and Python Decimal aggregate across the full portfolio. The browser formats decimal strings with decimal.js and integer grouping, with no fractional yen. Floating-point conversions are limited to chart geometry and presentation. Department shares use annualized amounts to avoid summing rounded monthly figures. Currency selection picks a separate group. No exchange rates are inferred. Date helpers use UTC calendar arithmetic for ISO days and organization time zones for today. The inclusive Through date becomes the following exclusive day. End dates are exclusive. Fixed terms without automatic renewal have no renewal projections.

**What happens after an edit?** A confirmed PATCH updates the contract and audit history transactionally. A successful mutation invalidates the organization's query prefix. Mounted queries refetch and inactive reports refresh when visited. The chart and totals come from the same summary. Lists fetch an extra row to decide whether Next is available. Directory and renewal views collect all API pages before filtering. Very large portfolios would benefit from server-side aggregation and paging for these views.

## Verification

Use Node 24. For a disposable run, stop any other stack using these ports first. Work in a fresh checkout with the README's .env, a new Compose project and no host DATABASE_URL. The explicit project name keeps the test volume separate. The last command deletes only this throwaway project's volumes.

```bash
export COMPOSE_PROJECT_NAME="subledger-test-$(openssl rand -hex 6)"
unset DATABASE_URL
docker compose up --build --wait
docker compose exec -T api python -m app.seed --reference-date 2027-01-01
cd frontend
npm ci
npm run typecheck
npm run lint
npm test
npm run build
npx playwright install --with-deps chromium
npm run e2e
cd ..
docker compose down -v
```

| Layer | Evidence |
|---|---|
| Backend | PostgreSQL tests cover auth, tenant access, money, renewal boundaries, migrations, own role visibility, member display names and renewal metadata. Ruff, strict mypy and Alembic check run separately. |
| Vitest | Precision above the safe integer limit, symbols and yen, dates, price syntax, roles, query encoding, expiry and safe error messages |
| React Testing Library | Loading, empty portfolio, denied controls, cancellation confirmation, paging, filters, retry after outage, invalid code, switching roles and invalid contract price |
| Playwright | Real operator codes for five identities, independent authenticated summary and renewal reads, currency changes, role switches, sign-out, guest state, phone search and details, contract lifecycle, invitation revocation and audit |
| Compose and CI | Both workflows start from checkout. The UI workflow builds from the lockfile, starts the full stack with a fresh volume and runs Chromium through the Vite proxy. |

Playwright compares each raw API currency group with the [documented seed](demo-dashboard.md) and the corresponding rendered card. The baseline is 15 total, 12 active, one pending cancellation, 70 purchased seats and nine occurrences. Charges are projections.

| Currency | Monthly | Annual | 30-day projected |
|---|---:|---:|---:|
| AUD | A$2,008.13 | A$24,097.60 | A$3,389.80 |
| USD | US$244.00 | US$2,928.00 | US$444.00 |
| JPY | ¥1,250 | ¥15,000 | ¥0 |

## Production and next steps

This Compose stack serves a local development app. A production rollout needs verified OIDC, secure session cookies with CSRF protection, HTTPS, a hardened static asset server, secret management, rate limits, monitoring, backups, restore testing and accessibility and browser coverage beyond Chromium. Review concurrency and authorization refresh for long-lived sessions. A fixed demo date is a reporting reference, not historical payment evidence.

The next milestone can attach organization-scoped employees and dated seat assignments to contracts. Define assignment overlap, license capacity, usage evidence and cancellation rights before estimating recoverable spend. Purchased quantity alone cannot establish utilization or savings.
