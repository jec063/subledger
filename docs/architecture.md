# How SubLedger works

## Request flow

A single backend keeps transactions and deployments simple. FastAPI turns Python type annotations into input validation and an interactive OpenAPI contract. Synchronous handlers fit the short, transactional SQL operations here. FastAPI runs them in its worker thread pool.

Consider a PATCH to a vendor.

1. Uvicorn receives HTTP. FastAPI dependencies resolve the bearer session, active account and organization role. Writers lock the organization before checking that role. FastAPI parses the UUIDs. Pydantic rejects unknown fields, including an attempted change to organization_id, and validates the supplied values.
2. The session dependency opens a SQLAlchemy unit of work. SQLAlchemy maps Python classes to rows and builds parameterized SQL. The psycopg driver communicates with PostgreSQL.
3. The service requests a row with both `organization_id = :org` and `id = :vendor`. A mismatch returns 404. Collection queries use the same scope. A list or create also checks that the parent exists.
4. The service applies only supplied values, flushes the change, refreshes database-generated fields and commits. Integrity errors trigger rollback. Closing the session releases its connection and rolls back any unfinished transaction.
5. A response model selects public fields. A duplicate yields 409 even when two writers race. SQL failure details stay out of the response.

Compose provides private DNS. The API connects to `db:5432` over that network. Host requests to loopback port 8800 reach Uvicorn on container port 8000. The database volume survives container replacement. Liveness stays independent of PostgreSQL. Readiness queries all three tables.

## Directory schema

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

## Identity and access

```mermaid
erDiagram
  users ||--o{ credentials : authenticates
  users ||--o{ memberships : holds
  organizations ||--o{ memberships : grants
  organizations ||--o{ departments : contains
  organizations ||--o{ vendors : tracks
  organizations ||--o{ invitations : issues
  users ||--o{ invitations : receives
  users ||--o{ invitations : sends
  organizations ||--o{ integration_connections : configures
  integration_connections ||--o{ sync_runs : tracks
  integration_connections ||--o{ external_accounts : scopes
  sync_runs ||--o{ external_accounts : last_observed
  external_accounts ||--o{ identity_mappings : links
  employees ||--o{ identity_mappings : confirms
  users ||--o{ sync_runs : requests
  users ||--o{ identity_mappings : records
  organizations ||--o{ audit_events : records
  users ||--o{ audit_events : performs
```

```mermaid
flowchart TD
  A[Bearer credential] --> B{Live session and active user?}
  B -->|No| U[401]
  B -->|Yes| C{Active membership in this organization?}
  C -->|No| H[404]
  C -->|Yes| D{Role permits action?}
  D -->|No| F[403]
  D -->|Yes| E[Query by organization and resource ID]
  E -->|Missing| H
  E -->|Read| R[Response model]
  E -->|Write| W[Commit change and audit event together]
  W --> R
```

Authentication answers who called. Authorization checks what that account may do here. In milestone 1 a caller could choose another tenant's ID and request its entire vendor list. Now the organization list joins active memberships before pagination. The diagram covers existing tenant resources. Creating an organization requires only an active account and establishes ownership in the same transaction. The inbox is scoped to the authenticated recipient.

### Login decision

A trusted local operator provisions synthetic users and privately issues a five-minute login code. Python secrets generates 32 random bytes per code or session. Only SHA-256 digests, account IDs, purpose and expiry are stored. These random values have high entropy, unlike human passwords. There are no passwords, signing keys, self-registration or unverified user headers. PostgreSQL DELETE RETURNING consumes a code atomically. A successful exchange creates a separate 30-minute bearer session. Logout deletes that session. Disabled accounts fail on subsequent requests. Expired credentials are cleaned on issuance. The CLI models a trusted delivery channel. It does not prove ownership of a real mailbox.

