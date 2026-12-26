# Testing & Acceptance Verification Report

**Project:** NorthStar Retail Analytics — AI-Powered Autonomous Data Pipeline Recovery & Reliability Platform  
**Generated:** 2026-12-26 13:57:19 UTC  
**Pytest Exit Code:** `0` (`12 passed, 0 failed`)  

---

## 1. Mandatory Technical Acceptance Tests Matrix (AT-01 to AT-08)

| ID | Requirement from Hackathon Brief | Automated Test Function | Key Verified Evidence | Status |
|---|---|---|---|---|
| **AT-01** | Replay one batch twice; target gains 0 duplicate business records | `test_at01_idempotent_batch_replay_no_duplicates` | Run 1: `LOADED_AND_REGISTERED` (`500` rows). Run 2: `SKIPPED_ALREADY_PROCESSED` (`0` duplicates added). | **PASS** |
| **AT-02** | Simulate partial load and demonstrate safe restart / staging recovery | `test_at02_partial_load_safe_restart_recovery` | Before: `320/500` loaded (`180` missing). After: `500/500` loaded, `0` missing, `0` duplicates. | **PASS** |
| **AT-03** | Introduce schema change and show detected difference | `test_at03_schema_drift_detection` | `5` diffs detected: `unit_price → item_unit_price` (renamed), `source_system` (removed), `promo_channel` (added), `quantity` & `discount` (type changed). | **PASS** |
| **AT-04** | Create payment mismatch and show exact reconciliation variance | `test_at04_payment_reconciliation_exact_variance` | Expected `$231,288.22` vs settled `$224,075.41` (Net variance `$7,212.81`, Missing `18`, Mismatched `12`, Dup `9`, Orphan `3`). | **PASS** |
| **AT-05** | Create late-arriving records and handle via watermark/backfill | `test_at05_late_arriving_data_watermark_backfill` | `24/60` (40.0%) late before `2026-12-25T00:00:00Z`. Controlled backfill staged all `24` with `full_history_reload_required=False`. | **PASS** |
| **AT-06** | Post-recovery checks & before/after evidence (≥2 simulations) | `test_at06_post_recovery_checks_all_simulations_before_after` | Executed **all 6** simulations: `5` RESOLVED, `1` PARTIALLY_RESOLVED (INC-03 awaits Finance settlement), `0` OPEN. | **PASS** |
| **AT-07** | Disable AI service; deterministic detection & dashboard still work | `test_at07_ai_disabled_deterministic_console_still_works` | With `ai_enabled=false`, `/api/overview` still returns all `6` incidents, exact SQL impact, and `mode=AI_DISABLED_DETERMINISTIC`. | **PASS** |
| **AT-08** | Example where AI's proposed action is rejected or requires approval | `test_at08_human_approval_gate_and_rejected_ai_proposal` | Unapproved execution raises `PermissionError` (HTTP `403`). `INC03-REJ-1` auto-adjust proposal explicitly logged as `REJECTED`. | **PASS** |

## 2. Additional Safety & Advanced Requirement Tests

| Test Function | Requirement Verified | Status |
|---|---|---|
| `test_extra_a4_malformed_ai_json_rejected` | A4 Pydantic contract catches malformed JSON & missing fields | **PASS** |
| `test_extra_a2_dag_dependency_restart_point` | A2 DAG blocks `reconcile` & `publish_dashboard` when `load` fails | **PASS** |
| `test_extra_raw_files_immutable_sha256` | All `13` raw source files match baseline SHA-256 checksums | **PASS** |
| `test_extra_api_endpoints_smoke` | All 12 FastAPI REST endpoints & SPA root return HTTP `200` | **PASS** |

## 3. Before vs. After Recovery Simulation Evidence (All 6 Incidents)

