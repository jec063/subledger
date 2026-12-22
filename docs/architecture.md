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
| Transfer ownership | Yes | — | — | — |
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

## Proposed extensions only

Organizations, departments and vendors anchor the proposed financial and employee tables.

```mermaid
erDiagram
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
```

Keep login identities independent of employees so former staff and unregistered licence holders can be reconciled. Make membership unique per user and organization. Carry organization_id on tenant-owned rows and use composite foreign keys to matching unique (organization_id, id) pairs to prevent cross-tenant joins on writes. Keep historical plan prices and invoice currencies. Use exact NUMERIC values or integer minor units with currency-specific scales, never binary floats. Track dated assignments, employment status and renewal events. Store integration secret references separately from usage and append-only audit records.
