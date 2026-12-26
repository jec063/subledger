# ERPNext purchasing and reconciliation

Harbour Analytics is a fictional Australian company. The January–June 2027 exercise uses submitted ERPNext transactions, AUD and the standard chart of accounts. The dates are simulated. No money moved.

**For finance managers.** The company expected $12,198.80 of charges and received $12,338.80 before GST. The $140 excess hides a double February bill and a missing March bill. Check both with the supplier before releasing payment. Of $3,269.60 outstanding at 30 June, $2,459.60 is overdue. Confirm the oldest balances, obtain approval for an unfamiliar $95 supplier and check the $45 Salesforce increase.

![Monthly charge comparison from the executed notebook](images/trend.png)

## Start an isolated Mac lab

The [support plan](https://github.com/frappe/erpnext/wiki/Supported-Versions) lists v15 and v16 with planned support through 2027 and 2029 respectively. At verification the release lines included ERPNext 15.129.5 / 16.64.1 and Frappe 15.132.1 / 16.68.0. This exercise targets v15 for Python 3.12 and its established document APIs. See [installation requirements](https://docs.frappe.io/framework/user/en/installation), [Frappe Docker](https://github.com/frappe/frappe_docker), [image architectures](https://hub.docker.com/r/frappe/erpnext/tags?name=v15.129.5) and [REST API](https://docs.frappe.io/framework/user/en/api/rest).

The verified Linux lab used the official ERPNext v15.129.5 and Frappe v15.132.1 source tags in a private Python 3.12 bench layout, Redis 8.0.2, MariaDB 11.8.9 and PostgreSQL 17.12. Frappe warned about MariaDB newer than 10.8. Docker's storage driver ran out of disk space even creating the PostgreSQL container. Native binaries, a loopback Gunicorn server and separate memory-backed databases allowed the live exercise to run. Their state is ephemeral.

The supplied API-only Compose adaptation uses the official ERPNext image, MariaDB 10.11 and Redis 7. Compose configuration was validated. Container startup and macOS execution remain unverified. The registry lists both arm64 and amd64 images for this ERPNext tag. Leave architecture selection automatic on Apple Silicon. If a dependency requires emulation, enable x86 emulation in the local runtime and set DOCKER_DEFAULT_PLATFORM=linux/amd64 before starting the stack. Check the actual bundled versions below. There is no Desk frontend, scheduler, public ingress or email worker.

Use a local Docker engine with Compose v2, for example Colima with Docker CLI and the Compose plugin, plus uv and Python 3.12. Reserve several GB of disk for images. Run from the extracted repository root. Use a fresh lab and free ports 18166 and 55436. Never connect this administrative seed to a shared site.

```bash
uv sync --project backend --locked
umask 077
mkdir -p erp/private
if [ ! -f erp/private/lab.env ]; then
  for k in ERP_ROOT ERP_ADMIN WAREHOUSE_PASSWORD; do
    printf '%s=%s\n' "$k" "$(openssl rand -hex 24)"
  done > erp/private/lab.env
fi
set -a
. erp/private/lab.env
set +a
lab() { docker compose -f erp/compose.yaml "$@"; }
lab config -q
lab up -d
lab logs --tail 20 init
lab exec -T backend bench version
curl -fsS http://localhost:18166/api/method/ping
```

Wait for pong and a successful init exit. Check the init logs before proceeding if setup fails. The database and site are persistent across restarts. Creating a site can take several minutes. Never display expanded Compose configuration or commit secrets.

Seed once. The site process runs Frappe's setup wizard and uses document insert, submit, mapped order invoices, debit notes and payment-entry helpers. It refuses an existing purchase ledger. If the wizard logs a missing Australian regional tax template on the standard chart, verify the company and manual GST posting below. The reference run used explicit tax lines, without relying on automatic regional rules.

```bash
lab --profile seed run --rm seed
export ERP_URL=http://localhost:18166
export ERP_TOKEN="$(lab exec -T backend cat sites/reader.token)"
export ERP_DSN="postgresql://postgres:${WAREHOUSE_PASSWORD}@127.0.0.1:55436/warehouse"
backend/.venv/bin/python -m erp.run --full erp/output/live
backend/.venv/bin/python -m erp.run erp/output/replay
diff erp/output/live/monthly.csv erp/output/replay/monthly.csv
cat erp/output/replay/summary.json
```

On a new shell repeat the environment loading, lab function and exports. Skip the seed and choose fresh output names. Protect the token file inside the sites volume. Provisioning checks read access and absence of create, write, submit, cancel and delete on the eight extracted DocTypes. The reader is restricted to this isolated single-company site. The warehouse user is a local administrative test identity. Use a separate least-privilege database identity outside the lab. Never share the staging database or use plaintext HTTP beyond loopback.

![Actual authenticated invoice list response from Chromium, limited to synthetic financial fields](images/api.png)

### Reproduce the tests and analysis

```bash
export ERP_TEST_DSN="$ERP_DSN"
backend/.venv/bin/python -m pytest -q erp/tests
ERP_LIVE=1 backend/.venv/bin/python -m pytest -q -s erp/tests
backend/.venv/bin/python -m erp.model erp/output/PowerBI
uv venv --python 3.12 erp/private/notebook
uv pip install --python erp/private/notebook/bin/python pandas matplotlib ipykernel nbconvert nbformat
export PATH="$PWD/erp/private/notebook/bin:$PATH"
export ERP_EXPORT="$PWD/erp/output/live"
jupyter nbconvert --execute --to notebook erp/review.ipynb --output-dir=erp/output --output=Review
jupyter nbconvert --to html --no-input erp/output/Review.ipynb
unset ERP_TOKEN ERP_DSN ERP_TEST_DSN
lab down
unset ERP_ROOT ERP_ADMIN WAREHOUSE_PASSWORD
```

Tests create and drop only randomly named disposable PostgreSQL databases and need CREATEDB privileges. Default CI uses HTTP fixtures and genuine PostgreSQL. Live mode reads the seeded site twice. The test deletes one GL row only inside a rolled-back transaction in the disposable warehouse. No ERP mutation occurs during extraction, reporting or testing. The notebook loads validated CSVs and reruns aggregations in SQLite using integer cents. Its assertions and interpretation target this fixed example.

## Data flow and access boundary

```mermaid
flowchart LR
  A[SubLedger synthetic snapshot] --> B[Expected renewals]
  B --> C[One-time Frappe seed]
  C --> D[ERPNext and MariaDB]
  D -->|GET only| E[Python reader]
  E --> F[PostgreSQL landing.document]
  B --> G[landing.schedule]
  F --> H[finance views]
  G --> H
  H --> I[Verified Excel and CSV]
  I --> J[Notebook]
  I --> K[Extended Power BI project]
```

One dedicated site, database and source URL per organisation. This release deliberately accepts only Harbour Analytics and AUD. Supplier and Item are global on a Frappe site. Company filters alone cannot isolate them on a shared site. The connector checks the authenticated identity and rejects foreign company or currency rows. It has no web endpoint or access to the application database. The scenario uses the published reference CSVs, not live tenant credentials.

GET /api/method/frappe.auth.get_logged_user checks identity. GET /api/resource/{DocType} reads ordered pages of 20 IDs. GET /api/resource/{DocType}/{name} retrieves documents with children. Each request has a 15-second HTTPX timeout per operation and at most four attempts on transport errors, throttling and selected server failures. No redirects or environment proxies. Logs contain only counts and type names.

PostgreSQL locks the binding for the run and upserts JSONB documents by organisation, type and name. The modified timestamp is local site time. Extraction time is a timezone-aware timestamp of the last changed version. The one-minute overlapping watermark rechecks ties. Invoices and ledger entries are rescanned because settlements can affect earlier postings. Full refresh replaces the current source snapshot and covers deletions. Missing references abort publication. Use a quiet site, then a full refresh after backdating, deletion or site restoration. REST pagination has no transaction-wide source snapshot. The raw store keeps current versions only and can include private ERP metadata. It is never included in public exports.

## Relationships and reporting grain

```mermaid
erDiagram
  BINDING ||--o{ DOCUMENT : org
  BINDING ||--o{ SCHEDULE : org
  SCHEDULE |o--o{ INVOICE : item_and_service_date
  INVOICE ||--o{ PAYMENT : reference_name
  INVOICE ||--o{ RETURN : return_against
  VOUCHER ||--o{ GL_ENTRY : type_and_number
```

The last four entities are logical projections of documents. Each voucher is either an invoice or a payment. See [landing tables](sql/stage.sql), [views](sql/report.sql), [reader](connector.py) and [export](run.py).

| Dataset | One row per | Financial definition |
|---|---|---|
| landing.schedule | Item and service date | Expected AUD charge from a unique SubLedger subscription. |
| invoices | Posted invoice or credit | Net expense excludes GST. Gross includes GST. Returns are negative. |
| payments | Submitted single-invoice payment | Cash paid on the payment date. |
| balances | Original invoice | Gross plus signed credits less allocations compared with ERP outstanding. |
| ageing | Currency and overdue bucket | Remaining gross liability at 30 June. Current includes amounts due that day. |
| monthly | Posting month and currency | Net posted minus scheduled. Running variance uses a window over months. Paid is a separate gross cash flow. |
| variance | Item, service date and currency | Full join of expected and aggregated observed dates. Includes missing and unexpected periods. |
| suppliers | Supplier and currency | Net expense divided by total net expense for concentration. |
| centers | Cost centre and currency | Signed net expense attributed to the invoice line owner. |
| controls | Voucher type and number | Net liability movement and expense or bank leg must match the document. Debits less credits must equal zero. |
| exceptions | Rule hit and source reference | Actual minus expected in AUD. Missing benchmarks stay blank. Flags overlap and must never be totalled. |

### Accounting policies and examples

- The Australian fiscal year runs July through June. Only January–June activity was seeded. ERP numbering can contain 2026. Use the posting date for analysis. Six nonzero contracted suppliers plus one extra supplier use non-stock service items. Quantity one represents the full contract charge. Recurring dates in the original 90 days extend three months for active monthly and quarterly plans. Zero-cost and cancelled future renewals are excluded.
- Each bill has one service line and a synthetic reference containing its service date. One order maps to one original invoice. The six-month lab assumes no prepayments, withholding, FX, multi-invoice payments or amortisation. A simulated bank can go negative without opening funding. This is an invoice and payables analysis, not an accrual P&L or cash forecast.
- Invoice postings debit software expense and any recoverable GST, then credit payables. Payment reverses the payable against Training Bank. A $30 Figma purchase return reduces a $330 bill to $300. A manually modelled 10% GST line applies only to Notion. Treat all other services as GST-free for this exercise. The $120 input tax is excluded from contractual variance. This simplified treatment is not tax advice.
- Compare net amounts exactly at cents. Match by item and service date, check supplier separately and allow up to seven days of posting lag. The two-day January Slack lag is accepted. A May posting references July and creates two service-date flags. The duplicate and missing bills cancel in aggregate. The duplicate uses a distinct reference for the same obligation. Unallocated is an explicit cost centre. A partial instalment is a review signal, not evidence of an error.
- At period end 12 original invoices were closed and seven remained open. Six were overdue. Three invoices more than 90 days overdue totalled $794.80. Salesforce accounted for 39.75% of net spend. The posted bank amount of $9,189.20 plus $3,269.60 payable equals $12,458.80 including GST.
- The accepted scope is a fixed closed lab. Do not append later transactions and interpret today's outstanding field as a historic balance. Reconstruct allocations by effective date for production as-of reporting. No automatic corrections are made.

![Supplier exposure and invoice ageing, calculated by the notebook](images/age.png)

```sql
select month, expected, actual, paid, variance, running_variance
from finance.monthly where currency='AUD' order by month;

select id, supplier, due, outstanding, age from finance.balances
where outstanding > 0 order by due;

select source, category, expected, actual, investigation
from finance.exceptions where category in ('Duplicate invoice','Contract price');

select result, count(*) from finance.controls group by result;
```

## Power BI

The [extension builder](model.py) copies the existing project and adds FactERP, [M](bi/FactERP.m) and [nine measures](bi/ERP.dax). Leave the published base project intact. Copy analytics/sample-data into the directory named by SourceFolder. Add erp/variance.csv under that directory from one successful export. Keep both CSVs and the base workbook. The extension always reads CSV even when the base uses Excel.

On Windows open the generated SubLedger.pbip, refresh and inspect the relationships. Add a page with DimCurrency.Currency set to AUD, cards for ERP contracted, ERP net invoiced, ERP variance and ERP payable, and a matrix of FactERP.ServiceMonth and FactERP.supplier. Use FactERP.center for cost ownership. The two active single-direction relationships share organisation and currency. The original vendor, subscription, department and 90-day calendar dimensions do not filter FactERP. Service month includes July's erroneous reference. Use monthly.csv for posting-month checks. The project has one contract snapshot. The snapshot slicer cannot time-travel through the ERP data. Verify all periods against the $140 net variance before filtering.

Microsoft Analysis Services 19.120.4 deserialized 11 tables, 18 relationships and 54 measures. The Microsoft parser accepted the new M script. Neither check executes DAX, refreshes Power Query or renders Power BI. No new native visual pages were built.

## Offline review

The [sample tables](sample-data) contain only financial fields from the synthetic ERPNext run. The notebook defaults to these files when run in this directory. They contain 20 invoice documents including one credit, 13 payment entries and 33 control results. The raw staging store stays private. To repeat the analysis from the repository root with uv, without a live site, use a temporary environment.

```bash
uv run --no-project --python 3.12 --with pandas --with matplotlib --with ipykernel --with nbconvert \
  jupyter nbconvert --execute --to html --no-input erp/review.ipynb --output-dir=erp/output
```

Build the extended model from the repository root with `python3 -m erp.model erp/output/PowerBI`. Use [variance.csv](sample-data/variance.csv) for the ERP input and the [finance snapshot](../analytics/sample-data) for the base project. Follow the [Windows checklist](windows.md) or [Mac browser exercise](mac.md).

SubLedger retains its [MIT licence](../LICENSE). [ERPNext](https://github.com/frappe/erpnext/blob/v15.129.5/license.txt) is distributed separately under GPLv3 and [Frappe Framework](https://github.com/frappe/frappe/blob/v15.132.1/LICENSE) under MIT. The Compose file references upstream images. No ERP application code, proprietary software or vendor credentials are included.
