import csv
from pathlib import Path
from sqlalchemy import select
from sqlalchemy.orm import Session
from .models import LabRecord, ValidationIssue
from .validation import validate

REQUIRED_HEADERS = {"source_id", "patient_id", "test_code", "result", "unit"}

def import_csv(path: str | Path, session: Session) -> dict[str, int]:
    summary = {"imported": 0, "invalid": 0, "skipped_duplicates": 0}
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or not REQUIRED_HEADERS.issubset(set(reader.fieldnames)):
            raise ValueError(f"CSV requires headers: {', '.join(sorted(REQUIRED_HEADERS))}")
        # Each file import is one transaction. Existing source IDs are not overwritten.
        with session.begin():
            for raw in reader:
                row = {key: (raw.get(key) or "").strip() for key in REQUIRED_HEADERS}
                source_id = row["source_id"]
                if source_id and session.scalar(select(LabRecord.id).where(LabRecord.source_id == source_id)) is not None:
                    summary["skipped_duplicates"] += 1
                    continue
                # Blank IDs get deterministic IDs unique to this import file and line.
                if not source_id:
                    source_id = f"missing-id:{Path(path).name}:{reader.line_num}"
                    if session.scalar(select(LabRecord.id).where(LabRecord.source_id == source_id)) is not None:
                        summary["skipped_duplicates"] += 1
                        continue
                issues = validate(row)
                record = LabRecord(source_id=source_id, patient_id=row["patient_id"],
                                   test_code=row["test_code"], result_raw=row["result"],
                                   unit=row["unit"], status="invalid" if issues else "valid")
                record.issues = [ValidationIssue(code=i.code, message=i.message) for i in issues]
                session.add(record)
                session.flush()
                summary["imported"] += 1
                summary["invalid"] += bool(issues)
    return summary
