"""Mission C & A4 - AI Root-Cause Assistant with Structured JSON Contract.

- Supports live Gemini or OpenAI APIs when API keys are set in environment variables.
- Automatically falls back to a clearly labelled Deterministic Fallback / Demo Mode
  when no API key is configured OR when the AI service is disabled/unavailable.
- Validates every output strictly against a Pydantic schema (A4) and safely handles
  malformed LLM JSON output.
- NEVER executes SQL, shell commands, or pipeline actions directly.
"""
import json
from typing import Any, Dict, List, Literal, Optional

import requests
from pydantic import BaseModel, Field, ValidationError

from app.config import AI_MODEL, GEMINI_API_KEY, OPENAI_API_KEY
from app.database import get_setting


class AIAnalysisContract(BaseModel):
    """A4: Strict structured JSON output contract for AI diagnosis."""

    incident_id: str
    summary: str = Field(min_length=10)
    evidence_refs: List[str] = Field(min_length=1)
    likely_cause: str = Field(min_length=10)
    hypotheses: List[str] = Field(min_length=1)
    recommended_actions: List[str] = Field(min_length=1)
    next_diagnostic_checks: List[str] = Field(min_length=1)
    risks: List[str] = Field(min_length=1)
    confidence: Literal["HIGH", "MEDIUM", "LOW", "NEEDS_INVESTIGATION"]
    mode: Literal["LIVE_LLM", "FALLBACK_DEMO_MODE", "AI_DISABLED_DETERMINISTIC"]
    contract_validated: bool = True
    raw_warning: Optional[str] = None


def _build_scoped_context(incident: Dict[str, Any]) -> Dict[str, Any]:
    """Supply ONLY relevant log excerpts, metrics, schema notes, and rule results."""
    return {
        "incident_id": incident["incident_id"],
        "title": incident["title"],
        "severity": incident["severity"],
        "rule_id": incident["rule_id"],
        "triggered_condition": incident["triggered_condition"],
        "affected_stage": incident["affected_stage"],
        "run_id": incident["run_id"],
        "relevant_logs": [
            {
                "timestamp": l["timestamp"],
                "severity": l["severity"],
                "error_code": l["error_code"],
                "message": l["message"],
            }
            for l in incident.get("evidence_logs", [])[:5]
        ],
        "dq_results": incident.get("evidence_dq", [])[:5],
        "deterministic_metrics": {
            "missing_orders": incident["impact"]["missing_orders"],
            "duplicate_orders": incident["impact"]["duplicate_orders"],
            "payment_amount_difference_usd": incident["impact"]["payment_amount_difference_usd"],
            "affected_records": incident["impact"]["affected_records"],
            "estimated_financial_exposure_usd": incident["impact"]["estimated_financial_exposure_usd"],
        },
        "note": "Do NOT invent numeric values. Reference only supplied logs/metrics. Do NOT emit executable SQL/shell commands.",
    }


