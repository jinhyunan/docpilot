from __future__ import annotations

from fastapi import APIRouter, HTTPException

from models.schemas import ProjectDetailResponse, ProjectListResponse, ProjectSummary
from services.project_service import project_service

router = APIRouter()


def _error(status_code: int, error_code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"error_code": error_code, "message": message},
    )


@router.get("", response_model=ProjectListResponse)
def list_projects() -> ProjectListResponse:
    try:
        rows = project_service.list_projects()
        projects = [ProjectSummary(**row) for row in rows]
        return ProjectListResponse(projects=projects)
    except Exception as exc:
        raise _error(
            500,
            "SERVER_ERROR",
            "AI 서버 처리 중 문제가 발생했습니다. 잠시 후 다시 시도해주세요.",
        ) from exc


@router.get("/{code}", response_model=ProjectDetailResponse)
def get_project(code: str) -> ProjectDetailResponse:
    try:
        project = project_service.get_project_detail(code)
        if project is None:
            raise _error(404, "MISSING_REQUIRED", "프로젝트를 찾을 수 없습니다.")
        return ProjectDetailResponse(**project)
    except HTTPException:
        raise
    except ValueError as exc:
        raise _error(400, "MISSING_REQUIRED", str(exc)) from exc
    except Exception as exc:
        raise _error(
            500,
            "SERVER_ERROR",
            "AI 서버 처리 중 문제가 발생했습니다. 잠시 후 다시 시도해주세요.",
        ) from exc

