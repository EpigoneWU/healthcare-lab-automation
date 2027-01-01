# Review tasks

Back up the database before upgrading to migration 011. The new review_assignments table stores optional ownership, priority, an inclusive UTC due date and a version for conflict detection. Existing invalid records appear without any backfill. SQLite to PostgreSQL transfer includes assignment rows.

## Plan and complete work

1. Open **Tasks** as a named administrator or analyst. Choose **Team board** or **My tasks**. Cards sort by overdue status, then priority, due date and record ID.
2. Administrators can assign, reassign or unassign any open task. Only active analysts and administrators are eligible. An analyst can claim unassigned work and edit their own plan. If a user loses access, an administrator can reassign their open tasks. Refresh after a conflict.
3. Select **Open review** to focus the existing review queue on that record. Choose **Show all reviews** to clear the filter. Assignment tracks responsibility without changing access to the underlying review workflow.
4. Starting a review moves the card to **In progress**. Draft corrections stay there. Revalidation moves it to **Awaiting approval**. Further corrections return it to **In progress**. Administrator approval moves it to **Done**, locks the plan and removes it from personal alerts.

The board counts open, overdue and completed tasks in the selected scope. Mean review time measures elapsed hours from the first review step to approval across completed cards. Reassigned cards count under their final owner. Tasks become overdue on the UTC day after their deadline. The separate review-age alert measures how long a record has waited for its first review.

Saved changes appear in the audit log. Personal alerts summarise open assignments, tasks due today and overdue tasks. Changes by colleagues appear on dashboard refresh. Alerts also refresh every minute while the app is open. No email is sent by the task board.
