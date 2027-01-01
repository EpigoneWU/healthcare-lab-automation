# Healthcare Lab Automation

[![Build and test](https://github.com/EpigoneWU/healthcare-lab-automation/actions/workflows/ci.yml/badge.svg)](https://github.com/EpigoneWU/healthcare-lab-automation/actions/workflows/ci.yml)

A lab sends the same file twice. Which results should count, and how can a reviewer explain a failed check? This project imports synthetic CSV and FHIR R4 observations, keeps invalid values available for review and records what each retry skipped.

**Python · FastAPI · SQLAlchemy · SQLite / PostgreSQL · React · TypeScript · Docker · GitHub Actions**

[Review tasks](docs/tasks.md) · [In-app notifications](docs/notifications.md) · [Quality monitor and Excel/PDF executive reports](docs/monitor.md) · [Local quality assistant](docs/assistant.md) · [Linked FHIR imports](docs/integrations.md) · [Reporting centre](docs/reports.md) · [Interactive registry insights](docs/insights.md) · [Cancer registry and annual KPIs](docs/registry.md) · [Patient profiles and history](docs/patients.md) · [Data quality and correction workflow](docs/reviews.md) · [Five-minute walkthrough](docs/walkthrough.md) · [System design and ER diagram](docs/design.md) · [Scheduled processing](docs/automation.md)

[Optional MFA and recovery](docs/security.md) · [Accounts and roles](docs/accounts.md) · [API reference](docs/api.md) · [FHIR mapping](docs/fhir.md) · [Deployment](docs/deployment.md) · [Sample CSV](data/synthetic_lab_results.csv) · [Sample Bundle](data/synthetic_observations.json)

> **Synthetic data only.** A passing result satisfies the demonstration rules. It carries no clinical interpretation.

![Dashboard showing validation status, issue types and synthetic results](docs/screenshots/desktop.png)

[Mobile preview](docs/screenshots/mobile.png) · [Full desktop preview](docs/screenshots/desktop.png)

## Explore the demo in one minute

Open the most recent successful [CI run](https://github.com/EpigoneWU/healthcare-lab-automation/actions/workflows/ci.yml), download the **healthcare-lab-demo** artifact while signed in to GitHub, unzip it and open **Healthcare-Lab-Demo.html** in a browser. The offline file requires no server or access token. The artifact also contains desktop and mobile screenshots.

Alternatively, run `npm ci && npm run dev` in `frontend/` and open [the local demo](http://localhost:5173/?demo=1). On a deployed dashboard use **View demo** or **Open read-only demo**.

1. Compare **50 valid** and **10 invalid** records. The pass rate is **83.33%**.
2. Choose **Review invalid records** and search for `LAB-0002` to see why a text value failed a numeric check.
3. Clear the search, choose **All Records**, then search for `fhir:` to see the two imported Observations.
4. Open **Activity**. The last upload skipped all 58 CSV rows because their source IDs already existed.

5. Choose **Insights** in the sidebar. Explore the separate fictional registry, switch to quarterly or annual trends and compare diagnosis years.

The lab demo uses a fixed snapshot from the actual Python import and validation code. It contains no workspace records or credentials. The workspace supports authenticated imports, exports and persistent storage.

## Architecture

The browser can display a fixed snapshot offline. In the workspace, the API, CLI and scheduled worker share the same record writer. [Explore the data model and transaction boundaries](docs/design.md).

```mermaid
flowchart LR
    subgraph Preview["Read-only demo · browser"]
        Sample["Synthetic snapshot"] --> Demo["React dashboard"]
    end
    subgraph Workspace["Workspace"]
        UI["React dashboard"] --> API["FastAPI · JWT and role checks"]
        API --> Import["CSV and FHIR R4 import"]
        CLI["Python CLI"] --> Import
        Worker["Scheduled worker"] --> Import
        Worker --> Alerts["Quality alerts and optional mail"]
        DB --> Backup["Daily snapshot"]
        Import --> Checks["Validation and duplicate checks"]
        Checks --> DB[("SQLite or PostgreSQL")]
        DB --> Results["Analytics, history and exports"]
        Results --> API
    end
    Checks -. "synthetic build only" .-> Sample
```

## Build and verify the preview

From the repository root after installing Python and frontend dependencies, run the following commands. The generator uses isolated in-memory SQLite and fixed fictional inputs.

```bash
python -m scripts.build_demo
(cd frontend && npm run build)
python scripts/package_demo.py frontend/dist/Healthcare-Lab-Demo.html
(cd frontend && node demo.test.mjs)  # requires Google Chrome
```

The browser checks cover the hosted and offline versions at desktop and mobile sizes. The test fails if the demo contacts an API endpoint or exposes an upload control.

## Background automation

The [worker guide](docs/automation.md) explains how to schedule CSV and FHIR imports, review quality alerts and failed jobs, verify database snapshots and configure optional email. The worker is off by default. In the workspace, select **Automation** in the activity menu to inspect scheduled jobs.

## Features
- Imports synthetic FHIR R4 Observations and Synthea Bundles, maps three LOINC codes and exports valid records. See the [FHIR guide and sample](docs/fhir.md).
- Imports a CSV of **entirely fictional** records into SQLite or PostgreSQL via the CLI or the React dashboard
- Validates required fields, demo test codes, units and numeric format
- Preserves invalid rows with explainable validation issues for auditability
- Avoids re-importing rows that share an existing `source_id`
- Provides CSV uploads, record filtering, summary metrics and charts by status, issue and test code
- Runs pytest, a sample import, frontend lint, a production build and a Docker Compose smoke test on GitHub Actions CI

**Important:** Quality rules are illustrative and not validated clinical reference ranges. `data_quality_pass_rate` means records passing the demo schema checks, not accuracy or clinical safety. Do not upload real patient information to this repository.

## Docker and cloud deployment

The [deployment guide](docs/deployment.md) covers Docker Compose, persistent PostgreSQL storage, readiness checks, backups and an optional paid Render Blueprint. The container serves the React dashboard and FastAPI on one port and requires an access token. Existing SQLite files stay outside the image.

## Run locally (Python 3.12+)
```bash
python3 -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
python -m app.cli data/synthetic_lab_results.csv
uvicorn app.main:app --reload
```
Open http://127.0.0.1:8000/docs for interactive API documentation.

```bash
curl http://127.0.0.1:8000/health
curl http://127.0.0.1:8000/api/summary
curl 'http://127.0.0.1:8000/api/records?status=invalid'
python -m pytest -q
```

Expected initial sample import: **8 imported**, **5 invalid**, **0 duplicates**. Re-importing the same CSV skips all 8 records. This count reflects only demonstration validation rules.

## Access and database setup

The [account guide](docs/accounts.md) covers the first administrator, JWT sessions, Argon2id passwords and Viewer, Analyst and Admin permissions. Named accounts disable shared-token access. No sample passwords are provided.

### Legacy access for workspaces without accounts

SQLite remains the local demo default. With no `LAB_ACCESS_TOKEN` set, the SQLite demo allows anonymous access. Keep it on loopback. Setting the token enables sign-in. PostgreSQL requires a shared token or account mode for API startup. Generate it once per session and keep it out of source control.

```bash
export LAB_ACCESS_TOKEN="$(python -c 'import secrets; print(secrets.token_hex(32))')"
# For PostgreSQL, set DATABASE_URL in your environment using a dedicated empty database.
# Example format: postgresql+psycopg://user:password@localhost:5432/lab
python -m app.db
uvicorn app.main:app --host 127.0.0.1
```

Enter the same token on the dashboard or use Swagger's Authorize button. For shell requests add `-H "Authorization: Bearer $LAB_ACCESS_TOKEN"` to curl. All data routes require authentication in protected mode. Health and API documentation remain public. The dashboard keeps the token in memory until sign-out or reload. Sign-out clears this browser session only. Rotate the environment value and restart the server to invalidate a shared token. Use HTTPS outside local testing ([Bearer token guidance](https://www.rfc-editor.org/rfc/rfc6750)).

### Optional SQLite transfer

Back up SQLite and pause imports first. Configure `DATABASE_URL` for a separate, empty PostgreSQL database and run from the repository root.

```bash
python -m app.migrate ./healthcare.db
```

The command opens the source read-only, applies Alembic migrations to the target, checks for existing application rows, and copies records, issues and activity in one data transaction. IDs and UTC timestamps are preserved. Verify the reported counts before switching the API. Unset `DATABASE_URL` to return to SQLite. No changes made after switching are synchronized back.

API and CLI startup also apply pending migrations. The baseline adopts existing Sprint 1 and 2 tables without deleting rows. Run migrations once before starting multiple workers. Restore a backup for rollback.

## Dashboard and API

With FastAPI running, open a second terminal using Node.js 22.18 or newer in the 22.x series.

```bash
cd frontend
npm ci
npm run dev
```

Open the URL printed by Vite. It proxies API requests to port 8000. Skip the initial CLI import to try the empty state with a fresh database. The summary returns zero counts and a null pass rate, shown as **—**. Upload a CSV or FHIR JSON file to populate the charts. Search and status filters apply across the entire database. The dashboard displays 25 rows per page. Summary cards and charts always cover all records.

```bash
curl -F 'file=@data/synthetic_lab_results.csv' http://127.0.0.1:8000/api/upload
curl http://127.0.0.1:8000/api/analytics
```

Upload a UTF-8 CSV up to 5 MiB with columns `source_id,patient_id,test_code,result,unit`. Invalid files return 400 and oversized files return 413. Invalid observations are stored with their validation issues.

Both import paths keep the first occurrence of each trimmed source ID. Missing IDs remain invalid. Their generated IDs use the trimmed fields and occurrence number within the file, so renaming a file or retrying an upload skips those records too. Identical missing-ID observations in separate files can therefore match. Existing IDs generated by older versions are unchanged and may import again once. The response counts newly stored rows in `imported`, the invalid subset in `invalid`, and ignored rows in `skipped_duplicates`.

## Data management

- `GET /api/records?search=LAB&status=invalid&offset=0&limit=25` searches source ID, patient ID and test code before pagination. Records are ordered by ID. The default limit remains 100.
- `GET /api/imports` lists CLI and API imports, including rejected files and duplicate-only retries. Each entry includes a UTC timestamp, filename, outcome and counts.
- `GET /api/audit` also includes generated CSV exports. Switch views below the records table. Activity is newest first and defaults to 25 rows.
- All three list endpoints return JSON arrays and an `X-Total-Count` response header. Offset starts at zero and limit accepts 1–500.
- **Export all invalid (CSV)** downloads `GET /api/records/invalid.csv` across all pages regardless of search or status. It includes issue codes and messages. Potential spreadsheet formulas are prefixed with an apostrophe.

Restart the API or run the CLI to create the activity table alongside existing records. Earlier operations cannot be reconstructed. Use synthetic filenames because filenames are logged. The log includes account names for new authenticated operations and preserves historical entries without inventing identities.

## Verification

Set `TEST_POSTGRES_URL` to a disposable PostgreSQL database using the psycopg driver for the migration integration test (otherwise skipped). CI supplies PostgreSQL 17. Run `python -m pytest -q` from the repository root. API tests use temporary SQLite databases. In `frontend/`, run `npm run lint` and `npm run build` after installation. GitHub Actions runs the backend, frontend and container jobs on pushes, pull requests and manual dispatch.

## Main tables
- `diagnostics` stores report metadata and ordered links to imported results.
- `reports` stores frozen aggregate snapshots and `report_schedules` stores optional recurrence settings.
- `cancer_cases` keeps synthetic registrations and ordered stage, treatment and follow-up events.
- `patient_profiles` stores optional synthetic details by exact patient ID.
- `reviews` stores versioned corrections, reasons, actors, timestamps and validation findings.
- `pair_decisions` retains versioned [side-by-side comparisons and decisions](docs/assistant.md#compare-possible-duplicates) by record pair. Back up the database before upgrading to migration 010.
- `account_security` stores optional account protections. `login_sessions` tracks revocable named sessions.
- `lab_users`: case-insensitive usernames, Argon2id hashes, roles, active status and session versions.
- `lab_records`: source ID, fictional patient ID, test code, raw result, unit, validity, timestamp.
- `activity`: import attempts and generated exports.
- `validation_issues`: relationship to record, issue code, explanation.

## Workspace navigation

Use the menu button to collapse the desktop sidebar or open the navigation drawer on phones and tablets. The top bar stays visible while scrolling. Submit a patient ID, source ID or test in the top search to open **Records** across all statuses. The bell opens personal alerts for analysts and administrators.

Each available page has a bookmarkable fragment such as `#quality` or `#tasks`. Browser Back and Forward work within the dashboard. Changing pages preserves in-memory drafts and filters. Reloading or signing out clears unsaved work. **Security** also contains password settings. The dark mode and desktop sidebar preferences are saved in this browser when storage is available.

## Roadmap
- **Phase 2**: Passkey support and additional account notification options.
- **Phase 3**: Scheduled reports and deployment monitoring.
- **Phase 4**: Additional LOINC mappings and source-specific version handling.

## Security / privacy boundary
- No real patient data; all IDs and observations are fictitious.
- Notifications cover import quality only. The application provides no clinical interpretation or medical recommendations.
- Use synthetic data only. Before hosting, review access policies, centralized rate limiting, backup retention and transport security.

## Reference
Synthea synthetic patient generator: https://github.com/synthetichealth/synthea
