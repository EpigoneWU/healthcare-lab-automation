from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from app.db import Base
from app.models import LabRecord
from app.pipeline import import_csv
from app.validation import validate


def test_validation_rules():
    base = {"source_id": "1", "patient_id": "P1", "test_code": "GLUCOSE", "result": "-5", "unit": "mg/dL"}
    assert "INVALID_RESULT" in [issue.code for issue in validate(base)]
    assert validate({**base, "result": "95"}) == []
    assert "UNIT_MISMATCH" in [i.code for i in validate({**base, "result": "95", "unit": "g/dL"})]


def test_import_and_idempotency(tmp_path):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    path = tmp_path / "results.csv"
    path.write_text("source_id,patient_id,test_code,result,unit\nA,P1,GLUCOSE,95,mg/dL\nB,P2,GLUCOSE,-3,mg/dL\n")
    with Session(engine) as db:
        first = import_csv(path, db)
        second = import_csv(path, db)
        assert first == {"imported": 2, "invalid": 1, "skipped_duplicates": 0}
        assert second == {"imported": 0, "invalid": 0, "skipped_duplicates": 2}
        assert len(db.scalars(select(LabRecord)).all()) == 2


def test_reject_missing_csv_headers(tmp_path):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    file = tmp_path / "bad.csv"
    file.write_text("source_id,patient_id\nA,P1\n")
    with Session(engine) as db:
        try:
            import_csv(file, db)
            assert False, "Expected ValueError"
        except ValueError:
            pass
