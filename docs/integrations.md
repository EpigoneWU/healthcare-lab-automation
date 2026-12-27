# Linked FHIR imports

This workspace handles a small synthetic R4 collection subset. It connects to a built-in example endpoint on the same origin. It does not fetch external references, contact a hospital or implement a general FHIR server. Back up the database before migration 008 adds the diagnostics table.

## Try the workflow

1. Sign in with a named analyst or administrator account and choose **Integrations**. The status check reads the local API and diagnostics table every 60 seconds while the dashboard is mounted. Choose **Check connection** to retry immediately.
2. Choose **Load API example** to stage a fictional patient, two observations and one panel. Loading the example leaves workspace data unchanged.
3. Leave **Link by ID only** selected or, as an administrator, choose **Create missing profiles with birth year**. Choose **Import selected files** only when you want to save the example.
4. Expand **Synthetic panel** to see both current results. Repeating the import skips matching observations and reuses the report. A changed result under an existing ID is rejected.
5. To test batch handling, select several JSON files. Each is processed in its own transaction. A malformed file rolls back without cancelling the next file. Authentication and infrastructure errors can interrupt the batch. Review **Import attempts** before retrying.

## Mapping and constraints

Use UTF-8 JSON, at most 5 MiB and 1–500 entries per collection. Include Patient and Observation resources in the same file. Entries may appear in any order. No other resource types are accepted apart from optional DiagnosticReport. IDs are case-sensitive and share one source namespace across uploads.

| Resource | Mapping |
| --- | --- |
| Patient | id links to lab records. Each patient must have a result. The admin option extracts the year from a supplied birthDate for new profiles only. Existing details stay unchanged. Names and contact details are ignored. |
| Observation | id becomes a source ID prefixed with fhir:. subject.reference must be Patient/id. The [existing mapping](fhir.md) handles LOINC, numeric valueQuantity, unit and optional effectiveDateTime. Unknown codes fail the linked file. Field-level validation failures remain available in the review queue. |
| DiagnosticReport | id, supported status, code.text up to 160 characters and subject.reference are required. Each result.reference must be Observation/id in this file for the same patient. Repeated references are rejected. |

The diagnostic view resolves current values in the original report order. It hides results whose patient link has changed. The reporting centre still produces aggregate management reports. The original Observation uploader, worker and FHIR export retain their previous behaviour. Use the original uploader for Synthea files and CSV round trips.

## API

- GET `/api/integration/status` checks database access and returns the supported code map.
- GET `/api/integration/example` returns the synthetic collection without writing it.
- POST `/api/integration/import?mapping=id` accepts a multipart file field named file. The profile mapping requires an administrator. Size errors return 413. Structural conflicts return 422 and include the one-based entry position where available.
- GET `/api/integration/batches` and GET `/api/integration/reports` support limit (1–100), offset and X-Total-Count. The first lists per-file attempts and the second resolves panel results.

Use synthetic file names and contents only. File names, error descriptions, timestamps and actors appear in the activity history.
