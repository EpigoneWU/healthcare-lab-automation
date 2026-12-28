# Local quality assistant

Sign in as an analyst or administrator, import the synthetic CSV and open **Assistant**. The summary counts each flagged row once even when several checks fail. Each finding shows the source ID, the failed checks and suggested steps to verify the original file.

Try “Which fields are missing?”, “Show invalid results”, “哪些資料重複？” or “哪些單位有問題？”. The browser matches English and Chinese keywords to one of six topics. Unmatched or ambiguous questions prompt a category selection. Each topic covers the entire workspace. Names, dates and other qualifiers do not narrow the search.

The browser sends only the topic to the local API. The Python rules use stored validation issues and an exact match on patient ID, test code, raw result and unit for rows without missing fields. All members of a repeated group count, including the first. Matching values may represent legitimate repeat tests. The separate skipped count comes from successful import history. No external model, diagnosis, automatic merging or deletion is involved.

For a pending invalid record, choose **Review finding**, enter a reason and confirm. Cancel leaves the queue unchanged. Confirmation starts the existing [versioned review](reviews.md). Correcting, revalidating and obtaining administrator approval remain separate steps. Use synthetic data only, including in review reasons.

Administrators can inspect **Activity → Audit Log** for query topics and confirmed record IDs. Review history stores the reason. Automatic summaries and page navigation are read-only. The browser keyword mapping and Python analysis function are separate from the [API contract](api.md#local-quality-assistant).

## Compare possible duplicates

Select **Possible duplicates → Compare matches** on a finding. Use **Next match** for groups with more than two records. Each comparison covers one pair. The table marks different values and incomplete evidence separately. FHIR observation times may be partial dates, and import timestamps only show when the workspace received each row. Verify collection details and source orders before deciding.

Choose **Duplicate**, **Legitimate repeat** or **Needs investigation**, enter a reason, tick the confirmation box and save. Each save adds a version with your account and the time. Opening the pair in reverse shows the same history. The latest ten decisions are visible. A stale version requires reloading. Decisions apply only to the selected pair and never change validation, counts, exports or the records themselves. Findings remain visible for reassessment. If a correction breaks the match, the comparison is no longer available and the saved history remains in the database.

Try importing these synthetic rows together in a CSV file.

```csv
source_id,patient_id,test_code,result,unit
PAIR-A,P9,GLUCOSE,81,mg/dL
PAIR-B,P9,GLUCOSE,81,mg/dL
```