| Incident | Effectiveness Status | Before Metrics | After Metrics | Recovery Output Artifact |
|---|---|---|---|---|
| **INC-01** | `RESOLVED` | `{"loaded_rows": 320, "expected_rows": 500, "missing_rows": 180, "duplicate_rows": 0, "status": "FAILED"}` | `{"loaded_rows": 500, "expected_rows": 500, "missing_rows": 0, "duplicate_rows": 0, "status": "RESOLVED"}` | `data\recovery\inc01_orders_recovered.csv` |
| **INC-02** | `RESOLVED` | `{"total_rows": 545, "unique_order_ids": 500, "duplicate_rows": 45, "status": "SUCCESS_WITH_WARNINGS"}` | `{"total_rows": 500, "unique_order_ids": 500, "duplicate_rows": 0, "status": "RESOLVED"}` | `data\recovery\inc02_orders_deduped.csv` |
| **INC-03** | `PARTIALLY_RESOLVED` | `{"duplicate_payment_rows": 9, "orphan_payment_rows": 3, "missing_payment_count": 18, "amount_mismatch_count": 12, "net_ledger_variance_usd": 7212.81, "gross_exception_exposure_usd": 14199.95, "status": "FAILED"}` | `{"duplicate_payment_rows": 0, "orphan_payment_rows": 0, "matched_clean_payments": 462, "quarantined_exceptions": 50, "pending_finance_settlement_count": 30, "remaining_variance_usd": 10706.38, "status": "PARTIALLY_RESOLVED"}` | `data\recovery\inc03_payment_exceptions.csv` |
| **INC-04** | `RESOLVED` | `{"schema_differences": 5, "loaded_rows": 0, "rejected_rows": 120, "status": "FAILED"}` | `{"schema_differences": 0, "loaded_rows": 120, "rejected_rows": 0, "status": "RESOLVED"}` | `data\recovery\inc04_orders_aligned.csv` |
| **INC-05** | `RESOLVED` | `{"total_batch_rows": 60, "loaded_rows": 36, "unprocessed_late_rows": 24, "full_history_reload_required": false, "status": "SUCCESS_WITH_WARNINGS"}` | `{"total_batch_rows": 60, "loaded_rows": 60, "unprocessed_late_rows": 0, "backfilled_late_rows": 24, "full_history_reload_required": false, "status": "RESOLVED"}` | `data\recovery\inc05_late_backfill.csv` |
| **INC-06** | `RESOLVED` | `{"checked_rows": 500, "valid_rows": 465, "failed_rows": 35, "failure_rate_pct": 7.0, "quarantined_rows": 0, "status": "SUCCESS_WITH_WARNINGS"}` | `{"checked_rows": 465, "valid_rows": 465, "failed_rows": 0, "failure_rate_pct": 0.0, "quarantined_rows": 35, "status": "RESOLVED"}` | `data\recovery\inc06_clean_orders.csv` |

**Overall A8 Recovery Effectiveness Score:** **91.7%** (`5` RESOLVED, `1` PARTIALLY_RESOLVED, `0` OPEN).

## 4. Prioritised Incident Detection Baseline (A6)

| Rank | Incident | Severity | Rule ID | Affected Records | Financial Exposure | Priority Score |
|---|---|---|---|---|---|---|
| #1 | **INC-01** — Partial Pipeline Load | `CRITICAL` | `RULE-INC-01` | 180 | $78,997.61 | **99.25** |
| #2 | **INC-04** — Schema Drift | `HIGH` | `RULE-INC-04` | 120 | $54,247.28 | **71.65** |
| #3 | **INC-03** — Payment Reconciliation Mismatch | `CRITICAL` | `RULE-INC-03` | 50 | $14,199.95 | **65.54** |
| #4 | **INC-02** — Duplicate Batch After Retry | `HIGH` | `RULE-INC-02` | 45 | $22,930.85 | **54.81** |
| #5 | **INC-06** — Data-Quality Threshold Breach | `HIGH` | `RULE-INC-06` | 35 | $13,399.43 | **50.25** |
| #6 | **INC-05** — Late-Arriving Data | `MEDIUM` | `RULE-INC-05` | 24 | $11,523.08 | **36.00** |

## 5. Raw Source File Integrity Verification (SHA-256)

**All Raw Files Intact:** `True` (13 checked files)

