"""Generate the public snapshot using only synthetic inputs and an isolated engine."""
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from fastapi import Response

from app import main
from app.db import Base
from app.fhir import import_fhir
from app.pipeline import import_csv

ROOT = Path(__file__).resolve().parents[1]


def snapshot():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with TemporaryDirectory() as folder, Session(engine) as db:
        path = Path(folder) / "lab-batch.csv"
        with path.open("w", newline="") as out:
            writer = csv.writer(out)
            writer.writerow(["source_id", "patient_id", "test_code", "result", "unit"])
            for i in range(1, 59):
                glucose = i % 3 != 0
                test = "GLUCOSE" if glucose else "HEMOGLOBIN"
                value = str(82 + i * 7 % 41) if glucose else f"{12 + i % 4}.{i % 10}"
                unit = "mg/dL" if glucose else "g/dL"
                if i in (2, 14, 23, 40):
                    value = "pending"
                if i in (5, 17, 35):
                    unit = "mmol/L"
                if i in (8, 27):
                    value = ""
                if i == 11:
                    test = "OTHER"
                writer.writerow([f"LAB-{i:04}", f"SYN-{100 + i:03}", test, value, unit])
        import_csv(path, db, upload_name=path.name)
        import_fhir((ROOT / "data/synthetic_observations.json").read_bytes(), db, "observations.json")
        import_csv(path, db, upload_name="retry.csv")
        audit = main.activity_page(db, Response(), 25, 0)
        for event in audit:
            event["created_at"] = f"2026-01-15T09:{event['id'] * 10:02}:00Z"
        charts = main.analytics(db)
        for name, key in (("issue_distribution", "code"), ("test_distribution", "test_code")):
            charts[name].sort(key=lambda r: (-r["count"], r[key]))
        return dict(summary=main.summary(db), analytics=charts, audit=audit,
                    records=main.records(Response(), limit=500, offset=0, db=db))


if __name__ == "__main__":
    (ROOT / "frontend/src/demo.json").write_text(json.dumps(snapshot(), indent=2) + "\n")
