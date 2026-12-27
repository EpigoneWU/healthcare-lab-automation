# Synthetic cancer registry

Use fictional cases only. These 11 example categories, manually entered stage labels and local workflow measures are for software demonstrations. They do not implement a clinical staging system, an accreditation standard or a national registry specification.

## Walkthrough

Back up the database before the API or worker starts migration 006. It adds an empty case table. Sign in with a named analyst or administrator account. Viewers and legacy sessions have no registry access.

1. In an isolated workspace, import the [patient walkthrough CSV](patients.md#walkthrough). In **Cancer registry**, choose **Register a case**. Enter DEMO-12, Lung, 2023-01-15 and stage II.
2. Choose **Treatment started**, Surgery and 2023-01-20. Add the event, then add **Completed** on 2023-01-25.
3. Schedule a follow-up on 2023-01-25 with a due date of 2023-02-15. Record attendance on 2023-02-15. No intervals or clinical actions are suggested by the application.
4. Select diagnosis year 2023. If this is the only case, all three rates are 1/1. Expand the category table and download the annual CSV. The all-years register has separate ID and category filters.

## Counting rules

The report includes cases diagnosed in the selected calendar year. It reconstructs their state from event dates through 31 December, or today in UTC for the current year. Later events are excluded. A backdated entry can change a historical report.

| Measure | Numerator | Denominator |
| --- | --- | --- |
| Treatment completion | Completed courses | Started courses |
| Treatment retention | Active or completed courses | Started courses, including transfers and discontinuations |
| Follow-up attendance | Visits due and attended by cutoff | Scheduled visits due by cutoff |

Each case supports one course and multiple sequential visits. An open visit must be attended before another can be scheduled. Attendance may be early or late. A dash in the dashboard and an empty CSV percentage mean zero denominator. Totals use combined counts across categories. The CSV includes the cutoff, category counts, numerators, denominators and percentages without patient identifiers.

## Integrity and limits

A registration requires an existing exact patient ID. The same patient, category and diagnosis date cannot be registered twice. The case retains its ID if a lab correction moves the last linked record. The register then flags the missing link. Historical cases still count. Events are appended in date order with actor and recording time. There is no deletion, backfill before the last event, or automatic inference from lab values. Authorised users can append a new stage. Concurrent updates require a refresh.

## API

- GET `/api/registry` returns cases, permitted next actions and vocabulary lists. Query by patient substring, exact category, offset and limit (1–100).
- POST `/api/registry` accepts patient_id, category, diagnosed (YYYY-MM-DD) and stage.
- POST `/api/registry/{id}/events` requires version, day and action. Supply stage for Stage updated, treatment for Treatment started or due for Follow-up scheduled. Dates are ISO calendar dates. Other actions take no additional fields.
- GET `/api/registry/annual?year=2023` returns a JSON breakdown. Add `&download=true` for a CSV and export audit event.

A duplicate, stale version or unavailable transition returns 409. Unknown cases or patient IDs return 404. Invalid dates and field combinations return 422.
