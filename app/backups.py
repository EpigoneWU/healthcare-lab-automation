"""Publish a verified snapshot only after the backup command completes."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
from tempfile import NamedTemporaryFile


def backup(engine, destination: Path):
    with NamedTemporaryFile(dir=destination.parent, delete=False) as handle:
        temporary = Path(handle.name)
    try:
        if engine.dialect.name == "sqlite":
            with closing(engine.raw_connection()) as source, closing(sqlite3.connect(temporary)) as output:
                source.driver_connection.backup(output)
                if output.execute("PRAGMA quick_check").fetchone() != ("ok",):
                    raise RuntimeError("Invalid SQLite snapshot")
        elif engine.dialect.name == "postgresql":
            from psycopg.conninfo import make_conninfo

            options = engine.url.translate_connect_args(username="user", database="dbname")
            options.update(engine.url.query)
            env = os.environ.copy()
            password = options.pop("password", None)
            if password is not None:
                env["PGPASSWORD"] = password
            subprocess.run(["pg_dump", "--no-password", "--format=custom", "--file", str(temporary),
                            "--dbname", make_conninfo(**options)], env=env, timeout=600,
                           check=True, stderr=subprocess.PIPE)
            subprocess.run(["pg_restore", "--list", str(temporary)], timeout=60, check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        else:
            raise ValueError("Unsupported database")
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
