from collections import Counter
import hashlib
import json
import csv
from pathlib import Path
from sqlalchemy import select
from sqlalchemy.orm import Session
from .models import Activity, LabRecord, Review, ValidationIssue
from .validation import validate

REQUIRED_HEADERS = {"source_id", "patient_id", "test_code", "result", "unit"}

def import_csv(path: str | Path, session: Session, *, upload_name: str | None = None,
               channel: str | None = None) -> dict[str, int]:
    summary = {"imported": 0, "invalid": 0, "skipped_duplicates": 0}
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or not REQUIRED_HEADERS.issubset(set(reader.fieldnames)):
            raise ValueError(f"CSV requires headers: {', '.join(sorted(REQUIRED_HEADERS))}")
        missing_counts = Counter()
        # Each file import is one transaction. Existing source IDs are not overwritten.
        with session.begin():
            for raw in reader:
                row = {key: (raw.get(key) or "").strip() for key in REQUIRED_HEADERS}
                source_id = row["source_id"]
                if not source_id:
                    # Keep repeated observations in one file distinct across retries.
                    payload = json.dumps(row, sort_keys=True).encode()
                    digest = hashlib.sha256(payload).hexdigest()[:48]
                    missing_counts[digest] += 1
                    source_id = f"missing-id:{digest}:{missing_counts[digest]}"
                save_record(session, row, source_id, summary)
            session.add(Activity(action="import", channel=channel or ("api" if upload_name else "cli"),
                                 filename=upload_name or Path(path).name,
                                 outcome="success", **summary))
    return summary


def record_failure(session: Session, filename: str, channel: str, error: str):
    session.rollback()
    with session.begin():
        session.add(Activity(action="import", channel=channel, filename=filename,
                             outcome="failed", error=error))


def save_record(session, row, source_id, summary, *, fhir_meta=None):
    if (session.scalar(select(LabRecord.id).where(LabRecord.source_id == source_id)) is not None
            or (source_id.startswith("missing-id:") and session.scalar(
                select(Review.id).where(Review.original_key == source_id)) is not None)):
        summary["skipped_duplicates"] += 1
        return
    issues = validate(row)
    record = LabRecord(fhir_meta=fhir_meta, source_id=source_id, patient_id=row["patient_id"],
                       test_code=row["test_code"], result_raw=row["result"],
                       unit=row["unit"], status="invalid" if issues else "valid")
    record.issues = [ValidationIssue(code=i.code, message=i.message) for i in issues]
    session.add(record)
    session.flush()
    summary["imported"] += 1
    summary["invalid"] += bool(issues)
