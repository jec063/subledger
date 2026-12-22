# How SubLedger works

## Request flow

A single backend keeps transactions and deployments simple. FastAPI turns Python type annotations into input validation and an interactive OpenAPI contract. Synchronous handlers fit the short, transactional SQL operations here. FastAPI runs them in its worker thread pool.

Consider a PATCH to a vendor.

1. Uvicorn receives HTTP. FastAPI parses the UUIDs. Pydantic rejects unknown fields, including an attempted change to organization_id, and validates the supplied values.
2. The session dependency opens a SQLAlchemy unit of work. SQLAlchemy maps Python classes to rows and builds parameterized SQL. The psycopg driver communicates with PostgreSQL.
3. The service requests a row with both `organization_id = :org` and `id = :vendor`. A mismatch returns 404. Collection queries use the same scope. A list or create also checks that the parent exists.
4. The service applies only supplied values, flushes the change, refreshes database-generated fields and commits. Integrity errors trigger rollback. Closing the session releases its connection and rolls back any unfinished transaction.
5. A response model selects public fields. A duplicate yields 409 even when two writers race. SQL failure details stay out of the response.

Compose provides private DNS. The API connects to `db:5432` over that network. Host requests to loopback port 8800 reach Uvicorn on container port 8000. The database volume survives container replacement. Liveness stays independent of PostgreSQL. Readiness queries all three tables.

## Implemented schema

PostgreSQL provides transactional writes, native UUIDs, timezone-aware timestamps and expression indexes. These rules also apply to direct SQL writers. Alembic stores the schema history as reviewable changes so an existing database can move between versions. Startup upgrades to head without creating tables from ORM metadata. Autogeneration needs human review, particularly for checks, renames and data migrations.

```mermaid
erDiagram
  organizations ||--o{ departments : contains
  organizations ||--o{ vendors : tracks
  organizations {
    uuid id PK
    varchar name
    varchar slug UK
    varchar default_currency
    varchar timezone
    timestamptz created_at
    timestamptz updated_at
  }
  departments {
    uuid id PK
    uuid organization_id FK
    varchar name
    varchar description "optional"
    timestamptz created_at
    timestamptz updated_at
  }
  vendors {
    uuid id PK
    uuid organization_id FK
    varchar name
    varchar website "optional"
    varchar category "optional"
    timestamptz created_at
    timestamptz updated_at
  }
```

- All IDs default to random UUIDs. Synthetic inserts use stable UUIDv5 keys. Primary keys and the global organization slug have unique B-tree indexes. Slugs use lowercase letters and digits with single hyphen separators.
- Each child has a required foreign key with ON DELETE RESTRICT. A unique index on (organization_id, lower(name)) per child table supports tenant lookups and allows two organizations to use the same name. PostgreSQL collation determines case folding. Names are nonblank and the API trims whitespace.
- All fields are required in storage except those marked optional. Both timestamps default to the database clock. SQLAlchemy updates updated_at on changes. Direct SQL writers must maintain it themselves.
- AUD is the default. Both layers allow only AUD, USD, NZD, EUR, GBP, CAD, JPY and SGD, a deliberate subset of ISO 4217. Extend both with a migration when needed. The API checks time zones against zoneinfo and websites as HTTP(S) URLs without credentials. The database checks that time zones are nonempty. URLs are never fetched.
- No public delete or archive operations exist. Future billing history needs explicit retention and archival rules before adding them.

## Security boundary

Multi-tenancy means several organizations share the application and tables while each owns its business records. Query scoping prevents accidental cross-organization lookups. A caller can still list all organizations and choose any ID. Before real data, authenticate the caller through a verified identity provider, check active membership and role permissions for every operation, restrict organization discovery and add negative tests for revoked access. Consider PostgreSQL row-level security as an additional safeguard.

## Proposed extensions only

The three existing tables appear as anchors. All other entities below are future work.

```mermaid
erDiagram
  users ||--o{ memberships : holds
  organizations ||--o{ memberships : grants
  roles ||--o{ memberships : defines
  organizations ||--o{ employees : employs
  departments |o--o{ employees : groups
  vendors ||--o{ subscription_plans : offers
  subscription_plans ||--o{ subscriptions : prices
  organizations ||--o{ subscriptions : buys
  subscriptions ||--o{ licence_assignments : allocates
  employees ||--o{ licence_assignments : receives
  subscriptions ||--o{ invoices : incurs
  subscriptions ||--o{ renewal_events : schedules
  licence_assignments ||--o{ usage_records : generates
  organizations ||--o{ integration_connections : authorizes
  integration_connections ||--o{ usage_records : imports
  organizations ||--o{ audit_events : records
  memberships |o--o{ audit_events : initiates
```

Keep login identities independent of employees so former staff and unregistered licence holders can be reconciled. Make membership unique per user and organization. Carry organization_id on tenant-owned rows and use composite foreign keys to matching unique (organization_id, id) pairs to prevent cross-tenant joins on writes. Keep historical plan prices and invoice currencies. Use exact NUMERIC values or integer minor units with currency-specific scales, never binary floats. Track dated assignments, employment status and renewal events. Store integration secret references separately from usage and append-only audit records.
