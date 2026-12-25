# SubLedger finance analytics

[Mac walkthrough](docs/mac.md) · [KPIs](docs/kpis.md) · [Data dictionary](sample-data/csv/Dictionary.csv) · [Power BI project](powerbi/README.md) · [Interview guide](docs/interview.md)

Use the [synthetic full workbook](sample-data/SubLedger_Finance_Data.xlsx) to explore the dimensional model, the [single-currency workbook](sample-data/SubLedger_Quick.xlsx) for a first browser report, or the [controls workbook](sample-data/SubLedger_Reconciliation.xlsx) to follow a discrepancy. Download raw files from GitHub before opening them. No employee contacts, integration identities, secret keys or sessions are included.

## Reproduce a run

From the repository root with Docker Compose v2, use the existing .env. On a fresh clone only, initialize a random local database password as shown below. Use a clean project name and free local ports for the exact reference example. Keep existing data volumes intact.

```bash
test -f .env || printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 24)" > .env
export COMPOSE_PROJECT_NAME=subledgerfinance
docker compose up --build --wait
docker compose exec -T api python -m app.seed --reference-date 2027-01-01
docker compose exec -T api python -m app.operator owner@example.com | \
  bash analytics/run.sh harbour-analytics 2027-01-01 AUD jan01
cat analytics/output/jan01/summary.json
docker compose down
```

Use this example identity only with the local synthetic seed. Only a trusted identity operator may issue a code. The helper exchanges the short-lived login code with the API on the private Compose network. Normal authentication writes happen in the API. The separate reporting transaction is read-only. An existing authorized session can instead supply its bearer on stdin to the Python command below. Never put credentials in a command argument, workbook or repository. With a private DATABASE_URL already configured and the session delivered by a secure pipe, run from backend.

```bash
PYTHONPATH=.. uv run --locked python -m analytics.export \
  --organization harbour-analytics --reference-date 2027-01-01 \
  --quick-currency AUD --output ../analytics/output/jan02
```

Choose a new run name each time. Quick currency selects the flattened file only. A missing currency, invalid session, wrong tenant or existing destination fails. The input organization slug resolves through active membership. Finance, licence and audit permissions together require an owner or admin. The PostgreSQL transaction uses REPEATABLE READ and READ ONLY. Use a minimally privileged database identity in an authorized environment. As in the development application, a host operator with database credentials is trusted. A file downloaded after authorization has no live row-level security. Restrict access to its directory and do not combine tenants.

## Flow and controls

1. [Contracts SQL](sql/contracts.sql) pre-aggregates current and future assignments before joining contract metadata. [Counts](sql/controls.sql) and [UTC audit categories](sql/operations.sql) are tenant-bound. The employee count excludes staff outside their employment interval. No personal records leave the database as report rows.
2. The extractor reuses SubLedger state, price, eligibility and calendar helpers. It advances original billing anniversaries in Python. The operational summary uses a separate set-based PostgreSQL occurrence query. The operational 30-day evidence classifier supplies the usage buckets. The reporting SQL independently counts held seats and bookings. The controls share application policy definitions, so they cannot detect a policy error common to both calculations.
3. Validate keys, date scope, required fields, amounts, references, balances and unsafe text. Reopen typed CSVs and aggregate by currency, supplier and owner. Compare against the operational summary and licence report plus direct SQL counts. An authenticated integration test compares extracted rows with the HTTP summary route.
4. Refresh data rows in the three preformatted structured Excel templates. Reopen every workbook with openpyxl and compare every row and typed cell. Outputs are static import values. Refresh by running the pipeline, without modifying the templates. The exporter rejects numbers beyond Excel's 15 significant digits.
5. Publish the folder by rename only after checks pass. A monetary mismatch writes a sibling -failed.csv diagnostic instead. Structural errors abort before publication. Inspect the offending key in the source and rerun into a fresh directory. A changed refresh timestamp and run metadata are expected between executions.
6. The [exception log](sample-data/csv/ExceptionDemo.csv) is generated from separate in-memory copies. It tests duplicate keys, missing owners and suppliers, wrong price, quantity, currency and renewal charge, a consistently repriced contract, and a valid-looking reassignment to Unallocated. The last two require financial tie-outs. None changes the database.

### Model and grain

All relationships filter from a unique dimension to many fact rows. Filter the two activity facts through shared dimensions. Never join renewal lines directly to spend amounts. One folder contains exactly one tenant and reporting date. Refresh replaces a snapshot. Historical stacking would require a versioned subscription dimension and new keys.

```mermaid
erDiagram
  DimOrganization ||--o{ FactContract : OrganizationKey
  DimOrganization ||--o{ FactRenewal : OrganizationKey
  DimOrganization ||--o{ FactControl : OrganizationKey
  DimSnapshot ||--o{ FactContract : SnapshotDate
  DimSnapshot ||--o{ FactRenewal : SnapshotDate
  DimSnapshot ||--o{ FactControl : SnapshotDate
  DimCurrency ||--o{ FactContract : Currency
  DimCurrency ||--o{ FactRenewal : Currency
  DimCurrency ||--o{ FactControl : Currency
  DimSubscription ||--o{ FactContract : SubscriptionKey
  DimSubscription ||--o{ FactRenewal : SubscriptionKey
  DimVendor ||--o{ FactContract : VendorKey
  DimVendor ||--o{ FactRenewal : VendorKey
  DimDepartment ||--o{ FactContract : DepartmentKey
  DimDepartment ||--o{ FactRenewal : DepartmentKey
  DimDate ||--o{ FactRenewal : DueDate
```

| Table | Unique grain | Purpose |
|---|---|---|
| FactContract | SnapshotDate and SubscriptionKey | One contract including inactive states. Seat and opportunity facts share this grain. |
| FactRenewal | SubscriptionKey and DueDate within this snapshot | One projected occurrence, including repeated billing within the horizon |
| FactControl | Currency, Metric and Scope in this snapshot | One source comparison. Scope is Portfolio or a vendor or department key. Never sum heterogeneous metrics. |
| DimOrganization, DimSnapshot, DimCurrency | OrganizationKey, SnapshotDate and Currency respectively | One organization with employee count, one reference day with refresh time and one row per contract currency |
| DimVendor, DimDepartment, DimSubscription | VendorKey, DepartmentKey and SubscriptionKey respectively | Supplier, contract owner and contract with plan attributes. Null department becomes UNALLOCATED. |
| DimDate | DueDate | 90 consecutive days with month start and offset |
| AuditSummary | EventDate and Action | Separate aggregate, previous 30 calendar days including reference day. A fresh seed has no qualifying events. |
| Browser | SubscriptionKey within one currency | Simplified contract view. Do not append to the facts. |

The last two tables, Dictionary and ExceptionDemo stay outside the semantic model. Use text for keys, date for calendar fields, whole numbers for counts and fixed decimals for amounts. [Field-level rules](sample-data/csv/Dictionary.csv) cover units, origins, transformations and nullability. The model-only CapacityBand groups inventory into fully assigned, outside inventory, eligible or restricted capacity.

## Verification

From backend with a disposable PostgreSQL administration database configured, run `uv run --locked pytest -q tests/test_analytics.py`. A test role needs CREATEDB to provision temporary databases. CI also runs the normal suites and a full Compose export. See [Power BI verification boundaries](powerbi/README.md). Only the reference seed in sample-data is intended for publication. Output directories are ignored.
