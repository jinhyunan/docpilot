import { useEffect, useMemo, useState } from "react";
import { Alert, AutoComplete, Button, Card, Form, Input, Space, Tag, Typography, message } from "antd";
import { useNavigate, useSearchParams } from "react-router-dom";
import FileUploader from "../components/FileUploader";
import ColumnSelector from "../components/ColumnSelector";
import ProgressPanel from "../components/ProgressPanel";
import RawPreviewTable from "../components/RawPreviewTable";
import HeaderRowPicker from "../components/HeaderRowPicker";
import SheetSelector from "../components/SheetSelector";
import { useAnalyzeCancel, useAnalyzeStatus } from "../hooks/useAnalyze";
import { useProjects } from "../hooks/useProjects";
import { hasMinimumSettings, useSettings } from "../hooks/useSettings";
import { extractErrorMessage } from "../api/client";
import type { UploadAssetResponse } from "../types";
import { useAppStore } from "../stores/appStore";

// 원본 Analyzer와 동일한 구조: 선택한 헤더 행을 기준으로 각 행 전체가
// `{context_placeholder}` 위치에 `헤더1: 값1, 헤더2: 값2 ...` 형태(JSON)로
// 삽입된다. 사용자 입력 컨텍스트 필드는 그대로 포맷 변수로 흘러간다.
const defaultAnalyzePrompt = `당신은 {epc_contractor}와 {owner} 간의 {document_type} 내용을 분석하는 전문가입니다.
다음 데이터를 분석하여 보고해주세요. 추가 맥락: {other_context}

{context_placeholder}

각 행에 대해 아래 항목을 간결하지만 충실하게 작성하세요(한국어).
1. 해당 항목의 요약
2. 핵심 기술 파라미터
3. 잠재적 이슈 또는 기준과의 편차
4. 권고사항`;