| File | SHA-256 Prefix | Status |
|---|---|---|
| `data_quality_results.csv` | `e9029a787d66` | **INTACT** |
| `inventory_snapshot.csv` | `717307a1c77b` | **INTACT** |
| `orders_batch.csv` | `1a1b479af0c5` | **INTACT** |
| `orders_batch_dq.csv` | `3483eecd96c6` | **INTACT** |
| `orders_batch_drifted.csv` | `ad28140e10f2` | **INTACT** |
| `orders_batch_late.csv` | `a9c38ff37b5d` | **INTACT** |
| `orders_batch_retry_target.csv` | `b7d1313ab175` | **INTACT** |
| `payments_batch.csv` | `2aa5886c2110` | **INTACT** |
| `pipeline_config.json` | `649f633ced08` | **INTACT** |
| `pipeline_logs.csv` | `2a0227f34be4` | **INTACT** |
| `pipeline_runs.csv` | `df60f1d16430` | **INTACT** |
| `pipeline_tasks.csv` | `4ff80328d091` | **INTACT** |
| `schema_contract.json` | `f648af9b4ca2` | **INTACT** |

## 6. Verbatim `pytest -v` Execution Output

```text
============================= test session starts =============================
platform win32 -- Python 3.11.9, pytest-8.2.2, pluggy-1.6.0 -- C:\Users\HP\AppData\Local\Programs\Python\Python311\python.exe
cachedir: .pytest_cache
rootdir: C:\Users\HP\.gemini\antigravity\scratch\Day_06_AI_Powered_Autonomous_Data_Pipeline
plugins: anyio-4.14.2, typeguard-4.6.0
collecting ... collected 12 items

tests/test_acceptance.py::test_at01_idempotent_batch_replay_no_duplicates PASSED [  8%]
tests/test_acceptance.py::test_at02_partial_load_safe_restart_recovery PASSED [ 16%]
tests/test_acceptance.py::test_at03_schema_drift_detection PASSED        [ 25%]
tests/test_acceptance.py::test_at04_payment_reconciliation_exact_variance PASSED [ 33%]
tests/test_acceptance.py::test_at05_late_arriving_data_watermark_backfill PASSED [ 41%]
tests/test_acceptance.py::test_at06_post_recovery_checks_all_simulations_before_after PASSED [ 50%]
tests/test_acceptance.py::test_at07_ai_disabled_deterministic_console_still_works PASSED [ 58%]
tests/test_acceptance.py::test_at08_human_approval_gate_and_rejected_ai_proposal PASSED [ 66%]
tests/test_acceptance.py::test_extra_a4_malformed_ai_json_rejected PASSED [ 75%]
tests/test_acceptance.py::test_extra_a2_dag_dependency_restart_point PASSED [ 83%]
tests/test_acceptance.py::test_extra_raw_files_immutable_sha256 PASSED   [ 91%]
tests/test_acceptance.py::test_extra_api_endpoints_smoke PASSED          [100%]

============================== warnings summary ===============================
tests/test_acceptance.py: 46 warnings
  C:\Users\HP\AppData\Local\Programs\Python\Python311\Lib\site-packages\pandas\core\dtypes\cast.py:1641: DeprecationWarning: np.find_common_type is deprecated.  Please use `np.result_type` or `np.promote_types`.
  See https://numpy.org/devdocs/release/1.25.0-notes.html and the docs for more information.  (Deprecated NumPy 1.25)
    return np.find_common_type(types, [])

tests/test_acceptance.py: 151 warnings
  C:\Users\HP\AppData\Local\Programs\Python\Python311\Lib\site-packages\pandas\core\algorithms.py:522: DeprecationWarning: np.find_common_type is deprecated.  Please use `np.result_type` or `np.promote_types`.
  See https://numpy.org/devdocs/release/1.25.0-notes.html and the docs for more information.  (Deprecated NumPy 1.25)
    common = np.find_common_type([values.dtype, comps_array.dtype], [])

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
====================== 12 passed, 197 warnings in 3.45s =======================
```

## 7. Known Test & Scale Limitations

- Synthetic dataset uses **500 base order rows** (+ retry, drifted, late, and DQ variants) and **494 payment rows**, matching the PDF scale recommendation.
- External LLM calls (`GEMINI_API_KEY` / `OPENAI_API_KEY`) are not exercised in offline CI; the clearly labelled Deterministic Fallback / Demo Mode and A4 malformed-JSON validator are thoroughly tested.
- Minor `DeprecationWarning` messages originate from `pandas 1.5.3` interacting with `numpy 1.26.4` and do not affect numeric accuracy.
