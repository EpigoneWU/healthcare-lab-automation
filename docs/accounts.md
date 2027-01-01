# Workspace accounts

Use personal accounts for named audit events and role-based access. Keep all records synthetic. Account mode is optional. No administrator, signing key or password ships with the project.

| Capability | Viewer | Analyst | Admin |
| --- | :---: | :---: | :---: |
| Dashboard, records, search, validation issues | Yes | Yes | Yes |
| Change own password and sign out | Yes | Yes | Yes |
| Import CSV or FHIR and download exports | — | Yes | Yes |
| Import history and scheduled jobs | — | Yes | Yes |
| Linked FHIR imports, diagnostic reports and batch history | — | Yes | Yes |
| Create missing profiles from Patient.birthDate | — | — | Yes |
| Create, list and download aggregate reports | — | Yes | Yes |
| Enable or disable recurring reports | — | — | Yes |
| View local alerts and personalise thresholds | — | Yes | Yes |
| Monitor import quality and review progress | — | Yes | Yes |
| Query local quality rules, classify matching pairs and confirm a review | — | Yes | Yes |
| Workspace registry insights | — | Yes | Yes |
| Register synthetic cases, append events and export registry statistics | — | Yes | Yes |
| Patient directory, trends and history | — | Yes | Yes |
| Edit synthetic patient details | — | — | Yes |
| View tasks, claim unassigned work and edit own plan | — | Yes | Yes |
| Assign, reassign or unassign team tasks | — | — | Yes |
| Review queue, draft corrections and revalidation | — | Yes | Yes |
| Approve corrections | — | — | Yes |
| Full audit log and account management | — | — | Yes |

The API checks permissions for each request. All three roles can see all synthetic records. Viewer restricts operations, not which patients or fields can be read. Host-level CLI and worker access remains separate.

## Enable on a local workspace

1. Back up the database and stop the API. Activate the virtual environment and install `requirements.txt`. Use the same project directory and database URL for bootstrap and the server.
2. Generate an independent signing key once, store it privately and supply it in the server environment on each restart. Do not reuse the shared access token or enter the signing key in the browser.
3. Run the interactive bootstrap command once. It prompts for the first administrator username and password without echoing the password. There is no public registration endpoint.

```bash
export LAB_JWT_SECRET="$(python -c 'import secrets; print(secrets.token_hex(32))')"
python -m app.bootstrap
uvicorn app.main:app --host 127.0.0.1
```

The example keeps the key in the current shell. For subsequent runs use a secret manager. Changing the key invalidates outstanding tokens. Existing accounts remain in the database. The API refuses to start without a signing key if it detects accounts. With the key configured, the shared token cannot grant access. With no accounts and no key the existing shared-token and local SQLite modes remain available.

### Optional local key file

For the default project `healthcare.db` on POSIX systems, the server also accepts an existing `.env.accounts/signing-key` when `LAB_JWT_SECRET` is unset. Keep the directory private (0700) and the regular file private (0600), both owned by the server user. Symlinks are rejected. The same key requirements apply. Leave an existing key in place across restarts and keep this directory out of source control. Other database paths and PostgreSQL require the environment variable for account mode.

### Docker Compose

For Docker Compose, set a separate `LAB_JWT_SECRET` in the project's private environment, then run the following commands from an interactive terminal.

```bash
docker compose stop web
docker compose up -d --wait db
docker compose run --rm --build --no-deps web python -m app.bootstrap
docker compose up -d --build --wait web
```

## Manage accounts

Sign in and select **Accounts**. Choose a unique username starting with an ASCII letter or digit and using 3–48 letters, digits, underscores, periods or hyphens. Names are case-insensitive. Passwords accept 15–128 characters. New accounts default to Viewer in the dashboard.

Save a role change, uncheck **Active** to suspend an account or supply an optional new password. Saving revokes previous sessions. Administrators can unlock accounts and restrict analyst imports. Password resets retire all recovery codes and retain any active MFA. Disabling preserves audit history. An administrator cannot edit their own role or status. Keep a second administrator for recovery. Use **Change my password** for your own account.

## Session and audit behavior

- Passwords use Argon2id. The server issues 30-minute signed JWTs with issuer, audience, expiry and account version checks. Signing is restricted to HS256. Roles and enabled status are read from the database on each request.
- The browser keeps credentials in memory. Refreshing clears the local session. Explicit sign-out revokes all sessions for that account. A request already in progress may finish.
- The audit log covers login outcomes, logout, role denials, account changes, imports and exports. Historical rows have no inferred actor. Shared and local operations use reserved labels. Read-only record views are not logged individually. The audit table is not tamper-proof.
- Login attempts are limited to 20 per client address per minute per API process. Configure HTTPS, trusted proxy settings and centralized limits before hosting. Named accounts support [optional MFA, recovery and session management](security.md). This demonstration has no compliance certification.
- SQLite transfer includes password hashes and account data. Protect backups accordingly. Use a separate signing key for a new deployment and retain the original MFA encryption key for enrolled accounts.
