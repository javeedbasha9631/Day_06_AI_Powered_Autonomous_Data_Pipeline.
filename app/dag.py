"""A2 - Pipeline Dependency DAG & Dependency-Aware Recovery.

Represents pipeline stages and directed dependencies. When an upstream stage fails,
identifies all blocked downstream stages and computes the exact safe restart point.
"""
from typing import Any, Dict, List, Set

from app.observability import get_consolidated_runs, load_config


def get_pipeline_dag() -> Dict[str, Any]:
    cfg = load_config()
    stages = cfg["pipeline_dag"]["stages"]
    runs = get_consolidated_runs()

    # Build stage adjacency
    children: Dict[str, List[str]] = {s["id"]: [] for s in stages}
    for s in stages:
        for parent in s["depends_on"]:
            children.setdefault(parent, []).append(s["id"])

    def downstream_of(stage_id: str) -> List[str]:
        visited: Set[str] = set()
        stack = list(children.get(stage_id, []))
        while stack:
            curr = stack.pop()
            if curr not in visited:
                visited.add(curr)
                stack.extend(children.get(curr, []))
        # Preserve topological order
        order = [s["id"] for s in stages]
        return [sid for sid in order if sid in visited]

    run_impacts: List[Dict[str, Any]] = []
    for r in runs:
        failed = r["failed_stages"]
        warn = r["warning_stages"]
        if failed:
            restart_point = failed[0]
            blocked = downstream_of(restart_point)
            stage_state = "FAILED"
        elif warn:
            restart_point = warn[0]
            blocked = downstream_of(restart_point)
            stage_state = "WARNING"
        else:
            restart_point = "none"
            blocked = []
            stage_state = "HEALTHY"

        stage_statuses = {}
        task_map = {t["task_name"]: t["task_status"] for t in r["tasks"]}
        for s in stages:
            sid = s["id"]
            if sid in task_map:
                stage_statuses[sid] = task_map[sid]
            elif sid in blocked:
                stage_statuses[sid] = "BLOCKED"
            else:
                stage_statuses[sid] = "NOT_APPLICABLE"

        run_impacts.append(
            {
                "run_id": r["run_id"],
                "pipeline_name": r["pipeline_name"],
                "overall_state": stage_state,
                "restart_point": restart_point,
                "blocked_downstream": blocked,
                "stage_statuses": stage_statuses,
            }
        )

    return {
        "stages": stages,
        "edges": [
            {"from": parent, "to": s["id"]}
            for s in stages
            for parent in s["depends_on"]
        ],
        "run_impacts": run_impacts,
    }
