from __future__ import annotations

from pathlib import Path
from urllib.parse import unquote
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from config import PATHS
from models.schemas import (
    ReviewExportRequest,
    ReviewExportResponse,
    ReviewProjectResponse,
    ReviewRecordPageResponse,
)
from services.review_service import review_service

router = APIRouter()


def _err(code: str, default: str, status_code: int = 400) -> HTTPException:
    key = code.split(":")[0]
    messages = {
        "MISSING_REQUIRED": "필수값을 입력해주세요.",
        "SERVER_ERROR": "AI 서버 처리 중 문제가 발생했습니다. 잠시 후 다시 시도해주세요.",
    }
    return HTTPException(
        status_code=status_code,
        detail={"error_code": key, "message": messages.get(key, default)},
    )


def _is_review_download_path(path: str) -> bool:
    try:
        candidate = Path(unquote(path)).resolve()
    except (OSError, ValueError, RuntimeError):
        return False
    if not candidate.is_file():
        return False
    if not PATHS.projects_dir.exists():
        return False
    for project_root in PATHS.projects_dir.iterdir():
        if not project_root.is_dir():
            continue
        exports_dir = (project_root / "exports").resolve()
        try:
            candidate.relative_to(exports_dir)
            return True
        except ValueError:
            continue
    return False


@router.get("/download")
async def review_download(path: str = Query(...)) -> FileResponse:
    if not _is_review_download_path(path):
        raise _err("INVALID_PATH", "파일 경로가 올바르지 않습니다.", 400)

    file_path = Path(unquote(path)).resolve()
    return FileResponse(path=str(file_path), filename=file_path.name)


@router.get("/{project_code}", response_model=ReviewProjectResponse)
async def review_summary(project_code: str) -> ReviewProjectResponse:
    if not (project_code and project_code.isalnum() and len(project_code) == 4):
        raise _err("INVALID_PROJECT_CODE", "프로젝트 코드는 영문/숫자 4글자여야 합니다.", 400)
    try:
        return ReviewProjectResponse(**review_service.get_summary(project_code.upper()))
    except ValueError as exc:
        code = str(exc)
        if code.startswith("MISSING_REQUIRED"):
            raise _err(code, "프로젝트를 찾을 수 없습니다.", 404) from exc
        raise _err(code, "결과를 조회하지 못했습니다.", 500) from exc


@router.get("/{project_code}/records", response_model=ReviewRecordPageResponse)
async def review_records(
    project_code: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    status: str | None = Query(default=None),
    search: str | None = Query(default=None),
) -> ReviewRecordPageResponse:
    if not (project_code and project_code.isalnum() and len(project_code) == 4):
        raise _err("INVALID_PROJECT_CODE", "프로젝트 코드는 영문/숫자 4글자여야 합니다.", 400)
    try:
        return ReviewRecordPageResponse(
            **review_service.get_records(
                project_code.upper(),
                page=page,
                page_size=page_size,
                status=status if status and status != "all" else None,
                search=search,
            )
        )
    except ValueError as exc:
        raise _err(str(exc), "결과 목록을 조회하지 못했습니다.") from exc


@router.post("/{project_code}/export", response_model=ReviewExportResponse)
async def review_export(project_code: str, request: ReviewExportRequest) -> ReviewExportResponse:
    if not (project_code and project_code.isalnum() and len(project_code) == 4):
        raise _err("INVALID_PROJECT_CODE", "프로젝트 코드는 영문/숫자 4글자여야 합니다.", 400)
    try:
        payload = review_service.export(
                project_code.upper(),
                fmt=request.format,
                record_ids=request.record_ids,
            )
        encoded = quote(payload["file_path"], safe="")
        payload["download_path"] = f"/api/review/download?path={encoded}"
        payload["path"] = payload["download_path"]
        payload["url"] = payload["download_path"]
        return ReviewExportResponse(**payload)
    except ValueError as exc:
        raise _err(str(exc), "내보내기에 실패했습니다.") from exc
