"""Strict, local, linked-resource import alongside the legacy Observation adapter."""
from datetime import date
from typing import Literal

import simplejson as json
from fastapi import Depends, File, HTTPException, Query, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from . import fhir
from .auth import authorize, importer
from .models import Activity, Diagnostic, LabRecord, PatientProfile, utc_now
from .patients import reader, utc
from .pipeline import save_record, record_failure


def sample():
    subject = {"reference": "Patient/DEMO-16"}
    observations = [
        {"resourceType": "Observation", "id": "demo16-" + code, "status": "final",
         "subject": subject, "code": {"coding": [{"system": fhir.LOINC, "code": code}]},
         "valueQuantity": {"value": value, "unit": unit, "code": unit, "system": fhir.UCUM}}
        for code, value, unit in [("2339-0", 84, "mg/dL"), ("718-7", 12, "g/dL")]]
    resources = [{"resourceType": "Patient", "id": "DEMO-16", "birthDate": "1990"},
                 *observations,
                 {"resourceType": "DiagnosticReport", "id": "panel-16", "status": "final",
                  "code": {"text": "Synthetic panel"}, "subject": subject,
                  "result": [{"reference": "Observation/" + o["id"]} for o in observations]}]
    return {"resourceType": "Bundle", "type": "collection",
            "entry": [{"resource": r} for r in resources]}


def reference(obj, kind):
    value = obj.get("reference") if isinstance(obj, dict) else None
    prefix = kind + "/"
    if not isinstance(value, str) or not value.startswith(prefix) or not fhir.ID.fullmatch(value[len(prefix):]):
        raise ValueError(f"Expected relative {kind}/id reference")
    return value[len(prefix):]


def birth_year(resource):
    value = resource.get("birthDate")
    if value is None:
        return None
    try:
        if not isinstance(value, str) or len(value) not in (4, 7, 10):
            raise ValueError
        parsed = date.fromisoformat(value + {4: "-01-01", 7: "-01", 10: ""}[len(value)])
        if parsed.isoformat()[:len(value)] != value or parsed.year < 1900 or parsed > utc_now().date():
            raise ValueError
        return parsed.year
    except ValueError:
        raise ValueError("Invalid Patient.birthDate") from None


def parse(content):
    try:
        doc = json.loads(content.decode("utf-8-sig"), use_decimal=True, allow_nan=False)
    except (ValueError, RecursionError, ArithmeticError):
        raise ValueError("Malformed UTF-8 JSON") from None
    if not isinstance(doc, dict) or doc.get("resourceType") != "Bundle" or doc.get("type") != "collection":
        raise ValueError("Expected a collection Bundle")
    entries = doc.get("entry")
    if not isinstance(entries, list) or not 1 <= len(entries) <= 500:
        raise ValueError("Expected 1 to 500 Bundle entries")
    index = {"Patient": {}, "Observation": {}, "DiagnosticReport": {}}
    for n, entry in enumerate(entries, 1):
        item = entry.get("resource") if isinstance(entry, dict) else None
        kind = item.get("resourceType") if isinstance(item, dict) else None
        if not isinstance(kind, str) or kind not in index:
            raise ValueError(f"Entry {n}: Unsupported resource")
        key = item.get("id")
        if not isinstance(key, str) or not fhir.ID.fullmatch(key) or key in index[kind]:
            raise ValueError(f"Entry {n}: Invalid or repeated {kind}.id")
        index[kind][key] = (n, item)
    return index


