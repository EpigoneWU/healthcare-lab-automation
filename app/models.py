from datetime import date, datetime, timezone
from sqlalchemy import BigInteger, JSON, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .db import Base


def utc_now():
    return datetime.now(timezone.utc)

class LabRecord(Base):
    __tablename__ = "lab_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[str] = mapped_column(Text, unique=True, index=True)
    patient_id: Mapped[str] = mapped_column(Text)
    test_code: Mapped[str] = mapped_column(Text)
    result_raw: Mapped[str] = mapped_column(Text)
    unit: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), default="valid")
    fhir_meta: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    issues: Mapped[list["ValidationIssue"]] = relationship(back_populates="record", cascade="all, delete-orphan")

class ValidationIssue(Base):
    __tablename__ = "validation_issues"
    id: Mapped[int] = mapped_column(primary_key=True)
    record_id: Mapped[int] = mapped_column(ForeignKey("lab_records.id"))
    code: Mapped[str] = mapped_column(String(50))
    message: Mapped[str] = mapped_column(Text)
    record: Mapped[LabRecord] = relationship(back_populates="issues")


class Activity(Base):
    __tablename__ = "activity"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    action: Mapped[str] = mapped_column(String(16), index=True)
    channel: Mapped[str] = mapped_column(String(8))
    filename: Mapped[str] = mapped_column(Text)
    outcome: Mapped[str] = mapped_column(String(16))
    imported: Mapped[int] = mapped_column(default=0)
    invalid: Mapped[int] = mapped_column(default=0)
    skipped_duplicates: Mapped[int] = mapped_column(default=0)
    skipped_unsupported: Mapped[int] = mapped_column(default=0)
    exported: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None] = mapped_column(Text)
    actor: Mapped[str | None] = mapped_column(String(64))


class User(Base):
    __tablename__ = "lab_users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(48), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(12))
    active: Mapped[bool] = mapped_column(default=True)
    version: Mapped[int] = mapped_column(default=1)


class Review(Base):
    __tablename__ = "reviews"
    __table_args__ = (UniqueConstraint("record_id", "version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    record_id: Mapped[int] = mapped_column(ForeignKey("lab_records.id"))
    version: Mapped[int]
    stage: Mapped[str] = mapped_column(String(20))
    actor: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSON)
    issues: Mapped[list] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    original_key: Mapped[str | None] = mapped_column(Text, unique=True)


class PatientProfile(Base):
    __tablename__ = "patient_profiles"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[str] = mapped_column(Text, unique=True)
    alias: Mapped[str] = mapped_column(String(80))
    birth_year: Mapped[int | None]
    version: Mapped[int] = mapped_column(default=1)
    __mapper_args__ = {"version_id_col": version}


class CancerCase(Base):
    __tablename__ = "cancer_cases"
    __table_args__ = (UniqueConstraint("patient_id", "category", "diagnosed"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(40))
    diagnosed: Mapped[date]
    events: Mapped[list] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(default=1)
    __mapper_args__ = {"version_id_col": version}


class Report(Base):
    __tablename__ = "reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    actor: Mapped[str] = mapped_column(String(64))
    period: Mapped[str] = mapped_column(String(16))
    start: Mapped[date]
    end: Mapped[date]
    snapshot: Mapped[dict] = mapped_column(JSON)
    scheduled_key: Mapped[str | None] = mapped_column(String(40), unique=True)


class Schedule(Base):
    __tablename__ = "report_schedules"
    id: Mapped[int] = mapped_column(primary_key=True)
    period: Mapped[str] = mapped_column(String(16), unique=True)
    next_run: Mapped[date | None]
    version: Mapped[int] = mapped_column(default=1)
    __mapper_args__ = {"version_id_col": version}


class Diagnostic(Base):
    __tablename__ = "diagnostics"
    id: Mapped[int] = mapped_column(primary_key=True)
    external_id: Mapped[str] = mapped_column(String(64), unique=True)
    patient_id: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20))
    label: Mapped[str] = mapped_column(String(160))
    sources: Mapped[list] = mapped_column(JSON)


class AccountSecurity(Base):
    __tablename__ = "account_security"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("lab_users.id"), unique=True)
    factor: Mapped[str | None] = mapped_column(Text)
    last_step: Mapped[int] = mapped_column(default=-1)
    recovery: Mapped[list] = mapped_column(JSON, default=list)
    failures: Mapped[int] = mapped_column(default=0)
    locked_until: Mapped[int] = mapped_column(BigInteger, default=0)
    imports: Mapped[bool] = mapped_column(default=True)


class LoginSession(Base):
    __tablename__ = "login_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("lab_users.id"))
    version: Mapped[int]
    session_key: Mapped[str] = mapped_column(String(64), unique=True)
    device: Mapped[str] = mapped_column(String(160))
    expires: Mapped[int] = mapped_column(BigInteger)


class PairDecision(Base):
    __tablename__ = "pair_decisions"
    __table_args__ = (UniqueConstraint("left_id", "right_id", "version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    left_id: Mapped[int] = mapped_column(ForeignKey("lab_records.id"))
    right_id: Mapped[int] = mapped_column(ForeignKey("lab_records.id"))
    version: Mapped[int]
    verdict: Mapped[str] = mapped_column(String(16))
    actor: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Assignment(Base):
    __tablename__ = "review_assignments"
    id: Mapped[int] = mapped_column(primary_key=True)
    record_id: Mapped[int] = mapped_column(ForeignKey("lab_records.id"), unique=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("lab_users.id"), index=True)
    priority: Mapped[str] = mapped_column(String(8))
    due: Mapped[date | None]
    version: Mapped[int] = mapped_column(default=1)
    __mapper_args__ = {"version_id_col": version}
