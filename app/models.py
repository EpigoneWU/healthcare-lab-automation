from datetime import datetime, timezone
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .db import Base


def utc_now():
    return datetime.now(timezone.utc)

class LabRecord(Base):
    __tablename__ = "lab_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    patient_id: Mapped[str] = mapped_column(String(80))
    test_code: Mapped[str] = mapped_column(String(80))
    result_raw: Mapped[str] = mapped_column(String(120))
    unit: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(12), default="valid")
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    issues: Mapped[list["ValidationIssue"]] = relationship(back_populates="record", cascade="all, delete-orphan")

class ValidationIssue(Base):
    __tablename__ = "validation_issues"
    id: Mapped[int] = mapped_column(primary_key=True)
    record_id: Mapped[int] = mapped_column(ForeignKey("lab_records.id"))
    code: Mapped[str] = mapped_column(String(50))
    message: Mapped[str] = mapped_column(Text)
    record: Mapped[LabRecord] = relationship(back_populates="issues")
