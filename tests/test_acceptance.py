"""Mandatory Technical Acceptance Tests & Safety Contract Tests (Model Hackathon Day 06)."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.ai_assistant import diagnose_incident, validate_ai_json_response
from app.config import RAW_DIR, RECOVERY_DIR
from app.dag import get_pipeline_dag
from app.data_generator import verify_raw_integrity
from app.database import fetch_audit_trail, set_setting
from app.drift_detector import detect_schema_drift
from app.impact import compute_payment_reconciliation
from app.main import app
from app.recovery_planner import get_recovery_plan
from app.recovery_simulator import (
    execute_recovery_simulation,
    reject_proposed_action,
    reset_recovery_state,
    run_idempotent_batch_check,
)
from app.rules_engine import detect_all_incidents
from app.verifier import get_effectiveness_scorecard
from app.watermark import detect_late_arriving_data

client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_state():
    """Ensure clean deterministic state before each test."""
    reset_recovery_state()
    set_setting("ai_enabled", "true")
    yield
    set_setting("ai_enabled", "true")


def test_at01_idempotent_batch_replay_no_duplicates():
    """AT-01: Replay one batch twice and prove target does not gain duplicate business records."""
    r1 = run_idempotent_batch_check(
        batch_id="BATCH-TEST-IDEMP-01",
        pipeline_name="orders_daily_ingest",
        run_id="RUN-TEST-1",
        source_csv=RAW_DIR / "orders_batch.csv",
    )
    r2 = run_idempotent_batch_check(
        batch_id="BATCH-TEST-IDEMP-01",
        pipeline_name="orders_daily_ingest",
        run_id="RUN-TEST-2",
        source_csv=RAW_DIR / "orders_batch.csv",
    )
    assert r1["action"] == "LOADED_AND_REGISTERED"
    assert r1["after_row_count"] == 500
    assert r2["action"] == "SKIPPED_ALREADY_PROCESSED"
    assert r2["idempotent_guard_triggered"] is True
    assert r2["after_row_count"] == 500
    assert r2["duplicates_added"] == 0


def test_at02_partial_load_safe_restart_recovery():
    """AT-02: Simulate a partial load (320/500) and demonstrate safe staging-table recovery."""
    incidents = {i["incident_id"]: i for i in detect_all_incidents()}
    inc01 = incidents["INC-01"]
    assert inc01["impact"]["missing_orders"] == 180
    assert inc01["impact"]["loaded_rows"] == 320

    res = execute_recovery_simulation(
        incident_id="INC-01",
        approver_name="Test Engineer",
        approver_role="DRE",
        human_approved=True,
    )
    assert res["before_metrics"]["loaded_rows"] == 320
    assert res["before_metrics"]["missing_rows"] == 180
    assert res["after_metrics"]["loaded_rows"] == 500
    assert res["after_metrics"]["missing_rows"] == 0
    assert res["after_metrics"]["duplicate_rows"] == 0
    assert res["effectiveness_status"] == "RESOLVED"
    assert (RECOVERY_DIR / "inc01_orders_recovered.csv").exists()


def test_at03_schema_drift_detection():
    """AT-03: Introduce a schema change and show exact added, removed, renamed, and type-changed diffs."""
    drift = detect_schema_drift(RAW_DIR / "orders_batch_drifted.csv")
    assert drift["has_drift"] is True
    assert drift["total_differences"] == 5
    assert any(r["expected_column"] == "unit_price" and r["incoming_column"] == "item_unit_price" for r in drift["renamed"])
    assert any(r["column"] == "source_system" for r in drift["removed"])
    assert any(a["column"] == "promo_channel" for a in drift["added"])
    changed_cols = {c["column"] for c in drift["type_changed"]}
    assert {"quantity", "discount"}.issubset(changed_cols)


def test_at04_payment_reconciliation_exact_variance():
    """AT-04: Detect payment mismatch and verify exact deterministic reconciliation variance."""
    recon = compute_payment_reconciliation()
    assert recon["expected_paid_orders"] == 500
    assert recon["missing_payment_count"] == 18
    assert recon["amount_mismatch_count"] == 12
    assert recon["non_success_payment_count"] == 8
    assert recon["duplicate_payment_row_count"] == 9
    assert recon["orphan_payment_count"] == 3
    expected_net = round(recon["expected_order_total_usd"] - recon["raw_successful_payment_total_usd"], 2)
    assert recon["net_ledger_variance_usd"] == expected_net
    assert recon["gross_exception_exposure_usd"] > 0


def test_at05_late_arriving_data_watermark_backfill():
    """AT-05: Detect late-arriving records earlier than watermark and run controlled backfill."""
    late = detect_late_arriving_data()
    assert late["total_records"] == 60
    assert late["ontime_count"] == 36
    assert late["late_count"] == 24
    assert late["late_pct"] == 40.0

    res = execute_recovery_simulation(
        incident_id="INC-05",
        approver_name="Test Engineer",
        approver_role="DRE",
        human_approved=True,
    )
    assert res["before_metrics"]["unprocessed_late_rows"] == 24
    assert res["after_metrics"]["unprocessed_late_rows"] == 0
    assert res["after_metrics"]["backfilled_late_rows"] == 24
    assert res["after_metrics"]["full_history_reload_required"] is False
    assert res["effectiveness_status"] == "RESOLVED"


def test_at06_post_recovery_checks_all_simulations_before_after():
    """AT-06: Run post-recovery checks and verify before/after evidence across all 6 simulations."""
    for iid in ["INC-01", "INC-02", "INC-03", "INC-04", "INC-05", "INC-06"]:
        res = execute_recovery_simulation(
            incident_id=iid,
            approver_name="Verification Bot (Human Sign-Off)",
            approver_role="Lead DRE",
            human_approved=True,
        )
        assert res["before_metrics"] != res["after_metrics"]
        assert res["output_path"]

    sc = get_effectiveness_scorecard()
    assert sc["resolved_count"] == 5
    assert sc["partially_resolved_count"] == 1  # INC-03 honestly awaits Finance bank settlement
    assert sc["open_count"] == 0
    assert sc["effectiveness_score_pct"] > 90.0


def test_at07_ai_disabled_deterministic_console_still_works():
    """AT-07: Disable AI service and prove deterministic detection, metrics, and dashboard still work."""
    set_setting("ai_enabled", "false")
    resp = client.get("/api/overview")
    assert resp.status_code == 200
    data = resp.json()
    assert data["ai_enabled"] is False
    assert data["kpis"]["total_incidents"] == 6
    assert data["kpis"]["total_financial_exposure_usd"] > 0

    detail = client.get("/api/incidents/INC-03").json()
    assert detail["ai_diagnosis"]["mode"] == "AI_DISABLED_DETERMINISTIC"
    assert detail["incident"]["impact"]["reconciliation"]["missing_payment_count"] == 18


def test_at08_human_approval_gate_and_rejected_ai_proposal():
    """AT-08: Unapproved execution is blocked AND unsafe AI proposal is explicitly rejected in audit."""
    with pytest.raises(PermissionError):
        execute_recovery_simulation(
            incident_id="INC-01",
            approver_name="Unauthorized Bot",
            human_approved=False,
        )

    plan_inc03 = get_recovery_plan("INC-03")
    assert any(step["classification"] == "REJECTED_UNSAFE" for step in plan_inc03)

    rej = reject_proposed_action(
        incident_id="INC-03",
        action_id="INC03-REJ-1",
        action_name="AI-Suggested Auto-Adjust Payment Amounts to Match Orders",
        approver_name="Finance Lead",
        approver_role="Controller",
        reason="Rejected: mutating payment ledger without bank settlement violates audit compliance.",
    )
    assert rej["decision"] == "REJECTED"
    audit = fetch_audit_trail(limit=5)
    assert any(a["decision"] == "REJECTED" and a["incident_id"] == "INC-03" for a in audit)


def test_extra_a4_malformed_ai_json_rejected():
    """A4 Contract Validation: malformed LLM output raises clean ValueError."""
    with pytest.raises(ValueError):
        validate_ai_json_response("NOT VALID JSON AT ALL {{{", "INC-01")
    with pytest.raises(ValueError):
        validate_ai_json_response(json.dumps({"incident_id": "INC-01"}), "INC-01")


def test_extra_a2_dag_dependency_restart_point():
    """A2 DAG: failed upstream stage accurately identifies restart point and blocked downstream."""
    dag = get_pipeline_dag()
    inc01_dag = next(r for r in dag["run_impacts"] if r["run_id"] == "RUN-20261226-01")
    assert inc01_dag["restart_point"] == "load"
    assert "reconcile" in inc01_dag["blocked_downstream"]
    assert "publish_dashboard" in inc01_dag["blocked_downstream"]


def test_extra_raw_files_immutable_sha256():
    """Safety constraint: raw input files must remain completely untouched (SHA-256 match)."""
    execute_recovery_simulation("INC-01", "Safety Auditor", human_approved=True)
    execute_recovery_simulation("INC-02", "Safety Auditor", human_approved=True)
    execute_recovery_simulation("INC-06", "Safety Auditor", human_approved=True)
    integrity = verify_raw_integrity()
    assert integrity["all_intact"] is True
    assert integrity["checked_files"] >= 11


def test_extra_api_endpoints_smoke():
    """Verify all major REST endpoints return HTTP 200."""
    for ep in [
        "/",
        "/api/health",
        "/api/overview",
        "/api/observability",
        "/api/logs",
        "/api/incidents",
        "/api/reconciliation",
        "/api/schema-drift",
        "/api/watermark",
        "/api/dag",
        "/api/scorecard",
        "/api/audit",
    ]:
        r = client.get(ep)
        assert r.status_code == 200, f"Endpoint {ep} returned {r.status_code}"
