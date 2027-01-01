# In-app notification centre

Sign in as a named analyst or administrator and select **Alerts** in the navigation bar. The number shows unread active alerts. Use **Check alerts** for an immediate update. While open, the dashboard checks every minute and refreshes after local imports, review steps and pair decisions.

## Thresholds

Open **Alert thresholds** to change the four limits. Reaching a limit triggers one summary per category.

| Condition | Default | Calculation |
| --- | ---: | --- |
| Import failure rate | 10% | Invalid rows divided by newly imported rows in the latest successful non-empty import |
| Rate increase | 5 percentage points | Latest failure rate minus the preceding non-empty import's rate across all channels |
| Review overdue | 7 days | Invalid records without a started review, measured in full 24-hour periods from import |
| Open matching pairs | 1 pair | Currently matching pairs awaiting a decision or marked for investigation |

Failed imports and duplicate-only retries do not replace the two batches being compared. For example, moving from 8% to 13% triggers the default increase alert. Later corrections affect the review queue but leave the original import rate intact. Open **Activity** for the original import counts.

## Read status and privacy

Use **Mark read**, **Mark unread**, **Unread only** or **Mark all as read**. Marking an alert leaves the underlying records unchanged. Resolved conditions disappear. A new qualifying batch, a changed overdue set, or an updated pair decision can make a category unread again. The centre shows current conditions without retaining a notification archive.

Thresholds and read markers are saved per username in this browser's local storage. They do not sync between devices. Clearing site data resets them. When storage is blocked, changes apply only to the current session. No record values or patient identifiers are stored by the notification controls.

The centre makes a same-origin request and sends no email. It leaves the existing worker and any separately configured delivery settings unchanged. No background checks run when the app is closed.

## Personal task reminders

An additional **Your review tasks** alert appears for active assignments. It counts open, due today and overdue tasks using UTC deadlines. Assignment edits and changes to the due or overdue counts can restore unread status. This alert is independent of the four adjustable thresholds. See [Review tasks](tasks.md).
