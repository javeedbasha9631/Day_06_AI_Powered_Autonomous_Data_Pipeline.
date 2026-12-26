# Project Report — AI-Powered Autonomous Data Pipeline Recovery & Reliability Platform

**Hackathon:** Model Hackathon – Day 06 (26 December 2026)  
**Client Scenario:** NorthStar Retail Analytics  
**Repository:** [Day_06_AI_Powered_Autonomous_Data_Pipeline.](https://github.com/javeedbasha9631/Day_06_AI_Powered_Autonomous_Data_Pipeline.)

---

## 1. Executive Summary

NorthStar Retail Analytics runs daily ETL pipelines ingesting orders, payments, inventory, and delivery events. Executive morning dashboards experienced **incomplete revenue**, **duplicate orders**, and **delayed delivery metrics**.

This platform delivers a production-style **Operational Incident Console** that:
- Consolidates run metadata, task timings, logs, and data-quality checks across 7 pipeline runs.
- Detects **all 6 incident scenarios (`INC-01`–`INC-06`)** using deterministic Python/SQL rules (never AI guesswork).
- Quantifies **exact business impact & financial reconciliation variance** purely in Python/SQLite.
- Provides an **evidence-grounded AI Root-Cause Assistant** with strict Pydantic JSON contract validation (`A4`) and a clearly labelled **Fallback / Demo Mode** that stays 100% functional even when AI is disabled.
- Enforces **dependency-aware DAG recovery (`A2`)**, **idempotent batch replay (`A1`)**, **watermark-scoped backfill (`A3`)**, **schema contract drift detection (`A7`)**, and an **explicit human approval gate with audit trail (`A5`)**.
- Simulates **all 6 safe, local, reversible recoveries** into `data/recovery/` while verifying raw source files remain **100% immutable via SHA-256**, and scores outcomes honestly via the **Recovery Effectiveness Scorecard (`A8`)**.

---

## 2. Core Engineering Missions Completed (A–F)

| Mission | Component | Implementation Highlights |
|---|---|---|
| **Mission A — Pipeline Observability** | `app/observability.py` | Consolidates runs, tasks, logs, and DQ checks; calculates durations, read/written/rejected/loaded ratios, failure stage, incomplete stages, and count mismatches. |
| **Mission B — Incident Detection & Severity** | `app/rules_engine.py` | 6 deterministic rules (`RULE-INC-01`..`RULE-INC-06`) mapped to documented `CRITICAL`/`HIGH`/`MEDIUM`/`LOW` thresholds with full log/DQ evidence. |
| **Mission C — AI Root-Cause Assistant** | `app/ai_assistant.py` | Supports live Gemini/OpenAI via env vars (zero hardcoded secrets) + clearly labelled `FALLBACK_DEMO_MODE` / `AI_DISABLED_DETERMINISTIC`. Hypotheses strictly labelled `[HYPOTHESIS]`. |
| **Mission D — Business Impact Assessment** | `app/impact.py` | Pure Python + SQLite SQL computes missing orders, duplicates, payment variances, affected products, delayed records, and at-risk dashboard KPIs. |
| **Mission E — Recovery Planner** | `app/recovery_planner.py` | Step-by-step plans with purpose, precondition, expected result, risk, rollback, and safety labels (`SAFE_AUTO_CHECK`, `REQUIRES_HUMAN_APPROVAL`, `REJECTED_UNSAFE`). |
| **Mission F — Recovery Simulation & Verification** | `app/recovery_simulator.py`, `app/verifier.py` | Executes all 6 reversible simulations into `data/recovery/` and isolated SQLite staging tables; reruns checks and compares before/after metrics. |

---

## 3. Incident Scenario Pack Outcomes (`INC-01` to `INC-06`)

| Rank | ID | Incident Type | Run ID | Severity | Key Deterministic Finding | Recovery Action & Post-Verification |
|---|---|---|---|---|---|---|
| **#1** | `INC-01` | Partial Pipeline Load | `RUN-20261226-01` | `CRITICAL` | `320/500` rows loaded (`180` missing after `DB_CONN_RESET` at load stage). Exposure: **$78,997.61** | Atomic staging-table safe restart → `500/500` loaded, `0` missing, `0` duplicates (`RESOLVED`) |
| **#2** | `INC-04` | Schema Drift | `RUN-20261226-04` | `HIGH` | `5` contract diffs: `unit_price → item_unit_price`, `source_system` removed, `promo_channel` added, `quantity`/`discount` stringified. Exposure: **$54,247.28** | Compatibility mapping adapter → `120` rows conformed, `0` schema diffs (`RESOLVED`) |
| **#3** | `INC-03` | Payment Reconciliation Mismatch | `RUN-20261226-03` | `CRITICAL` | Expected `$231,288.22` vs raw settled `$224,075.41` (Net variance `$7,212.81`; `18` missing, `12` mismatched, `8` failed/pending, `9` dup, `3` orphan). Exposure: **$14,199.95** | Quarantined dup/orphan/bad payments; honestly kept **`PARTIALLY_RESOLVED`** pending Finance bank settlement |
| **#4** | `INC-02` | Duplicate Batch After Retry | `RUN-20261226-02` | `HIGH` | `545` rows / `500` unique `order_id`s (`45` duplicate rows from non-idempotent retry). Exposure: **$22,930.85** | Deduplicated on `order_id` + registered `BATCH-ORD-102` → `500` unique rows (`RESOLVED`) |
| **#5** | `INC-06` | DQ Threshold Breach | `RUN-20261226-06` | `HIGH` | `35/500` failures (`7.0%` vs `2.0%` max): `14` bad dates, `12` missing/unknown FKs, `9` negative qty. Exposure: **$13,399.43** | Quarantined `35` invalid rows & promoted `465` clean rows → `0.0%` failure rate (`RESOLVED`) |
| **#6** | `INC-05` | Late-Arriving Data | `RUN-20261226-05` | `MEDIUM` | `24/60` (`40.0%`) POS_RETAIL rows older than watermark `2026-12-25T00:00:00Z`. Exposure: **$11,523.08** | Controlled watermark-scoped backfill (`24` rows only, no full reload) (`RESOLVED`) |

**Total Quantified Revenue Exposure:** `$195,298.20` across `454` affected records.  
**A8 Recovery Effectiveness Score:** **`91.7%`** (`5 RESOLVED`, `1 PARTIALLY_RESOLVED`, `0 OPEN`).

---

## 4. All 8 Advanced Requirements Implemented (Brief Requires Any 3)

| Code | Requirement | Evidence in Repository |
|---|---|---|
| **A1** | Idempotent Batch Processing | SQLite `processed_batches` registry + `/api/idempotent-replay-demo` + `AT-01` |
| **A2** | Dependency-Aware Recovery | Pipeline DAG (`app/dag.py`) + interactive Overview DAG highlighting blocked stages & restart point |
| **A3** | Watermark & Backfill Handling | SQLite `watermarks` table (`app/watermark.py`) + scoped backfill for `INC-05` + `AT-05` |
| **A4** | AI Output Structured Contract | Pydantic `AIAnalysisContract` (`app/ai_assistant.py`) + malformed-JSON unit test |
| **A5** | Human Approval Gate & Audit Trail | Mandatory `human_approved=True` gate (HTTP `403` otherwise) + SQLite `audit_trail` + rejection of unsafe AI proposals |
| **A6** | Incident Prioritisation | Transparent formula `0.40×Severity + 0.25×AffectedRows + 0.20×Exposure + 0.15×Criticality` |
| **A7** | Drift Detection | `app/drift_detector.py` comparing against `schema_contract.json` (`added`, `removed`, `renamed`, `type_changed`) |
| **A8** | Recovery Effectiveness Scorecard | `app/verifier.py` live scorecard (`RESOLVED` / `PARTIALLY_RESOLVED` / `OPEN`) |

---

## 5. Safety & Governance Verification

- **No AI Direct Execution:** LLM/fallback outputs only advisory JSON; zero SQL/shell/file tool access.
- **No Hardcoded Credentials:** Optional `GEMINI_API_KEY` / `OPENAI_API_KEY` read strictly from environment variables (`.env.example` committed, `.env` gitignored).
- **Immutable Raw Data:** All 13 synthetic files in `data/raw/` match their baseline SHA-256 digests before and after every recovery simulation.
- **Explicit Rejection Example:** `INC03-REJ-1` (*AI-Suggested Auto-Adjust Payment Amounts to Match Orders*) is explicitly blocked by policy and logged as `REJECTED` in `audit_trail`.
- **Graceful Degradation:** Disabling AI via the sidebar toggle or `POST /api/ai/toggle` preserves 100% of deterministic monitoring, metrics, and incident console functionality (`AT-07`).

---

## 6. Architecture, Screenshots, Video & Testing Links

- **Architecture Diagram:** [docs/architecture_diagram.png](architecture_diagram.png) & [docs/ARCHITECTURE.md](ARCHITECTURE.md)
- **Output Screenshots (8 views):** [docs/screenshots/](screenshots/)
- **HD Demo Walkthrough Video:** [docs/demo/demo_walkthrough.mp4](demo/demo_walkthrough.mp4)
- **Testing & Acceptance Report:** [docs/TESTING_REPORT.md](TESTING_REPORT.md) (`12/12 PASSED`)

---

## 7. Team / Individual Contribution Summary

*(Per hackathon brief deliverable requirement — tailored for single-author or team explanation)*

| Role | Scope & Modules Owned | Evidence |
|---|---|---|
| **Pipeline / Data Engineer** | Synthetic dataset (`orders`, `payments`, `inventory`, drifted/late/DQ batches), `schema_contract.json`, `pipeline_config.json`, SHA-256 integrity baseline | `app/data_generator.py`, `data/raw/*` |
| **Reliability Engineer** | Observability consolidation, 6 deterministic detection rules, severity matrix, SQL/Python impact & reconciliation, DAG, drift, watermark | `app/observability.py`, `app/rules_engine.py`, `app/impact.py`, `app/dag.py`, `app/drift_detector.py`, `app/watermark.py` |
| **AI Engineer** | Scoped-context AI diagnosis, live LLM integration + Fallback/Demo Mode, Pydantic A4 structured JSON contract & malformed-output handling | `app/ai_assistant.py` |
| **Recovery / UI Engineer** | Recovery planner, human approval gate, all 6 local reversible simulations, post-recovery verification scorecard, Operational Incident Console SPA | `app/recovery_planner.py`, `app/recovery_simulator.py`, `app/verifier.py`, `app/main.py`, `static/*` |
| **QA / Audit & Documentation** | 12 automated `pytest` tests (`AT-01`–`AT-08` + extras), audit trail, architecture diagram, screenshots, HD demo video, reports | `tests/test_acceptance.py`, `scripts/*`, `docs/*` |

**Author:** Javeed Basha (`javeedbasha9631`) — End-to-end architecture, implementation, testing, and documentation.

---

## 8. Known Limitations & Future Roadmap

1. **Scale Simulation:** Local synthetic dataset uses `500` base orders and `494` payments on SQLite for fast reproducible hackathon execution. Production deployment would connect to PostgreSQL/Snowflake/BigQuery via read-only observability roles.
2. **External Payment Settlement:** `INC-03` intentionally remains `PARTIALLY_RESOLVED` because missing (`18`) and underpaid (`12`) payments require genuine bank/PSP settlement confirmation rather than synthetic adjustment.
3. **Authentication:** Local demo console has no multi-user SSO; production rollout should add OIDC/RBAC so only authorized Finance/DRE leads can approve respective recovery tiers.
