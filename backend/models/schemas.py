from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class OperationResponse(BaseModel):
    success: bool
    message: str | None = None
    error_code: str | None = None


class SettingsResponse(BaseModel):
    base_url: str
    model_id: str
    user_email: str
    api_key_set: bool
    default_prompt_template: str
    last_module: str
    last_project_code: str
    updated_at: str = ""


class SettingsSaveRequest(BaseModel):
    base_url: str
    model_id: str
    user_email: str = ""
    api_key: str = ""
    default_prompt_template: str = ""


class ConnectionTestResponse(OperationResponse):
    response_time_ms: int | None = None


class FileUploadResponse(BaseModel):
    asset_id: str
    filename: str
    stored_path: str
    columns: list[str]
    row_count: int
    file_type: str
    preview_raw: list[list[Any]] = Field(default_factory=list)
    sheet_names: list[str] = Field(default_factory=list)
    active_sheet: str = ""
    default_header_row: int = 1


class FilePreviewResponse(BaseModel):
    columns: list[str]
    rows: list[dict[str, Any]]
    raw_rows: list[list[Any]] = Field(default_factory=list)
    sheet_names: list[str] = Field(default_factory=list)
    header_row: int = 1


class AnalyzeContextFields(BaseModel):
    doc_type: str = ""
    epc_contractor: str = ""
    owner: str = ""
    other_context: str = ""


class AnalyzeColumnMapping(BaseModel):
    primary_column: str
    context_columns: list[str] = Field(default_factory=list)


class TranslateColumnMapping(BaseModel):
    text_column: str
    context_column: str | None = None


class WriteColumnMapping(BaseModel):
    clause_column: str | None = None
    wording_column: str
    opinion1_column: str | None = None
    opinion2_column: str | None = None
    draft_column: str | None = None


class TranslateTextRequest(BaseModel):
    """One-off text-in/text-out translation — no file, no run, no DB."""
    text: str
    system_prompt: str | None = None
    context: str | None = None


class TranslateTextResponse(BaseModel):
    success: bool
    translated_text: str = ""
    elapsed_ms: int = 0
    error_code: str | None = None
    message: str | None = None


class TranslateRunRequest(BaseModel):
    asset_id: str
    mode: Literal["column", "fullfile"] = "column"
    text_column: str = ""
    context_column: str | None = None
    system_prompt: str | None = None
    project_code: str | None = None
    header_row: int = 1
    sheets: list[str] | None = None
    exclude_columns: list[str] = Field(default_factory=list)
    translate_header: bool = False
    column_mapping: TranslateColumnMapping = Field(
        default_factory=lambda: TranslateColumnMapping(text_column="")
    )


class AnalyzeRunRequest(BaseModel):
    project_code: str
    project_name: str = ""
    asset_id: str
    column_mapping: AnalyzeColumnMapping = Field(
        default_factory=lambda: AnalyzeColumnMapping(primary_column="", context_columns=[])
    )
    analysis_context: str = ""
    prompt_template: str | None = None
    context_fields: AnalyzeContextFields = Field(default_factory=AnalyzeContextFields)
    id_column: str | None = None
    header_row: int = 1
    sheet_name: str | None = None

    @field_validator("project_code")
    @classmethod
    def validate_project_code(cls, value: str) -> str:
        code = value.strip().upper()
        if len(code) != 4 or not code.isalnum():
            raise ValueError("project_code는 영문/숫자 4글자여야 합니다.")
        return code


class WriteRunRequest(BaseModel):
    project_code: str
    project_name: str = ""
    asset_id: str
    column_mapping: WriteColumnMapping
    prompt_template: str | None = None
    header_row: int = 1
    sheet_name: str | None = None

    @field_validator("project_code")
    @classmethod
    def validate_project_code(cls, value: str) -> str:
        code = value.strip().upper()
        if len(code) != 4 or not code.isalnum():
            raise ValueError("project_code는 영문/숫자 4글자여야 합니다.")
        return code


class WriteFromReviewRequest(BaseModel):
    project_code: str
    record_ids: list[str] = Field(default_factory=list)
    column_mapping: WriteColumnMapping
    prompt_template: str | None = None

    @field_validator("project_code")
    @classmethod
    def validate_project_code(cls, value: str) -> str:
        code = value.strip().upper()
        if len(code) != 4 or not code.isalnum():
            raise ValueError("project_code는 영문/숫자 4글자여야 합니다.")
        return code


class RunStartResponse(BaseModel):
    run_id: str
    status: Literal["ready", "running", "completed", "failed"]
    total_rows: int
    estimated_seconds: int
    module: str = "translate"
    message: str | None = None


class RunStatusResponse(BaseModel):
    run_id: str
    status: Literal["ready", "running", "completed", "failed"]
    total_rows: int
    processed_rows: int
    success_rows: int
    failed_rows: int
    elapsed_seconds: int
    estimated_remaining_seconds: int
    output_path: str | None = None
    error_summary: str = ""
    progress: int = 0
    module: str | None = None
    project_code: str | None = None
    started_at: str | None = None


class ActiveRun(BaseModel):
    run_id: str
    module: Literal["translate", "analyze", "write"] | str
    project_code: str
    project_name: str = ""
    status: Literal["ready", "running", "completed", "failed"] | str
    progress: int
    total: int
    processed: int
    started_at: str | None = None
    elapsed_seconds: int = 0
    estimated_remaining_seconds: int = 0


class ActiveRunsResponse(BaseModel):
    runs: list[ActiveRun]


class WriteRecord(BaseModel):
    record_id: str
    row_index: int
    source_data: dict[str, Any]
    display_label: str = ""
    proposed_deviation: str = ""
    reason_for_deviation: str = ""
    revised_wording: str = ""
    status: str


class WriteProjectResponse(BaseModel):
    project_code: str
    project_name: str
    run_id: str | None = None
    run_completed_at: str | None = None
    total_records: int
    records: list[WriteRecord]


class WriteStartResponse(RunStartResponse):
    pass


class ReviewRecord(BaseModel):
    record_id: str
    row_index: int
    source_data: dict[str, Any]
    display_label: str = ""
    analysis_result: str
    status: str


class ReviewProjectResponse(BaseModel):
    project_code: str
    project_name: str
    run_id: str | None = None
    run_completed_at: str | None = None
    total_records: int
    records: list[ReviewRecord]


class ReviewRecordPageResponse(BaseModel):
    total_records: int
    page: int
    page_size: int
    records: list[ReviewRecord]


class ReviewExportRequest(BaseModel):
    format: Literal["excel", "pdf"]
    record_ids: list[str] = Field(default_factory=list)


class ReviewExportResponse(BaseModel):
    success: bool
    file_path: str
    file_name: str
    total_records: int
    format: Literal["excel", "pdf"]
    download_path: str | None = None
    path: str | None = None
    url: str | None = None


class ProjectSummary(BaseModel):
    project_code: str
    project_name: str
    status: str
    last_module: str
    updated_at: str
    run_count: int = 0


class ProjectListResponse(BaseModel):
    projects: list[ProjectSummary]


class ProjectDetailResponse(BaseModel):
    project_code: str
    project_name: str
    status: str
    created_at: str
    updated_at: str
    last_module: str
    runs: list[dict[str, Any]]
