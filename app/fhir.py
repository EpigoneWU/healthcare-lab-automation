"""Bounded R4 lab Observation adapter for synthetic data."""
from datetime import datetime
from decimal import Decimal
import re
from uuid import NAMESPACE_URL, uuid5

import simplejson as json
from sqlalchemy import select

from .models import Activity, LabRecord
from .pipeline import save_record

LOINC = "http://loinc.org"
UCUM = "http://unitsofmeasure.org"
CODES = {"2339-0": "GLUCOSE", "2345-7": "GLUCOSE", "718-7": "HEMOGLOBIN"}
CSV_CODES = {"GLUCOSE": "2339-0", "HEMOGLOBIN": "718-7"}
ID = re.compile(r"[A-Za-z0-9.-]{1,64}")
STATUSES = {"registered", "preliminary", "final", "amended", "corrected", "unknown"}
CSV_SYSTEM = "https://example.org/healthcare-lab/csv"


def resources(doc):
    if not isinstance(doc, dict):
        raise ValueError("Expected an Observation or Bundle object")
    if doc.get("resourceType") == "Observation":
        yield doc
        return
    if doc.get("resourceType") != "Bundle" or doc.get("type") not in (
        "collection", "transaction", "batch", "searchset"
    ):
        raise ValueError("Expected an R4 Observation or supported Bundle")
    entries = doc.get("entry")
    if not isinstance(entries, list) or not entries:
        raise ValueError("Bundle requires a non-empty entry array")
    for entry in entries:
        item = entry.get("resource") if isinstance(entry, dict) else None
        if not isinstance(item, dict) or not isinstance(item.get("resourceType"), str):
            raise ValueError("Invalid Bundle entry.resource")
        yield item


def patient_id(subject):
    ref = subject.get("reference") if isinstance(subject, dict) else None
    if isinstance(ref, str):
        if ref.startswith("urn:uuid:"):
            value = ref.removeprefix("urn:uuid:")
            if re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", value):
                return value
        match = re.fullmatch(r"(?:https?://[^\s]+/)?Patient/([A-Za-z0-9.-]{1,64})", ref)
        if match:
            return match[1]
    if isinstance(subject, dict) and ref is None:
        identifier = subject.get("identifier")
        if isinstance(identifier, dict) and identifier.get("system") == CSV_SYSTEM:
            return clean_string(identifier.get("value"))
    raise ValueError("Expected a Patient reference or Synthea UUID")


def clean_string(value):
    if not isinstance(value, str) or not value.strip() or re.search(r"[\x00-\x1f\ud800-\udfff]", value):
        raise ValueError("Invalid text field")
    return value.strip()


def normalize(obs):
    if obs["resourceType"] != "Observation":
        return None
    concept = obs.get("code")
    coding = concept.get("coding") if isinstance(concept, dict) else None
    if not isinstance(coding, list) or not coding or not all(isinstance(c, dict) for c in coding):
        raise ValueError("Observation requires code.coding")
    matches = {c["code"] for c in coding if c.get("system") == LOINC
               and isinstance(c.get("code"), str) and c["code"] in CODES}
    if not matches:
        return None
    if len(matches) != 1:
        raise ValueError("Conflicting LOINC codes")
    loinc = matches.pop()
    identity = clean_string(obs.get("id"))
    if not ID.fullmatch(identity):
        raise ValueError("Invalid Observation.id")
    status = clean_string(obs.get("status"))
    if status not in STATUSES:
        raise ValueError("Invalid or unsupported Observation.status")
    quantity = obs.get("valueQuantity")
    if not isinstance(quantity, dict) or "comparator" in quantity or "dataAbsentReason" in obs:
        raise ValueError("Expected an exact valueQuantity")
    if any(k.startswith("value") and k != "valueQuantity" for k in obs):
        raise ValueError("Conflicting Observation values")
    value = quantity.get("value")
    if type(value) not in (int, Decimal) or not Decimal(value).is_finite():
        raise ValueError("Expected a finite numeric valueQuantity.value")
    if quantity.get("system", UCUM) != UCUM:
        raise ValueError("Expected a UCUM quantity")
    unit = clean_string(quantity.get("code", quantity.get("unit")))
    if len(unit) > 64:
        raise ValueError("Invalid quantity unit")
    meta = {"id": identity, "status": status, "loinc": loinc}
    if "effectiveDateTime" in obs:
        when = clean_string(obs["effectiveDateTime"])
        if not re.fullmatch(r"[0-9]{4}(?:-[0-9]{2}(?:-[0-9]{2}(?:T[0-9]{2}:[0-9]{2}:[0-9]{2}"
                            r"(?:\.[0-9]+)?(?:Z|[+-](?:(?:0[0-9]|1[0-3]):[0-5][0-9]|14:00)))?)?)?", when):
            raise ValueError("Invalid effectiveDateTime")
        try:
            if "T" in when:
                if datetime.fromisoformat(when).tzinfo is None:
                    raise ValueError
            else:
                datetime.strptime(when, {4: "%Y", 7: "%Y-%m", 10: "%Y-%m-%d"}[len(when)])
        except (ValueError, KeyError):
            raise ValueError("Invalid effectiveDateTime") from None
        meta["effectiveDateTime"] = when
    source = "fhir:" + identity
    identifiers = obs.get("identifier", [])
    if not isinstance(identifiers, list):
        raise ValueError("Expected an identifier array")
    for identifier in identifiers:
        if isinstance(identifier, dict) and identifier.get("system") == CSV_SYSTEM:
            original = clean_string(identifier.get("value"))
            if identity == csv_id(original):
                source = original
    row = {"source_id": source, "patient_id": patient_id(obs.get("subject")),
           "test_code": CODES[loinc], "result": str(value), "unit": unit}
    return row, meta


