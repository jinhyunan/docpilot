from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from models.schemas import ActiveRun, ActiveRunsResponse
from services.analyze_service import analyze_service
from services.write_service import write_service
from routers.translate import service as translate_service

router = APIRouter()


def _to_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _progress(total_rows: int, processed_rows: int) -> int:
    if total_rows <= 0:
        return 0
    return min(100, int((processed_rows / total_rows) * 100))


def _collect_service_runs(service: Any, module: str) -> list[ActiveRun]:
    runs: list[ActiveRun] = []
    service_tasks = getattr(service, "tasks", {})
    service_db = getattr(service, "db", None)

    for run_id, task in service_tasks.items():
        if task.done():
            continue

        try:
            status = service.get_status(run_id)
        except Exception:
            continue

        status_name = str(status.get("status", "running")).lower()
        if status_name != "running":
            continue

        total_rows = _to_int(status.get("total_rows"), 0)
        processed_rows = _to_int(status.get("processed_rows"), 0)
        project_code = str(status.get("project_code", "") or "")
        project_name = ""

        if project_code and service_db is not None:
            row = service_db.fetchone(
                "SELECT project_name FROM projects WHERE project_code = ?",
                (project_code,),
            )
            if row and row["project_name"]:
                project_name = str(row["project_name"])

        if not project_code:
            run_row = service_db.fetchone(
                "SELECT project_code FROM runs WHERE run_id = ?",
                (run_id,),
            ) if service_db is not None else None
            if run_row and run_row["project_code"]:
                project_code = str(run_row["project_code"] or "")

        runs.append(
            ActiveRun(
                run_id=run_id,
                module=module,
                project_code=project_code,
                project_name=project_name,
                status=status_name,
                progress=_progress(total_rows, processed_rows),
                total=total_rows,
                processed=processed_rows,
                started_at=status.get("started_at"),
                elapsed_seconds=_to_int(status.get("elapsed_seconds"), 0),
                estimated_remaining_seconds=_to_int(status.get("estimated_remaining_seconds"), 0),
            )
        )

    return runs


@router.get("/active", response_model=ActiveRunsResponse)
async def get_active_runs() -> ActiveRunsResponse:
    active = []
    active.extend(_collect_service_runs(analyze_service, "analyze"))
    active.extend(_collect_service_runs(translate_service, "translate"))
    active.extend(_collect_service_runs(write_service, "write"))

    active.sort(
        key=lambda item: item.started_at or "",
        reverse=True,
    )
    return ActiveRunsResponse(runs=active)
