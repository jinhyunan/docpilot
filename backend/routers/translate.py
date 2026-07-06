from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from models.schemas import (
    RunStartResponse,
    RunStatusResponse,
    TranslateRunRequest,
    TranslateTextRequest,
    TranslateTextResponse,
)
from services.translate_service import TranslateService

router = APIRouter()
service = TranslateService()


def _err(code: str, default: str) -> HTTPException:
    messages = {
        "INVALID_FILE": "지원하지 않는 파일 형식입니다. Excel 또는 CSV 파일을 사용해주세요.",
        "COLUMN_MISSING": "필수 컬럼이 누락되었습니다. 컬럼 매핑을 다시 확인해주세요.",
        "MISSING_REQUIRED": "필수값을 입력해주세요. (설정에서 API 정보를 먼저 저장하세요)",
        "INVALID_HEADER_ROW": "헤더 행은 1 이상이어야 합니다.",
        "INVALID_REQUIRED": "필수값을 입력해주세요.",
        "SERVER_ERROR": "AI 서버 처리 중 문제가 발생했습니다. 잠시 후 다시 시도해주세요.",
        "AUTH_FAILED": "인증에 실패했습니다. API Key를 확인해주세요.",
        "TIMEOUT": "AI 서버 응답 시간이 초과되었습니다. 네트워크 상태를 확인해주세요.",
        "RATE_LIMITED": "AI 서버 요청 한도에 도달했습니다. 잠시 후 다시 시도해주세요.",
        "CONNECTION_FAILED": "AI 서버 연결에 실패했습니다. Base URL과 인증 정보를 확인해주세요.",
        "FILTER_BLOCKED": "AI 서버가 응답을 필터로 차단했습니다.",
        "TRUNCATED": "응답 길이 제한에 도달했습니다. max_new_tokens을 늘려주세요.",
        "PROVIDER_STATUS": "AI 서버가 비정상 상태 코드를 반환했습니다.",
        "EMPTY_CONTENT": "AI 서버 응답에 content가 비어 있었습니다.",
        "CLIENT_CLOSED": "AI 클라이언트 연결이 종료되었습니다. 잠시 후 다시 시도해주세요.",
        "PROVIDER_HTTP": "AI 서버가 비정상 HTTP 상태를 반환했습니다. Base URL과 요청 형식을 확인해주세요.",
    }
    head = code.split(":", 1)[0]
    message = messages.get(head, default)
    return HTTPException(status_code=400, detail={"error_code": head, "message": message})


@router.post("/run", response_model=RunStartResponse)
async def run_translate(request: TranslateRunRequest) -> RunStartResponse:
    try:
        text_column = request.text_column or request.column_mapping.text_column
        context_column = request.context_column
        if request.mode == "column":
            if not text_column:
                raise ValueError("INVALID_REQUIRED:text_column")
            payload = service.start_column_run(
                asset_id=request.asset_id,
                text_column=text_column,
                context_column=context_column,
                system_prompt=request.system_prompt,
                project_code=request.project_code,
                header_row=request.header_row,
                sheets=request.sheets,
            )
        elif request.mode == "fullfile":
            payload = service.start_fullfile_run(
                asset_id=request.asset_id,
                system_prompt=request.system_prompt,
                project_code=request.project_code,
                header_row=request.header_row,
                sheets=request.sheets,
                exclude_columns=request.exclude_columns,
                translate_header=request.translate_header,
            )
        else:
            payload = service.start_run(
                asset_id=request.asset_id,
                text_column=text_column,
                context_column=context_column,
                system_prompt=request.system_prompt,
                project_code=request.project_code,
            )
        return RunStartResponse(**payload)
    except ValueError as exc:
        raise _err(str(exc), "번역 실행을 시작하지 못했습니다.") from exc


@router.post("/text", response_model=TranslateTextResponse)
async def translate_text(request: TranslateTextRequest) -> TranslateTextResponse:
    """Translate a single free-form string. No file, no run, no DB."""
    try:
        result = await service.translate_text_once(
            text=request.text,
            system_prompt=request.system_prompt,
            context=request.context,
        )
        return TranslateTextResponse(**result)
    except ValueError as exc:
        # INVALID_REQUIRED:text or MISSING_REQUIRED:<key>
        raise _err(str(exc), "문장을 번역하지 못했습니다.") from exc
    except RuntimeError as exc:
        # LLMClient-emitted codes: AUTH_FAILED, TIMEOUT, RATE_LIMITED,
        # FILTER_BLOCKED, TRUNCATED, PROVIDER_STATUS, EMPTY_CONTENT,
        # SERVER_ERROR, CONNECTION_FAILED, CLIENT_CLOSED, PROVIDER_HTTP.
        raise _err(str(exc), "AI 서버 호출에 실패했습니다.") from exc


@router.get("/status/{run_id}", response_model=RunStatusResponse)
async def translate_status(run_id: str) -> RunStatusResponse:
    try:
        return RunStatusResponse(**service.get_status(run_id))
    except ValueError as exc:
        raise _err(str(exc), "상태를 조회하지 못했습니다.") from exc


@router.post("/cancel/{run_id}", response_model=RunStatusResponse)
async def translate_cancel(run_id: str) -> RunStatusResponse:
    try:
        return RunStatusResponse(**service.cancel_run(run_id))
    except ValueError as exc:
        raise _err(str(exc), "작업 중지 요청을 처리하지 못했습니다.") from exc


@router.post("/retry/{run_id}", response_model=RunStartResponse)
async def translate_retry(run_id: str) -> RunStartResponse:
    try:
        payload = service.retry_failed(run_id)
        run_status = service.get_status(payload["run_id"])
        return RunStartResponse(
            run_id=payload["run_id"],
            status=run_status["status"],
            total_rows=run_status["total_rows"],
            estimated_seconds=max(run_status["estimated_remaining_seconds"], 1),
        )
    except ValueError as exc:
        raise _err(str(exc), "실패 행 재시도에 실패했습니다.") from exc


@router.get("/download/{run_id}")
async def translate_download(run_id: str) -> FileResponse:
    try:
        path = service.get_download_path(run_id)
    except ValueError as exc:
        raise _err(str(exc), "결과 파일을 찾을 수 없습니다.") from exc
    file_name = Path(path).name
    return FileResponse(
        path=str(path),
        filename=file_name,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