def import_fhir(content, db, filename, *, channel="fhir"):
    try:
        doc = json.loads(content.decode("utf-8-sig"), use_decimal=True, allow_nan=False)
    except (ValueError, RecursionError, ArithmeticError):
        raise ValueError("Malformed UTF-8 JSON") from None
    counts = dict(imported=0, invalid=0, skipped_duplicates=0, skipped_unsupported=0)
    with db.begin():
        for index, resource in enumerate(resources(doc), 1):
            try:
                item = normalize(resource)
            except ValueError as exc:
                raise ValueError(f"Resource {index}: {exc}") from None
            if item is None:
                counts["skipped_unsupported"] += 1
                continue
            row, meta = item
            save_record(db, row, row["source_id"], counts, fhir_meta=meta)
        if not (counts["imported"] or counts["skipped_duplicates"]):
            raise ValueError("No supported LOINC Observations found")
        db.add(Activity(action="import", channel=channel, outcome="success", filename=filename, **counts))
    return counts


def csv_id(source):
    return str(uuid5(NAMESPACE_URL, CSV_SYSTEM + "/" + source))


def observation(row):
    meta = row.fhir_meta or {}
    identity = meta.get("id") or csv_id(row.source_id)
    code = meta.get("loinc") or CSV_CODES[row.test_code.upper()]
    subject = ({"reference": "Patient/" + row.patient_id} if ID.fullmatch(row.patient_id)
               else {"identifier": {"system": CSV_SYSTEM, "value": row.patient_id}})
    resource = {
        "resourceType": "Observation", "id": identity, "status": meta.get("status", "unknown"),
        "code": {"coding": [{"system": LOINC, "code": code}]},
        "subject": subject,
        "valueQuantity": {"value": Decimal(row.result_raw), "unit": row.unit,
                          "code": row.unit, "system": UCUM},
    }
    if not meta or row.source_id != "fhir:" + identity:
        resource["identifier"] = [{"system": CSV_SYSTEM, "value": row.source_id}]
    if "effectiveDateTime" in meta:
        resource["effectiveDateTime"] = meta["effectiveDateTime"]
    return {"fullUrl": "urn:uuid:" + str(uuid5(NAMESPACE_URL, "Observation/" + identity)),
            "resource": resource}


def export_fhir(db, filename):
    stmt = select(LabRecord).where(LabRecord.status == "valid").order_by(LabRecord.id)
    entries = [observation(row) for row in db.scalars(stmt)]
    bundle = {"resourceType": "Bundle", "type": "collection"}
    if entries:
        bundle["entry"] = entries
    content = json.dumps(bundle, use_decimal=True, allow_nan=False)
    db.add(Activity(action="export", channel="fhir", filename=filename,
                    outcome="success", exported=len(entries)))
    db.commit()
    return content
