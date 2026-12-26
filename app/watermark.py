"""A3 - Watermark Tracking and Late-Arriving Data Detection."""
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from app.config import RAW_DIR, WATERMARK_CUTOFF
from app.database import get_conn, init_db


def get_watermark(pipeline_name: str = "orders_incremental") -> Dict[str, Any]:
    init_db()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM watermarks WHERE pipeline_name = ?", (pipeline_name,)
        ).fetchone()
    if row:
        return dict(row)
    return {
        "pipeline_name": pipeline_name,
        "last_successful_event_ts": WATERMARK_CUTOFF,
        "last_batch_id": "BATCH-ORD-100",
        "updated_at": WATERMARK_CUTOFF,
    }


def detect_late_arriving_data(
    batch_csv: Optional[Path] = None,
    pipeline_name: str = "orders_incremental",
    raw_dir: Path = RAW_DIR,
) -> Dict[str, Any]:
    """Identify records whose event timestamp precedes the last successful watermark."""
    wm = get_watermark(pipeline_name)
    cutoff_str = wm["last_successful_event_ts"]
    cutoff_dt = pd.to_datetime(cutoff_str, utc=True)

    target_csv = batch_csv or (raw_dir / "orders_batch_late.csv")
    df = pd.read_csv(target_csv)
    df["_parsed_ts"] = pd.to_datetime(df["order_date"], utc=True, errors="coerce")

    late_df = df[df["_parsed_ts"] < cutoff_dt].copy()
    ontime_df = df[df["_parsed_ts"] >= cutoff_dt].copy()

    late_df["hours_late"] = ((cutoff_dt - late_df["_parsed_ts"]).dt.total_seconds() / 3600.0).round(1)
    late_df["revenue_at_risk"] = (
        late_df["quantity"].astype(float) * late_df["unit_price"].astype(float)
        - late_df["discount"].astype(float)
    ).round(2)

    late_records: List[Dict[str, Any]] = late_df.drop(columns=["_parsed_ts"]).to_dict(orient="records")
    min_late_ts = late_df["order_date"].min() if not late_df.empty else None
    max_late_ts = late_df["order_date"].max() if not late_df.empty else None

    return {
        "pipeline_name": pipeline_name,
        "batch_file": target_csv.name,
        "last_successful_watermark": cutoff_str,
        "last_batch_id": wm["last_batch_id"],
        "total_records": int(len(df)),
        "ontime_count": int(len(ontime_df)),
        "late_count": int(len(late_df)),
        "late_pct": round((len(late_df) / max(len(df), 1)) * 100.0, 2),
        "late_window_start": min_late_ts,
        "late_window_end": max_late_ts,
        "affected_products": sorted(late_df["product_id"].unique().tolist()) if not late_df.empty else [],
        "revenue_at_risk_usd": round(float(late_df["revenue_at_risk"].sum()), 2) if not late_df.empty else 0.0,
        "sample_late_records": late_records[:10],
        "all_late_records": late_records,
    }
