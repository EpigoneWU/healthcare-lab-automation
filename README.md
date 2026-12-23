# Healthcare Lab Automation & Data Quality Platform

A portfolio project demonstrating ETL, validation, SQL persistence, REST APIs and CI for **synthetic** healthcare lab data. Not for medical use or clinical decision support.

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

SQLite remains the local demo default. With no `LAB_ACCESS_TOKEN` set, the SQLite demo allows anonymous access. Keep it on loopback. Setting the token enables sign-in. PostgreSQL requires a token for API startup. Generate it once per session and keep it out of source control.

```bash
export LAB_ACCESS_TOKEN="$(python -c 'import secrets; print(secrets.token_hex(32))')"
# For PostgreSQL, set DATABASE_URL in your environment using a dedicated empty database.
# Example format: postgresql+psycopg://user:password@localhost:5432/lab
python -m app.db
uvicorn app.main:app --host 127.0.0.1
```

Enter the same token on the dashboard or use Swagger's Authorize button. For shell requests add `-H "Authorization: Bearer $LAB_ACCESS_TOKEN"` to curl. All routes under `/api` require it in protected mode. Health and API documentation remain public. The dashboard keeps the token in memory until sign-out or reload. Sign-out clears this browser session only. Rotate the environment value and restart the server to invalidate a shared token. Use HTTPS outside local testing ([Bearer token guidance](https://www.rfc-editor.org/rfc/rfc6750)).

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

Restart the API or run the CLI to create the activity table alongside existing records. Earlier operations cannot be reconstructed. Use synthetic filenames because filenames are logged. The log records operations by channel, without authenticated identities or tamper protection.

## Verification

Set `TEST_POSTGRES_URL` to a disposable PostgreSQL database using the psycopg driver for the migration integration test (otherwise skipped). CI supplies PostgreSQL 17. Run `python -m pytest -q` from the repository root. API tests use temporary SQLite databases. In `frontend/`, run `npm run lint` and `npm run build` after installation. GitHub Actions runs both jobs on pushes, pull requests and manual dispatch.

## Main tables
- `lab_records`: source ID, fictional patient ID, test code, raw result, unit, validity, timestamp.
- `activity`: import attempts and generated exports.
- `validation_issues`: relationship to record, issue code, explanation.

## Roadmap
- **Phase 2**: Individual user accounts, import jobs and scheduled execution.
- **Phase 3**: Scheduled reports and deployment monitoring.
- **Phase 4**: Additional LOINC mappings and source-specific version handling.

## Security / privacy boundary
- No real patient data; all IDs and observations are fictitious.
- No clinical interpretation, medical recommendations or live alerting.
- Development-only configuration; add per-user access controls, rate limits, backups and security review before any actual deployment.

## Reference
Synthea synthetic patient generator: https://github.com/synthetichealth/synthea
