# How a result reaches the dashboard

[Walkthrough](walkthrough.md) · [API contracts](api.md) · [FHIR scope](fhir.md) · [Accounts](accounts.md)

## System boundaries

```mermaid
flowchart TB
    subgraph Browser
        Offline["Offline HTML + synthetic snapshot"]
        UI["React workspace"]
    end
    subgraph Server
        API["FastAPI / permissions"]
        Query["Search, analytics and exports"]
        UI <-->|HTTP| API
        API --> Query
    end
    subgraph Ingestion
        CSV["CSV reader"]
        FHIR["FHIR R4 mapper"]
        Save["Source ID lookup"]
        Rules["Validation rules"]
        CSV --> Save
        FHIR --> Save
        Save -->|new| Rules
        Save -->|existing| Skip["Count skip"]
    end
    API --> CSV
    API --> FHIR
    CLI["CLI"] --> CSV
    Worker["Scheduled worker"] --> CSV
    Worker --> FHIR
    Rules --> SQL[("SQLite or PostgreSQL")]
    Skip --> Log["Import summary"]
    Rules --> Log
    Log --> SQL
    Query --> SQL
    API -->|accounts| SQL
    Worker --> Quality["Quality report / optional email"]
```

The offline HTML has no connection to the workspace. Its snapshot comes from an isolated build with fictional inputs. The workspace reads current data through the API. CLI and worker processes use database access directly, so API roles do not govern those processes.

## Entity relationship diagram

```mermaid
erDiagram
    lab_records ||--o{ validation_issues : has
    lab_records ||--o{ reviews : tracks
    reviews {
        int id PK
        int record_id FK
        int version
        string stage
        string actor
        text reason
        json payload
        json issues
        datetime created_at
        text original_key UK
    }
    diagnostics {
        int id PK
        string external_id UK
        string patient_id
        string status
        string label
        json sources
    }
    reports {
        int id PK
        datetime created_at
        string actor
        string period
        date start
        date end
        json snapshot
        string scheduled_key UK
    }
    report_schedules {
        int id PK
        string period UK
        date next_run
        int version
    }
    cancer_cases {
        int id PK
        text patient_id
        string category
        date diagnosed
        json events
        int version
    }
    patient_profiles {
        int id PK
        text patient_id UK
        string alias
        int birth_year
        int version
    }
    lab_records {
        int id PK
        text source_id UK
        text patient_id
        text test_code
        text result_raw
        text unit
        string status
        json fhir_meta
        datetime imported_at
    }
    validation_issues {
        int id PK
        int record_id FK
        string code
        text message
    }
    activity {
        int id PK
        datetime created_at
        string action
        string channel
        text filename
        string outcome
        int imported
        int invalid
        int skipped_duplicates
        int skipped_unsupported
        int exported
        text error
        string actor
    }
    lab_users ||--o| account_security : configures
    lab_users ||--o{ login_sessions : opens
    account_security {
        int id PK
        int user_id FK,UK
        text factor
        int last_step
        json recovery
        int failures
        bigint locked_until
        boolean imports
    }
    login_sessions {
        int id PK
        int user_id FK
        int version
        string session_key UK
        string device
        bigint expires
    }
    lab_users {
        int id PK
        string username UK
        text password_hash
        string role
        boolean active
        int version
    }
```

The [integration adapter](integrations.md) resolves each diagnostic result by source ID and checks that the patient ID still matches. The [case register](registry.md) retains the original patient ID and checks current linkage without cascading changes. The [patient directory](patients.md) joins optional profiles by exact patient ID without a foreign key. Issues and reviews reference records. Each review version is unique within its record. A record can fail multiple checks. Counting issue rows would overstate the number of invalid records. Activity captures operation totals, with an optional actor label. There is no per-record link to a batch or user. See [SQLAlchemy models](../app/models.py) for exact types.

## Three design choices

1. **Keep the input value.** A text result in a numeric field remains visible in `result_raw`. The reviewer can inspect the original value alongside the issue code. A structurally unreadable file follows the failure path instead.
2. **Make retries predictable.** The [writer](../app/pipeline.py) checks the source ID before validation. A repeated ID skips even if its value changed. For a missing CSV ID, a digest of the normalised row plus its occurrence number preserves identical rows within one file across retries. Editing that row can produce a new ID. Use the [review queue](reviews.md) to correct an invalid result without replaying a file.
3. **Keep a batch consistent.** CSV rows, their issues and the success event share a transaction. The failure handler rolls back before writing a failure event separately. Concurrent writers can both pass the lookup. The database unique constraint prevents duplicate storage, but a collision can fail a batch. The worker lock coordinates local runs only.

## Access and limits

In account mode the API checks the signed token against the active user and account version. A password change invalidates earlier sessions. Permissions apply to actions across the entire fictional dataset. Activity is an operational history without tamper protection. The FHIR adapter supports a limited Observation subset. A passing check indicates conformity to the configured rules only.

## Verification

Run the [project checks](../README.md) and inspect [CI](../.github/workflows/ci.yml). The [account tests](../tests/test_accounts.py) exercise access boundaries. The [browser checks](../frontend/demo.test.mjs) use the packaged snapshot. The [automation guide](automation.md) covers worker operations and recovery.
