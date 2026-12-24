# GitHub organization membership

SubLedger imports identities to help administrators investigate membership and employee records. It never edits GitHub accounts or infers purchases, activity, departure or savings from membership.

![Synthetic directory overview](screenshots/github.png)

## What has been verified

| Capability | Evidence |
|---|---|
| GitHub.com REST adapter | Implemented with HTTPX, PyJWT, cryptography and Pydantic. The only outbound POST exchanges an app JWT for a read-only installation token. |
| Protocol simulation | Tests sign short-lived app JWTs with temporary test keys. MockTransport verifies signatures, request paths, headers, scope, pagination and failures offline. |
| Synthetic directory | Playwright drives React, FastAPI and PostgreSQL using the fixed Demo adapter. No GitHub credentials are needed. |
| Live authentication and directory visibility | Pending an authorized test installation in 6B. No claim of successful live authentication or completeness. |
| Paid seats and usage | Outside this integration. GitHub Copilot Business or Enterprise is required for organization Copilot seat reports. |

## Try it locally

Follow the [quick start](../README.md#start-from-a-fresh-checkout) on a disposable project with the reference seed. Use owner@example.com for Harbour Analytics. Under Integrations, choose **Start demo**. Opening the page alone never configures anything. A fresh demo creates two complete synthetic snapshots with an intervening simulated outage. The second snapshot includes a rename, a new identity and an omitted identity. The changes are relative to the last complete snapshot. Review the 16 observed members, 11 mapped, five unmatched, one renamed mapping and one departed employee. The account list also retains an older unobserved account.

1. Choose **Manage integration → Review**. Inspect the previous login for sl-demo-avery and the employee status for sl-demo-casey.
2. In **Accounts**, map sl-demo-blair to Blair West only after checking ownership. Remove the link and inspect Activity. These actions affect SubLedger alone.
3. Choose **Overview → Simulate failure**. The previous directory remains available. Choose **Sync now** and inspect **Sync history** for 16 unchanged accounts and zero new removals. Verify connection checks reachability without importing.
4. A viewer or member cannot see the destination. Switching organizations creates a separate workspace. Counts can differ after editing seeded employees.

### Interview example

Suppose page one returns 100 members and page two times out. Comparing those 100 with yesterday's 160 could falsely suggest that 60 people disappeared. SubLedger validates every page and rechecks installation authority before it compares identities. A failed attempt records a safe category and leaves yesterday's 160 untouched. Even after a complete import, an omitted ID means only that the account was no longer observed. An administrator should check visibility and membership before acting.

## Design and data

The API in backend/app/api/integrations.py applies central membership policies. Under backend/app/integrations, base.py defines an identity and a complete directory. github.py handles authentication, HTTP and schema validation. demo.py returns a deterministic fictional directory. service.py owns synchronization and persistence. review.py queries the directory and derives findings. A future provider can implement the small fetch interface. Future paid evidence needs separate product entitlements, observation coverage, source identifiers and approval.

[Relationship diagram](architecture.md#financial-schema) · [Migration](../backend/alembic/versions/b9e27e92294b_integration_directories.py)

| Table | Contract |
|---|---|
| integration_connections | One row per tenant, provider and source. Numeric installation and organization IDs are stored as strings. The installation is unique across live connections. Names are mutable. |
| sync_runs | Operation, actor, timestamps, result, committed snapshot counts and sanitized category. A partial unique index permits one running operation per connection. |
| external_accounts | Unique by connection and stable GitHub user ID. First creation, latest login, type, last observed time and run, presence and last transition. Composite keys tie the last observation to the correct connection. |
| identity_mappings | Tenant-scoped account and employee references, login at confirmation, actor, source, confirmation time, optional removal time and actor. One current link per account. |

SYNTHETIC labels the demo connection and initial fictional mappings. The bootstrap uses only known synthetic employee UUIDs. GITHUB_MEMBERSHIP labels the separately bound provider connection. MANUAL identifies administrator confirmations, including those on demo accounts. Always interpret a link alongside its connection source. The UI offers employee search without automatic matches. The request must include the observed login, and a concurrent rename or existing active link prevents confirmation. The employee and account must be in the same tenant. A removed link remains historical. No email, profile enrichment, repository access, activity streams or employee creation is needed.

A mapped departed employee, unobserved mapped account, changed login, returned account or unmatched observed member can prompt review. Each identity contributes one primary finding. A changed login is compared with the confirmed name even across unchanged syncs. Stale data over 24 hours old and connection failures add separate connection findings. Dates use actual synchronization time independent of the financial demo date. The metric counts observed members. Directory history also contains unobserved rows. Review against the source before acting.

## Authentication and synchronization

The server allows one configured live tenant per process. The owner selects a source. Browser requests cannot supply the installation, target organization, token, private key or response payload. Configuration records an unverified binding. Every verify or sync checks the tenant against server configuration again. The live adapter performs the following operations against https://api.github.com with X-GitHub-Api-Version 2026-03-10 and application/vnd.github+json.

1. Read the external PEM and sign an RS256 JWT with the numeric app ID as issuer, a 60-second clock allowance and eight minutes to expiry.
2. GET /app/installations/{installation_id}. Check installation, app, organization target and account IDs, target type, suspension and Members read. Reject extra scopes except implicit read-only metadata.
3. POST /app/installations/{installation_id}/access_tokens with only members read. Validate returned permissions and expiry. Use the opaque installation token only in memory for this operation. GitHub normally expires it after one hour.
4. GET /orgs/{login}/members with 100 results per page. Verify reads the first page only. Sync validates stable positive IDs and login/type, rejects duplicate IDs, checks next and last links, and reconstructs sequential requests against the fixed API host. Redirects are disabled. An ambiguous full terminal page is probed. No arbitrary link is fetched.
5. Recheck the installation including permissions and organization login before publishing. A rename during pagination requires a retry. The next complete run can update the organization name.

A membership endpoint may expose only public data without adequate authority. There is no anonymous fallback. The provider does not offer snapshot isolation across pages. The client detects inconsistent links, duplicates, malformed pages and authorization loss, but cannot establish completeness if the provider silently omits valid records. Validate private-member visibility in 6B. Treat missing as an observation, never as a definitive removal.

### Transactions and recovery

1. Lock the SubLedger organization, check active membership and authority, record a running job and audit request, then commit. Competing requests receive 409. Network I/O holds no organization lock.
2. Fetch a complete directory in memory. The client limits syncs to 200 pages, ten-second HTTP phase timeouts and a 90-second request-start budget. Transient GET failures retry twice after 0.5 and 1 second. The token exchange is single-attempt. Rate limits and Retry-After pause the connection until a conservative retry time respecting reset headers. A blocked request receives 429.
3. Reacquire the organization lock, recheck the running ID, active user and role, and reconcile by stable ID inside a savepoint. Update seen records, mark newly missing rows unobserved, then commit results and audit together. Repeated input updates last-seen metadata without creating duplicate records or new changes. Failure counts reflect accepted data only. A storage error rolls back the savepoint. Total database loss can leave a running row until recovery.
4. Suspensions, removal, permission loss, expired tokens, timeouts, invalid pages and provider errors preserve the last successful snapshot. Errors are categories only. Never log headers, keys, provider bodies or debug traces from credentials. A process crash leaves a five-minute lease. After expiry the summary reports attention. The next operation marks the abandoned run failed. A late writer cannot publish over its replacement.

A successful verification confirms access at that time. Only a full successful sync refreshes the directory timestamp. Run history stores aggregate counts and latest account state, without a full historical copy of each directory. Disconnect stops local operations and retains historical data. Reconnect requires the same organization. It never installs, uninstalls or revokes anything on GitHub.

## API and permissions

Use the existing bearer session and prefix /api/v1/organizations/{organization_id}/integrations. Swagger is available at /docs on the local API. Owner and admin can use every operation below except owner-only configuration and disconnection. Member and viewer have no integration access. Missing or foreign resources return 404, absent authentication returns 401 and insufficient roles return 403.

| Method and relative path | Result |
|---|---|
| GET collection or GET /{key} | Source, connection status, last sync, counts, staleness, error and retry time |
| POST /github | Owner only. Supply {"source":"SYNTHETIC"} or {"source":"GITHUB_MEMBERSHIP"}. Creates or reconnects. |
| POST /{key}/verify or /{key}/sync | Returns a run. Inspect status SUCCEEDED or FAILED even on HTTP 200. The optional simulate_failure=true flag is restricted to demo syncs. |
| GET /{key}/sync-runs | Newest operations first with a stable ID tie-breaker |
| GET /{key}/accounts | Search login or employee via search. Use focus=all, matched, unmatched, missing, changed or review for reconciliation. Sorted by login and ID. |
| POST /{key}/mappings | Supply account_id, expected_login and employee_id. Returns a mapping ID. |
| DELETE /{key}/mappings/{id} | Record revocation and retain history |
| POST /{key}/disconnect | Owner only. Stop local synchronization. |

Lists of accounts and runs take limit from 1 through 100 and offset from zero. The connections list is bounded by the two supported sources. Audit records include actor, action, time and internal resource ID. Limit log access because directory search terms can appear in HTTP request URLs. Establish a retention and deletion policy before handling business data. Use the local operator model only in trusted development.

## Prompt 6B owner checklist

Proceed only after explicit authorization. No paid plan is required for this check.

1. From [organization settings](https://github.com/settings/organizations) choose **New organization → Free**. Create a dedicated test organization and use only consenting test members. Keep the organization free of customer data and private projects.
2. Under **Your organizations → test organization → Settings → Developer settings → GitHub Apps → New GitHub App**, register an organization-owned app named SubLedger Directory Lab plus a unique suffix. Use https://github.com/jec063/subledger as the homepage. Select **Only on this account**. Leave callback and setup URLs blank, OAuth user authorization and device flow off, webhook Active unchecked and events unselected.
3. Grant only **Organization permissions → Members → Read-only**. Leave repository and account permissions, Contents, Administration, email, Copilot and all writes disabled. GitHub may include mandatory read-only Metadata. Stop if any additional scope is required.
4. Under the registration record the numeric App ID. Choose **Edit → Install App → Install** next to the dedicated organization only. With no repository permissions the repository selector should be absent. Review the permissions before installation. Record the installation number from the installed app Configure URL. Retrieve the numeric organization id from the public https://api.github.com/orgs/ORG_LOGIN response after substituting the approved login. Use id, not node_id. Record the destination SubLedger UUID from the authenticated organizations API. Prefer an isolated workspace with no synthetic staff for live checks.
5. Under **Edit → Credentials → Key pairs → New key**, download the PEM directly to secure local storage outside the repository and build contexts. Keep the parent private. On Linux grant read access only to its owner and the API service identity (container UID 10001, accounting for user namespace mappings). Never paste a private key or token into chat, .env, shell arguments or a screenshot.
6. Copy only the identifier variables and absolute host file path listed in [.env.example](../.env.example) to the ignored local .env. Set SL_GITHUB_TENANT, SL_GITHUB_ORG_ID, SL_GITHUB_APP_ID, SL_GITHUB_INSTALLATION_ID and SL_GITHUB_KEY_PATH. The optional override binds that single file read-only and sets SL_GITHUB_KEY_FILE inside the API. Keep the default workflow for demo use.

```bash
docker compose -f compose.yaml -f compose.github.yaml config --quiet
docker compose -f compose.yaml -f compose.github.yaml up --build --wait
docker compose -f compose.yaml -f compose.github.yaml exec -T api test -r /run/secrets/github-app.pem
```

7. As the authorized workspace owner choose **Integrations → Configure GitHub App → Verify connection → Sync now**. Confirm the organization, compare authorized public and concealed members against the owner's roster, and repeat to check unchanged counts. Stop on visibility discrepancies. Confirm no financial or employment records changed. Keep identifiable data out of public evidence.
8. To stop locally choose **Disconnect**, remove the optional settings and recreate the API using only compose.yaml. To block external access go to **Your organizations → Settings → Third-party Access → GitHub Apps → Configure → Suspend or Uninstall**. Delete unused key pairs under the app registration and dispose of local copies securely. Local history remains until separately removed by an authorized retention process.

## Official GitHub references

- [GitHub Apps overview](https://docs.github.com/en/apps/overview)
- [Registering a GitHub App](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/registering-a-github-app)
- [Authenticating as a GitHub App installation](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/authenticating-as-a-github-app-installation)
- [Generating an installation access token for a GitHub App](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app)
- [Obtaining a JSON Web Token (JWT) for a GitHub App](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-a-json-web-token-jwt-for-a-github-app)
- [REST API endpoints for organization members](https://docs.github.com/en/rest/orgs/members)
- [REST API endpoints for GitHub Apps](https://docs.github.com/en/rest/apps/apps)
- [Using pagination in the REST API](https://docs.github.com/en/rest/using-the-rest-api/using-pagination-in-the-rest-api)
- [API Versions](https://docs.github.com/en/rest/about-the-rest-api/api-versions)
- [Rate limits for the REST API](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api)
- [Troubleshooting the REST API](https://docs.github.com/en/rest/using-the-rest-api/troubleshooting-the-rest-api)
- [Reviewing and modifying installed GitHub Apps](https://docs.github.com/en/apps/using-github-apps/reviewing-and-modifying-installed-github-apps)
- [REST API endpoints for Copilot user management](https://docs.github.com/en/rest/copilot/copilot-user-management)
- [Creating a new organization from scratch](https://docs.github.com/en/organizations/collaborating-with-groups-in-organizations/creating-a-new-organization-from-scratch)
- [GitHub's plans](https://docs.github.com/en/get-started/learning-about-github/githubs-plans)
- [Installing your own GitHub App](https://docs.github.com/en/apps/using-github-apps/installing-your-own-github-app)
- [Managing private keys for GitHub Apps](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/managing-private-keys-for-github-apps)

GitHub documents organization Copilot seat listing as a preview for paid Business or Enterprise plans with GitHub Copilot Business read or Administration read. Neither permission is requested. IDE telemetry can limit activity fields even with those grants. Public commits, organization membership and repository visibility cannot replace product-level evidence.
