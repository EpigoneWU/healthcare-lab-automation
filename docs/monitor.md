# Quality monitor

Sign in as an analyst or administrator and open **Monitor**. Switch between daily and monthly import groups. The five cards cover all committed records. The table shows up to eight periods per page, newest first. Dates use UTC and periods without imports are omitted. The most recent period may still be in progress.

## Reading the rates

- **Invalid at import** counts records still invalid plus records corrected and approved. Only invalid records can start a review, and only approval changes them to valid. A record with several problems counts once.
- **Still invalid** includes records awaiting review and open reviews, including drafts awaiting approval. The denominator for both rates is the number of stored records in that import period. Retries skipped during import never enter the denominator.
- **Failure rate reduction** is the difference in percentage points between the two rates. For example, fixing one of two failures in a batch of ten lowers the failure rate from 20% to 10%, a reduction of 10 percentage points. The approved share of failures is 50%.
- The trend compares the two latest populated periods at import. The second bar describes each group's current state. It cannot reconstruct its status at an earlier month end.

## Matching pairs

Three identical complete observations form three distinct pairs. Only the latest decision for each currently matching pair counts. Duplicate and legitimate repeat decisions resolve a pair. Uncertain pairs remain open. A correction that breaks a match removes that pair from the current progress calculation and retains its history.

Use the links to open [reviews](reviews.md) or [pair comparisons](assistant.md). The monitor reloads after local imports, review actions and saved pair decisions. Use the dashboard refresh button to include other users' work.