def _fallback_analysis(
    incident: Dict[str, Any],
    mode: Literal["FALLBACK_DEMO_MODE", "AI_DISABLED_DETERMINISTIC"] = "FALLBACK_DEMO_MODE",
    warning: Optional[str] = None,
) -> AIAnalysisContract:
    """Deterministic, evidence-grounded explanation when LLM is offline or disabled."""
    inc_id = incident["incident_id"]
    log_refs = [f"{l['error_code']} ({l['timestamp']})" for l in incident.get("evidence_logs", [])[:4]]
    if not log_refs:
        log_refs = [f"{incident['rule_id']}: {incident['triggered_condition']}"]

    if incident.get("evidence_status") != "SUFFICIENT":
        return AIAnalysisContract(
            incident_id=inc_id,
            summary="Insufficient evidence to establish a definitive root cause. Manual investigation required.",
            evidence_refs=log_refs,
            likely_cause="Needs investigation — log and metric coverage is incomplete.",
            hypotheses=["[HYPOTHESIS] Upstream failure may not have emitted diagnostic telemetry."],
            recommended_actions=["Collect full stage logs before proposing any state-changing action."],
            next_diagnostic_checks=["Inspect worker node stderr and upstream batch arrival timestamps."],
            risks=["Acting without sufficient evidence could corrupt downstream aggregates."],
            confidence="NEEDS_INVESTIGATION",
            mode=mode,
            raw_warning=warning,
        )

    templates: Dict[str, Dict[str, Any]] = {
        "INC-01": {
            "summary": "Partial batch commit left 180 of 500 orders unloaded after a mid-load DB connection reset.",
            "likely_cause": "Transient database socket reset (DB_CONN_RESET) interrupted chunk 4/5 without transactional rollback or atomic staging swap.",
            "hypotheses": [
                "[HYPOTHESIS - Primary] Non-atomic chunked commits left 320 rows committed when TCP connection dropped.",
                "[HYPOTHESIS - Secondary] Connection pool idle timeout may be shorter than chunk write latency.",
            ],
            "recommended_actions": [
                "Verify exact 320 committed order_ids in staging target vs 500 source rows (safe automated check).",
                "Stage complete 500-row batch in isolated recovery table and perform atomic merge/restart (requires human approval).",
            ],
            "next_diagnostic_checks": [
                "Check DB server max_connections and idle_in_transaction_session_timeout logs.",
                "Verify network packet drops between ETL worker and warehouse host around 02:05:58Z.",
            ],
            "risks": [
                "Blind re-run without clearing/merging partial batch would introduce 320 duplicate orders.",
                "Publishing dashboards before recovery understates daily revenue and order count.",
            ],
            "confidence": "HIGH",
        },
        "INC-02": {
            "summary": "Retry after gateway timeout re-inserted 45 orders because batch ingestion lacks an idempotency registry.",
            "likely_cause": "At-least-once retry logic fired after write acknowledgment timeout (LOAD_TIMEOUT_RETRY) with no unique order_id upsert or processed-batch check.",
            "hypotheses": [
                "[HYPOTHESIS - Primary] Target write succeeded before gateway timeout returned to orchestrator, triggering blind retry.",
                "[HYPOTHESIS - Secondary] Missing primary-key constraint allowed duplicate order_id values to persist.",
            ],
            "recommended_actions": [
                "Audit duplicate key distribution for order_id (ORD-10121..ORD-10165) in staging target.",
                "Deduplicate staging target on business key order_id and register BATCH-ORD-102 in processed_batches (requires human approval).",
            ],
            "next_diagnostic_checks": [
                "Compare orchestrator retry timestamps against database commit timestamps.",
                "Verify processed_batches control table enforcement on all order ingestion DAGs.",
            ],
            "risks": [
                "Deleting duplicates without preserving first-seen valid record could drop legitimate orders.",
                "Overstated revenue KPIs remain visible to executives until deduplication completes.",
            ],
            "confidence": "HIGH",
        },
        "INC-03": {
            "summary": "Order-to-payment reconciliation failed with missing, mismatched, duplicate, failed/pending, and orphan payments.",
            "likely_cause": "Upstream payment gateway webhook lag, partial capture/discount rounding drift, and non-idempotent webhook replays created ledger divergence.",
            "hypotheses": [
                "[HYPOTHESIS - Primary] Missing payments reflect unsettled or delayed settlement batches from payment processor.",
                "[HYPOTHESIS - Secondary] Duplicate payment records stem from webhook retry storms lacking idempotency keys.",
                "[HYPOTHESIS - Tertiary] Underpaid mismatches likely reflect unrecorded promo vouchers or partial captures.",
            ],
            "recommended_actions": [
                "Export deterministic exception buckets (missing, mismatched, duplicate, orphan, non-success) for Finance review.",
                "Quarantine duplicate and orphan payment records into staging exception table without mutating raw files (requires human approval).",
                "NOTE: Auto-writing synthetic payment settlements is strictly REJECTED — requires Finance reconciliation approval.",
            ],
            "next_diagnostic_checks": [
                "Cross-check 18 missing order_ids against payment processor settlement API.",
                "Inspect the 12 underpaid orders for coupon/tax rounding discrepancies.",
            ],
            "risks": [
                "Silent adjustment of payment amounts violates financial audit controls.",
                "Executive revenue close reports diverge from actual cash collected.",
            ],
            "confidence": "HIGH",
        },
        "INC-04": {
            "summary": "Upstream schema drift altered 5 contract attributes (renamed unit_price, removed source_system, added promo_channel, changed 2 types).",
            "likely_cause": "Unannounced upstream API/producer v2 deployment changed field naming and formatted numeric values as display strings ('2 units', '5%').",
            "hypotheses": [
                "[HYPOTHESIS - Primary] Producer team rolled out a breaking payload update without contract versioning.",
                "[HYPOTHESIS - Secondary] Missing CI schema registry gate allowed breaking batch into staging extract.",
            ],
            "recommended_actions": [
                "Keep load halted so null values are not silently written to analytics warehouse.",
                "Apply versioned staging compatibility adapter mapping item_unit_price -> unit_price and parsing typed quantities/discounts (requires human approval).",
            ],
            "next_diagnostic_checks": [
                "Confirm upstream producer release notes and negotiate v2 schema contract timeline.",
                "Verify downstream BI queries do not depend on removed source_system without default fallback.",
            ],
            "risks": [
                "Forcing raw drifted load injects nulls into revenue metrics and breaks numeric aggregations.",
                "Coercion errors could reject valid orders unless regex parsing is validated first.",
            ],
            "confidence": "HIGH",
        },
        "INC-05": {
            "summary": "24 of 60 incremental records arrived with event timestamps earlier than the last successful watermark (2026-12-25T00:00:00Z).",
            "likely_cause": "POS_RETAIL store batch sync delayed across 5 days (Dec 20-24) due to offline terminal buffering or delayed upload queue.",
            "hypotheses": [
                "[HYPOTHESIS - Primary] Store POS edge terminals buffered offline transactions and flushed in a single catch-up batch.",
                "[HYPOTHESIS - Secondary] Advancing watermark blindly would permanently drop those 24 historical records.",
            ],
            "recommended_actions": [
                "Hold watermark advancement until late-arriving records are reviewed and staged.",
                "Execute controlled watermark-scoped backfill for Dec 20-24 late records only without reloading full history (requires human approval).",
            ],
            "next_diagnostic_checks": [
                "Check POS_RETAIL sync agent health logs for affected store terminals.",
                "Confirm deduplication key order_id protects against overlap with previously loaded dates.",
            ],
            "risks": [
                "Full historical reload wastes compute and risks mutating closed periods.",
                "Skipping late records creates under-reported prior-day revenue and delivery SLAs.",
            ],
            "confidence": "HIGH",
        },
        "INC-06": {
            "summary": "Batch completed technically with 35/500 (7.0%) data-quality failures exceeding the 2.0% configured threshold.",
            "likely_cause": "Missing hard DQ circuit-breaker gate allowed malformed dates, missing/unknown foreign keys, and negative quantities into target.",
            "hypotheses": [
                "[HYPOTHESIS - Primary] Upstream validation bypassed date/range checks during peak holiday order submission.",
                "[HYPOTHESIS - Secondary] Negative quantities may represent unmapped return/refund events mixed into orders feed.",
            ],
            "recommended_actions": [
                "Run row-level DQ classifier to separate 465 valid orders from 35 failing records.",
                "Quarantine 35 invalid rows to exception table and promote 465 clean rows to staging recovery target (requires human approval).",
            ],
            "next_diagnostic_checks": [
                "Confirm whether negative quantities are legitimate refunds needing routing to returns pipeline.",
                "Verify customer_id and product_id referential integrity against master dimension tables.",
            ],
            "risks": [
                "Accepting dirty batch corrupts Net Units Sold, cohort dates, and join coverage.",
                "Dropping batch completely delays 465 valid orders unnecessarily when quarantine is safe.",
            ],
            "confidence": "HIGH",
        },
    }

    t = templates.get(
        inc_id,
        {
            "summary": incident.get("evidence_summary", "Deterministic rule triggered pipeline incident."),
            "likely_cause": "Root cause analysis requires reviewing attached rule conditions and logs.",
            "hypotheses": ["[HYPOTHESIS] Rule breach indicates upstream or load-stage anomaly."],
            "recommended_actions": ["Review evidence and approve a safe staging recovery simulation."],
            "next_diagnostic_checks": ["Inspect task logs for the failed stage."],
            "risks": ["Unverified recovery may introduce inconsistent metrics."],
            "confidence": "MEDIUM",
        },
    )

    return AIAnalysisContract(
        incident_id=inc_id,
        summary=t["summary"],
        evidence_refs=log_refs,
        likely_cause=t["likely_cause"],
        hypotheses=t["hypotheses"],
        recommended_actions=t["recommended_actions"],
        next_diagnostic_checks=t["next_diagnostic_checks"],
        risks=t["risks"],
        confidence=t["confidence"],
        mode=mode,
        raw_warning=warning,
    )


