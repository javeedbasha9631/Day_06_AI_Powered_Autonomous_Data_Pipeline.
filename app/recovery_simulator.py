"""Mission F, A1, A5 - Controlled Recovery Simulator & Idempotent Batch Processing.

Executes ONLY safe, local, reversible recovery simulations into data/recovery/ and
isolated SQLite staging tables AFTER explicit human approval is recorded in audit_trail.
Raw input files in data/raw/ are NEVER modified.
"""
import csv
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from app.config import RAW_DIR, RECOVERY_DIR
from app.data_generator import sha256_file
from app.database import get_conn, init_db, log_audit, utc_now_iso
from app.impact import compute_dq_breakdown, compute_payment_reconciliation
from app.watermark import detect_late_arriving_data


def _parse_qty(val: Any) -> int:
    m = re.search(r"-?\d+", str(val))
    return int(m.group(0)) if m else 0


def _parse_discount_amount(disc_str: Any, qty: int, unit_price: float) -> float:
    s = str(disc_str).strip()
    if s.endswith("%"):
        pct = float(s.rstrip("%")) / 100.0
        return round(qty * unit_price * pct, 2)
    try:
        return round(float(s), 2)
    except Exception:
        return 0.0


def run_idempotent_batch_check(
    batch_id: str,
    pipeline_name: str,
    run_id: str,
    source_csv: Path,
    target_table: str = "idempotent_orders_demo",
) -> Dict[str, Any]:
    """A1: Demonstrate that replaying the same batch twice does NOT duplicate target records."""
    init_db()
    digest = sha256_file(source_csv)[:16]
    df = pd.read_csv(source_csv)

    with get_conn() as conn:
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {target_table} (
                order_id TEXT PRIMARY KEY,
                customer_id TEXT,
                product_id TEXT,
                order_date TEXT,
                quantity INTEGER,
                unit_price REAL,
                discount REAL,
                source_system TEXT,
                batch_id TEXT
            )
            """
        )
        existing_batch = conn.execute(
            "SELECT * FROM processed_batches WHERE batch_id = ?", (batch_id,)
        ).fetchone()
        before_count = conn.execute(f"SELECT COUNT(*) FROM {target_table}").fetchone()[0]

        if existing_batch:
            return {
                "batch_id": batch_id,
                "action": "SKIPPED_ALREADY_PROCESSED",
                "idempotent_guard_triggered": True,
                "before_row_count": before_count,
                "after_row_count": before_count,
                "duplicates_added": 0,
                "message": f"Batch {batch_id} already recorded in processed_batches ({existing_batch['processed_at']}). Replay safely skipped.",
            }

        # Insert with INSERT OR IGNORE on PRIMARY KEY order_id (double guard)
        rows = [
            (
                str(r["order_id"]),
                str(r["customer_id"]),
                str(r["product_id"]),
                str(r["order_date"]),
                int(r["quantity"]),
                float(r["unit_price"]),
                float(r["discount"]),
                str(r["source_system"]),
                batch_id,
            )
            for _, r in df.iterrows()
        ]
        conn.executemany(
            f"""
            INSERT OR IGNORE INTO {target_table}
                (order_id, customer_id, product_id, order_date, quantity, unit_price, discount, source_system, batch_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        after_count = conn.execute(f"SELECT COUNT(*) FROM {target_table}").fetchone()[0]
        conn.execute(
            """
            INSERT INTO processed_batches
                (batch_id, pipeline_name, run_id, record_count, checksum, status, processed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (batch_id, pipeline_name, run_id, len(rows), digest, "COMPLETED", utc_now_iso()),
        )

    return {
        "batch_id": batch_id,
        "action": "LOADED_AND_REGISTERED",
        "idempotent_guard_triggered": False,
        "before_row_count": before_count,
        "after_row_count": after_count,
        "duplicates_added": 0,
        "rows_ingested": after_count - before_count,
        "message": f"Batch {batch_id} loaded cleanly ({after_count - before_count} unique rows) and registered in processed_batches.",
    }


def reject_proposed_action(
    incident_id: str,
    action_id: str,
    action_name: str,
    approver_name: str,
    approver_role: str,
    reason: str,
) -> Dict[str, Any]:
    """A5: Record explicit human rejection of an unsafe or AI-proposed action."""
    audit_id = log_audit(
        incident_id=incident_id,
        action_id=action_id,
        action_name=action_name,
        decision="REJECTED",
        approver_name=approver_name,
        approver_role=approver_role,
        reason=reason,
        input_batch=f"BATCH-{incident_id}",
    )
    return {
        "audit_id": audit_id,
        "incident_id": incident_id,
        "decision": "REJECTED",
        "reason": reason,
        "timestamp": utc_now_iso(),
    }


def execute_recovery_simulation(
    incident_id: str,
    approver_name: str,
    approver_role: str = "Data Reliability Engineer",
    approval_note: str = "Approved local reversible staging simulation",
    human_approved: bool = False,
    raw_dir: Path = RAW_DIR,
    recovery_dir: Path = RECOVERY_DIR,
) -> Dict[str, Any]:
    """Execute an approved, safe, local, reversible recovery simulation."""
    if not human_approved:
        raise PermissionError(
            "Explicit human approval (human_approved=True) is required before executing any recovery simulation."
        )
    if not approver_name.strip():
        raise ValueError("Approver name is required for audit trail (A5).")

    init_db()
    recovery_dir.mkdir(parents=True, exist_ok=True)
    now = utc_now_iso()

    if incident_id == "INC-01":
        batch_id = "BATCH-ORD-101"
        src = pd.read_csv(raw_dir / "orders_batch.csv")
        with get_conn() as conn:
            before_loaded = conn.execute("SELECT COUNT(*) FROM staging_inc01_partial_target").fetchone()[0]
            before_metrics = {
                "loaded_rows": int(before_loaded),
                "expected_rows": int(len(src)),
                "missing_rows": int(len(src) - before_loaded),
                "duplicate_rows": 0,
                "status": "FAILED",
            }
            # Atomic staging table rebuild (never mutates raw source)
            conn.execute("DROP TABLE IF EXISTS staging_inc01_recovered")
            conn.execute("CREATE TABLE staging_inc01_recovered AS SELECT * FROM raw_orders_ref")
            after_loaded = conn.execute("SELECT COUNT(*) FROM staging_inc01_recovered").fetchone()[0]
            dup_after = conn.execute(
                "SELECT COUNT(*) - COUNT(DISTINCT order_id) FROM staging_inc01_recovered"
            ).fetchone()[0]
            conn.execute(
                """
                INSERT OR REPLACE INTO processed_batches
                    (batch_id, pipeline_name, run_id, record_count, checksum, status, processed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (batch_id, "orders_daily_ingest", "RUN-20261226-01", int(after_loaded), sha256_file(raw_dir / "orders_batch.csv")[:16], "RECOVERED", now),
            )
        out_path = recovery_dir / "inc01_orders_recovered.csv"
        src.to_csv(out_path, index=False)
        after_metrics = {
            "loaded_rows": int(after_loaded),
            "expected_rows": int(len(src)),
            "missing_rows": int(len(src) - after_loaded),
            "duplicate_rows": int(dup_after),
            "status": "RESOLVED",
        }
        action_id, action_name = "INC01-SIM-1", "Staging-Table Safe Restart (Atomic Recovery)"
        eff_status = "RESOLVED"

    elif incident_id == "INC-02":
        batch_id = "BATCH-ORD-102"
        df = pd.read_csv(raw_dir / "orders_batch_retry_target.csv")
        before_rows = int(len(df))
        before_unique = int(df["order_id"].nunique())
        before_dups = before_rows - before_unique
        before_metrics = {
            "total_rows": before_rows,
            "unique_order_ids": before_unique,
            "duplicate_rows": before_dups,
            "status": "SUCCESS_WITH_WARNINGS",
        }
        dedup_df = df.drop_duplicates(subset=["order_id"], keep="first").copy()
        out_path = recovery_dir / "inc02_orders_deduped.csv"
        dedup_df.to_csv(out_path, index=False)
        with get_conn() as conn:
            conn.execute("DROP TABLE IF EXISTS staging_inc02_recovered")
            conn.execute(
                """
                CREATE TABLE staging_inc02_recovered AS
                SELECT order_id, customer_id, product_id, order_date,
                       quantity, unit_price, discount, source_system
                FROM staging_inc02_dup_target
                GROUP BY order_id
                """
            )
            after_rows = conn.execute("SELECT COUNT(*) FROM staging_inc02_recovered").fetchone()[0]
            after_unique = conn.execute("SELECT COUNT(DISTINCT order_id) FROM staging_inc02_recovered").fetchone()[0]
            conn.execute(
                """
                INSERT OR REPLACE INTO processed_batches
                    (batch_id, pipeline_name, run_id, record_count, checksum, status, processed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (batch_id, "orders_retry_ingest", "RUN-20261226-02", int(after_rows), sha256_file(raw_dir / "orders_batch_retry_target.csv")[:16], "RECOVERED_DEDUPED", now),
            )
        after_metrics = {
            "total_rows": int(after_rows),
            "unique_order_ids": int(after_unique),
            "duplicate_rows": int(after_rows - after_unique),
            "status": "RESOLVED",
        }
        action_id, action_name = "INC02-SIM-1", "Idempotent Deduplication & Batch Registry Lock"
        eff_status = "RESOLVED"

    elif incident_id == "INC-03":
        batch_id = "BATCH-PAY-103"
        recon = compute_payment_reconciliation(raw_dir)
        orders = pd.read_csv(raw_dir / "orders_batch.csv")
        orders["expected_amount"] = (orders["quantity"] * orders["unit_price"] - orders["discount"]).round(2)
        payments = pd.read_csv(raw_dir / "payments_batch.csv")

        valid_order_ids = set(orders["order_id"])
        success_dedup = payments[payments["payment_status"] == "SUCCESS"].drop_duplicates(subset=["order_id"], keep="first")
        exact_clean_pay = success_dedup[success_dedup["order_id"].isin(valid_order_ids)].copy()
        exact_clean_pay = exact_clean_pay.merge(orders[["order_id", "expected_amount"]], on="order_id", how="inner")
        matched_pay = exact_clean_pay[(exact_clean_pay["expected_amount"] - exact_clean_pay["amount"]).abs() <= 0.01].copy()

        # Build exceptions table
        exceptions = []
        dup_rows = payments[
            (payments["payment_status"] == "SUCCESS")
            & payments.duplicated(subset=["order_id"], keep="first")
        ]
        for _, r in dup_rows.iterrows():
            exceptions.append({**r.to_dict(), "exception_type": "DUPLICATE_PAYMENT"})
        orphans = payments[~payments["order_id"].isin(valid_order_ids)]
        for _, r in orphans.iterrows():
            exceptions.append({**r.to_dict(), "exception_type": "ORPHAN_PAYMENT"})
        non_succ = payments[payments["payment_status"] != "SUCCESS"]
        for _, r in non_succ.iterrows():
            exceptions.append({**r.to_dict(), "exception_type": f"STATUS_{r['payment_status']}"})
        mism = exact_clean_pay[(exact_clean_pay["expected_amount"] - exact_clean_pay["amount"]).abs() > 0.01]
        for _, r in mism.iterrows():
            exceptions.append(
                {
                    "payment_id": r["payment_id"],
                    "order_id": r["order_id"],
                    "amount": r["amount"],
                    "payment_status": r["payment_status"],
                    "payment_time": r["payment_time"],
                    "exception_type": f"AMOUNT_MISMATCH_DELTA_{round(float(r['expected_amount'] - r['amount']), 2)}",
                }
            )
        missing_oids = sorted(valid_order_ids - set(payments["order_id"]))
        for oid in missing_oids:
            exp_amt = float(orders.loc[orders["order_id"] == oid, "expected_amount"].iloc[0])
            exceptions.append(
                {
                    "payment_id": "MISSING",
                    "order_id": oid,
                    "amount": 0.0,
                    "payment_status": "MISSING",
                    "payment_time": "",
                    "exception_type": f"MISSING_PAYMENT_EXPECTED_{exp_amt:.2f}",
                }
            )

        out_path = recovery_dir / "inc03_payment_exceptions.csv"
        pd.DataFrame(exceptions).to_csv(out_path, index=False)
        clean_path = recovery_dir / "inc03_payments_clean_matched.csv"
        matched_pay.drop(columns=["expected_amount"]).to_csv(clean_path, index=False)

        before_metrics = {
            "duplicate_payment_rows": recon["duplicate_payment_row_count"],
            "orphan_payment_rows": recon["orphan_payment_count"],
            "missing_payment_count": recon["missing_payment_count"],
            "amount_mismatch_count": recon["amount_mismatch_count"],
            "net_ledger_variance_usd": recon["net_ledger_variance_usd"],
            "gross_exception_exposure_usd": recon["gross_exception_exposure_usd"],
            "status": "FAILED",
        }
        after_metrics = {
            "duplicate_payment_rows": 0,
            "orphan_payment_rows": 0,
            "matched_clean_payments": int(len(matched_pay)),
            "quarantined_exceptions": len(exceptions),
            "pending_finance_settlement_count": recon["missing_payment_count"] + recon["amount_mismatch_count"],
            "remaining_variance_usd": round(recon["missing_payment_usd"] + recon["amount_mismatch_usd"] + recon["non_success_payment_usd"], 2),
            "status": "PARTIALLY_RESOLVED",
        }
        action_id, action_name = "INC03-SIM-1", "Quarantine Payment Exceptions & Produce Clean Ledger"
        # Honestly report PARTIALLY_RESOLVED because missing/underpaid payments need real bank settlement!
        eff_status = "PARTIALLY_RESOLVED"

    elif incident_id == "INC-04":
        batch_id = "BATCH-ORD-104"
        drifted = pd.read_csv(raw_dir / "orders_batch_drifted.csv", dtype=str, keep_default_na=False)
        aligned_rows = []
        for _, r in drifted.iterrows():
            qty = _parse_qty(r["quantity"])
            price = float(r["item_unit_price"])
            disc = _parse_discount_amount(r["discount"], qty, price)
            aligned_rows.append(
                {
                    "order_id": r["order_id"],
                    "customer_id": r["customer_id"],
                    "product_id": r["product_id"],
                    "order_date": r["order_date"],
                    "quantity": qty,
                    "unit_price": price,
                    "discount": disc,
                    "source_system": "UNKNOWN_UPSTREAM",
                    "promo_channel_meta": r["promo_channel"],
                }
            )
        out_path = recovery_dir / "inc04_orders_aligned.csv"
        pd.DataFrame(aligned_rows).to_csv(out_path, index=False)
        before_metrics = {
            "schema_differences": 5,
            "loaded_rows": 0,
            "rejected_rows": int(len(drifted)),
            "status": "FAILED",
        }
        after_metrics = {
            "schema_differences": 0,
            "loaded_rows": len(aligned_rows),
            "rejected_rows": 0,
            "status": "RESOLVED",
        }
        action_id, action_name = "INC04-SIM-1", "Deploy Compatibility Mapping Adapter to Staging"
        eff_status = "RESOLVED"

    elif incident_id == "INC-05":
        batch_id = "BATCH-ORD-105"
        late_info = detect_late_arriving_data(raw_dir=raw_dir)
        late_rows = late_info["all_late_records"]
        out_path = recovery_dir / "inc05_late_backfill.csv"
        pd.DataFrame(late_rows).to_csv(out_path, index=False)
        with get_conn() as conn:
            conn.execute("DROP TABLE IF EXISTS staging_inc05_backfill")
            conn.execute(
                """
                CREATE TABLE staging_inc05_backfill (
                    order_id TEXT PRIMARY KEY,
                    customer_id TEXT,
                    product_id TEXT,
                    order_date TEXT,
                    quantity INTEGER,
                    unit_price REAL,
                    discount REAL,
                    source_system TEXT
                )
                """
            )
            conn.executemany(
                "INSERT OR IGNORE INTO staging_inc05_backfill VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        r["order_id"],
                        r["customer_id"],
                        r["product_id"],
                        r["order_date"],
                        int(r["quantity"]),
                        float(r["unit_price"]),
                        float(r["discount"]),
                        r["source_system"],
                    )
                    for r in late_rows
                ],
            )
            backfilled_count = conn.execute("SELECT COUNT(*) FROM staging_inc05_backfill").fetchone()[0]
        before_metrics = {
            "total_batch_rows": late_info["total_records"],
            "loaded_rows": late_info["ontime_count"],
            "unprocessed_late_rows": late_info["late_count"],
            "full_history_reload_required": False,
            "status": "SUCCESS_WITH_WARNINGS",
        }
        after_metrics = {
            "total_batch_rows": late_info["total_records"],
            "loaded_rows": late_info["ontime_count"] + int(backfilled_count),
            "unprocessed_late_rows": 0,
            "backfilled_late_rows": int(backfilled_count),
            "full_history_reload_required": False,
            "status": "RESOLVED",
        }
        action_id, action_name = "INC05-SIM-1", "Controlled Watermark-Scoped Backfill"
        eff_status = "RESOLVED"

    elif incident_id == "INC-06":
        batch_id = "BATCH-ORD-106"
        dq_info = compute_dq_breakdown(raw_dir)
        df = pd.read_csv(raw_dir / "orders_batch_dq.csv", keep_default_na=False)
        bad_set = set(dq_info["bad_order_ids"])
        bad_df = df[df["order_id"].isin(bad_set)].copy()
        clean_df = df[~df["order_id"].isin(bad_set)].copy()
        out_path = recovery_dir / "inc06_clean_orders.csv"
        quarantine_path = recovery_dir / "inc06_quarantine_invalid.csv"
        clean_df.to_csv(out_path, index=False)
        bad_df.to_csv(quarantine_path, index=False)
        before_metrics = {
            "checked_rows": dq_info["checked_count"],
            "valid_rows": dq_info["valid_count"],
            "failed_rows": dq_info["failed_count"],
            "failure_rate_pct": dq_info["failure_rate_pct"],
            "quarantined_rows": 0,
            "status": "SUCCESS_WITH_WARNINGS",
        }
        after_metrics = {
            "checked_rows": int(len(clean_df)),
            "valid_rows": int(len(clean_df)),
            "failed_rows": 0,
            "failure_rate_pct": 0.0,
            "quarantined_rows": int(len(bad_df)),
            "status": "RESOLVED",
        }
        action_id, action_name = "INC06-SIM-1", "Quarantine Invalid DQ Rows & Promote Clean Subset"
        eff_status = "RESOLVED"

    else:
        raise ValueError(f"Unknown incident_id: {incident_id}")

    # Persist recovery state & audit trail (A5)
    with get_conn() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO recovery_state (
                incident_id, status, approved_by, approved_at, executed_at,
                output_path, before_json, after_json, effectiveness_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                incident_id,
                eff_status,
                f"{approver_name} ({approver_role})",
                now,
                now,
                str(out_path.relative_to(raw_dir.parent.parent)),
                json.dumps(before_metrics),
                json.dumps(after_metrics),
                eff_status,
            ),
        )

    audit_id = log_audit(
        incident_id=incident_id,
        action_id=action_id,
        action_name=action_name,
        decision="APPROVED_AND_EXECUTED",
        approver_name=approver_name,
        approver_role=approver_role,
        reason=approval_note,
        input_batch=batch_id,
        before_metrics=json.dumps(before_metrics),
        after_metrics=json.dumps(after_metrics),
    )

    return {
        "incident_id": incident_id,
        "audit_id": audit_id,
        "action_id": action_id,
        "action_name": action_name,
        "approved_by": f"{approver_name} ({approver_role})",
        "executed_at": now,
        "output_path": str(out_path.relative_to(raw_dir.parent.parent)),
        "before_metrics": before_metrics,
        "after_metrics": after_metrics,
        "effectiveness_status": eff_status,
    }


def reset_recovery_state() -> None:
    """Reset simulated recovery outputs in SQLite without altering raw files."""
    init_db()
    with get_conn() as conn:
        conn.execute("DELETE FROM recovery_state")
        conn.execute("DROP TABLE IF EXISTS staging_inc01_recovered")
        conn.execute("DROP TABLE IF EXISTS staging_inc02_recovered")
        conn.execute("DROP TABLE IF EXISTS staging_inc05_backfill")
        conn.execute("DROP TABLE IF EXISTS idempotent_orders_demo")
        conn.execute("DELETE FROM processed_batches WHERE batch_id != 'BATCH-INV-100'")