def ingest(db, content, name, profiles):
    items = parse(content)
    counts = dict(imported=0, invalid=0, skipped_duplicates=0)
    created = reports = 0
    observations = {}
    linked = set()
    with db.begin():
        try:
            for oid, (n, obs) in items["Observation"].items():
                pid = reference(obs.get("subject"), "Patient")
                if pid not in items["Patient"]:
                    raise ValueError("Missing Patient in this Bundle")
                item = fhir.normalize(obs)
                if item is None:
                    raise ValueError("Unsupported Observation coding")
                row, meta = item
                source = row["source_id"]
                if source != "fhir:" + oid:
                    raise ValueError("CSV round trips use the original FHIR uploader")
                previous = db.scalar(select(LabRecord).where(LabRecord.source_id == source))
                if previous and (previous.patient_id != pid or previous.fhir_meta != meta or
                                 previous.result_raw != row["result"] or previous.unit != row["unit"] or
                                 previous.test_code != row["test_code"]):
                    raise ValueError("Observation conflicts with a stored record")
                save_record(db, row, source, counts, fhir_meta=meta)
                observations[oid] = pid
                linked.add(pid)
            for pid, (n, patient) in items["Patient"].items():
                if pid not in linked:
                    raise ValueError("Patient has no linked Observation")
                if profiles:
                    year = birth_year(patient)
                    if not db.scalar(select(PatientProfile.id).where(PatientProfile.patient_id == pid)):
                        db.add(PatientProfile(patient_id=pid, alias="", birth_year=year))
                        created += 1
            for rid, (n, report) in items["DiagnosticReport"].items():
                pid = reference(report.get("subject"), "Patient")
                results = report.get("result")
                if not isinstance(results, list) or not results or len(results) > 500:
                    raise ValueError("Expected 1 to 500 result references")
                ids = [reference(r, "Observation") for r in results]
                if len(set(ids)) != len(ids) or any(observations.get(i) != pid for i in ids):
                    raise ValueError("Repeated, missing or cross-patient result reference")
                status = fhir.clean_string(report.get("status"))
                code = report.get("code")
                label = fhir.clean_string(code.get("text") if isinstance(code, dict) else None)
                if status not in fhir.STATUSES or len(label) > 160:
                    raise ValueError("Unsupported report status or label")
                values = dict(patient_id=pid, label=label, status=status, sources=["fhir:" + i for i in ids])
                old = db.scalar(select(Diagnostic).where(Diagnostic.external_id == rid))
                if old and any(getattr(old, k) != v for k, v in values.items()):
                    raise ValueError("DiagnosticReport conflicts with a stored report")
                if not old:
                    db.add(Diagnostic(external_id=rid, **values))
                    reports += 1
        except ValueError as exc:
            raise ValueError(f"Entry {n}: {exc}") from None
        db.add(Activity(action="import", filename=name, outcome="success", channel="linked", **counts))
    return dict(**counts, patients=len(linked), profiles=created, reports=reports)


def register(api, get_db, page, max_bytes):
    @api.get("/integration/status", dependencies=[Depends(reader)])
    def status(db=Depends(get_db)):
        db.execute(select(Diagnostic.id).limit(1))
        return dict(checked=utc_now(), codes=fhir.CODES)

    @api.get("/integration/example", dependencies=[Depends(reader)])
    def example():
        return sample()

    @api.post("/integration/import", dependencies=[Depends(importer)])
    async def upload(file: UploadFile = File(...), mapping: Literal["id", "profile"] = "id",
                     current=Depends(reader), db=Depends(get_db)):
        name = "linked-bundle.json"
        try:
            if mapping == "profile":
                authorize(current, {"admin"})
            raw = (file.filename or "").replace("\\", "/").split("/")[-1]
            if not raw.lower().endswith(".json"):
                raise ValueError("Choose a JSON file")
            name = "".join(c for c in raw if c.isprintable())[:160] or name
            content = await file.read(max_bytes + 1)
            if len(content) > max_bytes:
                record_failure(db, name, "linked", "Bundle exceeds 5 MiB")
                raise HTTPException(413, "Bundle exceeds 5 MiB")
            return ingest(db, content, name, mapping == "profile")
        except (ValueError, IntegrityError) as exc:
            detail = str(exc) if isinstance(exc, ValueError) else "Concurrent import. Retry this file."
            record_failure(db, name, "linked", detail)
            raise HTTPException(422 if isinstance(exc, ValueError) else 409, detail) from None
        finally:
            await file.close()

    @api.get("/integration/batches", dependencies=[Depends(reader)])
    def batches(response: Response, limit: int = Query(25, ge=1, le=100),
                offset: int = Query(0, ge=0), db=Depends(get_db)):
        stmt = select(Activity).where(Activity.channel == "linked").order_by(Activity.id.desc())
        return [dict(id=a.id, name=a.filename, actor=a.actor, time=utc(a.created_at), error=a.error,
                     imported=a.imported, invalid=a.invalid, duplicates=a.skipped_duplicates)
                for a in page(stmt, db, response, limit, offset)]

    @api.get("/integration/reports", dependencies=[Depends(reader)])
    def diagnostics(response: Response, limit: int = Query(25, ge=1, le=100),
                    offset: int = Query(0, ge=0), db=Depends(get_db)):
        rows = page(select(Diagnostic).order_by(Diagnostic.id.desc()), db, response, limit, offset)
        result = []
        for report in rows:
            records = db.scalars(select(LabRecord).where(LabRecord.source_id.in_(report.sources),
                                                        LabRecord.patient_id == report.patient_id))
            links = {r.source_id: dict(test=r.test_code, result=r.result_raw, unit=r.unit,
                                       status=r.status) for r in records}
            result.append(dict(id=report.external_id, patient=report.patient_id, label=report.label,
                               status=report.status, results=[dict(source=s, record=links.get(s))
                                                              for s in report.sources]))
        return result
