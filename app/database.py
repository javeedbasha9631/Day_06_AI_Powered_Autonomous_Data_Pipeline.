"""SQLite database management for staging, control tables, watermarks, and audit trail."""
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.config import DB_PATH, WATERMARK_CUTOFF


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@contextmanager
def get_conn(db_path: Optional[Path] = None):
    path = db_path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(db_path: Optional[Path] = None) -> None:
    """Create all control, staging, audit, and registry tables if missing."""
    with get_conn(db_path) as conn:
        cur = conn.cursor()

        # A1: Processed Batch Registry (Idempotent Batch Processing)
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS processed_batches (
                batch_id TEXT PRIMARY KEY,
                pipeline_name TEXT NOT NULL,
                run_id TEXT NOT NULL,
                record_count INTEGER NOT NULL,
                checksum TEXT NOT NULL,
                status TEXT NOT NULL,
                processed_at TEXT NOT NULL
            )
            """
        )

        # A3: Watermarks table
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS watermarks (
                pipeline_name TEXT PRIMARY KEY,
                last_successful_event_ts TEXT NOT NULL,
                last_batch_id TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )

        # A5: Human Approval Gate & Audit Trail
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_trail (
                audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
                incident_id TEXT NOT NULL,
                action_id TEXT NOT NULL,
                action_name TEXT NOT NULL,
                decision TEXT NOT NULL,
                approver_name TEXT NOT NULL,
                approver_role TEXT NOT NULL,
                reason TEXT,
                input_batch TEXT,
                before_metrics TEXT,
                after_metrics TEXT,
                timestamp TEXT NOT NULL
            )
            """
        )

        # Recovery state tracker per incident
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS recovery_state (
                incident_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                approved_by TEXT,
                approved_at TEXT,
                executed_at TEXT,
                output_path TEXT,
                before_json TEXT,
                after_json TEXT,
                effectiveness_status TEXT
            )
            """
        )

        # App runtime settings (e.g. AI toggle for Mandatory Test #7)
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )

        # Raw hash baseline (verify raw files are never silently altered)
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS raw_checksums (
                filename TEXT PRIMARY KEY,
                sha256 TEXT NOT NULL,
                recorded_at TEXT NOT NULL
            )
            """
        )

        # Seed default watermark if empty
        cur.execute(
            """
            INSERT OR IGNORE INTO watermarks
                (pipeline_name, last_successful_event_ts, last_batch_id, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            ("orders_incremental", WATERMARK_CUTOFF, "BATCH-ORD-100", utc_now_iso()),
        )

        # Seed default AI enabled setting
        cur.execute(
            "INSERT OR IGNORE INTO app_settings (key, value) VALUES (?, ?)",
            ("ai_enabled", "true"),
        )


def get_setting(key: str, default: str = "", db_path: Optional[Path] = None) -> str:
    init_db(db_path)
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default


def set_setting(key: str, value: str, db_path: Optional[Path] = None) -> None:
    init_db(db_path)
    with get_conn(db_path) as conn:
        conn.execute(
            "INSERT INTO app_settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )


def log_audit(
    incident_id: str,
    action_id: str,
    action_name: str,
    decision: str,
    approver_name: str,
    approver_role: str,
    reason: str = "",
    input_batch: str = "",
    before_metrics: str = "",
    after_metrics: str = "",
    db_path: Optional[Path] = None,
) -> int:
    init_db(db_path)
    with get_conn(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO audit_trail (
                incident_id, action_id, action_name, decision,
                approver_name, approver_role, reason, input_batch,
                before_metrics, after_metrics, timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                incident_id,
                action_id,
                action_name,
                decision,
                approver_name,
                approver_role,
                reason,
                input_batch,
                before_metrics,
                after_metrics,
                utc_now_iso(),
            ),
        )
        return int(cur.lastrowid)


def fetch_audit_trail(limit: int = 100, db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    init_db(db_path)
    with get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM audit_trail ORDER BY audit_id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


def fetch_processed_batches(db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    init_db(db_path)
    with get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM processed_batches ORDER BY processed_at DESC"
        ).fetchall()
        return [dict(r) for r in rows]
