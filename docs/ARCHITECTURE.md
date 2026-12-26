# System Architecture — NorthStar Pipeline Reliability & Recovery Platform

![Architecture Diagram](architecture_diagram.png)

## 1. Seven-Layer Operational Blueprint

| Layer | Module(s) | Responsibility | Key Output |
|---|---|---|---|
| **1. Input & Staging Layer** | `app/data_generator.py`, `data/raw/` | Load immutable CSV/JSON metadata, batches, logs, DQ results, and schema contract; track SHA-256 checksums. | Normalised run & batch records + integrity baseline |
| **2. Deterministic Rules Engine** | `app/observability.py`, `app/rules_engine.py`, `app/impact.py`, `app/drift_detector.py`, `app/watermark.py` | Execute Missions A, B, D plus A3/A6/A7 using pure Python & SQLite SQL — never AI math. | Ranked incident candidates, severity, exact impact & variance |
| **3. AI Diagnosis Layer (Guarded)** | `app/ai_assistant.py` | Supply scoped context (logs + metrics + rule results) to LLM or clearly labelled Fallback / Demo Mode. Validate JSON via Pydantic (A4). | Structured `AIAnalysisContract` JSON |
| **4. Recovery Planner & DAG** | `app/recovery_planner.py`, `app/dag.py` | Represent pipeline stage dependencies (A2), blocked downstream stages, safe restart points, and ordered recovery steps (Mission E). | Recovery plan labelled `SAFE_AUTO_CHECK`, `REQUIRES_HUMAN_APPROVAL`, or `REJECTED_UNSAFE` |
| **5. Human-Gated Simulation Layer** | `app/recovery_simulator.py` | Require explicit human approval (A5), enforce idempotent batch registry (A1), run reversible local simulations into `data/recovery/`. | Recovered staging artifacts & SQLite audit entries |
| **6. Verification & Scorecard Layer** | `app/verifier.py` | Rerun checks on before/after metrics (Mission F) and compute incident effectiveness status (A8). | `RESOLVED` / `PARTIALLY_RESOLVED` / `OPEN` scorecard |
| **7. UI & Control Plane** | `app/main.py`, `static/`, `app/database.py` | FastAPI backend + zero-CDN dark-slate Operational Incident Console SPA backed by SQLite control DB. | Live incident console with AI toggle & audit view |

## 2. Logical Dataflow Diagram (Mermaid)

```mermaid
flowchart LR
    RAW["data/raw/ (Immutable CSV/JSON + Schema Contract)"] --> OBS["Observability Engine (Mission A)"]
    RAW --> DET["Deterministic Rules & SQL Impact (Missions B & D)"]
    DET --> DAG["DAG & Recovery Planner (A2 + Mission E)"]
    DET --> AI["AI Root-Cause Assistant (Mission C + A4)"]
    AI -. "Advisory JSON Only (No Exec)" .-> DAG
    DAG --> GATE{"Human Approval Gate (A5)"}
    GATE -- "Rejected" --> AUDIT["SQLite Audit Trail"]
    GATE -- "Approved" --> SIM["Controlled Recovery Simulator (Mission F + A1)"]
    SIM --> REC["data/recovery/ & Staging Tables"]
    REC --> VER["Verification & Scorecard (A8)"]
    VER --> UI["Operational Incident Console SPA"]
    AUDIT --> UI
    OBS --> UI
```

## 3. SQLite Control & Audit Schema (`data/reliability.db`)

- `processed_batches` (**A1**): `batch_id (PK)`, `pipeline_name`, `run_id`, `record_count`, `checksum`, `status`, `processed_at`
- `watermarks` (**A3**): `pipeline_name (PK)`, `last_successful_event_ts`, `last_batch_id`, `updated_at`
- `audit_trail` (**A5**): `audit_id (PK)`, `incident_id`, `action_id`, `action_name`, `decision`, `approver_name`, `approver_role`, `reason`, `input_batch`, `before_metrics`, `after_metrics`, `timestamp`
- `recovery_state` (**A8**): `incident_id (PK)`, `status`, `approved_by`, `approved_at`, `executed_at`, `output_path`, `before_json`, `after_json`, `effectiveness_status`
- `raw_checksums`: Baseline SHA-256 hashes of every file in `data/raw/`
- `app_settings`: Runtime toggles (including `ai_enabled` for degraded-mode testing)

## 4. Safety & Design Guarantees

1. **Zero AI Direct Execution**: The LLM/fallback assistant only emits structured advisory JSON; it has zero access to SQL, shell, or file mutation tools.
2. **Deterministic Numeric Integrity**: Counts, duplicates, reconciliation variances, and financial exposures are computed strictly in Python/Pandas/SQLite.
3. **Immutable Raw Inputs**: Recovery artifacts are written exclusively to `data/recovery/` and isolated SQLite staging tables; SHA-256 checks prove zero mutation of `data/raw/`.
4. **Explicit Human Governance**: Unapproved state-changing requests return HTTP `403`. Unsafe AI proposals (e.g., auto-adjusting payments or truncating tables) are permanently marked `REJECTED_UNSAFE`.
5. **Graceful AI Degradation**: Toggling the AI service off keeps 100% of monitoring, detection, metrics, reconciliation, recovery, and audit functionality operational.
