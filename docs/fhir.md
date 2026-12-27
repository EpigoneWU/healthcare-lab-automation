# Synthetic lab observations in FHIR R4

This adapter reads a numeric subset of [HL7 R4 Observation](https://hl7.org/fhir/R4/observation.html) and [Bundle](https://hl7.org/fhir/R4/bundle.html). It does not implement a FHIR server, clinical interpretation, patient matching or full profile validation. Use fictional data only.

For linked Patient, Observation and DiagnosticReport collections, use the separate [Integrations workspace](integrations.md).

## Try a round trip

Start the application as described in the [README](../README.md). Use the dashboard file picker to upload [the sample](../data/synthetic_observations.json). On an empty database, expect two valid imports. Select **Export valid (FHIR)** and upload the downloaded JSON again. Both records should be skipped as duplicates. The audit log shows the import and export counts.

For a protected API, run from the repository root with the token in your shell environment. Omit the authorization header for local anonymous SQLite.

```bash
curl -fsS -H "Authorization: Bearer $LAB_ACCESS_TOKEN" \
  -F file=@data/synthetic_observations.json http://127.0.0.1:8000/api/fhir/import
curl -fsS -H "Authorization: Bearer $LAB_ACCESS_TOKEN" \
  http://127.0.0.1:8000/api/fhir/export -o /tmp/lab-observations.json
```

## Mapping assumptions

| LOINC | Local test | Expected UCUM unit |
|---|---|---|
| [2339-0](https://loinc.org/2339-0/) | GLUCOSE, blood | mg/dL |
| [2345-7](https://loinc.org/2345-7/) | GLUCOSE, serum or plasma | mg/dL |
| [718-7](https://loinc.org/718-7/) | HEMOGLOBIN, blood | g/dL |

FHIR imports retain the original supported LOINC code. For this synthetic CSV dataset only, the demo assumes blood specimens for GLUCOSE and HEMOGLOBIN and uses status `unknown`. The CSV schema does not establish specimen type or clinical status. Do not use this assumption for real observations.

## Import behavior

- Send one UTF-8 JSON file up to 5 MiB. The endpoint accepts an Observation or a collection, transaction, batch or searchset Bundle. It extracts observations only and never executes transaction requests.
- Supported fields include a FHIR logical ID, status, LOINC coding, Patient reference or Synthea UUID, optional effectiveDateTime and numeric valueQuantity. Use UCUM codes when supplied. Comparators and nonnumeric measurements are outside the adapter. No unit conversion takes place.
- Non-Observation resources and unsupported codes increment `skipped_unsupported`. Files with no supported observations return 400. A malformed supported observation rolls back the entire import. Incorrect units and negative demo results are stored with validation issues and excluded from FHIR export.
- A single source namespace is assumed. FHIR IDs use a reserved `fhir:` prefix internally. The first occurrence wins, including when later files contain changed values. No record updates or version reconciliation occur.
- The app stores normalized lab fields, the original logical ID, status, LOINC and optional observation time. It does not retain the entire input, patient demographics or linked encounters. Subject references are normalized to local IDs. Exports do not recreate the original clinical context.
- Export returns a collection Bundle with all valid records across pages. CSV records receive deterministic logical IDs and an identifier for duplicate detection on reimport. An empty export omits the entry array. The API and dashboard use the same access controls as CSV.
- Alembic revision 002 adds optional observation metadata and an unsupported-resource count. Existing rows remain CSV records. Back up the database before upgrading.

## Reproduce with Synthea

The small fixture adapts glucose and hemoglobin quantities and timestamps from the [Synthea November 2021 R4 sample archive](https://synthetichealth.github.io/synthea-sample-data/downloads/synthea_sample_data_fhir_r4_nov2021.zip), with replacement IDs and simplified references. To test a mixed transaction, extract a patient JSON file under 5 MiB containing a supported code and upload it directly. Use a disposable database for experiments.
