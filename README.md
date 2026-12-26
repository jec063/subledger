# SubLedger

SubLedger helps finance and IT teams track software contracts, purchased seats, normalized costs, upcoming renewals and licence allocation across organizations. The React dashboard connects to FastAPI and PostgreSQL with local passwordless sessions, membership permissions and transactional audit history. All demonstration prices are fictional.

![Harbour Analytics seat inventory](docs/screenshots/licences.png)

**[Licence management and optimization](docs/licence-management.md)** · [Optimization screenshot](docs/screenshots/optimization.png)

The 1 January 2027 Harbour demo has 57 assignments across 70 purchased seats. It shows why A$163.29 of monthly open capacity supports only A$114.98 in estimated monthly reductions. Each estimate requires documented renewal terms. Employees are distinct from SubLedger users. All usage observations in the demo are synthetic.

[Frontend guide and interview notes](docs/frontend.md) · [Financial rules and API examples](docs/financial-model.md) · [Three demo dashboards](docs/demo-dashboard.md) · [Architecture](docs/architecture.md)

**Local development only.** Use synthetic data, keep the loopback binding and never forward this service publicly. Anyone with Docker or database access is a trusted identity operator.

## Financial analytics and Power BI

[Finance reporting pipeline](analytics/README.md) · [Mac import guide](analytics/docs/mac.md) · [Power BI project](analytics/powerbi) · [Reconciliation workbook](analytics/sample-data/SubLedger_Reconciliation.xlsx)

The read-only export reconciles annualized expenditure, calendar renewals, department allocations and seat opportunities by currency. The Harbour sample passed 69 checks and detected nine disposable discrepancies. Six report pages are supplied as Power BI project source. Microsoft libraries parsed the model and queries offline. Native refresh, DAX execution and rendering remain unverified.

## Purchasing and accounts payable

[ERPNext reconciliation lab](erp/README.md) · [Financial review notebook](erp/review.ipynb) · [PostgreSQL transformations](erp/sql/report.sql)

Compare scheduled charges with submitted ERPNext invoices, supplier credits, payments and ledger entries. The isolated Australian example shows how a duplicated bill and a missing service period can offset each other in a six-month total.

## Start from a fresh checkout

Requires Docker Compose v2 with BuildKit, OpenSSL, Bash, curl and jq.

```bash
git clone https://github.com/jec063/subledger.git
cd subledger
printf 'POSTGRES_PASSWORD=%s\nVITE_REFERENCE_DATE=2027-01-01\n' "$(openssl rand -hex 24)" > .env
docker compose up --build --wait
docker compose exec api python -m app.seed --reference-date 2027-01-01
curl -fsS http://127.0.0.1:8800/ready
docker compose exec api python -m app.operator admin@example.com
```

