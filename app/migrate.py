"""Copy a SQLite snapshot into an empty PostgreSQL database."""
import argparse
from datetime import timezone
from pathlib import Path

from sqlalchemy import create_engine, inspect, select, text

from .db import engine, upgrade
from .models import Activity, LabRecord, ValidationIssue, Review, User, PatientProfile, CancerCase, Report, Schedule, Diagnostic, PairDecision, Assignment, AccountSecurity


def copy_sqlite(path: Path, target):
    if target.dialect.name != "postgresql":
        raise ValueError("Set DATABASE_URL to an empty PostgreSQL database.")
    source = create_engine(f"sqlite:///{path.resolve().as_uri()}?mode=ro&uri=true")
    tables = [model.__table__ for model in (LabRecord, ValidationIssue, Activity, User, Review, PatientProfile, CancerCase, Report, Schedule, Diagnostic, PairDecision, Assignment, AccountSecurity)]
    counts = {}
    try:
        with source.connect() as src:
            src.exec_driver_sql("BEGIN")
            existing = set(inspect(src).get_table_names())
            if not {"lab_records", "validation_issues"} <= existing:
                raise ValueError("Expected a lab database.")
            upgrade(target)
            with target.begin() as dst:
                dst.execute(text("LOCK TABLE lab_records, validation_issues, activity, lab_users, reviews, patient_profiles, cancer_cases, reports, report_schedules, diagnostics, account_security, pair_decisions, review_assignments, login_sessions IN EXCLUSIVE MODE"))
                for table in tables:
                    if dst.execute(select(table.c.id).limit(1)).first():
                        raise ValueError("Target contains data. Copy cancelled.")
                for table in tables:
                    if table.name not in existing:
                        continue
                    counts[table.name] = 0
                    # Older snapshots omit optional fields added after the baseline.
                    available = {c["name"] for c in inspect(src).get_columns(table.name)}
                    columns = [c for c in table.c if c.name in available]
                    for batch in src.execute(select(*columns)).mappings().partitions(500):
                        rows = [dict(row) for row in batch]
                        for row in rows:
                            if table.name == "lab_users":
                                row["version"] += 1
                            for field in ("imported_at", "created_at"):
                                if field in row and row[field].tzinfo is None:
                                    row[field] = row[field].replace(tzinfo=timezone.utc)
                        dst.execute(table.insert(), rows)
                        counts[table.name] += len(rows)
                    # Identifiers come only from the fixed application tables above.
                    dst.execute(text(
                        f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), "
                        f"COALESCE(MAX(id), 1), MAX(id) IS NOT NULL) FROM {table.name}"
                    ))
    finally:
        source.dispose()
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    print(copy_sqlite(parser.parse_args().source, engine))
