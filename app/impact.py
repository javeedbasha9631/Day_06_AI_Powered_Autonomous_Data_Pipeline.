"""Mission D - Deterministic Business Impact Assessment & Reconciliation.

All numeric impact values, duplicates, missing counts, and dollar variances are
computed strictly in deterministic Python/SQL — NEVER invented by an AI model.
"""
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

from app.config import RAW_DIR
from app.database import get_conn, init_db
from app.drift_detector import detect_schema_drift
from app.watermark import detect_late_arriving_data


def _safe_parse_date(val: Any) -> bool:
    try:
        dt = pd.to_datetime(str(val), utc=True, errors="raise")
        return pd.notna(dt)
    except Exception:
        return False


def compute_payment_reconciliation(raw_dir: Path = RAW_DIR) -> Dict[str, Any]:
    """Deterministic Python + SQL reconciliation of orders_batch vs payments_batch."""
    init_db()
    orders = pd.read_csv(raw_dir / "orders_batch.csv")
    payments = pd.read_csv(raw_dir / "payments_batch.csv")

    orders["expected_amount"] = (
        orders["quantity"] * orders["unit_price"] - orders["discount"]
    ).round(2)

    # Identify duplicate payment rows (by payment_id or duplicate SUCCESS per order_id)
    dup_payment_ids = payments[payments.duplicated(subset=["payment_id"], keep=False)]
    success_pay = payments[payments["payment_status"] == "SUCCESS"].copy()
    dup_success_orders = success_pay[success_pay.duplicated(subset=["order_id"], keep=False)]
    non_success_pay = payments[payments["payment_status"] != "SUCCESS"].copy()

    # Exact SQL cross-check for settled total vs expected total
    with get_conn() as conn:
        sql_order_total = conn.execute(
            "SELECT ROUND(SUM(quantity * unit_price - discount), 2) FROM raw_orders_ref"
        ).fetchone()[0] or 0.0
        sql_success_pay_total = conn.execute(
            "SELECT ROUND(SUM(amount), 2) FROM raw_payments_ref WHERE payment_status = 'SUCCESS'"
        ).fetchone()[0] or 0.0
        sql_unique_pay_orders = conn.execute(
            "SELECT COUNT(DISTINCT order_id) FROM raw_payments_ref WHERE payment_status = 'SUCCESS'"
        ).fetchone()[0] or 0

    # Group deduplicated SUCCESS payments by order_id (first occurrence)
    dedup_success = success_pay.drop_duplicates(subset=["order_id"], keep="first")
    order_ids = set(orders["order_id"])
    pay_order_ids_all = set(payments["order_id"])
    pay_order_ids_success = set(dedup_success["order_id"])

    missing_order_ids = sorted(order_ids - pay_order_ids_all)
    orphan_payments = payments[~payments["order_id"].isin(order_ids)].copy()

    merged = orders.merge(
        dedup_success[["order_id", "payment_id", "amount", "payment_status"]],
        on="order_id",
        how="left",
    )
    mismatched_df = merged[
        merged["amount"].notna() & ((merged["expected_amount"] - merged["amount"]).abs() > 0.01)
    ].copy()
    mismatched_df["variance_usd"] = (mismatched_df["expected_amount"] - mismatched_df["amount"]).round(2)

    missing_df = orders[orders["order_id"].isin(missing_order_ids)].copy()
    missing_amount_usd = round(float(missing_df["expected_amount"].sum()), 2)
    mismatch_diff_usd = round(float(mismatched_df["variance_usd"].sum()), 2)
    non_success_amount_usd = round(float(non_success_pay["amount"].sum()), 2)
    orphan_amount_usd = round(float(orphan_payments["amount"].sum()), 2)

    # Extra duplicate SUCCESS payment rows (excess beyond 1 per order)
    extra_dup_success = success_pay[success_pay.duplicated(subset=["order_id"], keep="first")].copy()
    duplicate_overcount_usd = round(float(extra_dup_success["amount"].sum()), 2)

    net_ledger_variance = round(float(sql_order_total - sql_success_pay_total), 2)
    gross_absolute_variance = round(
        missing_amount_usd + abs(mismatch_diff_usd) + non_success_amount_usd + duplicate_overcount_usd + orphan_amount_usd,
        2,
    )

    affected_products = sorted(
        set(missing_df["product_id"].tolist())
        | set(mismatched_df["product_id"].tolist())
    )

    return {
        "expected_paid_orders": int(len(orders)),
        "expected_order_total_usd": float(sql_order_total),
        "raw_payment_rows": int(len(payments)),
        "successful_payment_rows": int(len(success_pay)),
        "unique_paid_orders_in_payments": int(sql_unique_pay_orders),
        "raw_successful_payment_total_usd": float(sql_success_pay_total),
        "net_ledger_variance_usd": net_ledger_variance,
        "gross_exception_exposure_usd": gross_absolute_variance,
        "missing_payment_count": int(len(missing_order_ids)),
        "missing_payment_usd": missing_amount_usd,
        "amount_mismatch_count": int(len(mismatched_df)),
        "amount_mismatch_usd": mismatch_diff_usd,
        "non_success_payment_count": int(len(non_success_pay)),
        "non_success_payment_usd": non_success_amount_usd,
        "duplicate_payment_row_count": int(len(extra_dup_success)),
        "duplicate_payment_id_count": int(len(dup_payment_ids)),
        "duplicate_overcount_usd": duplicate_overcount_usd,
        "orphan_payment_count": int(len(orphan_payments)),
        "orphan_payment_usd": orphan_amount_usd,
        "affected_products_count": len(affected_products),
        "affected_products": affected_products[:20],
        "sample_missing_orders": missing_df[["order_id", "customer_id", "product_id", "expected_amount"]].head(8).to_dict(orient="records"),
        "sample_mismatched": mismatched_df[["order_id", "payment_id", "expected_amount", "amount", "variance_usd"]].head(8).to_dict(orient="records"),
        "sample_duplicates": extra_dup_success[["payment_id", "order_id", "amount", "payment_status"]].head(8).to_dict(orient="records"),
        "sample_orphans": orphan_payments[["payment_id", "order_id", "amount", "payment_status"]].to_dict(orient="records"),
        "sample_non_success": non_success_pay[["payment_id", "order_id", "amount", "payment_status"]].head(8).to_dict(orient="records"),
    }


