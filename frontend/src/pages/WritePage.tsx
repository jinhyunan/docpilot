import { useEffect, useMemo, useState } from "react";
import {
  Alert,
  AutoComplete,
  Button,
  Card,
  Checkbox,
  Form,
  Input,
  Radio,
  Space,
  Typography,
  message
} from "antd";
import { useNavigate, useSearchParams } from "react-router-dom";

import ColumnSelector from "../components/ColumnSelector";
import HeaderRowPicker from "../components/HeaderRowPicker";
import RawPreviewTable from "../components/RawPreviewTable";
import SheetSelector from "../components/SheetSelector";
import FileUploader from "../components/FileUploader";
import ProgressPanel from "../components/ProgressPanel";
import { useProjects } from "../hooks/useProjects";
import { hasMinimumSettings, useSettings } from "../hooks/useSettings";
import { useReviewRecords } from "../hooks/useReview";
import { useAppStore } from "../stores/appStore";
import { endpoints } from "../api/endpoints";
import { extractErrorMessage } from "../api/client";
import {
  ANALYSIS_RESULT_TOKEN,
  CLAUSE_NONE_TOKEN,
  useWriteActiveRun,
  useWriteFromReviewStart,
  useWriteCancel,
  useWriteStart,
  useWriteStatus
} from "../hooks/useWrite";
import type { ReviewRecord, UploadAssetResponse, WriteColumnMapping } from "../types";

type WriteMode = "standalone" | "review";

const defaultPrompt = `You are a Lead Proposal Engineer with 20+ years of experience.
Your task is to produce a professional deviation entry.

Return a JSON object only:
{
  "proposed_deviation": "...",
  "reason_for_deviation": "...",
  "revised_wording": "..."
}

Use plain JSON only. No markdown and no code block.`;

const projectCodeRegex = /^[A-Za-z0-9]{4}$/;
const reviewResultTokens = [ANALYSIS_RESULT_TOKEN] as const;

function normalizeRecordIds(value: string): string[] {
  const ids = value
    .split(/[,\n\r]+/)
    .map((item) => item.trim())
    .filter(Boolean);
  const deduped: string[] = [];
  ids.forEach((item) => {
    if (!deduped.includes(item)) {
      deduped.push(item);
    }
  });
  return deduped;
}

function toSourceObject(sourceData: ReviewRecord["source_data"]): Record<string, unknown> {
  if (typeof sourceData === "string") {
    try {
      const parsed = JSON.parse(sourceData);
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        return parsed as Record<string, unknown>;
      }
    } catch {
      return {};
    }
  }
  if (sourceData && typeof sourceData === "object") {
    return sourceData as Record<string, unknown>;
  }
  return {};
}

function normalizeColumns(values: string[] | undefined): string[] {
  return [...new Set((values ?? []).filter((value) => value.trim()))];
}

