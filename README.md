# Healthcare Lab Automation & Data Quality Platform

![Stage](https://img.shields.io/badge/stage-Phase%201%20MVP-blue)

A portfolio project demonstrating ETL, validation, SQL persistence, REST APIs and CI for **synthetic** healthcare lab data. Not for medical use or clinical decision support.

## Features — Phase 1
- Imports a CSV of **entirely fictional** records into SQLite via a Python CLI
- Validates required fields, demo test codes, units and numeric format
- Preserves invalid rows with explainable validation issues for auditability
- Avoids re-importing rows that share an existing `source_id`
- Exposes read-only REST API, auto-generated Swagger docs and summary metrics
- Runs Pytest and a sample import on GitHub Actions CI

**Important:** Quality rules are illustrative and not validated clinical reference ranges. `data_quality_pass_rate` means records passing the demo schema checks, not accuracy or clinical safety. Do not upload real patient information to this repository.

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

## Architecture
```text
Synthetic CSV --> CLI importer --> Validation rules --> SQLite
                                         |               |
                                         +--> Issue table +--> FastAPI --> JSON API
GitHub Actions --> automated unit tests and example import
```

## Main tables
- `lab_records`: source ID, fictional patient ID, test code, raw result, unit, validity, timestamp.
- `validation_issues`: relationship to record, issue code, explanation.

## Roadmap
- **Phase 2**: POST upload endpoint (size caps, auth), import jobs, audit log, richer tests, scheduled execution, PostgreSQL and migrations.
- **Phase 3**: Interactive dashboard, breakdown by issue/test, paginated history, reporting exports.
- **Phase 4**: FHIR R4 Observation ingestion from synthetic Synthea datasets, mapping and data provenance.

## Security / privacy boundary
- No real patient data; all IDs and observations are fictitious.
- No clinical interpretation, medical recommendations or live alerting.
- Development-only configuration; add authentication, access controls, rate limits, file limits, backups, database migrations and security review before any actual deployment.

## Reference
Synthea synthetic patient generator: https://github.com/synthetichealth/synthea
