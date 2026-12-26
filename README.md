# NorthStar Retail Analytics — AI-Powered Autonomous Data Pipeline Recovery & Reliability Platform

> **Model Hackathon – Day 06 (26 December 2026)**  
> An operational **Data Reliability Engineering (DRE) Incident Console** that inspects pipeline runs, tasks, logs, data-quality checks, and reconciliations; detects all **6 incident scenarios (`INC-01`–`INC-06`)** deterministically; explains root causes safely with AI (or clearly labelled Fallback/Demo Mode); plans human-gated recoveries; executes **6 local, reversible staging simulations**; and verifies before/after consistency.

---

## Quick Submission Links

| Deliverable | Link |
|---|---|
| **Project Folder (Repository)** | https://github.com/javeedbasha9631/Day_06_AI_Powered_Autonomous_Data_Pipeline. |
| **Project Report** | https://github.com/javeedbasha9631/Day_06_AI_Powered_Autonomous_Data_Pipeline./blob/main/docs/PROJECT_REPORT.md |
| **Demo Video (HD MP4)** | https://github.com/javeedbasha9631/Day_06_AI_Powered_Autonomous_Data_Pipeline./blob/main/docs/demo/demo_walkthrough.mp4 |
| **Architecture Diagram (PNG)** | https://github.com/javeedbasha9631/Day_06_AI_Powered_Autonomous_Data_Pipeline./blob/main/docs/architecture_diagram.png |
| **Output Screenshots (8 Views)** | https://github.com/javeedbasha9631/Day_06_AI_Powered_Autonomous_Data_Pipeline./tree/main/docs/screenshots |
| **Testing & Acceptance Report** | https://github.com/javeedbasha9631/Day_06_AI_Powered_Autonomous_Data_Pipeline./blob/main/docs/TESTING_REPORT.md |

---

## Key Capabilities

- **6 Deterministic Incident Detection Rules:** `INC-01` Partial Pipeline Load · `INC-02` Duplicate Batch After Retry · `INC-03` Payment Reconciliation Mismatch · `INC-04` Schema Drift · `INC-05` Late-Arriving Data · `INC-06` Data-Quality Threshold Breach
- **All 6 Core Missions (A–F):** Observability Engine, Rules & Severity Matrix, AI Root-Cause Assistant (with fallback mode), Deterministic Python/SQL Impact, Ordered Recovery Planner, Controlled Recovery Simulator & Post-Recovery Verifier
- **All 8 Advanced Requirements (A1–A8):** Idempotent Batch Registry (`A1`), Dependency-Aware DAG Recovery (`A2`), Watermark & Controlled Backfill (`A3`), Strict Pydantic AI JSON Contract (`A4`), Human Approval Gate & Audit Trail (`A5`), Weighted Incident Prioritisation (`A6`), Schema Contract Drift Detection (`A7`), Recovery Effectiveness Scorecard (`A8`)
- **All 8 Mandatory Acceptance Tests (`AT-01`–`AT-08`)** automated with `pytest` (**`12/12 PASSED`**)
- **Strict Safety Constraints:** Zero direct AI SQL/shell execution · zero hardcoded secrets · immutable raw inputs verified with SHA-256 · explicit human approval gate (HTTP `403` otherwise) · 100% deterministic functionality with AI disabled

---

## Architecture Preview

![Architecture Diagram](docs/architecture_diagram.png)

---

## Setup & Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. (Optional) Configure external LLM key; works offline in Fallback/Demo Mode by default
cp .env.example .env

# 3. (Optional) Regenerate synthetic input package & SQLite baseline
python -m app.data_generator

# 4. Run the Operational Incident Console
uvicorn app.main:app --reload --port 8000
# Open http://127.0.0.1:8000 in your browser

# 5. Run all 12 automated acceptance & safety tests
pytest -v
```

---

## Repository Structure

```text
Day_06_AI_Powered_Autonomous_Data_Pipeline/
├── app/                     # FastAPI backend + all deterministic & AI modules
│   ├── main.py              # REST API + static SPA server
│   ├── config.py            # Thresholds, weights, env config (no hardcoded secrets)
│   ├── database.py          # SQLite control tables (A1, A3, A5, A8, SHA-256)
│   ├── data_generator.py    # Reproducible synthetic dataset generator
│   ├── observability.py     # Mission A: consolidated run/task/log/DQ view
│   ├── rules_engine.py      # Mission B + A6: 6 rules, severity & priority score
│   ├── impact.py            # Mission D: deterministic Python/SQL impact & recon
│   ├── drift_detector.py    # A7: schema contract drift detection
│   ├── dag.py               # A2: pipeline DAG & dependency-aware restart
│   ├── watermark.py         # A3: watermark tracking & late-data detection
│   ├── ai_assistant.py      # Mission C + A4: structured AI JSON + fallback mode
│   ├── recovery_planner.py  # Mission E: ordered plans + safety labels
│   ├── recovery_simulator.py# Mission F + A1 + A5: 6 safe local simulations
│   └── verifier.py          # Mission F + A8: before/after verification scorecard
├── static/                  # Zero-CDN Operational Incident Console (HTML/CSS/JS)
├── data/
│   ├── raw/                 # Immutable synthetic input CSVs & JSON contracts
│   └── recovery/            # Isolated local recovery/quarantine outputs
├── tests/
│   └── test_acceptance.py   # AT-01..AT-08 + A2, A4, SHA-256, API smoke tests
├── scripts/                 # Diagram, screenshot, video & test report generators
└── docs/                    # Project Report, Testing Report, Architecture, Demo & Screenshots
```

---

## Known Limitations

- Uses a local synthetic dataset (`500` base orders, `494` payments) backed by SQLite for safe offline reproducibility.
- `INC-03` intentionally stops at **`PARTIALLY_RESOLVED`** because missing/underpaid payments require real Finance/PSP settlement proof rather than automated mutation.
- Multi-user RBAC/SSO is recommended before any production rollout.
