from __future__ import annotations

from fastapi import APIRouter, HTTPException

from models.schemas import AnalyzeRunRequest, RunStartResponse, RunStatusResponse
from services.analyze_service import analyze_service

router = APIRouter()


def _err(code: str, default: str) -> HTTPException:
    messages = {
        "INVALID_FILE": "지원하지 않는 파일 형식입니다. Excel 또는 CSV 파일을 사용해주세요.",
        "COLUMN_MISSING": "필수 컬럼이 누락되었습니다. 컬럼 매핑을 다시 확인해주세요.",
        "INVALID_HEADER_ROW": "헤더 행 번호를 확인해주세요.",
        "MISSING_REQUIRED": "필수값을 입력해주세요.",
        "SERVER_ERROR": "AI 서버 처리 중 문제가 발생했습니다. 잠시 후 다시 시도해주세요.",
    }
    key = code.split(":")[0]
    return HTTPException(status_code=400, detail={"error_code": key, "message": messages.get(key, default)})


@router.post("/run", response_model=RunStartResponse)
async def run_analyze(request: AnalyzeRunRequest) -> RunStartResponse:
    try:
        payload = analyze_service.start_run(
            project_code=request.project_code,
            project_name=request.project_name,
            asset_id=request.asset_id,
            analysis_context=request.analysis_context,
            prompt_template=request.prompt_template,
            header_row=request.header_row,
            sheet_name=request.sheet_name,
            id_column=request.id_column,
            context_fields=request.context_fields,
            primary_column=request.column_mapping.primary_column,
            context_columns=request.column_mapping.context_columns,
        )
        return RunStartResponse(**payload)
    except ValueError as exc:
        raise _err(str(exc), "분석 실행을 시작하지 못했습니다.") from exc


@router.get("/status/{run_id}", response_model=RunStatusResponse)
async def analyze_status(run_id: str) -> RunStatusResponse:
    try:
        return RunStatusResponse(**analyze_service.get_status(run_id))
    except ValueError as exc:
        raise _err(str(exc), "상태를 조회하지 못했습니다.") from exc


@router.post("/cancel/{run_id}", response_model=RunStatusResponse)
async def analyze_cancel(run_id: str) -> RunStatusResponse:
    try:
        return RunStatusResponse(**analyze_service.cancel_run(run_id))
    except ValueError as exc:
        raise _err(str(exc), "작업 중지 요청을 처리하지 못했습니다.") from exc
