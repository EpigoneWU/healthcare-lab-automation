# Reviewing synthetic laboratory results

Back up the database before starting an updated API or worker. Migration 004 adds a review history table. Existing results enter the open queue automatically if their status is invalid. To roll back, restore the pre-upgrade backup with the matching code.

## Try one correction

In a disposable [account workspace](accounts.md), upload a CSV with this content.

```csv
source_id,patient_id,test_code,result,unit
REVIEW-1,P-DEMO,GLUCOSE,pending,mg/dL
```

1. Open **Data quality** and locate REVIEW-1. Enter a reason and choose **Start review**.
2. Replace the result with the synthetic fixture value 75. Explain the change and choose **Save correction**. Inspect the original and proposed values.
3. Enter a reason and choose **Revalidate**. Unresolved checks block this step. Editing a revalidated draft requires another validation.
4. An administrator compares the values, enters a reason and chooses **Approve changes**. An administrator can perform the whole flow. Independent sign-off is not enforced.
5. Select **Approved history** and expand **Version history**. Check each actor, timestamp, reason and field change. Replaying the original CSV skips the source ID.

Only approval changes the current record and removes its active issues. The original fields and rule findings remain in the first snapshot. Reports and exports use committed values. Historical import counts describe the original batch. Approved reviews are closed. Existing IDs and FHIR test codes are locked. When a missing source ID is supplied, the original generated key remains reserved to recognise retries.

## Metrics

Each percentage uses stored records as its denominator except uniqueness. Empty datasets show a dash. Multiple issues on one row count once per metric.

| Metric | Definition |
| --- | --- |
| Completeness | No missing required field |
| Accuracy proxy | No invalid numeric result flag. Missing values count against completeness. No external truth comparison is performed. |
| Consistency | No unknown test code or unit mismatch |
| Uniqueness | Stored records divided by stored records plus duplicate rows skipped on successful imports. A retry reduces this percentage. |
| Validity | Records passing all configured rules |

## API

- GET `/api/quality` returns five percentages or null for empty data. All workspace readers have access.
- GET `/api/reviews?approved=false&limit=25&offset=0` returns open records with snapshots. Set approved to true for completed history. Analysts, admins and legacy workspace users can read this queue.
- POST `/api/reviews/{record_id}` requires a named analyst or administrator. Send the latest version (initially 0), a reason of 1–500 characters and an action of start, correct, validate or approve. Only admins can approve. Only correct accepts field edits, up to 512 characters per value.

```json
{"action":"correct","version":1,"reason":"Verified synthetic fixture","changes":{"result":"75"}}
```

A successful command appends a snapshot and an audit event in one transaction. A stale version, invalid transition or conflicting ID returns 409. Refresh and compare changes before retrying. Invalid inputs and unresolved checks return 422. Use synthetic values and reasons only. The offline dashboard remains a fixed read-only snapshot.
