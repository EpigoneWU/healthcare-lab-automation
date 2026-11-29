from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

# Demonstration-only schema rules. No diagnosis, clinical alerting, or medical reference ranges.
ALLOWED_UNITS = {"GLUCOSE": "mg/dL", "HEMOGLOBIN": "g/dL"}

@dataclass(frozen=True)
class Issue:
    code: str
    message: str

def validate(row: dict[str, str]) -> list[Issue]:
    issues = []
    for field in ("source_id", "patient_id", "test_code", "result", "unit"):
        if not (row.get(field) or "").strip():
            issues.append(Issue("MISSING_FIELD", f"Required field missing: {field}"))
    code = (row.get("test_code") or "").strip().upper()
    unit = (row.get("unit") or "").strip()
    if code and code not in ALLOWED_UNITS:
        issues.append(Issue("UNKNOWN_TEST", f"Unrecognized demo test code: {code}"))
    if code in ALLOWED_UNITS and unit and unit != ALLOWED_UNITS[code]:
        issues.append(Issue("UNIT_MISMATCH", f"Expected {ALLOWED_UNITS[code]} for {code}"))
    raw = (row.get("result") or "").strip()
    if raw:
        try:
            value = Decimal(raw)
            if not value.is_finite() or value < 0:
                issues.append(Issue("INVALID_RESULT", "Result must be a finite, nonnegative number"))
        except InvalidOperation:
            issues.append(Issue("INVALID_RESULT", "Result is not numeric"))
    return issues