def compute_dq_breakdown(raw_dir: Path = RAW_DIR) -> Dict[str, Any]:
    """Deterministic validation of orders_batch_dq.csv."""
    df = pd.read_csv(raw_dir / "orders_batch_dq.csv", keep_default_na=False)
    inv = pd.read_csv(raw_dir / "inventory_snapshot.csv")
    valid_products = set(inv["product_id"].unique().tolist())

    invalid_date_idx = []
    invalid_fk_idx = []
    negative_qty_idx = []

    for i, row in df.iterrows():
        if not _safe_parse_date(row["order_date"]):
            invalid_date_idx.append(i)
        cid = str(row["customer_id"]).strip()
        pid = str(row["product_id"]).strip()
        if cid == "" or cid == "CUST-9999" or pid not in valid_products:
            invalid_fk_idx.append(i)
        try:
            qty = int(float(row["quantity"]))
            if qty <= 0:
                negative_qty_idx.append(i)
        except Exception:
            negative_qty_idx.append(i)

    bad_indices = sorted(set(invalid_date_idx) | set(invalid_fk_idx) | set(negative_qty_idx))
    bad_df = df.loc[bad_indices].copy()
    valid_count = int(len(df) - len(bad_df))
    failure_rate = round((len(bad_df) / max(len(df), 1)) * 100.0, 2)

    bad_revenue = 0.0
    for _, r in bad_df.iterrows():
        try:
            bad_revenue += abs(float(r["quantity"]) * float(r["unit_price"]) - float(r["discount"]))
        except Exception:
            pass

    return {
        "checked_count": int(len(df)),
        "valid_count": valid_count,
        "failed_count": int(len(bad_df)),
        "failure_rate_pct": failure_rate,
        "threshold_pct": 2.0,
        "invalid_dates_count": len(invalid_date_idx),
        "invalid_fk_count": len(invalid_fk_idx),
        "negative_quantity_count": len(negative_qty_idx),
        "affected_products": sorted(bad_df["product_id"].unique().tolist())[:20],
        "revenue_impact_usd": round(bad_revenue, 2),
        "bad_order_ids": bad_df["order_id"].tolist(),
        "sample_invalid_rows": bad_df.head(8).to_dict(orient="records"),
    }


