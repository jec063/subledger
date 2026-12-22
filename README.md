# SubLedger

SubLedger is a portfolio project for finance, IT and operations teams who need to understand software spend, unused licences and upcoming renewals. The first milestone builds the organization, department and vendor directory those workflows will use.

**Local development only.** Anyone who can reach this API can read and change every organization's records. Use synthetic data only. Keep the loopback binding and do not forward the port.

## Quick start

Requires Docker with Compose v2 and a shell with OpenSSL. Run from a fresh checkout.

```sh
git clone https://github.com/jec063/subledger.git
cd subledger
printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 24)" > .env
docker compose up --build --wait
docker compose exec api python -m app.seed
curl -fsS http://127.0.0.1:8800/ready
```

Alternatively copy `.env.example` to `.env` and replace the placeholder before first startup. Keep the same password for the life of the data volume. Compose starts PostgreSQL 17, waits for its health check, runs Alembic and starts FastAPI. PostgreSQL has no host port. Use `docker compose down` to stop while retaining the volume. Rebuild after source changes.

Open [Swagger UI](http://127.0.0.1:8800/docs) or [OpenAPI JSON](http://127.0.0.1:8800/openapi.json). On an empty installation the optional seed adds three fictional Australian organizations, 18 departments and 30 vendor records. Real product names are illustrative. Repeating the command preserves edits and skips conflicts. It is an insert operation, so a renamed or missing record is never reset to its original values by updating it.

## API

Paths below use `O=/api/v1/organizations`. All IDs are UUIDs. Collections return arrays ordered by lowercase name then UUID. Use `?limit=25&offset=0` (defaults shown, limit 1–100).

| Path | Methods | Result |
|---|---|---|
| `/health` | GET | Process liveness |
| `/ready` | GET | Database and directory table access |
| `O` | GET, POST | List or create organizations |
| `O/{organization_id}` | GET, PATCH | Read or edit an organization |
| `O/{organization_id}/departments` | GET, POST | List or create departments |
| `O/{organization_id}/departments/{resource_id}` | GET, PATCH | Read or edit a department |
| `O/{organization_id}/vendors` | GET, POST | List or create vendors |
| `O/{organization_id}/vendors/{resource_id}` | GET, PATCH | Read or edit a vendor |

GET and PATCH return 200. POST returns 201. PATCH accepts only changed fields. Send null to clear description, category or website. Missing or mismatched IDs return 404, conflicts 409, invalid input 422 and connectivity failures 503. Errors use a `detail` field. There is no deletion endpoint.

```sh
base=http://127.0.0.1:8800/api/v1/organizations
curl -fsS "$base?limit=1"
# Stable synthetic Harbour Analytics ID after seeding
org="$base/f5b85039-8d7e-5ef6-b748-a3a88f90beea"
curl -fsS "$org/departments"
curl -fsS "$org/vendors" -H 'Content-Type: application/json' \
  -d '{"name":"Example Draw","website":"https://draw.example","category":"Design"}'
curl -fsS -X PATCH "$org" -H 'Content-Type: application/json' -d '{"timezone":"Australia/Sydney"}'
```

Example first page after seeding (timestamps vary)

```json
[{"id":"f5b85039-8d7e-5ef6-b748-a3a88f90beea","name":"Harbour Analytics","created_at":"2026-12-22T19:53:49.938704Z","updated_at":"2026-12-22T19:53:49.938704Z","slug":"harbour-analytics","default_currency":"AUD","timezone":"Australia/Sydney"}]
```

Repeating the example POST returns 409 with `{"detail":"Organization slug or scoped name already exists"}`.

## Verification and migrations

```sh
docker compose exec api alembic current
docker compose exec api alembic upgrade head
docker compose exec api alembic check
docker compose exec api pytest -p no:cacheprovider -ra
```

Tests create a randomly named PostgreSQL database, migrate it and drop only that database. Each API test runs inside an outer transaction with savepoints. The migration test runs `alembic downgrade base`, checks that the directory tables are gone, upgrades again and checks for drift. **Downgrading to base removes all directory data.** Keep this operation in the disposable test environment.

For host development install Python 3.12 and uv 0.13.9. From `backend/` run the following.

```sh
uv sync --locked
uv run ruff format --check .
uv run ruff check .
uv run mypy app tests
```

For host database commands set `DATABASE_URL` to a dedicated local `postgresql+psycopg://user:password@localhost:5432/database` connection with CREATEDB for tests. The Compose database is internal. Use `uv run pytest` or `uv run alembic upgrade head`. After changing models, run `uv run alembic revision --autogenerate -m "describe change"` against an up-to-date development database, inspect both directions and run the suite. Commit the migration and any updated lockfile.

## Design and roadmap

The modular Python monolith separates FastAPI routing, Pydantic contracts, services, SQLAlchemy 2 queries and PostgreSQL persistence. GitHub Actions runs formatting, lint, strict typing, migrations and pytest with PostgreSQL. See [architecture and schema](docs/architecture.md) for the request flow and proposed relationships.

Future work includes identity and membership checks, subscriptions and exact monetary accounting, licence utilization, a React client, integrations and deployment. None of these are available in this milestone.
