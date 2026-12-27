# Synthetic patient directory

Back up the database before starting an updated API or worker. Migration 005 adds an empty profile table and an index on patient ID, import time and record ID. It leaves existing lab rows and account credentials intact.

## Walkthrough

Sign in as an analyst or administrator and choose **Patients**. Search by ID or alias and filter for patients with invalid records. Select a patient to see all linked records, including invalid results. Only administrators can save a fictional alias and optional birth year. Use synthetic details only.

To see a trend in an isolated workspace, import the following CSV.

```csv
source_id,patient_id,test_code,result,unit
VISIT-A,DEMO-12,GLUCOSE,75,mg/dL
VISIT-B,DEMO-12,GLUCOSE,82,mg/dL
VISIT-C,DEMO-12,HEMOGLOBIN,12,g/dL
VISIT-D,DEMO-12,GLUCOSE,pending,mg/dL
```

Search for DEMO-12. The timeline contains four records and the glucose series has two points. Changing the selector to haemoglobin shows a single-result message. The pending value stays out of the chart. In the [review workflow](reviews.md), a correction appears in the timeline only after approval.

## How to interpret the view

- The directory groups committed rows by exact, case-sensitive patient ID across CSV and FHIR. It assumes a shared ID namespace. Search ignores case. A matching label alone never joins records.
- Missing IDs are counted separately. Resolve them in the review queue. If a correction moves the last record away from an ID, the old profile remains stored and counts as detached. It will be visible again if the same ID returns. Profile details never move automatically.
- The timeline uses import time, with record ID breaking ties. FHIR effective dates and correction approval times are separate annotations. The chart uses import order, without implying elapsed clinical time or diagnostic significance.
- Chart series separate test codes and units. They use up to the latest 500 valid records per patient. The timeline pages through all results. No demographics are inferred.
- Viewer, shared-token and anonymous sessions cannot access patient endpoints. Existing record APIs retain their original permissions, including viewer access to synthetic record IDs. There is no per-patient access policy. The offline snapshot is unchanged.

## API

| Method and path | Inputs and behaviour |
| --- | --- |
| GET `/api/patients` | Optional literal `search` and `status` of all, valid or invalid. The latter means at least one invalid result. Returns patients, workspace-wide missing and detached counts and a filtered X-Total-Count header. |
| GET `/api/patients/history` | Required `patient_id`. Returns newest-first rows, total, chart points and a truncation flag. |
| PUT `/api/patients/profile` | Admin only. Send the exact ID, alias (up to 80 characters), birth year (1900 through current UTC year or null) and current version. Use version 0 for first save. |

Both reads accept limit (1–100, default 25) and offset (default 0). A profile save logs the actor and profile reference in the audit log. Unknown IDs return 404. Refresh before retrying a 409 version conflict.