def compute_all_impacts(raw_dir: Path = RAW_DIR) -> Dict[str, Dict[str, Any]]:
    """Return exact deterministic business impact dict keyed by incident_id."""
    init_db()
    orders = pd.read_csv(raw_dir / "orders_batch.csv")
    orders["net_amount"] = (orders["quantity"] * orders["unit_price"] - orders["discount"]).round(2)

    # INC-01: partial load (rows 320..499 missing from staging_inc01_partial_target)
    with get_conn() as conn:
        loaded_01 = conn.execute("SELECT COUNT(*) FROM staging_inc01_partial_target").fetchone()[0]
    missing_01_df = orders.iloc[loaded_01:]
    missing_01_usd = round(float(missing_01_df["net_amount"].sum()), 2)

    # INC-02: duplicate batch after retry
    retry_df = pd.read_csv(raw_dir / "orders_batch_retry_target.csv")
    retry_df["net_amount"] = (retry_df["quantity"] * retry_df["unit_price"] - retry_df["discount"]).round(2)
    dup_rows_02 = retry_df[retry_df.duplicated(subset=["order_id"], keep="first")]
    dup_usd_02 = round(float(dup_rows_02["net_amount"].sum()), 2)

    # INC-03: payment reconciliation
    recon = compute_payment_reconciliation(raw_dir)

    # INC-04: schema drift
    drift = detect_schema_drift(raw_dir=raw_dir)
    drifted_df = pd.read_csv(raw_dir / "orders_batch_drifted.csv")
    blocked_04_usd = round(
        float((orders.iloc[: len(drifted_df)]["net_amount"]).sum()), 2
    )

    # INC-05: late arriving data
    late = detect_late_arriving_data(raw_dir=raw_dir)

    # INC-06: DQ breach
    dq = compute_dq_breakdown(raw_dir)

    return {
        "INC-01": {
            "missing_orders": int(len(orders) - loaded_01),
            "duplicate_orders": 0,
            "payment_amount_difference_usd": 0.0,
            "estimated_financial_exposure_usd": missing_01_usd,
            "affected_records": int(len(orders) - loaded_01),
            "affected_products": int(missing_01_df["product_id"].nunique()),
            "delayed_records": int(len(orders) - loaded_01),
            "dashboard_metrics_at_risk": ["Daily Gross Revenue", "Total Order Volume", "AOV", "Conversion Funnel"],
            "loaded_rows": int(loaded_01),
            "expected_rows": int(len(orders)),
        },
        "INC-02": {
            "missing_orders": 0,
            "duplicate_orders": int(len(dup_rows_02)),
            "payment_amount_difference_usd": 0.0,
            "estimated_financial_exposure_usd": dup_usd_02,
            "affected_records": int(len(dup_rows_02)),
            "affected_products": int(dup_rows_02["product_id"].nunique()),
            "delayed_records": 0,
            "dashboard_metrics_at_risk": ["Reported Revenue (Overstated)", "Order Count KPI", "Product Demand Forecast"],
            "duplicate_key": "order_id",
            "total_target_rows": int(len(retry_df)),
            "unique_order_ids": int(retry_df["order_id"].nunique()),
        },
        "INC-03": {
            "missing_orders": recon["missing_payment_count"],
            "duplicate_orders": recon["duplicate_payment_row_count"],
            "payment_amount_difference_usd": recon["net_ledger_variance_usd"],
            "estimated_financial_exposure_usd": recon["gross_exception_exposure_usd"],
            "affected_records": (
                recon["missing_payment_count"]
                + recon["amount_mismatch_count"]
                + recon["non_success_payment_count"]
                + recon["duplicate_payment_row_count"]
                + recon["orphan_payment_count"]
            ),
            "affected_products": recon["affected_products_count"],
            "delayed_records": recon["non_success_payment_count"],
            "dashboard_metrics_at_risk": ["Settled Revenue", "Cash Reconciliation Report", "Executive Gross Margin", "Finance Close"],
            "reconciliation": recon,
        },
        "INC-04": {
            "missing_orders": int(len(drifted_df)),
            "duplicate_orders": 0,
            "payment_amount_difference_usd": 0.0,
            "estimated_financial_exposure_usd": blocked_04_usd,
            "affected_records": int(len(drifted_df)),
            "affected_products": int(drifted_df["product_id"].nunique()),
            "delayed_records": int(len(drifted_df)),
            "dashboard_metrics_at_risk": ["Channel Attribution", "Unit Pricing Analytics", "Promo Discount Reporting"],
            "schema_drift": drift,
        },
        "INC-05": {
            "missing_orders": late["late_count"],
            "duplicate_orders": 0,
            "payment_amount_difference_usd": 0.0,
            "estimated_financial_exposure_usd": late["revenue_at_risk_usd"],
            "affected_records": late["late_count"],
            "affected_products": len(late["affected_products"]),
            "delayed_records": late["late_count"],
            "dashboard_metrics_at_risk": ["Prior-Day Revenue Accuracy", "Late Delivery SLA Metrics", "Weekly Cohort Totals"],
            "watermark": late,
        },
        "INC-06": {
            "missing_orders": 0,
            "duplicate_orders": 0,
            "payment_amount_difference_usd": 0.0,
            "estimated_financial_exposure_usd": dq["revenue_impact_usd"],
            "affected_records": dq["failed_count"],
            "affected_products": len(dq["affected_products"]),
            "delayed_records": dq["failed_count"],
            "dashboard_metrics_at_risk": ["Customer Retention KPI", "Net Units Sold", "Order Trend Charts", "Data Trust SLA"],
            "dq_breakdown": dq,
        },
    }