Open [SubLedger](http://127.0.0.1:5173) **on the machine running Docker**. Paste the last command's output into Sign-in code within five minutes. Use the workspace selector to switch from Harbour Analytics (Admin) to Southern Cross Design (Owner). Refreshing the page discards the in-memory bearer token. Run the operator command again to sign back in. Sign out explicitly to invalidate the session on the server.

The demo date appears beside the organization name. Use **Use today** for local reporting or remove VITE_REFERENCE_DATE from .env before starting to default to the organization's date. The date changes projections and status. Writes always use the actual organization clock.

**Existing checkout** — keep your original .env and volume. The API runs Alembic automatically. Existing organizations remain inaccessible. Only for the three original synthetic UUIDs and slugs, run `docker compose exec api python -m app.seed --claim-demo` after verifying those records. See [legacy ownership](docs/architecture.md#legacy-ownership) for the separate operator workflow.

PostgreSQL 17 runs on the internal Compose network. The non-root API listens on host loopback port 8800. Rebuild after edits. Use `docker compose down` to stop and retain data. Never commit .env.

### Subscription demo

For existing milestone 2 synthetic memberships, run `docker compose exec api python -m app.seed --reference-date 2027-01-01` after upgrading. For new relative schedules choose today's local date on a fresh database. Omit the flag to seed the directory alone. Repeating the command skips existing contracts, even with a different reference. To try another anchor use an isolated Compose project and fresh volume, stopping the previous stack first to free port 8800. Keep existing volumes intact.

## Explore GitHub membership

Use `docker compose exec api python -m app.operator owner@example.com` and sign into Harbour Analytics. Open **Integrations → Start demo → Manage integration**. Review a renamed identity, map an unmatched account, then simulate an outage and retry. All demo identities are fictional. The demo works offline from GitHub with no app configuration. Live verification is pending separate authorization.

[GitHub App guide and owner checklist](docs/github-integration.md) · [Synthetic GitHub dashboard](docs/screenshots/github.png)

## Explore licences

Sign in as admin@example.com, select **Licences**, open Slack and review its assigned employees. Under **Optimization**, choose the Slack scenario and move the slider from 18 to 19. This changes only the preview. The **Employees** page supports editing and offboarding. Revocations affect internal records only.

On an existing Milestone 4 checkout, rebuild with Compose, run the reference seed once and set the optional reference date in .env. The migration requires PostgreSQL btree_gist, included in the standard PostgreSQL image. Existing contracts retain unknown eligibility until an administrator verifies their seat terms. Use a fresh volume for the exact examples. Never remove a volume containing valuable records.

## Sign in and switch tenants

Each address below uses the reserved example.com domain. Seeding adds five accounts, seven memberships, three organizations, 18 departments and 30 vendors on a fresh database. Repeating it preserves existing grants and removals.

| Local part | Harbour Analytics | Southern Cross Design | Melbourne Digital Studio |
|---|---|---|---|
| owner | OWNER | — | — |
| admin | ADMIN | OWNER | — |
| member | MEMBER | VIEWER | — |
| viewer | VIEWER | — | OWNER |
| guest | — | — | — |

Run in one Bash session. The operator produces a private five-minute code. The login endpoint consumes it once and returns a 30-minute session. Keep shell tracing off and avoid recording credentials.

```bash
set -o pipefail
base=http://127.0.0.1:8800/api/v1
login() {
  token=$(docker compose exec -T api python -m app.operator "$1@example.com" </dev/null |
    jq -Rc '{code:.}' |
    curl -fsS --json @- "$base/auth/login" | jq -er .access_token)
}
api() {
  printf 'Authorization: Bearer %s\n' "$token" | curl -sS -H @- "$@"
}
login member
api "$base/me"
orgs=$(api "$base/organizations")
echo "$orgs" | jq
harbour="$base/organizations/$(echo "$orgs" | jq -r '.[]|select(.slug=="harbour-analytics").id')"
southern="$base/organizations/$(echo "$orgs" | jq -r '.[]|select(.slug=="southern-cross-design").id')"
api "$harbour/analytics/summary?as_of=2027-01-01&days=30" | jq
api "$harbour/renewals?as_of=2027-01-01&days=7" | jq
api --json '{"name":"Example Draw"}' "$harbour/vendors"   # 201 on first run
api --json '{"name":"Example Draw"}' "$southern/vendors"  # 403
api -X POST "$base/auth/logout"
login owner
api "$harbour/audit-events?action=vendor.created"
api --json '{"email":"guest@example.com","role":"VIEWER"}' "$harbour/invitations"
api -X POST "$base/auth/logout"
login guest
invitation=$(api "$base/me/invitations" | jq -er '.[0].id')
api -X POST "$base/me/invitations/$invitation/accept"
api -X POST "$base/auth/logout"
unset token
```

For [Swagger UI](http://127.0.0.1:8800/docs), issue a code with `docker compose exec api python -m app.operator owner@example.com`. Submit it as the code in POST /api/v1/auth/login. Paste only the returned access_token into Authorize. Call logout before clearing Swagger authorization. [OpenAPI JSON](http://127.0.0.1:8800/openapi.json) documents schemas and bearer requirements.

## HTTP operations

All paths below start with /api/v1 except public GET /health and GET /ready. O means /organizations and T means /organizations/{organization_id}. Only login and probes are anonymous among these operations.

| Path | Methods | Access |
|---|---|---|
| /auth/login | POST | Single-use code |
| /auth/logout | POST | Current session |
| /me | GET | Current user |
| /me/memberships | GET | Own active organization IDs and roles |
| /me/invitations | GET | Recipient inbox |
| /me/invitations/{invite_id}/accept | POST | Recipient only |
| O | GET, POST | My organizations or create as owner |
| T | GET, PATCH | Read or update settings |
| T/departments | GET, POST | Read or create |
| T/departments/{resource_id} | GET, PATCH | Read or update |
| T/vendors | GET, POST | Read or create |
| T/vendors/{resource_id} | GET, PATCH | Read or update |
| T/members | GET | Active memberships |
| T/members/{member_id} | GET, PATCH, DELETE | Inspect, change role or deactivate |
| T/invitations | GET, POST | Outstanding invitations or invite by email |
| T/invitations/{invite_id} | DELETE | Revoke |
| T/transfer-ownership | POST | Body contains membership_id |
| T/plans | GET, POST | List plans or create a default price |
| T/plans/{plan_id} | GET, PATCH | Read, reprice or deactivate a plan |
| T/subscriptions | GET, POST | Filter contracts or purchase against a plan |
| T/subscriptions/{subscription_id} | GET, PATCH | Read or change contracted terms |
| T/subscriptions/{subscription_id}/cancel | POST | Cancel today or on a future date |
| T/subscriptions/{subscription_id}/resume | POST | Withdraw pending cancellation |
| T/analytics/summary | GET | Portfolio snapshot and renewal totals |
| T/analytics/spend-by-vendor | GET | Vendor and currency breakdown |
| T/analytics/spend-by-department | GET | Includes unallocated spend |
| T/renewals | GET | Calendar of projected charges |
| T/audit-events | GET | Optional action and resource_type filters |

See [employee, allocation, observation and scenario endpoints](docs/licence-management.md#api) for additional operations and the paged analytics envelope. Directory lists return arrays with limit (1–100, default 25) and offset (default 0). Lookup and scope checks precede pagination. Invalid or expired credentials give 401, denied actions 403, missing or inaccessible resources 404, duplicates or ineligible transfers 409, invalid inputs 422 and database connection failures 503.

## Verify

See [frontend checks and a disposable browser test run](docs/frontend.md#verification). The test workflow creates contracts. Keep it separate from your regular demo.

```bash
docker compose exec api alembic current
docker compose exec api alembic upgrade head
docker compose exec api alembic check
docker compose exec api pytest -v
```

For host checks use Python 3.12 and uv 0.13.9 from backend/.

```bash
uv sync --locked
uv run ruff format --check .
uv run ruff check .
uv run mypy app tests
```

Host pytest additionally needs DATABASE_URL pointing at a dedicated local postgresql+psycopg database with CREATEDB. Tests create and drop randomly named databases, run migrations in both directions and use real sessions. Never downgrade a database containing valuable data. Review Alembic autogenerated revisions and commit them with model changes. CI runs PostgreSQL integration tests and the checks above.

See [architecture, role matrix and limitations](docs/architecture.md).
