# Five-minute project walkthrough

Open the [offline demo](../README.md#explore-the-demo-in-one-minute) before the interview. No login or database is needed. Keep the [design diagrams](design.md) in a second tab.

| Time | Show | Explain |
| --- | --- | --- |
| 0–1 min | Dashboard | “A lab resends a file. How do we keep the totals accurate while preserving failed checks?” Point out 50 of 60 records passing, or 83.33%. |
| 1–2 min | Review invalid records → search `LAB-0002` | Read the original text value and the numeric validation issue. Explain why a reviewer needs both. |
| 2–3 min | Clear search → All Records → search `fhir:` | Show the two Observations. Explain how [FHIR mapping](fhir.md) feeds the same checks as CSV. |
| 3–4 min | Activity | Find the retry with 58 skipped rows. Explain why the total stayed at 60 and why the attempt still appears in history. |
| 4–5 min | [Data model](design.md#entity-relationship-diagram) | Trace one result to several possible issues. Discuss the difference between a retry and a corrected value with the same ID. |

## Optional live retry in a disposable database

From the repository root with Python dependencies installed, run this in a POSIX shell. The subshell keeps the workspace database setting intact.

```sh
(
  set -eu
  scratch=$(mktemp -d)
  export DATABASE_URL="sqlite:///$scratch/example.db"
  python -m app.cli data/synthetic_lab_results.csv
  python -m app.cli data/synthetic_lab_results.csv
)
```

| Run | Imported | Invalid among new rows | Skipped |
| --- | ---: | ---: | ---: |
| First | 8 | 5 | 0 |
| Retry | 0 | 0 | 8 |

This small CSV is a separate fixture from the 60-record dashboard. Zero new invalid rows on retry means the importer found no new rows to assess. The original five invalid rows remain available.

If asked about write operations, use the [role matrix](accounts.md) to explain who can import and export. The offline file only demonstrates review. Avoid opening a personal workspace or showing credentials during a screen share.
