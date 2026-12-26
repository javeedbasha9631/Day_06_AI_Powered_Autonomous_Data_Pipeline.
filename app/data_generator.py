"""Deterministic synthetic data generator for NorthStar Retail Analytics (Day 06)."""
import csv
import hashlib
import json
import random
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List

from app.config import RAW_DIR, WATERMARK_CUTOFF
from app.database import get_conn, init_db, utc_now_iso


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _write_csv(path: Path, fieldnames: List[str], rows: List[Dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def generate_all(raw_dir: Path = RAW_DIR, seed_db: bool = True) -> Dict[str, int]:
    """Generate complete reproducible synthetic dataset covering all 6 incidents."""
    rng = random.Random(20261226)
    raw_dir.mkdir(parents=True, exist_ok=True)

    # Catalog & reference entities
    warehouses = ["WH-NORTH-01", "WH-SOUTH-02", "WH-EAST-03", "WH-WEST-04"]
    source_systems = ["WEB_STORE", "MOBILE_APP", "POS_RETAIL", "MARKETPLACE"]
    products = [
        {"product_id": f"PROD-{i:03d}", "base_price": round(rng.uniform(19.99, 249.99), 2)}
        for i in range(1, 51)
    ]
    valid_product_ids = [p["product_id"] for p in products]
    product_price_map = {p["product_id"]: p["base_price"] for p in products}
    customers = [f"CUST-{i:04d}" for i in range(1, 221)]

    # 1. inventory_snapshot.csv (200 rows: 50 products x 4 warehouses)
    inventory_rows = []
    for p in products:
        for wh in warehouses:
            inventory_rows.append(
                {
                    "product_id": p["product_id"],
                    "snapshot_date": "2026-12-26",
                    "available_quantity": rng.randint(15, 450),
                    "warehouse_id": wh,
                }
            )
    _write_csv(
        raw_dir / "inventory_snapshot.csv",
        ["product_id", "snapshot_date", "available_quantity", "warehouse_id"],
        inventory_rows,
    )

    # 2. orders_batch.csv (500 base paid orders ORD-10001..ORD-10500)
    # Also used as baseline for INC-01 (partial load 320/500), INC-02 (duplicate retry),
    # INC-03 (payment reconciliation).
    base_orders = []
    base_date = datetime(2026, 12, 25, 6, 0, 0)
    for idx in range(1, 501):
        prod = rng.choice(products)
        qty = rng.randint(1, 5)
        unit_price = prod["base_price"]
        discount = round(rng.choice([0.0, 0.0, 0.0, 0.05, 0.10, 0.15]) * qty * unit_price, 2)
        order_dt = base_date + timedelta(minutes=idx * 2)
        base_orders.append(
            {
                "order_id": f"ORD-{10000 + idx}",
                "customer_id": rng.choice(customers),
                "product_id": prod["product_id"],
                "order_date": order_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "quantity": qty,
                "unit_price": unit_price,
                "discount": discount,
                "source_system": rng.choice(source_systems),
            }
        )
    _write_csv(
        raw_dir / "orders_batch.csv",
        [
            "order_id",
            "customer_id",
            "product_id",
            "order_date",
            "quantity",
            "unit_price",
            "discount",
            "source_system",
        ],
        base_orders,
    )

    # 3. orders_batch_retry_target.csv (INC-02: 500 base + 45 retried duplicate order_ids = 545 rows)
    dup_subset = [dict(r) for r in base_orders[120:165]]
    retry_target_rows = [dict(r) for r in base_orders] + dup_subset
    _write_csv(
        raw_dir / "orders_batch_retry_target.csv",
        [
            "order_id",
            "customer_id",
            "product_id",
            "order_date",
            "quantity",
            "unit_price",
            "discount",
            "source_system",
        ],
        retry_target_rows,
    )

    # 4. orders_batch_drifted.csv (INC-04: Schema Drift)
    # Renamed: unit_price -> item_unit_price
    # Type-changed: quantity (int -> string "2 units"), discount (float -> string "5%")
    # Added: promo_channel
    # Removed: source_system
    drifted_rows = []
    for idx, r in enumerate(base_orders[:120]):
        drifted_rows.append(
            {
                "order_id": r["order_id"],
                "customer_id": r["customer_id"],
                "product_id": r["product_id"],
                "order_date": r["order_date"],
                "quantity": f"{r['quantity']} units",
                "item_unit_price": r["unit_price"],
                "discount": f"{int(round((r['discount'] / max(r['quantity']*r['unit_price'], 1)) * 100))}%",
                "promo_channel": rng.choice(["WINTER_SALE", "EMAIL_VIP", "ORGANIC", "PARTNER"]),
            }
        )
    _write_csv(
        raw_dir / "orders_batch_drifted.csv",
        [
            "order_id",
            "customer_id",
            "product_id",
            "order_date",
            "quantity",
            "item_unit_price",
            "discount",
            "promo_channel",
        ],
        drifted_rows,
    )

    # 5. orders_batch_late.csv (INC-05: 60 records: 36 on-time >= 2026-12-25, 24 late < 2026-12-25)
    late_batch_rows = []
    for i in range(1, 25):
        prod = rng.choice(products)
        qty = rng.randint(1, 4)
        ev_dt = datetime(2026, 12, 20, 8, 0, 0) + timedelta(hours=i * 4)
        late_batch_rows.append(
            {
                "order_id": f"ORD-LATE-{i:03d}",
                "customer_id": rng.choice(customers),
                "product_id": prod["product_id"],
                "order_date": ev_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "quantity": qty,
                "unit_price": prod["base_price"],
                "discount": 0.0,
                "source_system": "POS_RETAIL",
            }
        )
    for i in range(1, 37):
        prod = rng.choice(products)
        qty = rng.randint(1, 4)
        ev_dt = datetime(2026, 12, 25, 10, 0, 0) + timedelta(minutes=i * 15)
        late_batch_rows.append(
            {
                "order_id": f"ORD-CUR-{i:03d}",
                "customer_id": rng.choice(customers),
                "product_id": prod["product_id"],
                "order_date": ev_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "quantity": qty,
                "unit_price": prod["base_price"],
                "discount": 0.0,
                "source_system": "WEB_STORE",
            }
        )
    _write_csv(
        raw_dir / "orders_batch_late.csv",
        [
            "order_id",
            "customer_id",
            "product_id",
            "order_date",
            "quantity",
            "unit_price",
            "discount",
            "source_system",
        ],
        late_batch_rows,
    )

    # 6. orders_batch_dq.csv (INC-06: 500 rows with 35 invalid records: 14 bad dates, 12 missing/unknown FKs, 9 negative qty)
    dq_rows = [dict(r) for r in base_orders]
    for i in range(0, 14):
        dq_rows[i]["order_date"] = "2026-13-45T99:00:00Z" if i % 2 == 0 else "INVALID_DATE"
    for i in range(14, 20):
        dq_rows[i]["customer_id"] = "" if i % 2 == 0 else "CUST-9999"
    for i in range(20, 26):
        dq_rows[i]["product_id"] = "PROD-999"
    for i in range(26, 35):
        dq_rows[i]["quantity"] = -rng.randint(1, 5)
    _write_csv(
        raw_dir / "orders_batch_dq.csv",
        [
            "order_id",
            "customer_id",
            "product_id",
            "order_date",
            "quantity",
            "unit_price",
            "discount",
            "source_system",
        ],
        dq_rows,
    )

    # 7. payments_batch.csv (INC-03: Reconciliation Mismatch vs 500 paid orders)
    # 0..461 (462 rows): exact match SUCCESS
    # 462..479 (18 rows): MISSING payment (omitted completely)
    # 480..491 (12 rows): MISMATCHED amount (underpaid by $12.50 - $45.00)
    # 492..499 (8 rows): FAILED / PENDING status
    # Plus 9 duplicate payment rows for indices 10..18 (same order_id, duplicate SUCCESS)
    # Plus 3 orphan payments referencing non-existent order IDs ORD-99001..ORD-99003
    payment_rows = []
    pay_counter = 1

    def order_net_amount(order: Dict) -> float:
        return round(order["quantity"] * order["unit_price"] - order["discount"], 2)

    for idx, order in enumerate(base_orders):
        net = order_net_amount(order)
        pay_dt = (datetime.strptime(order["order_date"], "%Y-%m-%dT%H:%M:%SZ") + timedelta(minutes=3)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        if idx < 462:
            payment_rows.append(
                {
                    "payment_id": f"PAY-{20000 + pay_counter}",
                    "order_id": order["order_id"],
                    "amount": net,
                    "payment_status": "SUCCESS",
                    "payment_time": pay_dt,
                }
            )
            pay_counter += 1
        elif 462 <= idx < 480:
            # Missing payment intentionally skipped
            continue
        elif 480 <= idx < 492:
            short = round(rng.uniform(12.50, 48.00), 2)
            mismatched = round(max(1.00, net - short), 2)
            payment_rows.append(
                {
                    "payment_id": f"PAY-{20000 + pay_counter}",
                    "order_id": order["order_id"],
                    "amount": mismatched,
                    "payment_status": "SUCCESS",
                    "payment_time": pay_dt,
                }
            )
            pay_counter += 1
        else:
            payment_rows.append(
                {
                    "payment_id": f"PAY-{20000 + pay_counter}",
                    "order_id": order["order_id"],
                    "amount": net,
                    "payment_status": "FAILED" if idx % 2 == 0 else "PENDING",
                    "payment_time": pay_dt,
                }
            )
            pay_counter += 1

    # Add 9 duplicate payments (same order_id, 6 with new payment_id, 3 exact duplicate payment_id)
    for dup_i in range(10, 19):
        order = base_orders[dup_i]
        net = order_net_amount(order)
        pay_dt = (datetime.strptime(order["order_date"], "%Y-%m-%dT%H:%M:%SZ") + timedelta(minutes=8)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        if dup_i < 16:
            pid = f"PAY-{20000 + pay_counter}"
            pay_counter += 1
        else:
            pid = payment_rows[dup_i]["payment_id"]  # exact duplicate payment_id too
        payment_rows.append(
            {
                "payment_id": pid,
                "order_id": order["order_id"],
                "amount": net,
                "payment_status": "SUCCESS",
                "payment_time": pay_dt,
            }
        )

    # Add 3 orphan payments
    for o_i in range(1, 4):
        payment_rows.append(
            {
                "payment_id": f"PAY-{20000 + pay_counter}",
                "order_id": f"ORD-99{o_i:03d}",
                "amount": round(rng.uniform(40.0, 150.0), 2),
                "payment_status": "SUCCESS",
                "payment_time": "2026-12-25T15:30:00Z",
            }
        )
        pay_counter += 1

    _write_csv(
        raw_dir / "payments_batch.csv",
        ["payment_id", "order_id", "amount", "payment_status", "payment_time"],
        payment_rows,
    )

    # 8. pipeline_runs.csv
    pipeline_runs = [
        {
            "run_id": "RUN-20261226-00",
            "pipeline_name": "inventory_daily_snapshot",
            "start_time": "2026-12-26T01:00:00Z",
            "end_time": "2026-12-26T01:04:12Z",
            "status": "SUCCESS",
            "source_count": 200,
            "processed_count": 200,
            "rejected_count": 0,
            "loaded_count": 200,
        },
        {
            "run_id": "RUN-20261226-01",
            "pipeline_name": "orders_daily_ingest",
            "start_time": "2026-12-26T02:00:00Z",
            "end_time": "2026-12-26T02:06:45Z",
            "status": "FAILED",
            "source_count": 500,
            "processed_count": 500,
            "rejected_count": 0,
            "loaded_count": 320,
        },
        {
            "run_id": "RUN-20261226-02",
            "pipeline_name": "orders_retry_ingest",
            "start_time": "2026-12-26T02:30:00Z",
            "end_time": "2026-12-26T02:39:10Z",
            "status": "SUCCESS_WITH_WARNINGS",
            "source_count": 500,
            "processed_count": 545,
            "rejected_count": 0,
            "loaded_count": 545,
        },
        {
            "run_id": "RUN-20261226-03",
            "pipeline_name": "payments_reconcile",
            "start_time": "2026-12-26T03:00:00Z",
            "end_time": "2026-12-26T03:07:22Z",
            "status": "FAILED",
            "source_count": 500,
            "processed_count": 494,
            "rejected_count": 8,
            "loaded_count": 486,
        },
        {
            "run_id": "RUN-20261226-04",
            "pipeline_name": "orders_schema_ingest",
            "start_time": "2026-12-26T03:30:00Z",
            "end_time": "2026-12-26T03:32:18Z",
            "status": "FAILED",
            "source_count": 120,
            "processed_count": 120,
            "rejected_count": 120,
            "loaded_count": 0,
        },
        {
            "run_id": "RUN-20261226-05",
            "pipeline_name": "orders_incremental",
            "start_time": "2026-12-26T04:00:00Z",
            "end_time": "2026-12-26T04:03:05Z",
            "status": "SUCCESS_WITH_WARNINGS",
            "source_count": 60,
            "processed_count": 60,
            "rejected_count": 24,
            "loaded_count": 36,
        },
        {
            "run_id": "RUN-20261226-06",
            "pipeline_name": "orders_dq_pipeline",
            "start_time": "2026-12-26T04:30:00Z",
            "end_time": "2026-12-26T04:36:50Z",
            "status": "SUCCESS_WITH_WARNINGS",
            "source_count": 500,
            "processed_count": 500,
            "rejected_count": 0,
            "loaded_count": 500,
        },
    ]
    _write_csv(
        raw_dir / "pipeline_runs.csv",
        [
            "run_id",
            "pipeline_name",
            "start_time",
            "end_time",
            "status",
            "source_count",
            "processed_count",
            "rejected_count",
            "loaded_count",
        ],
        pipeline_runs,
    )

    # 9. pipeline_tasks.csv
    pipeline_tasks = [
        # Healthy inventory run
        {"run_id": "RUN-20261226-00", "task_id": "T00-1", "task_name": "extract", "task_status": "SUCCESS", "duration_seconds": 62, "rows_read": 200, "rows_written": 200},
        {"run_id": "RUN-20261226-00", "task_id": "T00-2", "task_name": "validate", "task_status": "SUCCESS", "duration_seconds": 48, "rows_read": 200, "rows_written": 200},
        {"run_id": "RUN-20261226-00", "task_id": "T00-3", "task_name": "transform", "task_status": "SUCCESS", "duration_seconds": 74, "rows_read": 200, "rows_written": 200},
        {"run_id": "RUN-20261226-00", "task_id": "T00-4", "task_name": "load", "task_status": "SUCCESS", "duration_seconds": 68, "rows_read": 200, "rows_written": 200},
        # INC-01 Partial load
        {"run_id": "RUN-20261226-01", "task_id": "T01-1", "task_name": "extract", "task_status": "SUCCESS", "duration_seconds": 85, "rows_read": 500, "rows_written": 500},
        {"run_id": "RUN-20261226-01", "task_id": "T01-2", "task_name": "validate", "task_status": "SUCCESS", "duration_seconds": 64, "rows_read": 500, "rows_written": 500},
        {"run_id": "RUN-20261226-01", "task_id": "T01-3", "task_name": "transform", "task_status": "SUCCESS", "duration_seconds": 96, "rows_read": 500, "rows_written": 500},
        {"run_id": "RUN-20261226-01", "task_id": "T01-4", "task_name": "load", "task_status": "FAILED", "duration_seconds": 160, "rows_read": 500, "rows_written": 320},
        {"run_id": "RUN-20261226-01", "task_id": "T01-5", "task_name": "reconcile", "task_status": "SKIPPED", "duration_seconds": 0, "rows_read": 0, "rows_written": 0},
        {"run_id": "RUN-20261226-01", "task_id": "T01-6", "task_name": "publish_dashboard", "task_status": "SKIPPED", "duration_seconds": 0, "rows_read": 0, "rows_written": 0},
        # INC-02 Duplicate batch after retry
        {"run_id": "RUN-20261226-02", "task_id": "T02-1", "task_name": "extract", "task_status": "SUCCESS", "duration_seconds": 90, "rows_read": 500, "rows_written": 500},
        {"run_id": "RUN-20261226-02", "task_id": "T02-2", "task_name": "validate", "task_status": "SUCCESS", "duration_seconds": 70, "rows_read": 500, "rows_written": 500},
        {"run_id": "RUN-20261226-02", "task_id": "T02-3", "task_name": "transform", "task_status": "SUCCESS", "duration_seconds": 140, "rows_read": 500, "rows_written": 500},
        {"run_id": "RUN-20261226-02", "task_id": "T02-4", "task_name": "load", "task_status": "WARNING", "duration_seconds": 250, "rows_read": 545, "rows_written": 545},
        # INC-03 Payment reconciliation mismatch
        {"run_id": "RUN-20261226-03", "task_id": "T03-1", "task_name": "extract", "task_status": "SUCCESS", "duration_seconds": 78, "rows_read": 494, "rows_written": 494},
        {"run_id": "RUN-20261226-03", "task_id": "T03-2", "task_name": "validate", "task_status": "SUCCESS", "duration_seconds": 65, "rows_read": 494, "rows_written": 486},
        {"run_id": "RUN-20261226-03", "task_id": "T03-3", "task_name": "load", "task_status": "SUCCESS", "duration_seconds": 112, "rows_read": 486, "rows_written": 486},
        {"run_id": "RUN-20261226-03", "task_id": "T03-4", "task_name": "reconcile", "task_status": "FAILED", "duration_seconds": 187, "rows_read": 500, "rows_written": 462},
        # INC-04 Schema drift
        {"run_id": "RUN-20261226-04", "task_id": "T04-1", "task_name": "extract", "task_status": "SUCCESS", "duration_seconds": 44, "rows_read": 120, "rows_written": 120},
        {"run_id": "RUN-20261226-04", "task_id": "T04-2", "task_name": "validate", "task_status": "FAILED", "duration_seconds": 38, "rows_read": 120, "rows_written": 0},
        {"run_id": "RUN-20261226-04", "task_id": "T04-3", "task_name": "transform", "task_status": "SKIPPED", "duration_seconds": 0, "rows_read": 0, "rows_written": 0},
        {"run_id": "RUN-20261226-04", "task_id": "T04-4", "task_name": "load", "task_status": "SKIPPED", "duration_seconds": 0, "rows_read": 0, "rows_written": 0},
        # INC-05 Late-arriving data
        {"run_id": "RUN-20261226-05", "task_id": "T05-1", "task_name": "extract", "task_status": "SUCCESS", "duration_seconds": 40, "rows_read": 60, "rows_written": 60},
        {"run_id": "RUN-20261226-05", "task_id": "T05-2", "task_name": "validate", "task_status": "WARNING", "duration_seconds": 35, "rows_read": 60, "rows_written": 36},
        {"run_id": "RUN-20261226-05", "task_id": "T05-3", "task_name": "load", "task_status": "SUCCESS", "duration_seconds": 52, "rows_read": 36, "rows_written": 36},
        # INC-06 DQ threshold breach
        {"run_id": "RUN-20261226-06", "task_id": "T06-1", "task_name": "extract", "task_status": "SUCCESS", "duration_seconds": 80, "rows_read": 500, "rows_written": 500},
        {"run_id": "RUN-20261226-06", "task_id": "T06-2", "task_name": "validate", "task_status": "WARNING", "duration_seconds": 95, "rows_read": 500, "rows_written": 500},
        {"run_id": "RUN-20261226-06", "task_id": "T06-3", "task_name": "transform", "task_status": "SUCCESS", "duration_seconds": 115, "rows_read": 500, "rows_written": 500},
        {"run_id": "RUN-20261226-06", "task_id": "T06-4", "task_name": "load", "task_status": "SUCCESS", "duration_seconds": 120, "rows_read": 500, "rows_written": 500},
    ]
    _write_csv(
        raw_dir / "pipeline_tasks.csv",
        ["run_id", "task_id", "task_name", "task_status", "duration_seconds", "rows_read", "rows_written"],
        pipeline_tasks,
    )

    # 10. pipeline_logs.csv
    pipeline_logs = [
        {"timestamp": "2026-12-26T01:04:12Z", "run_id": "RUN-20261226-00", "stage": "load", "severity": "INFO", "error_code": "OK", "message": "Inventory snapshot loaded cleanly (200 rows across 4 warehouses)."},
        {"timestamp": "2026-12-26T02:02:10Z", "run_id": "RUN-20261226-01", "stage": "extract", "severity": "INFO", "error_code": "OK", "message": "Extracted 500 records from orders_batch.csv (BATCH-ORD-101)."},
        {"timestamp": "2026-12-26T02:05:58Z", "run_id": "RUN-20261226-01", "stage": "load", "severity": "ERROR", "error_code": "DB_CONN_RESET", "message": "Connection reset by peer during chunk 4/5 commit at row 320 of 500."},
        {"timestamp": "2026-12-26T02:06:45Z", "run_id": "RUN-20261226-01", "stage": "load", "severity": "CRITICAL", "error_code": "PARTIAL_BATCH_LOAD", "message": "Job FAILED after load stage: 320 rows committed to target, 180 rows missing."},
        {"timestamp": "2026-12-26T02:34:20Z", "run_id": "RUN-20261226-02", "stage": "load", "severity": "WARN", "error_code": "LOAD_TIMEOUT_RETRY", "message": "Gateway timeout after write ACK; retry attempt 1 triggered for BATCH-ORD-102 without idempotency key."},
        {"timestamp": "2026-12-26T02:38:55Z", "run_id": "RUN-20261226-02", "stage": "load", "severity": "ERROR", "error_code": "DUPLICATE_PRIMARY_KEY", "message": "Detected 45 duplicate order_id rows (ORD-10121..ORD-10165) in target table."},
        {"timestamp": "2026-12-26T03:04:15Z", "run_id": "RUN-20261226-03", "stage": "validate", "severity": "WARN", "error_code": "PAYMENT_STATUS_NON_SUCCESS", "message": "8 payments marked FAILED/PENDING and excluded from settled revenue."},
        {"timestamp": "2026-12-26T03:06:50Z", "run_id": "RUN-20261226-03", "stage": "reconcile", "severity": "CRITICAL", "error_code": "RECON_VARIANCE_BREACH", "message": "Order-to-payment reconciliation failed: 18 missing payments, 12 amount mismatches, 9 duplicate payments, 3 orphan payments."},
        {"timestamp": "2026-12-26T03:31:20Z", "run_id": "RUN-20261226-04", "stage": "extract", "severity": "INFO", "error_code": "OK", "message": "Extracted 120 records from orders_batch_drifted.csv (BATCH-ORD-104)."},
        {"timestamp": "2026-12-26T03:32:05Z", "run_id": "RUN-20261226-04", "stage": "validate", "severity": "ERROR", "error_code": "SCHEMA_CONTRACT_VIOLATION", "message": "Schema drift detected: unit_price renamed to item_unit_price; source_system removed; promo_channel added; quantity/discount types changed to string."},
        {"timestamp": "2026-12-26T03:32:18Z", "run_id": "RUN-20261226-04", "stage": "validate", "severity": "HIGH", "error_code": "BATCH_ABORTED_COMPAT", "message": "Load halted to prevent silent null injection into unit_price and type coercion failures."},
        {"timestamp": "2026-12-26T04:01:40Z", "run_id": "RUN-20261226-05", "stage": "validate", "severity": "WARN", "error_code": "LATE_ARRIVING_RECORDS", "message": "24 records carry order_date earlier than last successful watermark 2026-12-25T00:00:00Z."},
        {"timestamp": "2026-12-26T04:03:05Z", "run_id": "RUN-20261226-05", "stage": "load", "severity": "WARN", "error_code": "WATERMARK_SKIP_RISK", "message": "Loaded 36 current-window rows; 24 late-arriving rows held for controlled backfill."},
        {"timestamp": "2026-12-26T04:33:12Z", "run_id": "RUN-20261226-06", "stage": "validate", "severity": "ERROR", "error_code": "DQ_THRESHOLD_EXCEEDED", "message": "Data quality failures 35/500 (7.0%) exceed configured threshold 2.0%: 14 invalid dates, 12 missing/unknown foreign keys, 9 negative quantities."},
        {"timestamp": "2026-12-26T04:36:50Z", "run_id": "RUN-20261226-06", "stage": "load", "severity": "WARN", "error_code": "DIRTY_BATCH_LOADED", "message": "Pipeline completed technically without blocking; quarantine decision required immediately."},
    ]
    _write_csv(
        raw_dir / "pipeline_logs.csv",
        ["timestamp", "run_id", "stage", "severity", "error_code", "message"],
        pipeline_logs,
    )

    # 11. data_quality_results.csv
    dq_results = [
        {"run_id": "RUN-20261226-00", "rule_name": "inventory_non_negative", "checked_count": 200, "failed_count": 0, "status": "PASS"},
        {"run_id": "RUN-20261226-01", "rule_name": "row_count_match_source_to_target", "checked_count": 500, "failed_count": 180, "status": "FAIL"},
        {"run_id": "RUN-20261226-02", "rule_name": "unique_order_id_check", "checked_count": 545, "failed_count": 45, "status": "FAIL"},
        {"run_id": "RUN-20261226-03", "rule_name": "payment_order_reconciliation", "checked_count": 500, "failed_count": 38, "status": "FAIL"},
        {"run_id": "RUN-20261226-04", "rule_name": "schema_contract_conformance", "checked_count": 8, "failed_count": 5, "status": "FAIL"},
        {"run_id": "RUN-20261226-05", "rule_name": "event_watermark_freshness", "checked_count": 60, "failed_count": 24, "status": "WARN"},
        {"run_id": "RUN-20261226-06", "rule_name": "valid_order_date", "checked_count": 500, "failed_count": 14, "status": "FAIL"},
        {"run_id": "RUN-20261226-06", "rule_name": "valid_foreign_keys", "checked_count": 500, "failed_count": 12, "status": "FAIL"},
        {"run_id": "RUN-20261226-06", "rule_name": "positive_quantity", "checked_count": 500, "failed_count": 9, "status": "FAIL"},
    ]
    _write_csv(
        raw_dir / "data_quality_results.csv",
        ["run_id", "rule_name", "checked_count", "failed_count", "status"],
        dq_results,
    )

    # 12. pipeline_config.json
    pipeline_config = {
        "platform": "NorthStar Retail Analytics - Reliability Platform",
        "environment": "local_demo_sandbox",
        "source_paths": {
            "pipeline_runs": "data/raw/pipeline_runs.csv",
            "pipeline_tasks": "data/raw/pipeline_tasks.csv",
            "pipeline_logs": "data/raw/pipeline_logs.csv",
            "orders_batch": "data/raw/orders_batch.csv",
            "orders_batch_retry_target": "data/raw/orders_batch_retry_target.csv",
            "orders_batch_drifted": "data/raw/orders_batch_drifted.csv",
            "orders_batch_late": "data/raw/orders_batch_late.csv",
            "orders_batch_dq": "data/raw/orders_batch_dq.csv",
            "payments_batch": "data/raw/payments_batch.csv",
            "inventory_snapshot": "data/raw/inventory_snapshot.csv",
            "data_quality_results": "data/raw/data_quality_results.csv",
            "schema_contract": "data/raw/schema_contract.json",
        },
        "expected_thresholds": {
            "max_dq_failure_rate_pct": 2.0,
            "max_reconciliation_variance_usd": 50.0,
            "max_duplicate_rows": 0,
            "max_partial_load_gap": 0,
            "max_late_arrival_pct": 5.0,
        },
        "retry_limit": 2,
        "watermarks": {
            "orders_incremental": WATERMARK_CUTOFF,
        },
        "allowed_recovery_operations": [
            "staging_table_safe_restart",
            "idempotent_deduplicate_by_order_id",
            "quarantine_payment_exceptions",
            "schema_mapping_adapter_staging",
            "controlled_watermark_backfill",
            "quarantine_invalid_dq_rows",
        ],
        "disallowed_automated_operations": [
            "DROP_TABLE",
            "TRUNCATE_PRODUCTION",
            "DELETE_RAW_SOURCE_FILES",
            "FULL_HISTORY_RELOAD_UNAPPROVED",
            "DIRECT_AI_SQL_EXECUTION",
        ],
        "pipeline_dag": {
            "stages": [
                {"id": "extract", "label": "Extract Raw Batches", "depends_on": []},
                {"id": "validate", "label": "Schema & DQ Validate", "depends_on": ["extract"]},
                {"id": "transform", "label": "Transform & Enrich", "depends_on": ["validate"]},
                {"id": "load", "label": "Load Staging/Target", "depends_on": ["transform"]},
                {"id": "reconcile", "label": "Orders-Payments Reconcile", "depends_on": ["load"]},
                {"id": "publish_dashboard", "label": "Publish Management KPIs", "depends_on": ["reconcile"]},
            ]
        },
    }
    with open(raw_dir / "pipeline_config.json", "w", encoding="utf-8") as f:
        json.dump(pipeline_config, f, indent=2)

    # 13. schema_contract.json (A7 Drift Detection baseline)
    schema_contract = {
        "contract_name": "northstar_orders_v1",
        "version": "1.2.0",
        "primary_key": ["order_id"],
        "columns": {
            "order_id": {"type": "string", "nullable": False},
            "customer_id": {"type": "string", "nullable": False},
            "product_id": {"type": "string", "nullable": False},
            "order_date": {"type": "datetime", "nullable": False},
            "quantity": {"type": "integer", "nullable": False},
            "unit_price": {"type": "float", "nullable": False},
            "discount": {"type": "float", "nullable": True},
            "source_system": {"type": "string", "nullable": False},
        },
    }
    with open(raw_dir / "schema_contract.json", "w", encoding="utf-8") as f:
        json.dump(schema_contract, f, indent=2)

    if seed_db:
        seed_staging_and_checksums(raw_dir)

    return {
        "inventory_rows": len(inventory_rows),
        "orders_rows": len(base_orders),
        "retry_target_rows": len(retry_target_rows),
        "drifted_rows": len(drifted_rows),
        "late_batch_rows": len(late_batch_rows),
        "dq_rows": len(dq_rows),
        "payment_rows": len(payment_rows),
        "runs": len(pipeline_runs),
        "tasks": len(pipeline_tasks),
        "logs": len(pipeline_logs),
    }


def seed_staging_and_checksums(raw_dir: Path = RAW_DIR) -> None:
    """Seed SQLite baseline checksums and initial staging/target tables."""
    init_db()
    with get_conn() as conn:
        # Record immutable raw file checksums
        for fpath in sorted(raw_dir.glob("*")):
            if fpath.is_file():
                digest = sha256_file(fpath)
                conn.execute(
                    "INSERT OR REPLACE INTO raw_checksums (filename, sha256, recorded_at) VALUES (?, ?, ?)",
                    (fpath.name, digest, utc_now_iso()),
                )

        # Create initial simulated target tables for deterministic SQL checks
        conn.execute("DROP TABLE IF EXISTS raw_orders_ref")
        conn.execute(
            """
            CREATE TABLE raw_orders_ref (
                order_id TEXT, customer_id TEXT, product_id TEXT,
                order_date TEXT, quantity INTEGER, unit_price REAL,
                discount REAL, source_system TEXT
            )
            """
        )
        with open(raw_dir / "orders_batch.csv", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            rows = [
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
                for r in reader
            ]
        conn.executemany(
            "INSERT INTO raw_orders_ref VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows
        )

        # INC-01 partial load target (only first 320 rows)
        conn.execute("DROP TABLE IF EXISTS staging_inc01_partial_target")
        conn.execute(
            "CREATE TABLE staging_inc01_partial_target AS SELECT * FROM raw_orders_ref LIMIT 320"
        )

        # INC-02 duplicate batch target (545 rows)
        conn.execute("DROP TABLE IF EXISTS staging_inc02_dup_target")
        conn.execute(
            """
            CREATE TABLE staging_inc02_dup_target (
                order_id TEXT, customer_id TEXT, product_id TEXT,
                order_date TEXT, quantity INTEGER, unit_price REAL,
                discount REAL, source_system TEXT
            )
            """
        )
        with open(raw_dir / "orders_batch_retry_target.csv", encoding="utf-8") as f:
            dup_rows = [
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
                for r in csv.DictReader(f)
            ]
        conn.executemany(
            "INSERT INTO staging_inc02_dup_target VALUES (?, ?, ?, ?, ?, ?, ?, ?)", dup_rows
        )

        # Raw payments table for deterministic SQL reconciliation
        conn.execute("DROP TABLE IF EXISTS raw_payments_ref")
        conn.execute(
            """
            CREATE TABLE raw_payments_ref (
                payment_id TEXT, order_id TEXT, amount REAL,
                payment_status TEXT, payment_time TEXT
            )
            """
        )
        with open(raw_dir / "payments_batch.csv", encoding="utf-8") as f:
            pay_rows = [
                (
                    r["payment_id"],
                    r["order_id"],
                    float(r["amount"]),
                    r["payment_status"],
                    r["payment_time"],
                )
                for r in csv.DictReader(f)
            ]
        conn.executemany(
            "INSERT INTO raw_payments_ref VALUES (?, ?, ?, ?, ?)", pay_rows
        )

        # Register baseline already-processed batch for RUN-20261226-00 & RUN-20261226-02 demo
        conn.execute(
            """
            INSERT OR IGNORE INTO processed_batches
                (batch_id, pipeline_name, run_id, record_count, checksum, status, processed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "BATCH-INV-100",
                "inventory_daily_snapshot",
                "RUN-20261226-00",
                200,
                sha256_file(raw_dir / "inventory_snapshot.csv")[:16],
                "COMPLETED",
                "2026-12-26T01:04:12Z",
            ),
        )


def verify_raw_integrity(raw_dir: Path = RAW_DIR) -> Dict[str, object]:
    """Verify SHA-256 hashes of all raw files match initial baseline."""
    init_db()
    with get_conn() as conn:
        baseline = {
            r["filename"]: r["sha256"]
            for r in conn.execute("SELECT filename, sha256 FROM raw_checksums").fetchall()
        }
    results = []
    all_intact = True
    for fname, expected in sorted(baseline.items()):
        fpath = raw_dir / fname
        if not fpath.exists():
            results.append({"file": fname, "status": "MISSING", "match": False})
            all_intact = False
            continue
        actual = sha256_file(fpath)
        match = actual == expected
        if not match:
            all_intact = False
        results.append(
            {
                "file": fname,
                "status": "INTACT" if match else "MODIFIED",
                "match": match,
                "sha256_prefix": actual[:12],
            }
        )
    return {"all_intact": all_intact, "checked_files": len(results), "files": results}


if __name__ == "__main__":
    summary = generate_all()
    print("Generated synthetic dataset:", json.dumps(summary, indent=2))
