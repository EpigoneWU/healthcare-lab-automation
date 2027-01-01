# Lab API quick reference

[Security API](security.md#api) · [Linked import API](integrations.md#api) · [Report API](reports.md#api) · [Registry insights](insights.md) · [Registry API](registry.md#api) · [Patient API](patients.md#api) · [Quality metrics, review history and correction API](reviews.md#api)

Open [Swagger UI](http://127.0.0.1:8000/docs) on a running local server or fetch [the OpenAPI schema](http://127.0.0.1:8000/openapi.json). Use synthetic data and filenames only.

| Method | Path | Response |
| --- | --- | --- |
| GET | `/health` · `/ready` | Process status and database readiness respectively |
| GET | `/api/auth/mode` | Public flag indicating whether to show the username form |
| POST | `/api/auth/login` | JSON username, password and optional code, returns a 30-minute bearer token |
| POST | `/api/auth/logout` | Revoke all sessions of the current named account |
| POST | `/api/auth/password` | Current and new passwords using `current_password` and `new_password` |
| GET / POST | `/api/users` | Admin list or create with username, password and role |
| PATCH | `/api/users/{id}` | Admin update of role, active flag or password |
| GET | `/api/session` | Whether the current request is authenticated |
| GET | `/api/summary` | Counts and validation pass percentage, null for an empty database |
| GET | `/api/analytics` | Status, issue and test distributions |
| GET | `/api/records` | Records with nested validation issues |
| POST | `/api/upload` | CSV import counts |
| POST | `/api/fhir/import` | R4 import counts including unsupported resources |
| GET | `/api/records/invalid.csv` | Invalid rows with validation messages |
| GET | `/api/fhir/export` | Valid observations in an R4 collection Bundle |
| GET | `/api/jobs` | Scheduled imports, quality alerts, backups and mail outcomes, newest first |
| GET | `/api/imports` · `/api/audit` | Import history and activity including exports respectively |

See [workspace accounts](accounts.md) for role requirements. Send the issued access token as a Bearer credential. Never send the signing key. A denied role returns 403, a conflicting username or protected self-edit returns 409 and a throttled login returns 429.

## Trace an import

Set the access token in your environment for a protected workspace. Omit the authorization header in anonymous local mode. From the repository root, upload the same sample twice and inspect the results.

```bash
base=http://127.0.0.1:8000
for attempt in 1 2; do
  curl -fsS -H "Authorization: Bearer $LAB_ACCESS_TOKEN" \
    -F file=@data/synthetic_lab_results.csv "$base/api/upload"
done
curl -fsS -i -H "Authorization: Bearer $LAB_ACCESS_TOKEN" \
  "$base/api/records?status=invalid&search=GLUCOSE&limit=5&offset=0"
curl -fsS -H "Authorization: Bearer $LAB_ACCESS_TOKEN" "$base/api/imports?limit=2"
```

On a fresh database the first import stores eight rows, including five invalid rows. The retry skips eight duplicates. List responses use the `X-Total-Count` header for matching rows before pagination. Use a positive limit up to 500 and a nonnegative offset.

Uploads use the multipart field `file` with a 5 MiB file limit. HTTP 400 indicates invalid input, 401 a missing or incorrect token, 413 an oversized file and 422 invalid request parameters. HTTP 503 on readiness indicates a database failure. Check the [FHIR mapping guide](fhir.md) for the supported subset.

The read-only demo renders a bundled snapshot. It sends no API requests and cannot upload or export live data. Its sample activity times are fixed for reproducibility.

## Local quality assistant

Named analysts and admins can use these [local rules](assistant.md).

- `GET /api/assistant?intent=summary&offset=0` returns counts across all committed records, skipped import duplicates and up to ten matching rows ordered by ID. This read does not create an activity.
- `POST /api/assistant/query` accepts only `{"intent":"missing"}` with one of `summary`, `missing`, `duplicates`, `results`, `units` or `codes`. Returns the first page and logs the selected topic.
- `POST /api/assistant/{record_id}/review` accepts `{"confirmed":true,"reason":"Check source mapping"}`. The reason must contain 1–500 characters after trimming. Only pending invalid records are eligible. A stale or ineligible request returns 409.

### Pair decisions

Named analysts and admins can compare and classify exact matches.

- `GET /api/assistant/{record_id}/matches?offset=0` returns one peer ordered by record ID, the total peer count, both rows and the latest ten decisions for the pair. Missing or unavailable matches return 404.
- `POST /api/assistant/{record_id}/matches/{peer_id}` accepts `{"version":0,"statuses":["valid","valid"],"verdict":"uncertain","reason":"Verify the original orders","confirmed":true}`. Supply the two validation statuses in URL order and the latest decision version (zero initially). Verdicts are `duplicate`, `repeat` and `uncertain`. The trimmed reason must contain 1–500 characters. Stale versions, changed statuses or mismatched pairs return 409. The decision and audit event commit together.

## Quality monitoring

`GET /api/quality/monitor?period=month` is a read-only aggregate for named analysts and administrators. Choose `month` (default) or `day`. The response contains `totals`, descending UTC `cohorts` with total, pending, active and approved counts, and `pairs` with current pair totals by latest decision. An empty workspace returns zero counts and an empty cohort list. See [metric definitions](monitor.md).

Optional `start` and `end` must be supplied together as inclusive UTC import dates in YYYY-MM-DD order. Both members of a matching pair must be in range. JSON includes an executive summary and the scope. Choose `format=xlsx` or `format=pdf` to download a fresh aggregate report and log the export. For example, `GET /api/quality/monitor?period=day&start=2025-01-01&end=2025-01-31&format=pdf`. Invalid ranges or formats return 422.

## In-app notifications

Named analysts and administrators can call `GET /api/notifications?rate=10&rise=5&days=7&pairs=1`. All arguments are optional integers. Rate and rise accept 1–100, days accepts 1–365 and pairs accepts 1–1000000. Out-of-range values return 422.

The read-only response is an array of active alerts with `kind`, `title`, `detail`, `target` and an opaque `version` for local read tracking. No alerts produces an empty array. See [threshold definitions](notifications.md).

## Review tasks

Named analysts and administrators can use the [review board](tasks.md).

- `GET /api/tasks?mine=false` returns cards, completed count and mean completed review duration in hours. Only admins receive an eligible user list. Set `mine=true` for personal work.
- `PUT /api/tasks/{record_id}` accepts `{"owner":"analyst","priority":"High","due":"2027-04-30","version":0}`. Use High, Normal or Low and an ISO date or null. Use the version returned by the board. Administrators can clear the owner with null. Stale or closed tasks return 409. Plans never advance review status.
- `GET /api/reviews?record_id=1` focuses the open queue on one record. Add `approved=true` for completed history.
