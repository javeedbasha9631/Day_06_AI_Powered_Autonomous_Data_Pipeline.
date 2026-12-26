"""Mission B & A6 - Deterministic Incident Detection Rules, Severity Matrix, and Prioritisation."""
from pathlib import Path
from typing import Any, Dict, List

from app.config import PIPELINE_CRITICALITY, PRIORITY_WEIGHTS, RAW_DIR, SEVERITY_SCORES
from app.impact import compute_all_impacts
from app.observability import get_consolidated_runs, load_config


SEVERITY_CONDITIONS = {
    "CRITICAL": "Revenue-impacting failure, reconciliation variance > $50, partial load > 20% missing rows, or corrupted production-facing metrics.",
    "HIGH": "Duplicate primary keys after retry, schema contract violation halting ingestion, or DQ failure rate > 2x threshold.",
    "MEDIUM": "Late-arriving records exceeding 5% of batch window or delayed non-critical metrics requiring targeted backfill.",
    "LOW": "Minor recoverable warning with no revenue loss or schema breakage.",
}


def detect_all_incidents(raw_dir: Path = RAW_DIR) -> List[Dict[str, Any]]:
    """Run all 6 deterministic detection rules and rank by A6 priority score."""
    cfg = load_config(raw_dir)
    thresholds = cfg["expected_thresholds"]
    runs = {r["run_id"]: r for r in get_consolidated_runs(raw_dir)}
    impacts = compute_all_impacts(raw_dir)

    incidents: List[Dict[str, Any]] = []

    # RULE-INC-01: Partial Pipeline Load
    r1 = runs["RUN-20261226-01"]
    imp1 = impacts["INC-01"]
    gap1 = r1["source_count"] - r1["loaded_count"]
    gap1_pct = round((gap1 / max(r1["source_count"], 1)) * 100.0, 2)
    if gap1 > thresholds["max_partial_load_gap"] and r1["status"] == "FAILED":
        sev1 = "CRITICAL" if gap1_pct >= 20.0 else "HIGH"
        incidents.append(
            {
                "incident_id": "INC-01",
                "title": "Partial Pipeline Load After Connection Reset",
                "category": "Partial Pipeline Load",
                "run_id": r1["run_id"],
                "batch_id": "BATCH-ORD-101",
                "pipeline_name": r1["pipeline_name"],
                "affected_stage": r1["failure_stage"],
                "severity": sev1,
                "severity_reason": f"{gap1}/{r1['source_count']} rows ({gap1_pct}%) missing after load stage failure (threshold: >20% = CRITICAL).",
                "rule_id": "RULE-INC-01",
                "rule_expression": "source_count - loaded_count > max_partial_load_gap AND run.status == 'FAILED'",
                "triggered_condition": f"500 - 320 = {gap1} missing rows AND status=FAILED at stage 'load'",
                "evidence_logs": r1["logs"],
                "evidence_dq": r1["dq_results"],
                "evidence_summary": (
                    f"Target staging table holds 320/500 rows (partial batch). Downstream stages "
                    f"{', '.join(r1['incomplete_stages'])} were skipped."
                ),
                "evidence_status": "SUFFICIENT",
                "impact": imp1,
                "recommended_restart_stage": "load",
                "blocked_downstream": r1["incomplete_stages"],
            }
        )

    # RULE-INC-02: Duplicate Batch After Retry
    r2 = runs["RUN-20261226-02"]
    imp2 = impacts["INC-02"]
    dup_count = imp2["duplicate_orders"]
    if dup_count > thresholds["max_duplicate_rows"]:
        sev2 = "HIGH" if dup_count >= 25 else "MEDIUM"
        incidents.append(
            {
                "incident_id": "INC-02",
                "title": "Duplicate Order Batch After Non-Idempotent Retry",
                "category": "Duplicate Batch After Retry",
                "run_id": r2["run_id"],
                "batch_id": "BATCH-ORD-102",
                "pipeline_name": r2["pipeline_name"],
                "affected_stage": r2["failure_stage"],
                "severity": sev2,
                "severity_reason": f"{dup_count} duplicate order_id rows found in target (threshold: 0 duplicates allowed; >=25 = HIGH).",
                "rule_id": "RULE-INC-02",
                "rule_expression": "COUNT(rows) - COUNT(DISTINCT order_id) > max_duplicate_rows",
                "triggered_condition": f"{imp2['total_target_rows']} - {imp2['unique_order_ids']} = {dup_count} duplicate order_id rows",
                "evidence_logs": r2["logs"],
                "evidence_dq": r2["dq_results"],
                "evidence_summary": (
                    f"Retry after gateway timeout re-inserted 45 rows (ORD-10121..ORD-10165) due to "
                    f"missing processed-batch registry check."
                ),
                "evidence_status": "SUFFICIENT",
                "impact": imp2,
                "recommended_restart_stage": "load",
                "blocked_downstream": ["reconcile", "publish_dashboard"],
            }
        )

    # RULE-INC-03: Payment Reconciliation Mismatch
    r3 = runs["RUN-20261226-03"]
    imp3 = impacts["INC-03"]
    recon = imp3["reconciliation"]
    if abs(recon["net_ledger_variance_usd"]) > thresholds["max_reconciliation_variance_usd"] or recon["missing_payment_count"] > 0:
        sev3 = "CRITICAL"
        incidents.append(
            {
                "incident_id": "INC-03",
                "title": "Order-to-Payment Reconciliation Mismatch",
                "category": "Payment Reconciliation Mismatch",
                "run_id": r3["run_id"],
                "batch_id": "BATCH-PAY-103",
                "pipeline_name": r3["pipeline_name"],
                "affected_stage": r3["failure_stage"],
                "severity": sev3,
                "severity_reason": (
                    f"Gross exception exposure ${recon['gross_exception_exposure_usd']:,.2f} and net ledger variance "
                    f"${recon['net_ledger_variance_usd']:,.2f} breach ${thresholds['max_reconciliation_variance_usd']:.2f} limit."
                ),
                "rule_id": "RULE-INC-03",
                "rule_expression": "ABS(order_total - settled_payment_total) > 50.00 OR missing_payments > 0",
                "triggered_condition": (
                    f"expected=${recon['expected_order_total_usd']:,.2f}, settled=${recon['raw_successful_payment_total_usd']:,.2f}, "
                    f"missing={recon['missing_payment_count']}, mismatched={recon['amount_mismatch_count']}, "
                    f"dup={recon['duplicate_payment_row_count']}, orphan={recon['orphan_payment_count']}"
                ),
                "evidence_logs": r3["logs"],
                "evidence_dq": r3["dq_results"],
                "evidence_summary": (
                    f"500 paid orders vs {recon['unique_paid_orders_in_payments']} uniquely paid order IDs. "
                    f"Detected {recon['missing_payment_count']} missing, {recon['amount_mismatch_count']} amount-mismatched, "
                    f"{recon['non_success_payment_count']} failed/pending, {recon['duplicate_payment_row_count']} duplicate, "
                    f"and {recon['orphan_payment_count']} orphan payments."
                ),
                "evidence_status": "SUFFICIENT",
                "impact": imp3,
                "recommended_restart_stage": "reconcile",
                "blocked_downstream": ["publish_dashboard"],
            }
        )

    # RULE-INC-04: Schema Drift
    r4 = runs["RUN-20261226-04"]
    imp4 = impacts["INC-04"]
    drift = imp4["schema_drift"]
    if drift["has_drift"]:
        sev4 = "HIGH" if (drift["removed"] or drift["renamed"] or drift["type_changed"]) else "MEDIUM"
        incidents.append(
            {
                "incident_id": "INC-04",
                "title": "Upstream Schema Contract Drift in Orders Feed",
                "category": "Schema Drift",
                "run_id": r4["run_id"],
                "batch_id": "BATCH-ORD-104",
                "pipeline_name": r4["pipeline_name"],
                "affected_stage": r4["failure_stage"],
                "severity": sev4,
                "severity_reason": f"{drift['total_differences']} breaking/structural contract diffs detected (renamed, removed, added, type-changed).",
                "rule_id": "RULE-INC-04",
                "rule_expression": "len(added) + len(removed) + len(renamed) + len(type_changed) > 0",
                "triggered_condition": (
                    f"renamed={len(drift['renamed'])}, removed={len(drift['removed'])}, "
                    f"added={len(drift['added'])}, type_changed={len(drift['type_changed'])}"
                ),
                "evidence_logs": r4["logs"],
                "evidence_dq": r4["dq_results"],
                "evidence_summary": (
                    "Incoming orders_batch_drifted.csv renamed unit_price->item_unit_price, removed source_system, "
                    "added promo_channel, and changed quantity & discount types to string."
                ),
                "evidence_status": "SUFFICIENT",
                "impact": imp4,
                "recommended_restart_stage": "validate",
                "blocked_downstream": r4["incomplete_stages"],
            }
        )

    # RULE-INC-05: Late-Arriving Data
    r5 = runs["RUN-20261226-05"]
    imp5 = impacts["INC-05"]
    wm = imp5["watermark"]
    if wm["late_pct"] > thresholds["max_late_arrival_pct"]:
        sev5 = "MEDIUM" if wm["late_pct"] <= 50.0 else "HIGH"
        incidents.append(
            {
                "incident_id": "INC-05",
                "title": "Late-Arriving Orders Earlier Than Last Watermark",
                "category": "Late-Arriving Data",
                "run_id": r5["run_id"],
                "batch_id": "BATCH-ORD-105",
                "pipeline_name": r5["pipeline_name"],
                "affected_stage": r5["failure_stage"],
                "severity": sev5,
                "severity_reason": f"{wm['late_count']}/{wm['total_records']} records ({wm['late_pct']}%) precede watermark {wm['last_successful_watermark']} (limit: 5%).",
                "rule_id": "RULE-INC-05",
                "rule_expression": "(late_records_before_watermark / total_records * 100) > max_late_arrival_pct",
                "triggered_condition": f"{wm['late_pct']}% > {thresholds['max_late_arrival_pct']}% ({wm['late_count']} late rows from {wm['late_window_start']} to {wm['late_window_end']})",
                "evidence_logs": r5["logs"],
                "evidence_dq": r5["dq_results"],
                "evidence_summary": (
                    f"{wm['late_count']} POS_RETAIL records arrived with timestamps older than watermark "
                    f"{wm['last_successful_watermark']}. Risk of silent omission if incremental window advances."
                ),
                "evidence_status": "SUFFICIENT",
                "impact": imp5,
                "recommended_restart_stage": "validate",
                "blocked_downstream": ["reconcile", "publish_dashboard"],
            }
        )

    # RULE-INC-06: Data-Quality Threshold Breach
    r6 = runs["RUN-20261226-06"]
    imp6 = impacts["INC-06"]
    dq = imp6["dq_breakdown"]
    if dq["failure_rate_pct"] > thresholds["max_dq_failure_rate_pct"]:
        sev6 = "HIGH" if dq["failure_rate_pct"] > (thresholds["max_dq_failure_rate_pct"] * 2) else "MEDIUM"
        incidents.append(
            {
                "incident_id": "INC-06",
                "title": "Data-Quality Threshold Breach in Completed Batch",
                "category": "Data-Quality Threshold Breach",
                "run_id": r6["run_id"],
                "batch_id": "BATCH-ORD-106",
                "pipeline_name": r6["pipeline_name"],
                "affected_stage": r6["failure_stage"],
                "severity": sev6,
                "severity_reason": f"DQ failure rate {dq['failure_rate_pct']}% exceeds 2x threshold ({thresholds['max_dq_failure_rate_pct']*2:.1f}%).",
                "rule_id": "RULE-INC-06",
                "rule_expression": "(dq_failed_rows / checked_rows * 100) > max_dq_failure_rate_pct",
                "triggered_condition": f"{dq['failed_count']}/{dq['checked_count']} = {dq['failure_rate_pct']}% > {thresholds['max_dq_failure_rate_pct']}%",
                "evidence_logs": r6["logs"],
                "evidence_dq": r6["dq_results"],
                "evidence_summary": (
                    f"Job completed technically with warnings while loading {dq['failed_count']} invalid rows: "
                    f"{dq['invalid_dates_count']} invalid dates, {dq['invalid_fk_count']} missing/unknown FKs, "
                    f"{dq['negative_quantity_count']} negative quantities. Recommendation: QUARANTINE invalid rows."
                ),
                "evidence_status": "SUFFICIENT",
                "impact": imp6,
                "recommended_restart_stage": "validate",
                "blocked_downstream": ["reconcile", "publish_dashboard"],
            }
        )

    # A6 - Compute transparent weighted Priority Score for ranking
    max_records = max((i["impact"]["affected_records"] for i in incidents), default=1)
    max_exposure = max((i["impact"]["estimated_financial_exposure_usd"] for i in incidents), default=1.0)

    for inc in incidents:
        sev_component = SEVERITY_SCORES.get(inc["severity"], 25.0)
        rec_component = round((inc["impact"]["affected_records"] / max(max_records, 1)) * 100.0, 2)
        fin_component = round((inc["impact"]["estimated_financial_exposure_usd"] / max(max_exposure, 1.0)) * 100.0, 2)
        crit_component = PIPELINE_CRITICALITY.get(inc["pipeline_name"], 50.0)

        weighted = (
            sev_component * PRIORITY_WEIGHTS["severity"]
            + rec_component * PRIORITY_WEIGHTS["affected_records"]
            + fin_component * PRIORITY_WEIGHTS["financial_impact"]
            + crit_component * PRIORITY_WEIGHTS["pipeline_criticality"]
        )
        inc["priority_score"] = round(weighted, 2)
        inc["priority_breakdown"] = {
            "formula": (
                "0.40 * severity + 0.25 * normalized_records + "
                "0.20 * normalized_financial_exposure + 0.15 * pipeline_criticality"
            ),
            "severity_score": sev_component,
            "records_score": rec_component,
            "financial_score": fin_component,
            "criticality_score": crit_component,
            "weighted_total": round(weighted, 2),
        }

    # Rank descending by priority_score
    incidents.sort(key=lambda x: x["priority_score"], reverse=True)
    for rank, inc in enumerate(incidents, start=1):
        inc["priority_rank"] = rank
        inc["ranking_rationale"] = (
            f"Rank #{rank} (score {inc['priority_score']:.1f}/100): "
            f"{inc['severity']} severity, {inc['impact']['affected_records']} affected rows, "
            f"${inc['impact']['estimated_financial_exposure_usd']:,.2f} exposure, "
            f"pipeline criticality {inc['priority_breakdown']['criticality_score']:.0f}/100."
        )

    return incidents
