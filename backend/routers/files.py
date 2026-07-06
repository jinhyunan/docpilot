from __future__ import annotations

from fastapi import APIRouter, Body, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel

from models.schemas import FilePreviewResponse, FileUploadResponse
from services.project_service import project_service
from utils.file_parser import FileParserError, parse_file_metadata, validate_extension

class SetHeaderRequest(BaseModel):
    asset_id: str
    header_row: int = 1
    sheet_name: str | None = None


router = APIRouter()


def _error(status_code: int, error_code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"error_code": error_code, "message": message},
    )


@router.post("/upload", response_model=FileUploadResponse)
async def upload_file(
    file: UploadFile = File(...),
    project_code: str | None = Form(default=None),
) -> FileUploadResponse:
    if not file.filename:
        raise _error(400, "MISSING_REQUIRED", "파일을 선택해주세요.")
    try:
        validate_extension(file.filename)
        normalized_code = project_service.normalize_project_code(project_code)
        target_path = project_service.build_upload_path(file.filename, normalized_code)
        target_path.parent.mkdir(parents=True, exist_ok=True)

        with target_path.open("wb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
        metadata = parse_file_metadata(target_path)
        asset = project_service.register_file_asset(
            filename=file.filename,
            stored_path=target_path,
            columns=metadata["columns"],
            row_count=metadata["row_count"],
            file_type=metadata["file_type"],
            project_code=normalized_code,
        )
        return FileUploadResponse(
            asset_id=asset["asset_id"],
            filename=asset["filename"],
            stored_path=asset["stored_path"],
            columns=asset["columns"],
            row_count=asset["row_count"],
            file_type=asset["file_type"],
            preview_raw=metadata.get("raw_preview", []),
            sheet_names=metadata.get("sheet_names", []),
            active_sheet=metadata.get("active_sheet", ""),
            default_header_row=1,
        )
    except ValueError as exc:
        raise _error(400, "MISSING_REQUIRED", str(exc)) from exc
    except FileParserError as exc:
        raise _error(400, exc.error_code, str(exc)) from exc
    except OSError as exc:
        raise _error(
            500,
            "SAVE_FAILED",
            "파일을 저장하지 못했습니다. 다른 프로그램에서 열려 있는지 확인해주세요.",
        ) from exc
    finally:
        await file.close()


@router.get("/preview/{asset_id}", response_model=FilePreviewResponse)
def get_preview(
    asset_id: str,
    rows: int = Query(default=5, ge=1, le=100),
    sheet_name: str | None = Query(default=None),
    header_row: int = Query(default=1, ge=1, le=1000000),
) -> FilePreviewResponse:
    try:
        preview = project_service.get_file_preview(
            asset_id=asset_id, rows=rows, sheet_name=sheet_name, header_row=header_row
        )
        if preview is None:
            raise _error(404, "INVALID_FILE", "업로드된 파일을 찾을 수 없습니다.")
        return FilePreviewResponse(
            columns=preview["columns"],
            rows=preview["rows"],
            raw_rows=preview.get("raw_rows", []),
            sheet_names=preview.get("sheet_names", []),
            header_row=preview.get("header_row", header_row),
        )
    except HTTPException:
        raise
    except FileParserError as exc:
        raise _error(400, exc.error_code, str(exc)) from exc
    except Exception as exc:
        if isinstance(exc, ValueError):
            raise _error(400, "INVALID_FILE", str(exc)) from exc
        raise _error(
            500,
            "SERVER_ERROR",
            "AI 서버 처리 중 문제가 발생했습니다. 잠시 후 다시 시도해주세요.",
        ) from exc


@router.post("/set-header", response_model=FileUploadResponse)
def set_header(
    request: SetHeaderRequest = Body(...),
) -> FileUploadResponse:
    try:
        payload = project_service.set_file_header(
            asset_id=request.asset_id,
            header_row=request.header_row,
            sheet_name=request.sheet_name,
        )
        if payload is None:
            raise _error(404, "INVALID_FILE", "업로드된 파일을 찾을 수 없습니다.")
        preview = payload.pop("preview", {})
        return FileUploadResponse(
            asset_id=payload["asset_id"],
            filename=payload["filename"],
            stored_path=payload["stored_path"],
            columns=payload["columns"],
            row_count=payload["row_count"],
            file_type=payload["file_type"],
            preview_raw=preview.get("raw_rows", []),
            sheet_names=payload.get("sheet_names", []),
            active_sheet=payload.get("active_sheet", ""),
            default_header_row=payload.get("default_header_row", request.header_row),
        )
    except HTTPException:
        raise
    except FileParserError as exc:
        raise _error(400, exc.error_code, str(exc)) from exc
    except Exception as exc:
        if isinstance(exc, ValueError):
            raise _error(400, "INVALID_FILE", str(exc)) from exc
        raise _error(
            500,
            "SERVER_ERROR",
            "AI 서버 처리 중 문제가 발생했습니다. 잠시 후 다시 시도해주세요.",
        ) from exc