def validate_ai_json_response(raw_text: str, incident_id: str) -> AIAnalysisContract:
    """A4: Strictly parse & validate raw LLM JSON output; raise ValueError on malformed payload."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`").strip()
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Malformed AI JSON response: {exc}") from exc

    if not isinstance(parsed, dict):
        raise ValueError("AI JSON response must be an object.")
    parsed.setdefault("incident_id", incident_id)
    parsed.setdefault("mode", "LIVE_LLM")
    try:
        return AIAnalysisContract(**parsed)
    except ValidationError as exc:
        raise ValueError(f"AI JSON contract validation failed: {exc}") from exc


def _call_gemini(context: Dict[str, Any]) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{AI_MODEL}:generateContent?key={GEMINI_API_KEY}"
    prompt = (
        "You are a Data Reliability Engineer assistant. Return ONLY valid JSON matching keys: "
        "incident_id, summary, evidence_refs (list), likely_cause, hypotheses (list, prefix with [HYPOTHESIS]), "
        "recommended_actions (list), next_diagnostic_checks (list), risks (list), "
        "confidence (HIGH|MEDIUM|LOW|NEEDS_INVESTIGATION), mode ('LIVE_LLM'). "
        "Never invent numbers and never propose direct SQL/shell execution.\n\n"
        f"CONTEXT:\n{json.dumps(context, indent=2)}"
    )
    resp = requests.post(
        url,
        json={"contents": [{"parts": [{"text": prompt}]}]},
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()
    return data["candidates"][0]["content"]["parts"][0]["text"]


def _call_openai(context: Dict[str, Any]) -> str:
    url = "https://api.openai.com/v1/chat/completions"
    prompt = (
        "Return ONLY valid JSON with keys: incident_id, summary, evidence_refs, likely_cause, "
        "hypotheses, recommended_actions, next_diagnostic_checks, risks, confidence, mode ('LIVE_LLM'). "
        "Do not invent numbers. Context:\n" + json.dumps(context)
    )
    resp = requests.post(
        url,
        headers={"Authorization": f"Bearer {OPENAI_API_KEY}", "Content-Type": "application/json"},
        json={
            "model": "gpt-4o-mini",
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.1,
        },
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def diagnose_incident(incident: Dict[str, Any], force_ai_disabled: bool = False) -> Dict[str, Any]:
    """Produce structured, validated AI diagnosis with clear mode labelling."""
    ai_enabled_setting = get_setting("ai_enabled", "true").lower() == "true"
    if force_ai_disabled or not ai_enabled_setting:
        result = _fallback_analysis(
            incident,
            mode="AI_DISABLED_DETERMINISTIC",
            warning="AI service disabled by operator toggle — deterministic rule engine and impact metrics remain 100% operational.",
        )
        return result.model_dump()

    context = _build_scoped_context(incident)

    # Attempt live LLM only if env API key provided
    if GEMINI_API_KEY:
        try:
            raw = _call_gemini(context)
            return validate_ai_json_response(raw, incident["incident_id"]).model_dump()
        except Exception as exc:
            return _fallback_analysis(
                incident,
                mode="FALLBACK_DEMO_MODE",
                warning=f"Live Gemini call unavailable or malformed ({type(exc).__name__}); safely reverted to deterministic fallback.",
            ).model_dump()

    if OPENAI_API_KEY:
        try:
            raw = _call_openai(context)
            return validate_ai_json_response(raw, incident["incident_id"]).model_dump()
        except Exception as exc:
            return _fallback_analysis(
                incident,
                mode="FALLBACK_DEMO_MODE",
                warning=f"Live OpenAI call unavailable or malformed ({type(exc).__name__}); safely reverted to deterministic fallback.",
            ).model_dump()

    return _fallback_analysis(
        incident,
        mode="FALLBACK_DEMO_MODE",
        warning="No external LLM API key configured in environment — running clearly labelled Deterministic Fallback / Demo Mode.",
    ).model_dump()
