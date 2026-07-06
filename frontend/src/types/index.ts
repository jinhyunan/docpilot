export type RunState = "ready" | "running" | "completed" | "failed";

export interface SettingsResponse {
  base_url: string;
  model_id: string;
  user_email: string;
  api_key_set: boolean;
  default_prompt_template: string;
  last_module: string;
  last_project_code: string;
  updated_at?: string;
}

export interface SettingsPayload {
  base_url: string;
  model_id: string;
  user_email: string;
  // Optional so the client can omit it to preserve the existing secret.
  // If absent or empty, the backend leaves the stored key in secrets.enc
  // untouched.
  api_key?: string;
  default_prompt_template: string;
}

export interface TestConnectionResponse {
  success: boolean;
  message: string;
  response_time_ms?: number;
  error_code?: string;
}

export interface TranslateTextRequest {
  text: string;
  system_prompt?: string;
  context?: string;
}

export interface TranslateTextResponse {
  success: boolean;
  translated_text: string;
  elapsed_ms: number;
  error_code?: string;
  message?: string;
}

export interface FileSheetMetadata {
  name: string;
  index?: number;
  rows?: number;
}

export interface UploadAssetResponse {
  asset_id: string;
  filename: string;
  stored_path: string;
  columns: string[];
  row_count: number;
  file_type: string;
  preview_raw?: Array<Array<unknown>>;
  sheet_names?: string[];
  active_sheet?: string;
  default_header_row?: number;
}

export interface FilePreviewResponse {
  columns: string[];
  rows: Record<string, unknown>[];
  raw_rows?: Array<Array<unknown>>;
  sheet_names?: string[];
  header_row?: number;
}

export interface SetHeaderRequest {
  asset_id: string;
  header_row: number;
  sheet_name?: string | null;
}

export interface AnalyzeContextFields {
  doc_type: string;
  epc_contractor: string;
  owner: string;
  other_context: string;
}

export interface AnalyzeColumnMapping {
  primary_column: string;
  context_columns: string[];
}

export interface TranslateColumnMapping {
  text_column: string;
  context_column?: string | null;
}

export interface WriteColumnMapping {
  clause_column?: string | null;
  wording_column: string;
  opinion1_column?: string | null;
  opinion2_column?: string | null;
  draft_column?: string | null;
}

export interface RunStartResponse {
  run_id: string;
  status: RunState;
  total_rows: number;
  estimated_seconds?: number;
  module?: "translate" | "analyze" | "write" | string;
  message?: string;
}

export interface RunStatusResponse {
  run_id: string;
  status: RunState;
  total_rows: number;
  processed_rows: number;
  success_rows: number;
  failed_rows: number;
  elapsed_seconds: number;
  estimated_remaining_seconds: number;
  output_path?: string;
  error_summary?: string;
  progress?: number;
  module?: "translate" | "analyze" | "write" | string;
  project_code?: string;
  started_at?: string;
}

export interface ActiveRun {
  run_id: string;
  module: "translate" | "analyze" | "write" | string;
  project_code: string;
  project_name: string;
  status: RunState | string;
  progress: number;
  total: number;
  processed: number;
  started_at?: string;
  elapsed_seconds?: number;
  estimated_remaining_seconds?: number;
}

export interface ActiveRunsResponse {
  runs: ActiveRun[];
}

export interface TranslateRunRequest {
  asset_id: string;
  mode?: "column" | "fullfile";
  text_column: string;
  context_column?: string | null;
  system_prompt?: string | null;
  project_code?: string | null;
  header_row?: number;
  sheets?: string[];
  exclude_columns?: string[];
  translate_header?: boolean;
  column_mapping?: TranslateColumnMapping;
}

export interface AnalyzeRunRequest {
  project_code: string;
  project_name: string;
  asset_id: string;
  column_mapping: AnalyzeColumnMapping;
  analysis_context?: string;
  prompt_template?: string | null;
  context_fields?: AnalyzeContextFields;
  id_column?: string | null;
  header_row?: number;
  sheet_name?: string | null;
}

export interface WriteRunRequest {
  project_code: string;
  project_name: string;
  asset_id: string;
  column_mapping: WriteColumnMapping;
  prompt_template?: string | null;
  header_row?: number;
  sheet_name?: string | null;
}

export interface WriteFromReviewRequest {
  project_code: string;
  record_ids: string[];
  column_mapping: WriteColumnMapping;
  prompt_template?: string | null;
}

export interface ProjectSummary {
  project_code: string;
  project_name: string;
  status: string;
  last_module: string;
  updated_at: string;
  run_count?: number;
}

export interface ReviewRecord {
  record_id: string;
  row_index: number;
  source_data: Record<string, unknown> | string;
  display_label?: string;
  analysis_result: string;
  status: string;
}

export interface ReviewSummaryResponse {
  project_code: string;
  project_name: string;
  run_id: string;
  run_completed_at?: string;
  total_records: number;
  records?: ReviewRecord[];
}

export interface ReviewRecordsResponse {
  total_records: number;
  page: number;
  page_size: number;
  records: ReviewRecord[];
}

export interface ReviewExportRequest {
  format: "excel" | "pdf";
  record_ids: string[];
}

export interface ReviewExportResponse {
  success: boolean;
  file_path: string;
  file_name: string;
  total_records: number;
  format: "excel" | "pdf";
  download_path?: string | null;
  path?: string | null;
  url?: string | null;
}

export interface WriteRecord {
  record_id: string;
  row_index: number;
  source_data: Record<string, unknown> | string;
  display_label?: string;
  proposed_deviation: string;
  reason_for_deviation: string;
  revised_wording: string;
  status: string;
}

export interface WriteProjectResponse {
  project_code: string;
  project_name: string;
  run_id: string | null;
  run_completed_at: string | null;
  total_records: number;
  records: WriteRecord[];
}

export interface WriteStartResponse extends RunStartResponse {}

export interface ProjectListResponse {
  projects: ProjectSummary[];
}

export interface ProjectDetailResponse {
  project_code: string;
  project_name: string;
  status: string;
  created_at: string;
  updated_at: string;
  last_module: string;
  runs: Array<Record<string, unknown>>;
}
