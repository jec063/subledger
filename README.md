# SubLedger

[![Backend CI](https://github.com/jec063/subledger/actions/workflows/backend.yml/badge.svg?branch=main)](https://github.com/jec063/subledger/actions/workflows/backend.yml)
[![Frontend CI](https://github.com/jec063/subledger/actions/workflows/frontend.yml/badge.svg?branch=main)](https://github.com/jec063/subledger/actions/workflows/frontend.yml)

**SubLedger tracks SaaS contracts, licences and renewals across organisations.** Finance teams can compare scheduled charges with ERPNext supplier invoices, trace payments to the general ledger and inspect overdue balances. All examples use synthetic data.

[Financial analysis notebook](erp/review.ipynb) · [ERPNext setup](erp/README.md) · [SQL transformations](erp/sql/report.sql) · [Power BI source](analytics/powerbi) · [Excel sample](analytics/sample-data/SubLedger_Finance_Data.xlsx)

![SubLedger dashboard showing recurring costs, renewal dates and vendor concentration](docs/screenshots/overview.png)

## How a duplicate charge disappeared from the total

Harbour Analytics expected **AUD 12,198.80** of software charges from January to June 2027. Net invoices came to **AUD 12,338.80**, an unfavourable variance of **AUD 140.00**. That difference alone would have missed a billing problem.

| Slack service period | Scheduled | Invoiced | Difference |
|---|---:|---:|---:|
| February | 399.80 | 799.60 | +399.80 |
| March | 399.80 | 0.00 | −399.80 |
| Both months, AUD | 799.60 | 799.60 | 0.00 |

Two February invoices offset a missing March bill. Accounts payable should confirm the service dates with the supplier before releasing payment. The remaining six-month variance comes from a separate AUD 95 add-on and an AUD 45 price increase.

![Monthly contracted and invoiced charges from the executed notebook](erp/images/trend.png)

The [Python REST reader](erp/connector.py) extracted 226 records from eight ERPNext document types. All 33 vouchers reconciled to 67 ledger entries. The [17 review flags](erp/sample-data/exceptions.csv) can overlap. At 30 June, [outstanding payables](erp/sample-data/balances.csv) were AUD 3,269.60, including [AUD 2,459.60 overdue](erp/sample-data/ageing.csv).

## Architecture

```mermaid
flowchart LR
  UI[React and TypeScript] --> API[FastAPI]
  API --> DB[(PostgreSQL)]
  DB --> S[Contract snapshot]
  S --> R[Scheduled charges]
  S -. Synthetic seed .-> E[ERPNext and MariaDB]
  E -->|Read-only REST| P[Python ETL]
  P --> W[(PostgreSQL staging)]
  R --> SQL[SQL reconciliation]
  W --> SQL
  SQL --> X[Excel and CSV]
  X --> N[Jupyter analysis]
  X --> B[Power BI model]
  S --> B
```

- **Application** · [Role-based access and audit history](docs/architecture.md), [licence allocation](docs/licence-management.md), [renewal rules](docs/financial-model.md) and [GitHub directory integration](docs/github-integration.md).
- **Finance** · [PostgreSQL staging](erp/sql/stage.sql) preserves source IDs and timestamps. Invoice, payment and ledger amounts are aggregated separately to avoid double counting. The [Excel pipeline](analytics/README.md) validates each workbook after export.
- **Business intelligence** · The [ERP extension](erp/README.md#power-bi) adds nine DAX measures to the existing project. Microsoft libraries parsed the model with 11 tables, 18 relationships and 54 measures. Native Power BI refresh, DAX execution and rendering remain unverified.
- **Continuous integration** · GitHub Actions runs PostgreSQL integration tests, API fixtures, linting, type checks, the frontend build, a Compose export and Playwright workflows. The [live ERP test](erp/tests/test_pipeline.py) runs separately against a seeded local site. No automatic deployment is configured.

<details>
<summary>View the licence inventory and optimisation example</summary>

![Harbour Analytics seat inventory](docs/screenshots/licences.png)

The sample has 57 assignments across 70 purchased seats. Contract minimums and other restrictions reduce AUD 163.29 of open monthly capacity to AUD 114.98 of estimated opportunity. [See the renewal scenario](docs/screenshots/optimization.png).

</details>

## Reproduce the analysis without an ERP installation

Open [the notebook](erp/review.ipynb) with a Python kernel containing pandas and Matplotlib. Run all cells from the erp directory. The default input is a [verified synthetic export](erp/sample-data). Set ERP_EXPORT to an absolute export directory to analyse a fresh run of the same scenario.

The [ERPNext lab](erp/README.md) uses one isolated Australian company, AUD, one service line per bill and one invoice per payment. The live exercise ran on Linux using release sources. The Mac Compose configuration was validated without running that stack. [Mac Power BI walkthrough](analytics/docs/mac.md)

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

Keep the demo on loopback. A database or Docker operator can issue sign-in codes. Use the [operations guide](docs/local-operations.md) for existing checkouts, API examples and test commands.

[MIT licence](LICENSE) · [Frontend guide](docs/frontend.md) · [Demo organisations](docs/demo-dashboard.md)
