# SubLedger

SubLedger is a portfolio project for finance, IT and operations teams managing software subscriptions. Milestone 2 provides a multi-tenant directory with passwordless local authentication, organization roles, invitations and audit history. Billing, renewals, a React client and cloud deployment are future work.

**Local development only.** Use synthetic data, keep the loopback binding and never forward this service publicly. Anyone with Docker or database access is a trusted identity operator.

## Start from a fresh checkout

Requires Docker Compose v2 with BuildKit, OpenSSL, Bash, curl and jq.

```bash
git clone https://github.com/jec063/subledger.git
cd subledger
printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 24)" > .env
docker compose up --build --wait
docker compose exec api python -m app.seed
curl -fsS http://127.0.0.1:8800/ready
```

**Existing checkout** — keep your original .env and volume. The API runs Alembic automatically. Existing organizations remain inaccessible. Only for the three original synthetic UUIDs and slugs, run `docker compose exec api python -m app.seed --claim-demo` after verifying those records. See [legacy ownership](docs/architecture.md#legacy-ownership) for the separate operator workflow.

PostgreSQL 17 runs on the internal Compose network. The non-root API listens on host loopback port 8800. Rebuild after edits. Use `docker compose down` to stop and retain data. Never commit .env.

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
| T/audit-events | GET | Optional action and resource_type filters |

Lists return arrays with limit (1–100, default 25) and offset (default 0). Lookup and scope checks precede pagination. Invalid or expired credentials give 401, denied actions 403, missing or inaccessible resources 404, duplicates or ineligible transfers 409, invalid inputs 422 and database connection failures 503.

## Verify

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
