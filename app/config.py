"""Core configuration and paths for the NorthStar Pipeline Reliability Platform."""
from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
RECOVERY_DIR = DATA_DIR / "recovery"
STATIC_DIR = BASE_DIR / "static"
DB_PATH = DATA_DIR / "reliability.db"

RAW_DIR.mkdir(parents=True, exist_ok=True)
RECOVERY_DIR.mkdir(parents=True, exist_ok=True)

# Optional external AI config (never hardcoded secrets)
AI_ENABLED_DEFAULT = os.getenv("AI_ENABLED", "true").lower() not in {"false", "0", "no"}
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
AI_MODEL = os.getenv("AI_MODEL", "gemini-2.0-flash").strip()

# Severity weights for A6 Incident Prioritisation (sum to 1.0)
PRIORITY_WEIGHTS = {
    "severity": 0.40,
    "affected_records": 0.25,
    "financial_impact": 0.20,
    "pipeline_criticality": 0.15,
}

SEVERITY_SCORES = {
    "CRITICAL": 100.0,
    "HIGH": 75.0,
    "MEDIUM": 50.0,
    "LOW": 25.0,
}

PIPELINE_CRITICALITY = {
    "payments_reconcile": 100.0,
    "orders_daily_ingest": 95.0,
    "orders_retry_ingest": 85.0,
    "orders_dq_pipeline": 80.0,
    "orders_schema_ingest": 75.0,
    "orders_incremental": 65.0,
    "inventory_daily_snapshot": 50.0,
}

WATERMARK_CUTOFF = "2026-12-25T00:00:00Z"
