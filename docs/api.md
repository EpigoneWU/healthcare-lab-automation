# Lab API quick reference

Open [Swagger UI](http://127.0.0.1:8000/docs) on a running local server or fetch [the OpenAPI schema](http://127.0.0.1:8000/openapi.json). Use synthetic data and filenames only.

| Method | Path | Response |
| --- | --- | --- |
| GET | `/health` · `/ready` | Process status and database readiness respectively |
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
