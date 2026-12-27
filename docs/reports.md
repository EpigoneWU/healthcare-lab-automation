# Reporting centre

Back up the database before starting an updated API or worker. Migration 007 adds two empty tables. Install the updated Python requirements. Named analysts and administrators can use **Reports** in the workspace. No reporting data is included in the offline example.

## Generate and download

1. Choose Monthly, Quarterly or Annual and enter any date in the period. For Custom, select inclusive start and end dates. The current period stops at today in UTC.
2. Choose **Generate report**. The report history shows the date range, time, creator and counts. Select **Excel** or **PDF** on any saved row.
3. To include later imports or corrections, generate another snapshot. Earlier reports retain the original numbers. Files are rendered on demand, so formatting may change with software updates.

The Excel workbook includes a summary with an editable chart, counts by registry category and lab validation totals. The A4 PDF includes a KPI chart, the 11 categories and calculation notes. Reports exclude patient IDs, individual results and event histories. Only workspace aggregates are used.

Lab counts use UTC import dates and the current validation status at generation. Registry counts use diagnosis dates in the range and events through its end, even for a custom period spanning years. See [definitions](registry.md#counting-rules). Missing denominators display as n.a. Backdated events can affect newly generated reports.

## Schedules

An administrator can open **Automatic reports** and enable each interval individually. All are off by default. Enabling a schedule does not start a process. The existing [worker](automation.md) must run against the same database. On the first scan on or after a UTC month, quarter or year boundary, it saves the preceding complete period. A run on 1 April generates January through March for a quarterly schedule.

The worker catches up a maximum of twelve periods per interval per scan. A unique scheduled key prevents duplicate snapshots on retries. Disabling a schedule clears the next run without deleting history. Re-enabling starts at the next boundary. Retention is indefinite. No report emails or external uploads are performed.

## API

- GET `/api/reports?limit=10&offset=0` returns history and schedule state. The X-Total-Count header covers all reports.
- POST `/api/reports` accepts a period and ISO start date. Custom also requires end. For example, `{"period":"Custom","start":"2024-02-01","end":"2024-02-29"}`.
- GET `/api/reports/{id}/xlsx` or `/api/reports/{id}/pdf` downloads the saved snapshot.
- PUT `/api/reports/schedules/{period}` accepts enabled and version. Use version 0 for a new schedule. A stale version returns 409.

Generation, downloads and schedule changes create audit entries. Refresh history to see worker results.
