"""FastAPI backend for the NorthStar AI-Powered Autonomous Data Pipeline Recovery & Reliability Platform."""
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.ai_assistant import diagnose_incident
from app.config import RAW_DIR, STATIC_DIR
from app.dag import get_pipeline_dag
from app.data_generator import verify_raw_integrity
from app.database import (
    fetch_audit_trail,
    fetch_processed_batches,
    get_setting,
    init_db,
    set_setting,
)
from app.drift_detector import detect_schema_drift
from app.impact import compute_payment_reconciliation
from app.observability import get_logs_filtered, get_observability_summary
from app.recovery_planner import get_recovery_plan
from app.recovery_simulator import (
    execute_recovery_simulation,
    reject_proposed_action,
    reset_recovery_state,
    run_idempotent_batch_check,
)
from app.rules_engine import SEVERITY_CONDITIONS, detect_all_incidents
from app.verifier import get_effectiveness_scorecard
from app.watermark import detect_late_arriving_data

app = FastAPI(
    title="NorthStar Pipeline Reliability & Recovery Platform",
    description="Model Hackathon Day 06 - Operational Incident Console API",
    version="1.0.0",
)

init_db()
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class RecoveryRequest(BaseModel):
    approver_name: str = Field(..., min_length=2)
    approver_role: str = Field(default="Data Reliability Engineer")
    approval_note: str = Field(default="Approved safe local reversible staging recovery")
    human_approved: bool = Field(default=False)


class RejectionRequest(BaseModel):
    action_id: str
    action_name: str
    approver_name: str = Field(..., min_length=2)
    approver_role: str = Field(default="Data Reliability Engineer")
    reason: str = Field(..., min_length=5)


class AIToggleRequest(BaseModel):
    enabled: bool


@app.get("/")
def serve_console():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/api/health")
def api_health():
    integrity = verify_raw_integrity()
    return {
        "status": "ok",
        "platform": "NorthStar Retail Analytics - Pipeline Reliability Platform",
        "ai_enabled": get_setting("ai_enabled", "true").lower() == "true",
        "raw_data_intact": integrity["all_intact"],
    }


@app.get("/api/overview")
def api_overview():
    obs = get_observability_summary()
    incidents = detect_all_incidents()
    scorecard = get_effectiveness_scorecard()
    dag = get_pipeline_dag()
    integrity = verify_raw_integrity()
    ai_enabled = get_setting("ai_enabled", "true").lower() == "true"

    total_exposure = round(
        sum(i["impact"]["estimated_financial_exposure_usd"] for i in incidents), 2
    )
    total_affected = sum(i["impact"]["affected_records"] for i in incidents)
    critical_count = sum(1 for i in incidents if i["severity"] == "CRITICAL")
    high_count = sum(1 for i in incidents if i["severity"] == "HIGH")

    return {
        "ai_enabled": ai_enabled,
        "raw_integrity": integrity,
        "kpis": {
            "total_runs": obs["total_runs"],
            "healthy_runs": obs["healthy_runs"],
            "failed_runs": obs["failed_runs"],
            "warning_runs": obs["warning_runs"],
            "total_incidents": len(incidents),
            "critical_incidents": critical_count,
            "high_incidents": high_count,
            "affected_records": total_affected,
            "total_financial_exposure_usd": total_exposure,
            "resolved_count": scorecard["resolved_count"],
            "partially_resolved_count": scorecard["partially_resolved_count"],
            "open_count": scorecard["open_count"],
            "effectiveness_score_pct": scorecard["effectiveness_score_pct"],
        },
        "severity_conditions": SEVERITY_CONDITIONS,
        "incidents": incidents,
        "runs": obs["runs"],
        "dag": dag,
    }


@app.get("/api/observability")
def api_observability():
    return get_observability_summary()


@app.get("/api/logs")
def api_logs(
    run_id: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
):
    return {"logs": get_logs_filtered(run_id=run_id, severity=severity, search=search)}


@app.get("/api/incidents")
def api_incidents():
    return {"incidents": detect_all_incidents()}


@app.get("/api/incidents/{incident_id}")
def api_incident_detail(incident_id: str):
    incidents = detect_all_incidents()
    match = next((i for i in incidents if i["incident_id"] == incident_id), None)
    if not match:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found")
    ai = diagnose_incident(match)
    plan = get_recovery_plan(incident_id)
    scorecard = get_effectiveness_scorecard()
    sc_entry = next((s for s in scorecard["scorecard"] if s["incident_id"] == incident_id), None)
    return {
        "incident": match,
        "ai_diagnosis": ai,
        "recovery_plan": plan,
        "recovery_state": sc_entry,
    }


@app.get("/api/reconciliation")
def api_reconciliation():
    return compute_payment_reconciliation()


@app.get("/api/schema-drift")
def api_schema_drift():
    return detect_schema_drift()


@app.get("/api/watermark")
def api_watermark():
    return detect_late_arriving_data()


@app.get("/api/dag")
def api_dag():
    return get_pipeline_dag()


@app.post("/api/ai/toggle")
def api_ai_toggle(req: AIToggleRequest):
    set_setting("ai_enabled", "true" if req.enabled else "false")
    return {"ai_enabled": req.enabled}


@app.post("/api/incidents/{incident_id}/recover")
def api_recover_incident(incident_id: str, req: RecoveryRequest):
    try:
        result = execute_recovery_simulation(
            incident_id=incident_id,
            approver_name=req.approver_name,
            approver_role=req.approver_role,
            approval_note=req.approval_note,
            human_approved=req.human_approved,
        )
        return result
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/incidents/{incident_id}/reject")
def api_reject_action(incident_id: str, req: RejectionRequest):
    return reject_proposed_action(
        incident_id=incident_id,
        action_id=req.action_id,
        action_name=req.action_name,
        approver_name=req.approver_name,
        approver_role=req.approver_role,
        reason=req.reason,
    )


@app.post("/api/idempotent-replay-demo")
def api_idempotent_replay():
    first = run_idempotent_batch_check(
        batch_id="BATCH-IDEMP-DEMO-01",
        pipeline_name="orders_daily_ingest",
        run_id="RUN-DEMO-REPLAY",
        source_csv=RAW_DIR / "orders_batch.csv",
    )
    second = run_idempotent_batch_check(
        batch_id="BATCH-IDEMP-DEMO-01",
        pipeline_name="orders_daily_ingest",
        run_id="RUN-DEMO-REPLAY",
        source_csv=RAW_DIR / "orders_batch.csv",
    )
    return {"first_run": first, "second_run": second}


@app.post("/api/reset-simulations")
def api_reset_simulations():
    reset_recovery_state()
    return {"status": "reset", "message": "Simulated recovery tables cleared; raw files untouched."}


@app.get("/api/scorecard")
def api_scorecard():
    return get_effectiveness_scorecard()


@app.get("/api/audit")
def api_audit():
    return {
        "audit_trail": fetch_audit_trail(limit=100),
        "processed_batches": fetch_processed_batches(),
        "raw_integrity": verify_raw_integrity(),
    }