function WritePage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const setLastModule = useAppStore((state) => state.setLastModule);
  const setLastProjectCode = useAppStore((state) => state.setLastProjectCode);
  const fetchFilePreview = useAppStore((state) => state.fetchFilePreview);
  const setFileHeader = useAppStore((state) => state.setFileHeader);
  const refreshActiveRuns = useAppStore((state) => state.refreshActiveRuns);
  const { data: settings } = useSettings();
  const isConfigured = hasMinimumSettings(settings);
  const { data: projects = [] } = useProjects();
  const projectLookup = useMemo(() => {
    const map = new Map<string, string>();
    projects.forEach((project) => {
      map.set(project.project_code, project.project_name);
    });
    return map;
  }, [projects]);

  const isQueryReviewLink = searchParams.get("fromReview") === "1";
  const queryMode = (searchParams.get("mode") === "review" || isQueryReviewLink) ? "review" : "standalone";
  const queryProject = (searchParams.get("project") ?? "").toUpperCase();
  const queryRecordIds = searchParams.get("record_ids") ?? searchParams.get("records") ?? "";
  const queryRunId = searchParams.get("run_id") ?? undefined;

  const [mode, setMode] = useState<WriteMode>(queryMode);
  const [asset, setAsset] = useState<UploadAssetResponse | null>(null);
  const [projectCode, setProjectCode] = useState(queryProject);
  const [projectName, setProjectName] = useState("");
  const [sheetName, setSheetName] = useState<string>();
  const [headerRow, setHeaderRow] = useState(1);
  const [previewRows, setPreviewRows] = useState<Record<string, unknown>[]>([]);
  const [rawRows, setRawRows] = useState<Array<Array<unknown>>>([]);
  const [isApplyingHeader, setIsApplyingHeader] = useState(false);
  const [runId, setRunId] = useState<string | undefined>(queryRunId);
  const [estimatedSeconds, setEstimatedSeconds] = useState(0);

  const [clauseEnabled, setClauseEnabled] = useState(false);
  const [clauseColumn, setClauseColumn] = useState<string>(CLAUSE_NONE_TOKEN);
  const [wordingColumn, setWordingColumn] = useState<string>("");
  const [opinion1Column, setOpinion1Column] = useState<string>("");
  const [opinion2Column, setOpinion2Column] = useState<string>("");
  const [draftColumn, setDraftColumn] = useState<string>("");
  const [promptTemplate, setPromptTemplate] = useState(defaultPrompt);
  const [reviewRecordIdText, setReviewRecordIdText] = useState(queryRecordIds);

  const activeRunQuery = useWriteActiveRun(runId ?? queryRunId);
  const writeStart = useWriteStart();
  const writeFromReviewStart = useWriteFromReviewStart();
  const writeCancelMutation = useWriteCancel();
  const { data: runStatus, refetch: refetchRunStatus } = useWriteStatus(runId);

  const reviewRecordsQuery = useReviewRecords({
    projectCode: mode === "review" ? projectCode || undefined : undefined,
    page: 1,
    pageSize: 200,
    status: "all"
  });
  const reviewRecords = reviewRecordsQuery.data?.records ?? [];
  const reviewColumns = useMemo(() => {
    const columns = new Set<string>();
    reviewRecords.forEach((record) => {
      const source = toSourceObject(record.source_data);
      Object.keys(source).forEach((column) => {
        columns.add(column);
      });
    });
    return normalizeColumns(Array.from(columns));
  }, [reviewRecords]);

  const modeColumns = mode === "review" ? reviewColumns : (asset?.columns ?? []);
  const selectedReviewIds = useMemo(() => normalizeRecordIds(reviewRecordIdText), [reviewRecordIdText]);
  const availableClauseColumns = useMemo(() => {
    const extra = mode === "review" ? reviewResultTokens : [];
    return normalizeColumns([...modeColumns, ...extra]);
  }, [mode, modeColumns]);

  useEffect(() => {
    setLastModule("write");
  }, [setLastModule]);

  useEffect(() => {
    if (!projectCode) {
      setProjectName("");
      return;
    }
    const nameFromList = projectLookup.get(projectCode);
    if (nameFromList !== undefined) {
      setProjectName(nameFromList);
    }
  }, [projectCode, projectLookup]);

  useEffect(() => {
    const resolved = queryMode === "review" ? "review" : "standalone";
    setMode(resolved);
  }, [queryMode]);

  useEffect(() => {
    const nextSearch = new URLSearchParams(searchParams);
    if (mode !== (searchParams.get("mode") as WriteMode | null)) {
      nextSearch.set("mode", mode);
      if (mode === "standalone") {
        nextSearch.delete("records");
        nextSearch.delete("record_ids");
        nextSearch.delete("fromReview");
      }
      if (mode === "review") {
        nextSearch.delete("fromReview");
      }
      setSearchParams(nextSearch, { replace: true });
    }
  }, [mode, searchParams, setSearchParams]);

  useEffect(() => {
    if (mode === "standalone") {
      setClauseEnabled(false);
      setClauseColumn(CLAUSE_NONE_TOKEN);
      setOpinion1Column("");
    } else {
      setClauseEnabled(true);
      setOpinion1Column(opinion1Column || ANALYSIS_RESULT_TOKEN);
      setClauseColumn(CLAUSE_NONE_TOKEN);
    }
  }, [mode]);

  useEffect(() => {
    if (mode === "review") {
      setReviewRecordIdText(queryRecordIds);
    }
  }, [mode, queryRecordIds]);

  useEffect(() => {
    if (!mode || mode !== "review") {
      return;
    }
    if (!queryProject) {
      return;
    }
    setProjectCode(queryProject);
  }, [mode, queryProject]);

  useEffect(() => {
    if (mode === "review" && projectCode && !queryProject) {
      const nextSearch = new URLSearchParams(searchParams);
      nextSearch.set("project", projectCode);
      setSearchParams(nextSearch, { replace: true });
    }
  }, [mode, projectCode, queryProject, searchParams, setSearchParams]);

  useEffect(() => {
    if (runId) {
      return;
    }
    if (queryRunId) {
      setRunId(queryRunId);
      return;
    }
    if (activeRunQuery.data) {
      setRunId(activeRunQuery.data);
    }
  }, [activeRunQuery.data, queryRunId, runId]);

  const refreshPreview = async (targetAsset: UploadAssetResponse, options?: { sheetName?: string | null; headerRow?: number }) => {
    const nextHeader = options?.headerRow ?? headerRow;
    const nextSheet = options?.sheetName;
    const params = {
      sheetName: nextSheet && nextSheet.trim() ? nextSheet : undefined,
      headerRow: nextHeader
    };
    const data = await fetchFilePreview(targetAsset.asset_id, 20, params);
    setPreviewRows(data.rows);
    setRawRows(data.raw_rows ?? targetAsset.preview_raw ?? []);
    if (data.columns.length > 0 && !asset?.columns.length) {
      setAsset((current) => (current ? { ...current, columns: data.columns } : current));
    }
  };

  const handleModeChange = (nextMode: WriteMode) => {
    setMode(nextMode);
    setRunId(undefined);
    setRunStatusDefaults();
    if (nextMode === "standalone") {
      setOpinion1Column("");
      setReviewRecordIdText("");
    }
  };

  const setRunStatusDefaults = () => {
    setEstimatedSeconds(0);
  };

  const syncRunIdToSearchParams = (nextRunId?: string) => {
    const nextSearch = new URLSearchParams(searchParams);
    if (nextRunId) {
      nextSearch.set("run_id", nextRunId);
    } else {
      nextSearch.delete("run_id");
    }
    setSearchParams(nextSearch, { replace: true });
  };

  const handleRunCompleted = (nextRunId?: string, estimated = 0) => {
    setRunId(nextRunId);
    setEstimatedSeconds(estimated);
    if (nextRunId) {
      syncRunIdToSearchParams(nextRunId);
    }
  };

  const handleAssetUploaded = async (uploaded: UploadAssetResponse) => {
    setAsset(uploaded);
    setHeaderRow(uploaded.default_header_row ?? 1);
    setSheetName(
      uploaded.active_sheet || (uploaded.sheet_names?.length ? uploaded.sheet_names[0] : undefined)
    );
    setPreviewRows([]);
    setRawRows(uploaded.preview_raw ?? []);
    setWordingColumn("");
    setOpinion1Column("");
    setOpinion2Column("");
    setDraftColumn("");
    setClauseEnabled(false);
    setClauseColumn(CLAUSE_NONE_TOKEN);
    setRunId(undefined);
    syncRunIdToSearchParams(undefined);
    try {
      await refreshPreview(uploaded, {
        sheetName: uploaded.active_sheet,
        headerRow: uploaded.default_header_row ?? 1
      });
    } catch (error) {
      message.error(extractErrorMessage(error));
    }
  };

  useEffect(() => {
    if (!modeColumns.length) {
      return;
    }
    if (!modeColumns.includes(wordingColumn)) {
      setWordingColumn(modeColumns[0]);
    }
    if (clauseEnabled && clauseColumn !== CLAUSE_NONE_TOKEN && !modeColumns.includes(clauseColumn)) {
      setClauseColumn(modeColumns[0]);
    }
    if (opinion2Column && !modeColumns.includes(opinion2Column)) {
      setOpinion2Column("");
    }
    if (draftColumn && !modeColumns.includes(draftColumn)) {
      setDraftColumn("");
    }
  }, [clauseColumn, clauseEnabled, draftColumn, modeColumns, opinion2Column, wordingColumn]);

  const resolveMapping = (): WriteColumnMapping => {
    return {
      clause_column: clauseEnabled ? clauseColumn || null : CLAUSE_NONE_TOKEN,
      wording_column: wordingColumn,
      opinion1_column: opinion1Column || null,
      opinion2_column: opinion2Column || null,
      draft_column: draftColumn || null
    };
  };

  const handleApplyHeader = async () => {
    if (!asset) {
      return;
    }

    try {
      setIsApplyingHeader(true);
      const updated = await setFileHeader({
        asset_id: asset.asset_id,
        header_row: headerRow,
        sheet_name: sheetName
      });
      setAsset(updated);
      setRawRows(updated.preview_raw ?? rawRows);
      setSheetName(updated.active_sheet || sheetName);
      await refreshPreview(updated, { sheetName: updated.active_sheet || sheetName, headerRow });
      message.success("헤더 행이 반영되었습니다.");
    } catch (error) {
      message.error(extractErrorMessage(error));
    } finally {
      setIsApplyingHeader(false);
    }
  };

  const handleWordingColumnPick = (value: string) => {
    setWordingColumn(value);
  };

  const canRun =
    Boolean(
      projectCodeRegex.test(projectCode) &&
      hasMinimumSettings(settings) &&
      (mode === "review" ? selectedReviewIds.length > 0 : Boolean(asset && wordingColumn))
    ) &&
    runStatus?.status !== "running" &&
    !writeStart.isPending &&
    !writeFromReviewStart.isPending;

  const isRunning = runStatus?.status === "running";

  const handleCancel = async () => {
    if (!runId) {
      return;
    }

    try {
      await writeCancelMutation.mutateAsync(runId);
      await refreshActiveRuns();
      await refetchRunStatus();
      message.success("Deviation Writer 작업 중지를 요청했습니다.");
    } catch (error) {
      message.error(extractErrorMessage(error));
    }
  };

  const projectCodeValid = projectCodeRegex.test(projectCode);

  const handleStartRun = async () => {
    if (!projectCodeValid) {
      message.warning("프로젝트 코드는 영문/숫자 4글자여야 합니다.");
      return;
    }

    if (!wordingColumn) {
      message.warning("Current Wording 컬럼은 필수입니다.");
      return;
    }

    const mapping = resolveMapping();
    setLastProjectCode(projectCode);

    if (mode === "standalone") {
      if (!asset) {
        message.warning("업로드된 파일이 필요합니다.");
        return;
      }
      try {
        const response = await writeStart.mutateAsync({
          project_code: projectCode,
          project_name: projectName,
          asset_id: asset.asset_id,
          column_mapping: mapping,
          prompt_template: promptTemplate,
          header_row: headerRow,
          sheet_name: sheetName || null
        });
        handleRunCompleted(response.run_id, response.estimated_seconds ?? 0);
        message.success("Deviation Writer 작업이 시작되었습니다.");
      } catch (error) {
        message.error(extractErrorMessage(error));
      }
      return;
    }

    if (!selectedReviewIds.length) {
      message.warning("선택한 Review 항목이 없습니다.");
      return;
    }

    try {
      const response = await writeFromReviewStart.mutateAsync({
        project_code: projectCode,
        record_ids: selectedReviewIds,
        column_mapping: mapping,
        prompt_template: promptTemplate
      });
      handleRunCompleted(response.run_id, response.estimated_seconds ?? 0);
      message.success("Review 기반 Deviation Writer 작업이 시작되었습니다.");
    } catch (error) {
      message.error(extractErrorMessage(error));
    }
  };

  const hasReviewRecordData = reviewRecords.length > 0;

  return (
    <Space direction="vertical" style={{ width: "100%" }} size={16}>
      {!isConfigured ? (
        <Alert
          type="warning"
          showIcon
          message="설정이 완료되지 않았습니다."
          action={
            <Button type="link" onClick={() => navigate("/settings")}>
              설정으로 이동
            </Button>
          }
        />
      ) : null}

      <Card title="Deviation Writer 모드">
        <Radio.Group
          value={mode}
          onChange={(event) => handleModeChange(event.target.value as WriteMode)}
          options={[
            { label: "Standalone", value: "standalone" },
            { label: "Review 기반", value: "review" }
          ]}
        />
      </Card>

      <Card title="프로젝트">
        <Form layout="vertical">
          <AutoComplete
            value={projectCode}
            onChange={(value) => setProjectCode(value.toUpperCase().slice(0, 4))}
            options={projects.map((project) => ({ value: project.project_code }))}
            placeholder="프로젝트 코드(4자)"
            style={{ width: 200 }}
          />
          <Input
            value={projectName}
            onChange={(event) => setProjectName(event.target.value)}
            placeholder="프로젝트명 (선택)"
            style={{ marginTop: 8, maxWidth: 520 }}
          />
          {!projectCodeValid && projectCode ? (
            <Typography.Text type="danger">프로젝트 코드는 4자리 영문/숫자만 허용됩니다.</Typography.Text>
          ) : null}
        </Form>
      </Card>

      {mode === "standalone" ? (
        <Card title="파일 업로드 / 헤더 설정">
          <FileUploader
            projectCode={projectCodeValid ? projectCode : undefined}
            onUploaded={handleAssetUploaded}
          />
          {asset ? (
            <Space direction="vertical" style={{ width: "100%" }} size={8}>
              <Typography.Text type="secondary">
                {asset.filename} ({asset.row_count}행)
              </Typography.Text>
              <SheetSelector
                sheetNames={asset.sheet_names ?? []}
                selectedSheets={sheetName ? [sheetName] : []}
                disabled={isApplyingHeader}
                onChange={(nextSheets) => {
                  setSheetName(nextSheets[0]);
                }}
              />
              <HeaderRowPicker
                value={headerRow}
                disabled={!asset}
                loading={isApplyingHeader}
                onChange={setHeaderRow}
                onApply={handleApplyHeader}
              />
            </Space>
          ) : null}

          {asset && rawRows.length > 0 ? (
            <Card title="원본 미리보기" size="small" style={{ marginTop: 12 }}>
              <RawPreviewTable rows={rawRows} titlePrefix="RAW" />
            </Card>
          ) : null}

          {previewRows.length > 0 ? (
            <Card title="파싱 미리보기" size="small" style={{ marginTop: 12 }}>
              <RawPreviewTable
                rows={previewRows.map((row) => {
                  return Object.keys(row).map((key) => row[key] as unknown);
                })}
              />
            </Card>
          ) : null}
        </Card>
      ) : null}

      {mode === "review" ? (
        <Card title="Review 링크">
          <Form layout="vertical">
            <Form.Item label="선택한 Review 레코드 ID (콤마/줄바꿈 구분)">
              <Input.TextArea
                value={reviewRecordIdText}
                onChange={(event) => setReviewRecordIdText(event.target.value)}
                rows={3}
                placeholder="예: rec_1, rec_2"
              />
            </Form.Item>
            <Typography.Text type={hasReviewRecordData ? "secondary" : "danger"}>
              {selectedReviewIds.length}건 선택됨
            </Typography.Text>
            {!hasReviewRecordData ? <Typography.Text type="danger">Review 데이터 미리보기를 읽어오지 못했습니다.</Typography.Text> : null}
          </Form>
        </Card>
      ) : null}

      <Card title="컬럼 매핑">
        <Form layout="vertical">
          <Checkbox
            checked={clauseEnabled}
            onChange={(event) => {
              setClauseEnabled(event.target.checked);
              if (!event.target.checked) {
                setClauseColumn(CLAUSE_NONE_TOKEN);
              }
            }}
          >
            Clause/Ref 사용
          </Checkbox>
          <ColumnSelector
            label="Clause/Ref 컬럼"
            options={normalizeColumns([...availableClauseColumns, CLAUSE_NONE_TOKEN])}
            value={clauseColumn}
            placeholder="Clause/Ref 컬럼을 선택하세요."
            onChange={(value) => setClauseColumn(value as string)}
          />
          <ColumnSelector
            label="Current Wording 컬럼(필수)"
            options={modeColumns}
            value={wordingColumn}
            placeholder="필수 컬럼을 선택하세요."
            onChange={(value) => handleWordingColumnPick(value as string)}
          />
          <ColumnSelector
            label="Opinion1 컬럼"
            options={availableClauseColumns}
            value={opinion1Column}
            placeholder="빈 값이면 비활성화"
            onChange={(value) => setOpinion1Column(value as string)}
          />
          <ColumnSelector
            label="Opinion2 컬럼"
            options={modeColumns}
            value={opinion2Column}
            placeholder="빈 값이면 비활성화"
            onChange={(value) => setOpinion2Column(value as string)}
          />
          <ColumnSelector
            label="Draft Text 컬럼"
            options={modeColumns}
            value={draftColumn}
            placeholder="빈 값이면 비활성화"
            onChange={(value) => setDraftColumn(value as string)}
          />
        </Form>
      </Card>

      <Card title="프롬프트">
        <Input.TextArea
          rows={10}
          value={promptTemplate}
          onChange={(event) => setPromptTemplate(event.target.value)}
        />
      </Card>

      {mode === "review" ? (
        <Alert
          type="info"
          showIcon
          message="Opinion1 기본값은 분석 결과를 사용하도록 설정되어 있습니다."
          description="기획 요구사항에 따라 review_record의 analysis_result를 항목별 의견 소스로 사용할 수 있습니다."
        />
      ) : null}

      <Card title="실행">
        <Space>
          <Button type="primary" onClick={handleStartRun} disabled={!canRun} loading={writeStart.isPending || writeFromReviewStart.isPending}>
            {mode === "standalone" ? "작성 시작" : "Review 기반 작성 시작"}
          </Button>
          <Button onClick={handleCancel} disabled={!runId || !isRunning} loading={writeCancelMutation.isPending}>
            중지
          </Button>
          <Button
            onClick={() => {
              if (runId) {
                navigate(`/review?project=${projectCode}`);
              } else {
                message.warning("표시할 리뷰 프로젝트가 없습니다.");
              }
            }}
            disabled={!projectCode}
          >
            리뷰로 이동
          </Button>
          <Button
            disabled={!runId || runStatus?.status !== "completed"}
            onClick={() => {
              if (runId) {
                window.open(`/api${endpoints.writeDownload(runId)}`, "_blank");
              }
            }}
          >
            결과 다운로드
          </Button>
        </Space>
        <div style={{ marginTop: 12 }}>
          <ProgressPanel runStatus={runStatus} estimatedSeconds={estimatedSeconds} />
        </div>
      </Card>
    </Space>
  );
}

export default WritePage;
