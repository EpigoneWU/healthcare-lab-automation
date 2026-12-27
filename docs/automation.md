# Scheduled laboratory imports and monitoring

The optional worker runs separately from FastAPI. It uses the same database, CSV and FHIR validation rules and duplicate checks. Use one trusted, private queue directory per database and fictional files only. The default workspace and offline preview start no background processes.

## Try one isolated run

From the repository root with the virtual environment active on macOS or Linux, run this example in a subshell. It creates an independent SQLite database and leaves the workspace database alone.

```bash
(
  set -e
  export DATABASE_URL=sqlite:///./.lab-worker/sandbox.sqlite3
  export LAB_EMAIL_ENABLED=0
  mkdir -p .lab-worker/sandbox/inbox
  cp data/synthetic_lab_results.csv data/synthetic_observations.json .lab-worker/sandbox/inbox/
  python -m app.worker --root .lab-worker/sandbox --once
)
```

The first run stores ten records, raises a quality alert for five invalid CSV rows and creates a snapshot. Repeating the sample skips all ten records. One-shot mode exits nonzero for rejected inputs, failed processing, a failed backup or an overlapping scan. Optional email delivery errors are recorded separately and do not roll back imports.

## Run alongside the workspace

Use the same working directory and database environment as the API. In another terminal run:

```bash
python -m app.worker --root .lab-worker --interval 300 --threshold 10
```

Each scan starts after the previous scan finishes and the interval elapses. The first scan is immediate. Stop with Ctrl+C. To load a file, copy it under a temporary name and rename it inside the inbox once complete.

```bash
cp data/synthetic_lab_results.csv .lab-worker/inbox/.batch.tmp
mv .lab-worker/inbox/.batch.tmp .lab-worker/inbox/batch.csv
```

- The worker claims completed CSV and JSON files up to 5 MiB. Hidden entries, symlinks and other extensions are ignored. A file lock prevents overlapping scans on the same local filesystem.
- Each input is moved into a unique directory under `processing`. Successful files move to `done`, rejected ones to `failed`. Correct bad files before putting them back. Infrastructure errors leave unarchived work for the next scan. After an interruption, retries can generate additional audit events. Source identifiers prevent duplicate rows.
- Select **Automation** below the records table and choose **Refresh jobs**. The authenticated workspace endpoint `GET /api/jobs` accepts limit and offset. It lists events, not a live process heartbeat. The offline demo never queries this endpoint.
- The alert percentage is invalid rows divided by newly imported rows for each batch. The threshold is inclusive, from 1 to 100. Duplicates and unsupported resources do not contribute. A batch containing only duplicates produces no alert.
- Progress and sanitized failure categories go to standard error. Audit records include filenames. Do not use identifying filenames. Protect the queue and its backups and manage retention yourself. No automatic deletion is performed.

## Docker Compose

Configure the database password and API token as described in the [deployment guide](deployment.md). The automation profile uses a persistent worker volume separate from PostgreSQL.

```bash
docker compose --profile automation up -d --build --wait
docker compose exec worker sh -ec 'mkdir -p /queue/inbox && cp data/synthetic_lab_results.csv /queue/inbox/.batch.tmp && mv /queue/inbox/.batch.tmp /queue/inbox/batch.csv'
docker compose logs --tail=50 worker
docker compose stop worker
```

## Notifications and recovery

Mail is disabled unless `LAB_EMAIL_ENABLED=1`. Configure the sender, approved recipient, host, port and credentials listed in [.env.example](../.env.example). Compose reads the project environment file. For a directly launched worker, set the variables in its process environment. Use an implicit TLS SMTP endpoint (default port 465). Only scheduled job failure categories and threshold warnings are sent, without record details, filenames or attachments. Check the activity history for failed delivery. There is no automatic mail retry.

The worker saves one snapshot on the first completed scan of each UTC day. Files are written under `backups` and published after checking the SQLite database or PostgreSQL archive listing. Each backup contains data committed before the snapshot, excluding later activity. Store independent protected copies outside the worker host.

- SQLite uses the online backup API. Copy the snapshot to a new path and run `sqlite3 copy.sqlite3 'PRAGMA integrity_check;'` before testing with an isolated API.
- PostgreSQL uses a custom-format dump. Install matching PostgreSQL client tools when running outside Compose. Verify a restore into a new empty database with `pg_restore --exit-on-error --no-owner -d lab_restore snapshot.dump`. Container CI restores an isolated dump and checks its record count.

## Scheduled reporting

See [Reporting centre](reports.md#schedules) for opt-in generation of monthly, quarterly and annual snapshots.
