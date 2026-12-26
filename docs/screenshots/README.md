# Output Screenshots — NorthStar Pipeline Reliability & Recovery Platform

All screenshots below are **real rendered captures (1440px wide)** taken directly from the running FastAPI Operational Incident Console via headless Chromium CDP.

| # | Screenshot | What It Demonstrates |
|---|---|---|
| 01 | ![Incident Overview](01_incident_overview.png) | **Incident Overview & A2 DAG** — KPI strip, A6 weighted priority queue (6 incidents), deterministic exposure bar chart, and interactive DAG showing blocked downstream stages & safe restart point. |
| 02 | ![Observability & Logs](02_observability_logs.png) | **Observability & Logs (Mission A)** — Consolidated 7-run metrics table, source-to-loaded ratio bars, mismatch flags, and filterable execution log stream. |
| 03 | ![INC-03 Deep-Dive](03_incident_deep_dive_inc03.png) | **INC-03 Deep-Dive & AI Root-Cause** — Exact Python/SQL payment reconciliation variance (`$7,212.81` net / `$14,199.95` gross), exception breakdown, and validated `FALLBACK_DEMO_MODE` AI JSON diagnosis. |
| 04 | ![INC-04 Schema Drift](04_schema_drift_inc04.png) | **INC-04 Schema Contract Drift (A7)** — Exact diff table reporting `unit_price → item_unit_price` (renamed), `source_system` (removed), `promo_channel` (added), and `quantity`/`discount` (type-changed). |
| 05 | ![INC-05 Watermark](05_watermark_late_data_inc05.png) | **INC-05 Late-Arriving Data (A3)** — Watermark cutoff `2026-12-25T00:00:00Z` isolating `24` late POS_RETAIL records for controlled backfill. |
| 06 | ![AI Disabled Mode](06_ai_disabled_degraded_mode.png) | **AI Disabled Degraded Mode (AT-07)** — Yellow degraded-mode banner proving deterministic rule detection, SQL impact, and dashboard remain 100% functional without AI. |
| 07 | ![Recovery Scorecard](07_recovery_scorecard_and_gate.png) | **Recovery Scorecard (A8), Replay (A1) & Approval Gate (A5)** — All 6 simulations executed (`5 RESOLVED`, `1 PARTIALLY_RESOLVED`), idempotent batch replay result, ordered plan with `REJECTED_UNSAFE`, and human sign-off form. |
| 08 | ![Audit & Integrity](08_audit_trail_and_integrity.png) | **Audit Trail, Batch Registry & Raw Integrity** — Timestamped SQLite approvals & rejected unsafe proposals, `processed_batches` registry, and all 13 raw source files `INTACT` (SHA-256). |
