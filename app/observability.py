"""Mission A - Pipeline Observability Engine.

Ingests run metadata, task-level metrics, logs, and data-quality results to produce
a consolidated run view with durations, read/written/rejected/loaded counts,
failure stage, count mismatches, and incomplete stages.
"""
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from app.config import RAW_DIR


def _parse_iso(ts: str) -> datetime:
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ")


def load_config(raw_dir: Path = RAW_DIR) -> Dict[str, Any]:
    with open(raw_dir / "pipeline_config.json", encoding="utf-8") as f:
        return json.load(f)


def load_raw_tables(raw_dir: Path = RAW_DIR) -> Dict[str, pd.DataFrame]:
    return {
        "runs": pd.read_csv(raw_dir / "pipeline_runs.csv"),
        "tasks": pd.read_csv(raw_dir / "pipeline_tasks.csv"),
        "logs": pd.read_csv(raw_dir / "pipeline_logs.csv"),
        "dq": pd.read_csv(raw_dir / "data_quality_results.csv"),
    }


def get_consolidated_runs(raw_dir: Path = RAW_DIR) -> List[Dict[str, Any]]:
    tables = load_raw_tables(raw_dir)
    runs_df = tables["runs"]
    tasks_df = tables["tasks"]
    logs_df = tables["logs"]
    dq_df = tables["dq"]

    consolidated: List[Dict[str, Any]] = []
    for _, row in runs_df.iterrows():
        run_id = str(row["run_id"])
        start = _parse_iso(str(row["start_time"]))
        end = _parse_iso(str(row["end_time"]))
        duration_sec = int((end - start).total_seconds())

        r_tasks = tasks_df[tasks_df["run_id"] == run_id]
        r_logs = logs_df[logs_df["run_id"] == run_id]
        r_dq = dq_df[dq_df["run_id"] == run_id]

        failed_tasks = r_tasks[r_tasks["task_status"] == "FAILED"]["task_name"].tolist()
        warning_tasks = r_tasks[r_tasks["task_status"] == "WARNING"]["task_name"].tolist()
        skipped_tasks = r_tasks[r_tasks["task_status"] == "SKIPPED"]["task_name"].tolist()

        if failed_tasks:
            failure_stage = failed_tasks[0]
        elif warning_tasks:
            failure_stage = warning_tasks[0]
        else:
            failure_stage = "none"

        source_count = int(row["source_count"])
        processed_count = int(row["processed_count"])
        rejected_count = int(row["rejected_count"])
        loaded_count = int(row["loaded_count"])

        # Count mismatch checks
        mismatches: List[str] = []
        if source_count != loaded_count + rejected_count:
            diff = source_count - (loaded_count + rejected_count)
            if diff > 0:
                mismatches.append(f"Missing {diff} rows (source={source_count}, loaded+rejected={loaded_count+rejected_count})")
            else:
                mismatches.append(f"Over-loaded by {abs(diff)} rows (source={source_count}, loaded={loaded_count})")
        if processed_count > source_count:
            mismatches.append(f"Processed ({processed_count}) exceeds source ({source_count}) — possible duplicate retry")

        dq_failed_total = int(r_dq["failed_count"].sum()) if not r_dq.empty else 0
        dq_rules_failed = int((r_dq["status"] == "FAIL").sum()) if not r_dq.empty else 0

        error_logs = int(r_logs["severity"].isin(["ERROR", "CRITICAL"]).sum()) if not r_logs.empty else 0
        warn_logs = int((r_logs["severity"] == "WARN").sum()) if not r_logs.empty else 0

        consolidated.append(
            {
                "run_id": run_id,
                "pipeline_name": str(row["pipeline_name"]),
                "start_time": str(row["start_time"]),
                "end_time": str(row["end_time"]),
                "duration_seconds": duration_sec,
                "status": str(row["status"]),
                "source_count": source_count,
                "processed_count": processed_count,
                "rejected_count": rejected_count,
                "loaded_count": loaded_count,
                "load_ratio_pct": round((loaded_count / max(source_count, 1)) * 100.0, 2),
                "failure_stage": failure_stage,
                "incomplete_stages": skipped_tasks,
                "warning_stages": warning_tasks,
                "failed_stages": failed_tasks,
                "count_mismatches": mismatches,
                "has_mismatch": len(mismatches) > 0,
                "dq_failed_total": dq_failed_total,
                "dq_rules_failed": dq_rules_failed,
                "error_log_count": error_logs,
                "warn_log_count": warn_logs,
                "tasks": r_tasks.to_dict(orient="records"),
                "logs": r_logs.to_dict(orient="records"),
                "dq_results": r_dq.to_dict(orient="records"),
            }
        )
    return consolidated


def get_logs_filtered(
    run_id: Optional[str] = None,
    severity: Optional[str] = None,
    search: Optional[str] = None,
    raw_dir: Path = RAW_DIR,
) -> List[Dict[str, Any]]:
    df = pd.read_csv(raw_dir / "pipeline_logs.csv")
    if run_id and run_id != "ALL":
        df = df[df["run_id"] == run_id]
    if severity and severity != "ALL":
        df = df[df["severity"] == severity]
    if search:
        s = search.lower()
        mask = (
            df["message"].str.lower().str.contains(s, na=False)
            | df["error_code"].str.lower().str.contains(s, na=False)
            | df["stage"].str.lower().str.contains(s, na=False)
        )
        df = df[mask]
    return df.sort_values("timestamp", ascending=False).to_dict(orient="records")


def get_observability_summary(raw_dir: Path = RAW_DIR) -> Dict[str, Any]:
    runs = get_consolidated_runs(raw_dir)
    total_runs = len(runs)
    healthy = sum(1 for r in runs if r["status"] == "SUCCESS")
    failed = sum(1 for r in runs if r["status"] == "FAILED")
    warnings = sum(1 for r in runs if r["status"] == "SUCCESS_WITH_WARNINGS")
    total_source = sum(r["source_count"] for r in runs)
    total_loaded = sum(r["loaded_count"] for r in runs)
    total_rejected = sum(r["rejected_count"] for r in runs)
    total_mismatches = sum(1 for r in runs if r["has_mismatch"])
    return {
        "total_runs": total_runs,
        "healthy_runs": healthy,
        "failed_runs": failed,
        "warning_runs": warnings,
        "total_source_rows": total_source,
        "total_loaded_rows": total_loaded,
        "total_rejected_rows": total_rejected,
        "runs_with_mismatch": total_mismatches,
        "runs": runs,
    }
