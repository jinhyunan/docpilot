import { useEffect, useMemo, useState } from "react";
import {
  Alert,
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
import FileUploader from "../components/FileUploader";
import ColumnSelector from "../components/ColumnSelector";
import HeaderRowPicker from "../components/HeaderRowPicker";
import ProgressPanel from "../components/ProgressPanel";
import ResultTable from "../components/ResultTable";
import SheetSelector from "../components/SheetSelector";
import { endpoints } from "../api/endpoints";
import { hasMinimumSettings, useSettings } from "../hooks/useSettings";
import {
  useFilePreview,
  useTranslateCancel,
  useTranslateRetry,
  useTranslateStart,
  useTranslateStatus,
  useTranslateText
} from "../hooks/useTranslate";
import { extractErrorMessage } from "../api/client";
import type { UploadAssetResponse } from "../types";
import { useAppStore } from "../stores/appStore";

const defaultTranslatePrompt = `You are a professional technical translator.
Translate the text from the source language to the target language accurately.
Maintain technical terminology and formatting.
Return ONLY a raw JSON object: {"translated_text": "..."}.
Do NOT use markdown code blocks.
Do NOT echo the input text.`;

function TranslatePage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const requestedRunId = searchParams.get("run_id")?.trim() ?? "";
  const setLastModule = useAppStore((state) => state.setLastModule);
  const refreshActiveRuns = useAppStore((state) => state.refreshActiveRuns);
  // Subscribe to the underlying map (stable reference between renders when the
  // batch of active runs has not actually changed) and derive the filtered
  // array via useMemo. Returning `Object.values(...)` directly from the
  // selector produced a new array on every render, which in turn invalidated
  // useEffect dependencies below and caused an infinite update loop
  // (Minified React error #185).
  const activeRunsMap = useAppStore((state) => state.activeRuns);
  const activeTranslateRuns = useMemo(
    () => Object.values(activeRunsMap).filter((run) => run.module === "translate"),
    [activeRunsMap]
  );
  const setFileHeader = useAppStore((state) => state.setFileHeader);
  const { data: settings } = useSettings();
  const isConfigured = hasMinimumSettings(settings);

  const [asset, setAsset] = useState<UploadAssetResponse | null>(null);
  const [translateMode, setTranslateMode] = useState<"column" | "fullfile" | "text">("column");
  const [textColumn, setTextColumn] = useState<string>();
  const [contextColumn, setContextColumn] = useState<string>();
  const [systemPrompt, setSystemPrompt] = useState("");
  const [headerRow, setHeaderRow] = useState<number>(1);
  const [sheetName, setSheetName] = useState<string | null>(null);
  const [selectedSheets, setSelectedSheets] = useState<string[]>([]);
  const [excludeColumns, setExcludeColumns] = useState<string[]>([]);
  const [translateHeader, setTranslateHeader] = useState(false);
  const [runId, setRunId] = useState<string>();
  const [estimatedSeconds, setEstimatedSeconds] = useState<number>(0);
  const [isApplyingHeader, setIsApplyingHeader] = useState(false);

  // Text-mode state. Independent from the run pipeline so leaving/returning
  // to the Translate page preserves the last translation shown.
  const [textInput, setTextInput] = useState("");
  const [textContext, setTextContext] = useState("");
  const [textOutput, setTextOutput] = useState("");
  const [textElapsedMs, setTextElapsedMs] = useState<number | null>(null);

  const startMutation = useTranslateStart();
  const retryMutation = useTranslateRetry();
  const cancelMutation = useTranslateCancel();
  const textMutation = useTranslateText();
  const { data: runStatus, refetch: refetchRunStatus } = useTranslateStatus(runId);
  const { data: previewData } = useFilePreview(
    asset?.asset_id,
    20,
    {
      sheetName: sheetName,
      headerRow
    }
  );

  useEffect(() => {
    setLastModule("translate");
  }, [setLastModule]);

  useEffect(() => {
    if (!systemPrompt) {
      setSystemPrompt(settings?.default_prompt_template || defaultTranslatePrompt);
    }
  }, [settings, systemPrompt]);

  useEffect(() => {
    void refreshActiveRuns();
  }, [refreshActiveRuns]);

  useEffect(() => {
    if (runId) {
      return;
    }

    const requestedRun = requestedRunId
      ? activeTranslateRuns.find((run) => run.run_id === requestedRunId)
      : undefined;
    if (requestedRun) {
      setRunId(requestedRun.run_id);
      return;
    }

    const sortedRunningRuns = [...activeTranslateRuns]
      .filter((run) => run.status === "running")
      .sort((a, b) => (b.started_at ?? "").localeCompare(a.started_at ?? ""));
    if (sortedRunningRuns.length > 0) {
      setRunId(sortedRunningRuns[0].run_id);
      return;
    }

    const fetchAndRestoreRun = async () => {
      try {
        const response = await refreshActiveRuns();
        const moduleRuns = response.runs.filter((candidate) => candidate.module === "translate");
        const requested = requestedRunId
          ? moduleRuns.find((candidate) => candidate.run_id === requestedRunId)
          : undefined;
        const running = requested ?? moduleRuns.find((candidate) => candidate.status === "running");
        if (running) {
          setRunId(running.run_id);
        }
      } catch {
        // 실행 복원 실패는 진행 중인 흐름을 막지 않음
      }
    };

    void fetchAndRestoreRun();
  }, [activeTranslateRuns, runId, refreshActiveRuns, requestedRunId]);

  useEffect(() => {
    if (!asset) {
      return;
    }

    const initialHeaderRow = asset.default_header_row && asset.default_header_row >= 1 ? asset.default_header_row : 1;
    setHeaderRow(initialHeaderRow);
    const initialSheet = asset.sheet_names?.length ? asset.active_sheet || asset.sheet_names[0] : null;
    setSheetName(initialSheet);
    setSelectedSheets(asset.sheet_names?.length ? [...asset.sheet_names] : []);
    setTextColumn(undefined);
    setContextColumn(undefined);
    setExcludeColumns([]);
    setTranslateHeader(false);
  }, [asset?.asset_id]);

  const hasActiveRunningTranslate = activeTranslateRuns.some(
    (run) => run.run_id === runId && run.status === "running"
  );
  const isRunning = runStatus?.status === "running" || hasActiveRunningTranslate;
  const isFileMode = translateMode === "column" || translateMode === "fullfile";
  const canRun =
    isConfigured &&
    isFileMode &&
    Boolean(asset) &&
    (translateMode === "fullfile" || Boolean(textColumn)) &&
    !isRunning &&
    !startMutation.isPending;

  const handleRun = async () => {
    if (!asset) {
      return;
    }
    if (translateMode === "text") {
      // Text mode has its own handler and does not use the run pipeline.
      return;
    }
    if (translateMode === "column" && !textColumn) {
      message.warning("번역 대상 컬럼을 선택해주세요.");
      return;
    }

    const fileMode: "column" | "fullfile" = translateMode;
    try {
      const response = await startMutation.mutateAsync({
        mode: fileMode,
        asset_id: asset.asset_id,
        text_column: translateMode === "column" ? textColumn : "",
        context_column: translateMode === "column" ? contextColumn : undefined,
        system_prompt: systemPrompt || defaultTranslatePrompt,
        project_code: null,
        header_row: headerRow,
        sheets: selectedSheets.length > 0 ? selectedSheets : undefined,
        exclude_columns: translateMode === "fullfile" ? excludeColumns : undefined,
        translate_header: translateMode === "fullfile" ? translateHeader : false
      });
      setRunId(response.run_id);
      setEstimatedSeconds(response.estimated_seconds ?? 0);
      message.success("번역 작업이 시작되었습니다.");
      await refreshActiveRuns();
    } catch (error) {
      message.error(extractErrorMessage(error));
    }
  };

  const handleTranslateText = async () => {
    const source = textInput.trim();
    if (!source) {
      message.warning("번역할 문장을 입력해주세요.");
      return;
    }
    try {
      const response = await textMutation.mutateAsync({
        text: source,
        system_prompt: systemPrompt || defaultTranslatePrompt,
        context: textContext.trim() || undefined
      });
      if (response.success) {
        setTextOutput(response.translated_text || "");
        setTextElapsedMs(response.elapsed_ms ?? null);
      } else {
        message.error(response.message || "번역에 실패했습니다.");
      }
    } catch (error) {
      message.error(extractErrorMessage(error));
    }
  };

  const handleCopyOutput = async () => {
    if (!textOutput) {
      return;
    }
    try {
      await navigator.clipboard.writeText(textOutput);
      message.success("결과를 클립보드에 복사했습니다.");
    } catch {
      message.warning("클립보드 복사를 사용할 수 없는 환경입니다.");
    }
  };

  const handleRetry = async () => {
    if (!runId) {
      return;
    }
    try {
      await retryMutation.mutateAsync(runId);
      message.success("실패 행 재시도를 시작했습니다.");
      await refreshActiveRuns();
    } catch (error) {
      message.error(extractErrorMessage(error));
    }
  };

  const handleCancel = async () => {
    if (!runId) {
      return;
    }

    try {
      await cancelMutation.mutateAsync(runId);
      await refreshActiveRuns();
      await refetchRunStatus();
      message.success("번역 작업 중지를 요청했습니다.");
    } catch (error) {
      message.error(extractErrorMessage(error));
    }
  };

  const applyHeaderRow = async () => {
    if (!asset) {
      return;
    }

    try {
      setIsApplyingHeader(true);
      const data = await setFileHeader({
        asset_id: asset.asset_id,
        header_row: headerRow,
        sheet_name: sheetName ?? undefined
      });
      setAsset(data);
      setTextColumn(undefined);
      setContextColumn(undefined);
      message.success("헤더 행이 적용되었습니다.");
    } catch (error) {
      message.error(extractErrorMessage(error));
    } finally {
      setIsApplyingHeader(false);
    }
  };

  const handleSheetsChange = (nextSheets: string[]) => {
    setSelectedSheets(nextSheets);
    if (nextSheets.length > 0) {
      setSheetName(nextSheets[0]);
    } else {
      setSheetName(null);
    }
  };

  const handleFileUploaded = (uploadedAsset: UploadAssetResponse) => {
    setAsset(uploadedAsset);
    setTextColumn(undefined);
    setContextColumn(undefined);
    setRunId(undefined);
  };

  const runStatusWithPreview = runStatus as
    | (typeof runStatus & { preview_rows?: Record<string, unknown>[] })
    | undefined;
  const previewRows = Array.isArray(runStatusWithPreview?.preview_rows)
    ? runStatusWithPreview.preview_rows
    : (previewData?.rows as Record<string, unknown>[] | undefined) ?? [];

  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }}>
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

      <Card title="번역 모드" className="page-card">
        <Radio.Group
          value={translateMode}
          onChange={(event) => setTranslateMode(event.target.value)}
          buttonStyle="solid"
        >
          <Radio.Button value="column">컬럼 번역</Radio.Button>
          <Radio.Button value="fullfile">파일 전체 번역</Radio.Button>
          <Radio.Button value="text">문장 번역</Radio.Button>
        </Radio.Group>
        <Typography.Text type="secondary" style={{ display: "block", marginTop: 8 }}>
          {translateMode === "column"
            ? "특정 컬럼만 번역하여 결과 컬럼을 추가합니다."
            : translateMode === "fullfile"
              ? "파일 내 모든 텍스트 셀을 번역합니다. 원본과 동일한 구조로 출력됩니다."
              : "파일 없이 입력한 문장을 바로 번역합니다. 결과는 텍스트로 표시되며 저장되지 않습니다."}
        </Typography.Text>
      </Card>

      {translateMode === "text" ? (
        <Card title="문장 번역" className="page-card">
          <Form layout="vertical">
            <Form.Item label="원문">
              <Input.TextArea
                rows={6}
                value={textInput}
                onChange={(event) => setTextInput(event.target.value)}
                placeholder="번역할 문장을 입력하세요. (Ctrl+Enter 로 번역)"
                onKeyDown={(event) => {
                  if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
                    event.preventDefault();
                    void handleTranslateText();
                  }
                }}
              />
            </Form.Item>
            <Form.Item label="컨텍스트 (선택)">
              <Input.TextArea
                rows={2}
                value={textContext}
                onChange={(event) => setTextContext(event.target.value)}
                placeholder="번역 대상에 대한 부가 설명 (문서 유형, 도메인 등). 비워두어도 됩니다."
              />
            </Form.Item>
            <Space>
              <Button
                type="primary"
                onClick={handleTranslateText}
                loading={textMutation.isPending}
                disabled={!isConfigured || !textInput.trim()}
              >
                번역
              </Button>
              <Button
                onClick={() => {
                  setTextInput("");
                  setTextContext("");
                  setTextOutput("");
                  setTextElapsedMs(null);
                }}
                disabled={textMutation.isPending}
              >
                초기화
              </Button>
              {textElapsedMs !== null && !textMutation.isPending ? (
                <Typography.Text type="secondary">
                  응답 시간: {textElapsedMs.toLocaleString()} ms
                </Typography.Text>
              ) : null}
            </Space>
            <Form.Item label="번역 결과" style={{ marginTop: 16 }}>
              <Input.TextArea
                rows={8}
                value={textOutput}
                readOnly
                placeholder="번역 결과가 여기에 표시됩니다."
              />
            </Form.Item>
            <Space>
              <Button onClick={handleCopyOutput} disabled={!textOutput}>
                결과 복사
              </Button>
            </Space>
          </Form>
        </Card>
      ) : null}

      {isFileMode ? (
      <>
      <Card title="파일 업로드" className="page-card">
        <FileUploader
          onUploaded={handleFileUploaded}
        />
        {asset ? (
          <Typography.Text type="secondary">
            {asset.filename} ({asset.row_count}행
            {asset.sheet_names && asset.sheet_names.length > 1 ? `, ${asset.sheet_names.length}개 시트` : ""})
          </Typography.Text>
        ) : null}
      </Card>

      {asset ? (
        <>
          <Card title="헤더 행/시트" className="page-card">
            <HeaderRowPicker
              value={headerRow}
              sheetName={sheetName ?? undefined}
              onChange={setHeaderRow}
              onApply={applyHeaderRow}
              disabled={!isConfigured}
              loading={isApplyingHeader}
            />
            <SheetSelector
              sheetNames={asset.sheet_names ?? []}
              selectedSheets={selectedSheets}
              disabled={!isConfigured}
              onChange={handleSheetsChange}
            />
          </Card>

          {translateMode === "column" ? (
            <Card title="컬럼 선택" className="page-card">
              <Form layout="vertical">
                <ColumnSelector
                  label="번역 대상"
                  options={asset?.columns ?? []}
                  value={textColumn}
                  placeholder="번역할 컬럼을 선택하세요."
                  onChange={(value) => setTextColumn(value as string)}
                />
                <ColumnSelector
                  label="컨텍스트"
                  options={asset?.columns ?? []}
                  value={contextColumn}
                  placeholder="선택하지 않아도 실행할 수 있습니다."
                  onChange={(value) => setContextColumn(value as string)}
                />
              </Form>
            </Card>
          ) : (
            <Card title="번역 제외 컬럼" className="page-card">
              <Form layout="vertical">
                <Typography.Text type="secondary" style={{ marginBottom: 8, display: "block" }}>
                  번역하지 않을 컬럼을 선택하세요 (예: 번호, 코드 등)
                </Typography.Text>
                <Checkbox.Group value={excludeColumns} onChange={(value) => setExcludeColumns(value as string[])}>
                  <Space wrap>
                    {(asset?.columns ?? []).map((item) => (
                      <Checkbox key={item} value={item}>
                        {item}
                      </Checkbox>
                    ))}
                  </Space>
                </Checkbox.Group>
                <div style={{ marginTop: 12 }}>
                  <Checkbox checked={translateHeader} onChange={(event) => setTranslateHeader(event.target.checked)}>
                    헤더 행도 번역
                  </Checkbox>
                </div>
              </Form>
            </Card>
          )}
        </>
      ) : null}
      </>
      ) : null}

      <Card title="번역 옵션 (공통)" className="page-card">
        <Form layout="vertical">
          <Form.Item
            label="시스템 프롬프트"
            help="문장 번역·컬럼 번역·파일 전체 번역이 모두 이 프롬프트를 공유합니다."
          >
            <Input.TextArea
              rows={6}
              value={systemPrompt}
              onChange={(event) => setSystemPrompt(event.target.value)}
            />
          </Form.Item>
        </Form>
      </Card>

      {isFileMode ? (
        <>
          <Card title="실행" className="page-card">
            <Space>
              <Button type="primary" onClick={handleRun} disabled={!canRun} loading={startMutation.isPending}>
                번역 시작
              </Button>
              <Button onClick={handleCancel} disabled={!runId || !isRunning} loading={cancelMutation.isPending}>
                중지
              </Button>
              <Button
                onClick={handleRetry}
                disabled={!runId || runStatus?.failed_rows === 0}
                loading={retryMutation.isPending}
              >
                실패 행 재시도
              </Button>
              <Button
                onClick={() => (runId ? window.open(`/api${endpoints.translateDownload(runId)}`, "_blank") : null)}
                disabled={!runId || runStatus?.status !== "completed"}
              >
                결과 다운로드
              </Button>
            </Space>
            <div style={{ marginTop: 12 }}>
              <ProgressPanel runStatus={runStatus} estimatedSeconds={estimatedSeconds} />
            </div>
          </Card>

          <Card title="결과 미리보기 (최대 20행)">
            <ResultTable rows={previewRows} />
          </Card>
        </>
      ) : null}
    </Space>
  );
}

export default TranslatePage;
