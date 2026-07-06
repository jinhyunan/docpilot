from __future__ import annotations

from fastapi import APIRouter, HTTPException

from models.schemas import (
    ConnectionTestResponse,
    OperationResponse,
    SettingsResponse,
    SettingsSaveRequest,
)
from services.config_service import config_service

router = APIRouter()


def _error(status_code: int, error_code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"error_code": error_code, "message": message},
    )


@router.get("", response_model=SettingsResponse)
def get_settings() -> SettingsResponse:
    try:
        return SettingsResponse(**config_service.load_public_settings())
    except Exception as exc:
        raise _error(
            500,
            "SERVER_ERROR",
            "AI 서버 처리 중 문제가 발생했습니다. 잠시 후 다시 시도해주세요.",
        ) from exc


@router.post("", response_model=OperationResponse)
def save_settings(request: SettingsSaveRequest) -> OperationResponse:
    try:
        config_service.save_settings(request.model_dump())
        return OperationResponse(success=True)
    except Exception as exc:
        raise _error(
            500,
            "SAVE_FAILED",
            "파일을 저장하지 못했습니다. 다른 프로그램에서 열려 있는지 확인해주세요.",
        ) from exc


@router.post("/test-connection", response_model=ConnectionTestResponse)
async def test_connection() -> ConnectionTestResponse:
    try:
        result = await config_service.test_connection()
        return ConnectionTestResponse(**result)
    except Exception as exc:
        raise _error(
            500,
            "SERVER_ERROR",
            "AI 서버 처리 중 문제가 발생했습니다. 잠시 후 다시 시도해주세요.",
        ) from exc