A full OIDC provider would add separate configuration, callbacks and identity infrastructure. Local development needs no external service. For deployment, OAuth 2.0 delegates access, while OpenID Connect adds authenticated identity claims. Prefer authorization code with PKCE and verified issuer, audience, nonce and signature. Map issuer and subject to internal UUIDs. Keep permissions in memberships. For a browser consider a same-origin backend with HttpOnly Secure cookies and CSRF defenses. Do not persist these development bearer tokens in local storage.

References include [Python secrets](https://docs.python.org/3/library/secrets.html), [FastAPI security](https://fastapi.tiangolo.com/reference/security/), [OWASP session guidance](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html) and [OpenID Connect Core](https://openid.net/specs/openid-connect-core-1_0.html).

### Permissions per active membership

| Operation | OWNER | ADMIN | MEMBER | VIEWER |
|---|:---:|:---:|:---:|:---:|
| Read organization, departments and vendors | Yes | Yes | Yes | Yes |
| Edit settings including slug | Yes | Yes | — | — |
| Create or update departments | Yes | Yes | — | — |
| Create or update vendors | Yes | Yes | Yes | — |
| List and read memberships and outstanding invites | Yes | Yes | — | — |
| Invite or revoke MEMBER and VIEWER | Yes | Yes | — | — |
| Change roles between MEMBER and VIEWER or remove either | Yes | Yes | — | — |
| Grant, invite, revoke, change or remove ADMIN | Yes | — | — | — |
| Read audit history | Yes | Yes | — | — |
| Read GitHub identities, verify, sync and map | Yes | Yes | — | — |
| Configure or disconnect integrations | Yes | — | — | — |
| Read plans, contracts, projections and spending | Yes | Yes | Yes | Yes |
| Create and change plans, contracts and cancellations | Yes | Yes | — | — |
| Transfer ownership | Yes | — | — | — |
| Aggregate licence utilization and opportunities | Yes | Yes | Yes | Yes |
| Employees, assignments, offboarding and usage evidence | Yes | Yes | — | — |
| Change seat terms or preview reductions | Yes | Yes | — | — |
| Directly assign or remove OWNER | — | — | — | — |

Unknown actions are denied. The same user can edit Harbour vendors and only read Southern Cross vendors because roles live on unique organization/user pairs. Removal deactivates that pair, so even a live session loses access. A new accepted invitation can reactivate it.

### Invitations, ownership and audit

Invitations require a provisioned active account. Email locates that account once. The immutable recipient UUID controls inbox visibility and acceptance. The invitation ID is a locator and carries no authority. A partial unique index prevents duplicate open invitations. After 48 hours a forgotten invitation no longer grants access. Replacement closes an expired row. Acceptance locks the tenant, rechecks the issuer's current authority, recipient, membership and expiry, then grants the role and marks acceptance atomically. Revocation and reuse fail closed. No email is sent. A future mail service should only notify recipients and rely on verified sign-in.

A partial unique index allows at most one OWNER. Deferred constraint triggers check ownership at commit for new organizations and membership changes. Writes take a PostgreSQL organization row lock before resolving privileges. A transfer first demotes the previous owner to ADMIN, flushes, then promotes an active member with an enabled account. Failure rolls back both changes. A competing transfer waits and then sees the updated permissions.

An audit event stores organization, actor, action, resource type and ID, event UUID and UTC-aware timestamp. Bootstrap records the designated owner as actor for the operator-assisted grant. Audit queries sort by timestamp and UUID descending. Changes and events commit together so a failed write cannot appear successful. This gives future finance reviewers a way to trace who changed a vendor or granted privileges. No credentials, payloads or personal details are copied into history. Database administrators can modify the table. It provides no cryptographic tamper evidence.

### Legacy ownership

Revision 04695250b351 preserves all original rows. Organizations without memberships are quarantined. Login cannot claim them. The regular seed only grants roles on new synthetic rows. The explicit --claim-demo option matches reserved synthetic UUID and slug pairs with zero memberships. Never use this option on customer data.

For an individually verified legacy organization, a trusted operator must verify the intended active local account and organization UUID independently, then run the following once with approved values.

```sh
docker compose exec api python -m app.operator "$ACCOUNT_EMAIL" --bootstrap "$ORGANIZATION_UUID"
```

The command locks the row and refuses any existing membership. Downgrading to the first revision discards identity and audit tables. Restrict downgrade tests to disposable databases.

### Limitations

No public deployment. Trusted operators can impersonate local users. Production requires an identity provider, TLS, throttling, recovery, account lifecycle controls, least-privilege database credentials and an audit retention policy. Account disablement blocks access but does not permanently revoke stored sessions on reactivation. Resolve ownership before disabling an owner. Tenant writes serialize on a single row. Measure contention before changing locking. Tests use real code exchange and bearer validation, overriding only database sessions. A separate concurrent test uses independent connections and commits.

## Financial schema

```mermaid
erDiagram
  organizations ||--o{ memberships : authorizes
  users ||--o{ memberships : holds
  users ||--o{ credentials : authenticates
  organizations ||--o{ invitations : sends
  organizations ||--o{ vendors : tracks
  organizations ||--o{ departments : contains
  organizations ||--o{ plans : catalogs
  vendors ||--o{ plans : offers
  plans ||--o{ subscriptions : originates
  organizations ||--o{ subscriptions : owns
  departments |o--o{ subscriptions : allocated
  organizations ||--o{ employees : employs
  departments |o--o{ employees : groups
  subscriptions ||--o{ assignments : provides
  employees ||--o{ assignments : receives
  assignments ||--o{ usage_observations : documents
  users |o--o{ assignments : administers
  users |o--o{ usage_observations : records
  organizations ||--o{ integration_connections : configures
  integration_connections ||--o{ sync_runs : tracks
  integration_connections ||--o{ external_accounts : scopes
  sync_runs ||--o{ external_accounts : last_observed
  external_accounts ||--o{ identity_mappings : links
  employees ||--o{ identity_mappings : confirms
  users ||--o{ sync_runs : requests
  users ||--o{ identity_mappings : records
  organizations ||--o{ audit_events : records
  users ||--o{ audit_events : acts
```

Revision 7f8f028843a6 adds plans and subscriptions plus nullable JSONB changes on audit_events. Composite keys require the plan's vendor and the contract's optional department to be in the same organization. A triple foreign key binds organization, vendor and plan. A plan name is unique within a tenant and vendor ignoring case. Every list query starts from a tenant predicate. Tenant-leading indexes cover plan lookup, vendor and department, anchor and name ordering. There is no cross-tenant warehouse or aggregate cache.

The finance permission is a deliberate product choice for OWNER and ADMIN. MEMBER retains directory vendor editing but cannot change financial terms. All active roles can inspect costs. Disabling an account or membership blocks subsequent requests. One event per write captures the actor and changed terms as before/after strings. Audit visibility remains restricted. A scheduled cancellation is recorded at request time. The state changes by calendar without a second synthetic event. Derived future renewals require no job or event table.

The migration adds no contracts to existing installations. Downgrading to 04695250b351 removes all contracts, plans and financial change detail, retaining base audit rows. Use only disposable databases for downgrade verification. See [financial rules](financial-model.md).

## Future scope

Keep employee identities independent of login accounts. Licence assignments, actual usage, invoice records, FX and realized savings require separate data sources and business rules.


## Licence inventory

Revision f0e74d66b857 follows 7f8f028843a6. The three new tables use tenant-scoped composite foreign keys. Subscription terms add nullable minimum_seats and reduction_policy with an UNKNOWN default. Upgrade creates no employees, assignments or evidence. Downgrade removes those tables and terms, leaving the shared btree_gist extension installed. See [licence management](licence-management.md) for write serialization, evidence rules, calculations and the integration boundary.

## External identity directory

Migration b9e27e92294b follows f0e74d66b857. New tables start empty. The downgrade discards connections, runs, accounts and identity mappings. Existing employees, audit events, contracts, assignments and usage observations survive. The [GitHub guide](github-integration.md) describes permission boundaries, transaction scope and the distinct synthetic and provider sources.