function AnalyzePage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const requestedRunId = searchParams.get("run_id")?.trim() ?? "";
  const setLastModule = useAppStore((state) => state.setLastModule);
  const getRunsByModule = useAppStore((state) => state.getRunsByModule);
  const refreshActiveRuns = useAppStore((state) => state.refreshActiveRuns);
  const setFileHeader = useAppStore((state) => state.setFileHeader);
  const setLastProjectCode = useAppStore((state) => state.setLastProjectCode);
  const startAnalyze = useAppStore((state) => state.startAnalyze);

  const { data: settings } = useSettings();
  const { data: projects = [] } = useProjects();
  const isConfigured = hasMinimumSettings(settings);

  const [projectCode, setProjectCode] = useState((searchParams.get("project") ?? "").toUpperCase());
  const [projectName, setProjectName] = useState("");
  const [asset, setAsset] = useState<UploadAssetResponse | null>(null);
  const [selectedSheet, setSelectedSheet] = useState<string>("");
  const [headerRow, setHeaderRow] = useState<number>(1);
  const [isApplyingHeader, setIsApplyingHeader] = useState(false);
  const [idColumn, setIdColumn] = useState<string>();
  const [docType, setDocType] = useState("");
  const [epcContractor, setEpcContractor] = useState("");
  const [owner, setOwner] = useState("");
  const [otherContext, setOtherContext] = useState("");
  const [promptTemplate, setPromptTemplate] = useState(defaultAnalyzePrompt);
  const [runId, setRunId] = useState<string>();
  const [estimatedSeconds, setEstimatedSeconds] = useState<number>(0);
  const [isStarting, setIsStarting] = useState(false);

  const { data: runStatus, refetch: refetchRunStatus } = useAnalyzeStatus(runId);
  const analyzeCancelMutation = useAnalyzeCancel();

  useEffect(() => {
    const restoreRunningRun = async () => {
      if (runId) {
        return;
      }

      const localRuns = getRunsByModule("analyze");
      const requestedLocalRun = requestedRunId ? localRuns.find((run) => run.run_id === requestedRunId) : undefined;
      const localActive = requestedLocalRun ?? localRuns.find((run) => run.status === "running");
      if (localActive) {
        setRunId(localActive.run_id);
        if (!projectCode) {
          setProjectCode(localActive.project_code);
        }
        const matched = projects.find((item) => item.project_code === localActive.project_code);
        if (matched?.project_name) {
          setProjectName(matched.project_name);
        }
        return;
      }

      try {
        const response = await refreshActiveRuns();
        const moduleRuns = response.runs.filter((candidate) => candidate.module === "analyze");
        const requestedRun = requestedRunId ? moduleRuns.find((candidate) => candidate.run_id === requestedRunId) : undefined;
        const running = requestedRun ?? moduleRuns.find((candidate) => candidate.status === "running");

        if (running) {
          setRunId(running.run_id);
          if (!projectCode) {
            setProjectCode(running.project_code);
          }
          const matched = projects.find((item) => item.project_code === running.project_code);
          if (matched?.project_name) {
            setProjectName(matched.project_name);
          }
        }
      } catch {
        // active-run 복원 실패는 UI를 중단시키지 않음
      }
    };

    void restoreRunningRun();
  }, [getRunsByModule, projectCode, projects, refreshActiveRuns, requestedRunId, runId]);

  useEffect(() => {
    setLastModule("analyze");
  }, [setLastModule]);

  useEffect(() => {
    if (!promptTemplate) {
      setPromptTemplate(settings?.default_prompt_template || defaultAnalyzePrompt);
    }
  }, [settings, promptTemplate]);

  const codeIsValid = /^[A-Za-z0-9]{4}$/.test(projectCode);
  const localActiveRun = getRunsByModule("analyze").find((run) => run.run_id === runId);
  const isRunning = runStatus?.status === "running" || localActiveRun?.status === "running";
  const canRun =
    isConfigured &&
    codeIsValid &&
    Boolean(asset) &&
    !isStarting &&
    !isRunning;

  const handleCancel = async () => {
    if (!runId) {
      return;
    }
    try {
      await analyzeCancelMutation.mutateAsync(runId);
      await refreshActiveRuns();
      await refetchRunStatus();
      message.success("분석 작업 중지를 요청했습니다.");
    } catch (error) {
      message.error(extractErrorMessage(error));
    }
  };

  const projectOptions = projects.map((item) => ({
    value: item.project_code,
    label: `${item.project_code} - ${item.project_name || "이름 없음"}`
  }));

  const handleProjectCodeChange = (value: string) => {
    const normalized = value.toUpperCase().slice(0, 4);
    setProjectCode(normalized);
    const matched = projects.find((item) => item.project_code === normalized);
    if (matched?.project_name) {
      setProjectName(matched.project_name);
    }
  };

  const handleApplyHeader = async () => {
    if (!asset) {
      return;
    }

    setIsApplyingHeader(true);
    try {
      const response = await setFileHeader({
        asset_id: asset.asset_id,
        header_row: headerRow,
        sheet_name: selectedSheet || null
      });
      setAsset(response);
      setHeaderRow(response.default_header_row ?? headerRow);
      setSelectedSheet(response.active_sheet ?? selectedSheet ?? "");
      message.success("헤더 행이 반영되어 컬럼이 갱신되었습니다.");
      setRunId(undefined);
    } catch (error) {
      message.error(extractErrorMessage(error));
    } finally {
      setIsApplyingHeader(false);
    }
  };

  const handleRun = async () => {
    if (!asset || !codeIsValid) {
      message.warning("필수 항목을 확인해주세요.");
      return;
    }

    try {
      setIsStarting(true);
      const response = await startAnalyze({
        project_code: projectCode,
        project_name: projectName,
        asset_id: asset.asset_id,
        column_mapping: {
          primary_column: "",
          context_columns: []
        },
        header_row: headerRow,
        id_column: idColumn,
        context_fields: {
          doc_type: docType,
          epc_contractor: epcContractor,
          owner,
          other_context: otherContext
        },
        prompt_template: promptTemplate,
        sheet_name: selectedSheet || null
      });
      setRunId(response.run_id);
      setEstimatedSeconds(response.estimated_seconds ?? 0);
      setLastProjectCode(projectCode);
      message.success("분석 작업이 시작되었습니다.");
    } catch (error) {
      message.error(extractErrorMessage(error));
    } finally {
      setIsStarting(false);
    }
  };

  const previewRows = asset?.preview_raw ?? [];
  const hasSheets = Boolean(asset?.sheet_names && asset.sheet_names.length > 0);

  // Build a human-readable preview of what will be sent to the LLM for the
  // first data row: `헤더1: 값1 · 헤더2: 값2 · ...`. This mirrors the original
  // 1_analyzer behavior where the full row (all columns as JSON) is injected
  // into {context_placeholder}.
  const rowContextPreview = useMemo(() => {
    if (!asset?.columns?.length) {
      return null;
    }
    // preview_raw includes the header row at headerRow-1 (0-based). The first
    // data row immediately follows it.
    const dataRowIndex = headerRow; // 0-based position right after headers
    const sampleRow = previewRows[dataRowIndex] ?? previewRows[headerRow] ?? [];
    return asset.columns.map((col, idx) => ({
      header: col,
      value: sampleRow[idx] == null || sampleRow[idx] === "" ? "(빈 값)" : String(sampleRow[idx])
    }));
  }, [asset?.columns, previewRows, headerRow]);

  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }}>
      {!isConfigured ? (
        <Alert type="warning" showIcon message="분석을 실행하려면 먼저 설정을 완료해주세요." />
      ) : null}

      <Card title="프로젝트 정보" className="page-card">
        <Form layout="vertical">
          <Form.Item label="프로젝트 코드 (영문/숫자 4글자)" required>
            <AutoComplete
              options={projectOptions}
              value={projectCode}
              onChange={handleProjectCodeChange}
              placeholder="예: ABCD"
              style={{ width: 300 }}
            />
          </Form.Item>
          <Form.Item label="프로젝트명">
            <Input
              value={projectName}
              onChange={(event) => setProjectName(event.target.value)}
              placeholder="프로젝트명을 입력하세요."
              style={{ maxWidth: 520 }}
            />
          </Form.Item>
        </Form>
        {!codeIsValid && projectCode ? (
          <Typography.Text type="danger">
            프로젝트 코드는 영문/숫자 4글자 형식이어야 합니다.
          </Typography.Text>
        ) : null}
      </Card>

      <Card title="파일 업로드" className="page-card">
        <FileUploader
          projectCode={codeIsValid ? projectCode : undefined}
          onUploaded={(uploadedAsset) => {
            setAsset(uploadedAsset);
            setSelectedSheet(uploadedAsset.active_sheet || "");
            setHeaderRow(uploadedAsset.default_header_row || 1);
            setIdColumn(undefined);
            setDocType("");
            setEpcContractor("");
            setOwner("");
            setOtherContext("");
            setRunId(undefined);
          }}
        />
        {asset ? (
          <Typography.Text type="secondary">
            {asset.filename} ({asset.row_count}행)
          </Typography.Text>
        ) : null}
      </Card>

      {asset ? (
        <Card title="파일 미리보기 및 헤더 설정" className="page-card">
          <Form layout="vertical">
            {hasSheets ? (
              <SheetSelector
                sheetNames={asset.sheet_names ?? []}
                selectedSheets={selectedSheet ? [selectedSheet] : []}
                onChange={(sheets) => {
                  const nextSheet = sheets[0] ?? "";
                  setSelectedSheet(nextSheet);
                }}
                disabled={isApplyingHeader}
              />
            ) : null}

            <HeaderRowPicker
              value={headerRow}
              disabled={!asset}
              loading={isApplyingHeader}
              onChange={(next) => setHeaderRow(next)}
              onApply={() => void handleApplyHeader()}
              max={Math.max(5, asset.row_count)}
              sheetName={selectedSheet}
            />

            <RawPreviewTable rows={previewRows} titlePrefix="원본" />
          </Form>
        </Card>
      ) : null}

      <Card title="분석 컨텍스트" className="page-card">
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 16 }}
          message="헤더 행을 기준으로 모든 컬럼이 각 행의 컨텍스트로 함께 전송됩니다."
          description="예: 한 행에 대해 `헤더1: 값1, 헤더2: 값2, …` 형태가 프롬프트의 {context_placeholder} 위치에 주입됩니다. 단일 컬럼을 고르는 것이 아니라, 위에서 '헤더 행'을 올바르게 지정하는 것이 핵심입니다."
        />
        <Form layout="vertical">
          <ColumnSelector
            label="행 라벨 컬럼 (선택)"
            options={asset?.columns ?? []}
            value={idColumn}
            onChange={(value) => setIdColumn(value as string)}
            placeholder="Review 화면에서 각 행을 식별하기 위한 표시용 — 미선택 시 'Row N'"
          />
          <Form.Item label="문서 유형">
            <Input
              value={docType}
              onChange={(event) => setDocType(event.target.value)}
              placeholder="예: P&ID, Specification, Datasheet"
            />
          </Form.Item>
          <Form.Item label="EPC 시공사">
            <Input value={epcContractor} onChange={(event) => setEpcContractor(event.target.value)} />
          </Form.Item>
          <Form.Item label="발주처 / 소유주">
            <Input value={owner} onChange={(event) => setOwner(event.target.value)} />
          </Form.Item>
          <Form.Item label="기타 컨텍스트">
            <Input.TextArea
              rows={3}
              value={otherContext}
              onChange={(event) => setOtherContext(event.target.value)}
            />
          </Form.Item>
        </Form>
      </Card>

      {rowContextPreview && rowContextPreview.length > 0 ? (
        <Card
          title="컨텍스트 미리보기 (첫 데이터 행 기준)"
          className="page-card"
          extra={
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              실제 프롬프트로 전송되는 `헤더: 값` 쌍
            </Typography.Text>
          }
        >
          <Space size={[6, 8]} wrap>
            {rowContextPreview.map((pair) => (
              <Tag key={pair.header} color="blue">
                <strong>{pair.header}</strong>: {pair.value}
              </Tag>
            ))}
          </Space>
        </Card>
      ) : null}

      <Card title="프롬프트 템플릿" className="page-card">
        <Typography.Paragraph type="secondary" style={{ marginBottom: 8 }}>
          사용 가능한 플레이스홀더:
          <code> {"{document_type}"} </code>,
          <code> {"{epc_contractor}"} </code>,
          <code> {"{owner}"} </code>,
          <code> {"{other_context}"} </code>,
          <code> {"{context_placeholder}"} </code>(행 데이터가 JSON으로 치환됨).
          플레이스홀더를 쓰지 않으면 각 행 JSON이 프롬프트 끝에 자동으로 붙습니다.
        </Typography.Paragraph>
        <Form layout="vertical">
          <Form.Item>
            <Input.TextArea
              rows={10}
              value={promptTemplate}
              onChange={(event) => setPromptTemplate(event.target.value)}
            />
          </Form.Item>
        </Form>
      </Card>

      <Card title="실행">
        <Space>
          <Button type="primary" onClick={handleRun} disabled={!canRun} loading={isStarting}>
            분석 시작
          </Button>
          <Button onClick={handleCancel} disabled={!runId || !isRunning} loading={analyzeCancelMutation.isPending}>
            중지
          </Button>
          <Button
            disabled={runStatus?.status !== "completed"}
            onClick={() => navigate(`/review?project=${projectCode}`)}
          >
            Review에서 결과 확인하기
          </Button>
        </Space>

        <div style={{ marginTop: 12 }}>
          <ProgressPanel runStatus={runStatus} estimatedSeconds={estimatedSeconds} />
        </div>
      </Card>
    </Space>
  );
}

export default AnalyzePage;
