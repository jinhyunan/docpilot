from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from models.schemas import (
    RunStartResponse,
    RunStatusResponse,
    WriteFromReviewRequest,
    WriteRunRequest,
)
from services.write_service import write_service


router = APIRouter()


def _err(code: str, default: str) -> HTTPException:
    messages = {
        "INVALID_FILE": "지원하지 않는 파일 형식입니다. Excel 또는 CSV 파일을 사용해주세요.",
        "COLUMN_MISSING": "필수 컬럼이 누락되었습니다. 컬럼 매핑을 다시 확인해주세요.",
        "MISSING_REQUIRED": "필수값을 입력해주세요.",
        "SERVER_ERROR": "AI 서버 처리 중 문제가 발생했습니다. 잠시 후 다시 시도해주세요.",
    }
    key = code.split(":")[0]
    return HTTPException(
        status_code=400,
        detail={"error_code": key, "message": messages.get(key, default)},
    )


@router.post("/run", response_model=RunStartResponse)
async def run_write(request: WriteRunRequest) -> RunStartResponse:
    try:
        payload = write_service.start_run(
            project_code=request.project_code,
            project_name=request.project_name,
            asset_id=request.asset_id,
            column_mapping=request.column_mapping,
            prompt_template=request.prompt_template,
            header_row=request.header_row,
            sheet_name=request.sheet_name,
        )
        return RunStartResponse(**payload)
    except ValueError as exc:
        raise _err(str(exc), "작성 실행을 시작하지 못했습니다.") from exc


@router.post("/from-review", response_model=RunStartResponse)
async def run_write_from_review(request: WriteFromReviewRequest) -> RunStartResponse:
    try:
        payload = write_service.start_from_review(
            project_code=request.project_code,
            record_ids=request.record_ids,
            column_mapping=request.column_mapping,
            prompt_template=request.prompt_template,
        )
        return RunStartResponse(**payload)
    except ValueError as exc:
        raise _err(str(exc), "Review 선택 항목 기반 작성 실행을 시작하지 못했습니다.") from exc


@router.get("/status/{run_id}", response_model=RunStatusResponse)
async def write_status(run_id: str) -> RunStatusResponse:
    try:
        return RunStatusResponse(**write_service.get_status(run_id))
    except ValueError as exc:
        raise _err(str(exc), "상태를 조회하지 못했습니다.") from exc


@router.post("/cancel/{run_id}", response_model=RunStatusResponse)
async def write_cancel(run_id: str) -> RunStatusResponse:
    try:
        return RunStatusResponse(**write_service.cancel_run(run_id))
    except ValueError as exc:
        raise _err(str(exc), "작업 중지 요청을 처리하지 못했습니다.") from exc


@router.get("/download/{run_id}")
async def download_write_result(run_id: str) -> FileResponse:
    try:
        path = write_service.get_download_path(run_id)
    except ValueError as exc:
        raise _err(str(exc), "결과 파일을 찾을 수 없습니다.") from exc
    file_name = Path(path).name
    return FileResponse(
        path=str(path),
        filename=file_name,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
