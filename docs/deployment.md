# Deploy the synthetic lab dashboard

## Docker Compose

The following example uses a shared token. For individual JWT sessions and role checks follow the [named account setup](accounts.md).

Install Docker with Compose v2 supporting `--wait`. From the repository root, create a private `.env` once. The command refuses to overwrite an existing file.

```bash
(umask 077 && python3 - <<'PY'
from secrets import token_hex
with open(".env", "x") as env:
    for key in ("POSTGRES_PASSWORD", "LAB_ACCESS_TOKEN"):
        print(key, token_hex(32), sep="=", file=env)
PY
)
docker compose up --build --wait
```

Open http://127.0.0.1:8000 and sign in with the `LAB_ACCESS_TOKEN` from your private file. The dashboard and API share one origin. The database has no published port. If 8000 is busy, add `LAB_PORT=8080` to `.env` and use that port instead. Never commit the file or share the token.

- `docker compose ps` shows service health. `/health` checks the process and `/ready` queries the lab table.
- `docker compose logs --tail=100 web` shows startup errors. Keep logs private.
- `docker compose down` keeps the named PostgreSQL volume. Keep the same project name and credentials when restarting. Removing the volume deletes the database.
- First start creates an empty database. Existing local SQLite data stays on the host. The image includes the synthetic sample CSV. For an optional one-time transfer to an empty database, pause writes, back up SQLite and use the command below from the project root.

```bash
docker compose run --rm --volume "$PWD/healthcare.db:/source.db:ro" web python -m app.migrate /source.db
```

Before upgrades, back up PostgreSQL. Substitute a new private path outside the repository and verify the archive in a separate database.

```bash
docker compose exec -T db pg_dump -U lab -d lab -Fc > /path/to/private/new-backup.dump
```

## Optional Render deployment

[Render Blueprint reference](https://render.com/docs/blueprint-spec) · [Deployment configuration](../render.yaml)

The Blueprint requests a **paid** Docker web service and managed PostgreSQL 17 in Singapore. Review the region, plans, retention and costs before provisioning. Repository pushes alone do not create resources. Automatic service deployments are disabled.

1. In Render, create a Blueprint from this repository and review the proposed resources. Supply a new private `LAB_ACCESS_TOKEN` of 64 random hex characters when prompted. Use a different token from local development.
2. Render provides the internal database connection and web port. The container applies migrations on startup. Start with one instance. External database connections are disabled in the Blueprint.
3. Verify `/ready` over HTTPS, check that `/api/records` returns 401 without a token, then sign in and import the synthetic CSV. Repeating the upload should skip eight rows.
4. For updates, back up PostgreSQL, select a commit with passing CI and deploy manually. If a release fails, redeploy the last compatible image. Restoring the application does not undo database changes.

Use synthetic records only. A shared token does not identify individual users.
