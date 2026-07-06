import { type ReactNode, useEffect, useState, type Key } from "react";
import {
  Button,
  Card,
  Col,
  Descriptions,
  Input,
  Row,
  Select,
  Space,
  Table,
  Typography,
  message
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { useNavigate, useSearchParams } from "react-router-dom";
import StatusBadge from "../components/StatusBadge";
import { getReviewDisplayLabel, getReviewSummaryLine, toSourceObject } from "../components/reviewRecordHelpers";
import { useProjects } from "../hooks/useProjects";
import { useReviewExport, useReviewRecords, useReviewSummary } from "../hooks/useReview";
import type { ReviewExportResponse, ReviewRecord } from "../types";
import { extractErrorMessage } from "../api/client";
import { useAppStore } from "../stores/appStore";

function isMarkdownLike(content: string): boolean {
  return /(^#{1,6}\s+|^>\s+|^\s*[-*]\s+|^\s*\d+\.\s+|```|\*\*|\* [^ \n]|`)/m.test(content);
}

function renderInlineMarkdown(content: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  const tokenPattern = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;

  while ((match = tokenPattern.exec(content)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(content.slice(lastIndex, match.index));
    }

    if (match[0].startsWith("**") && match[0].endsWith("**")) {
      nodes.push(<strong key={`bold-${match.index}`}>{match[0].slice(2, -2)}</strong>);
    }
    if (match[0].startsWith("`") && match[0].endsWith("`")) {
      nodes.push(<code key={`code-${match.index}`}>{match[0].slice(1, -1)}</code>);
    }

    lastIndex = tokenPattern.lastIndex;
  }

  if (lastIndex < content.length) {
    nodes.push(content.slice(lastIndex));
  }

  return nodes;
}

function renderMarkdown(content: string): ReactNode[] {
  const lines = content.replace(/\r\n/g, "\n").split("\n");
  const nodes: ReactNode[] = [];
  const listNodes: ReactNode[] = [];
  let hasList = false;

  const flushList = (index: number) => {
    if (!hasList || listNodes.length === 0) {
      return;
    }
    nodes.push(
      <ul style={{ paddingLeft: 24, marginBottom: 12 }} key={`list-${index}`}>
        {listNodes}
      </ul>
    );
    listNodes.length = 0;
    hasList = false;
  };

  lines.forEach((line, index) => {
    const headingMatch = line.match(/^(#{1,6})\s+(.*)$/);
    const unorderedMatch = line.match(/^\s*[-*]\s+(.*)$/);
    const orderedMatch = line.match(/^\s*\d+\.\s+(.*)$/);
    const quoteMatch = line.match(/^\s*>\s+(.*)$/);

    if (headingMatch) {
      flushList(index);
      const [, hashes, text] = headingMatch;
      const level = Math.min(5, hashes.length) as 1 | 2 | 3 | 4 | 5;
      nodes.push(
        <Typography.Title level={level} style={{ marginBottom: 8, marginTop: 12 }} key={`heading-${index}`}>
          {renderInlineMarkdown(text)}
        </Typography.Title>
      );
      return;
    }

    if (unorderedMatch) {
      hasList = true;
      listNodes.push(<li key={`ul-${index}`}>{renderInlineMarkdown(unorderedMatch[1])}</li>);
      return;
    }

    if (orderedMatch) {
      hasList = true;
      listNodes.push(<li key={`ol-${index}`}>{renderInlineMarkdown(orderedMatch[1])}</li>);
      return;
    }

    if (quoteMatch) {
      flushList(index);
      nodes.push(
        <blockquote
          style={{ margin: "6px 0 12px 12px", borderLeft: "3px solid #ddd", paddingLeft: 12 }}
          key={`quote-${index}`}
        >
          {renderInlineMarkdown(quoteMatch[1])}
        </blockquote>
      );
      return;
    }

    if (line.trim() === "") {
      flushList(index);
      nodes.push(<br key={`br-${index}`} />);
      return;
    }

    flushList(index);
    nodes.push(
      <Typography.Paragraph style={{ marginBottom: 0 }} key={`paragraph-${index}`}>
        {renderInlineMarkdown(line)}
      </Typography.Paragraph>
    );
  });

  flushList(lines.length);

  return nodes;
}

function renderAnalysisResult(content: string): ReactNode {
  if (!isMarkdownLike(content)) {
    return (
      <Typography.Paragraph style={{ marginBottom: 0, whiteSpace: "pre-wrap" }}>{content}</Typography.Paragraph>
    );
  }
  return <div style={{ lineHeight: 1.6 }}>{renderMarkdown(content)}</div>;
}

function ReviewPage() {
  const navigate = useNavigate();
  const setLastModule = useAppStore((state) => state.setLastModule);
  const [searchParams, setSearchParams] = useSearchParams();
  const initialProjectCode = searchParams.get("project") ?? "";

  const { data: projects = [] } = useProjects();
  const reviewProjects = projects.filter(
    (project) => project.status === "review_ready" || project.status === "analyzed"
  );

  const [projectCode, setProjectCode] = useState(initialProjectCode);
  const [statusFilter, setStatusFilter] = useState("all");
  const [searchText, setSearchText] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);
  const [selectedRecordIds, setSelectedRecordIds] = useState<Key[]>([]);
  const [activeRecord, setActiveRecord] = useState<ReviewRecord>();

  const { data: summary } = useReviewSummary(projectCode || undefined);
  const { data: recordsData, isFetching } = useReviewRecords({
    projectCode: projectCode || undefined,
    page,
    pageSize,
    status: statusFilter,
    search: searchText
  });

  const exportMutation = useReviewExport(projectCode || undefined);

  useEffect(() => {
    setLastModule("review");
  }, [setLastModule]);

  useEffect(() => {
    if (!projectCode && reviewProjects.length) {
      setProjectCode(reviewProjects[0].project_code);
    }
  }, [projectCode, reviewProjects]);

  useEffect(() => {
    if (projectCode) {
      setSearchParams({ project: projectCode });
    }
  }, [projectCode, setSearchParams]);

  useEffect(() => {
    setSelectedRecordIds([]);
    setActiveRecord(undefined);
  }, [projectCode, statusFilter, searchText, page, pageSize]);

  const records = recordsData?.records ?? summary?.records ?? [];
  const total = recordsData?.total_records ?? summary?.total_records ?? records.length;

  const columns: ColumnsType<ReviewRecord> = [
    {
      title: "항목 라벨",
      dataIndex: "display_label",
      key: "display_label",
      width: 220,
      render: (_, record) => getReviewDisplayLabel(record)
    },
    {
      title: "원문 요약",
      key: "source",
      render: (_, record) => getReviewSummaryLine(record)
    },
    {
      title: "상태",
      dataIndex: "status",
      key: "status",
      width: 120,
      render: (value: string) => <StatusBadge status={value} />
    }
  ];

  const runExport = async (format: "excel" | "pdf", exportAll = false) => {
    if (!projectCode) {
      return;
    }

    const targetIds = exportAll ? [] : selectedRecordIds.map((item) => String(item));

    try {
      const response = await exportMutation.mutateAsync({
        format,
        record_ids: targetIds
      });

      const responseData: ReviewExportResponse = response;
      const maybePath = responseData.download_path ||
        responseData.path ||
        responseData.url ||
        (responseData.file_path
          ? `/api/review/download?path=${encodeURIComponent(responseData.file_path)}`
          : null);
      if (typeof maybePath !== "string" || !maybePath) {
        message.success("내보내기 요청이 처리되었지만 다운로드 경로가 내려오지 않았습니다.");
        return;
      }

      const normalizedPath = maybePath.startsWith("http") ? maybePath : `${window.location.origin}${maybePath}`;
      window.open(normalizedPath, "_blank");
    } catch (error) {
      message.error(extractErrorMessage(error));
    }
  };

  const handleWriteHandoff = () => {
    if (!projectCode) {
      message.warning("프로젝트를 선택해주세요.");
      return;
    }
    if (selectedRecordIds.length === 0) {
      message.warning("Write로 전달할 항목을 먼저 선택해주세요.");
      return;
    }

    const recordIds = selectedRecordIds.map((item) => String(item));
    navigate(
      `/write?mode=review&fromReview=1&project=${encodeURIComponent(projectCode)}&record_ids=${encodeURIComponent(recordIds.join(","))}`
    );
  };

  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }}>
      <Card title="프로젝트 선택">
        <Space wrap>
          <Typography.Text>프로젝트</Typography.Text>
          <Select
            style={{ minWidth: 340 }}
            value={projectCode || undefined}
            placeholder="검토 가능한 프로젝트를 선택하세요."
            options={reviewProjects.map((project) => ({
              value: project.project_code,
              label: `${project.project_code} - ${project.project_name || "이름 없음"}`
            }))}
            onChange={(value) => {
              setProjectCode(value);
              setPage(1);
            }}
          />
          <Typography.Text type="secondary">
            분석일시: {summary?.run_completed_at ?? "-"}
          </Typography.Text>
          <Typography.Text type="secondary">총 결과: {total}건</Typography.Text>
        </Space>
      </Card>

      <Row gutter={16}>
        <Col span={10}>
          <Card title="결과 리스트">
            <Space style={{ marginBottom: 12 }} wrap>
              <Select
                value={statusFilter}
                onChange={(value) => {
                  setStatusFilter(value);
                  setPage(1);
                }}
                options={[
                  { value: "all", label: "전체 상태" },
                  { value: "success", label: "성공" },
                  { value: "failed", label: "실패" },
                  { value: "skipped", label: "건너뜀" }
                ]}
                style={{ width: 140 }}
              />
              <Input.Search
                allowClear
                placeholder="검색"
                onSearch={(value) => {
                  setSearchText(value);
                  setPage(1);
                }}
                style={{ width: 200 }}
              />
            </Space>

            <Table
              rowKey="record_id"
              size="small"
              columns={columns}
              dataSource={records}
              loading={isFetching}
              rowSelection={{
                selectedRowKeys: selectedRecordIds,
                onChange: setSelectedRecordIds
              }}
              onRow={(record) => ({
                onClick: () => setActiveRecord(record)
              })}
              pagination={{
                current: page,
                pageSize,
                total,
                showSizeChanger: true,
                onChange: (nextPage, nextPageSize) => {
                  setPage(nextPage);
                  setPageSize(nextPageSize);
                }
              }}
            />
            <Typography.Text type="secondary">
              선택된 결과: {selectedRecordIds.length}건
            </Typography.Text>
          </Card>
        </Col>

        <Col span={14}>
          <Card title="상세 보기">
            {activeRecord ? (
              <Space direction="vertical" style={{ width: "100%" }}>
                <Descriptions bordered column={1} size="small">
                  <Descriptions.Item label="항목 라벨">{getReviewDisplayLabel(activeRecord)}</Descriptions.Item>
                  <Descriptions.Item label="상태">
                    <StatusBadge status={activeRecord.status} />
                  </Descriptions.Item>
                  <Descriptions.Item label="원문 데이터">
                    <pre style={{ margin: 0, whiteSpace: "pre-wrap" }}>
                      {JSON.stringify(toSourceObject(activeRecord.source_data), null, 2)}
                    </pre>
                  </Descriptions.Item>
                  <Descriptions.Item label="분석 결과">
                    {renderAnalysisResult(activeRecord.analysis_result)}
                  </Descriptions.Item>
                </Descriptions>
              </Space>
            ) : (
              <Typography.Text type="secondary">
                리스트에서 항목을 선택하면 상세 내용을 확인할 수 있습니다.
              </Typography.Text>
            )}
          </Card>
        </Col>
      </Row>

      <Card title="Export">
        <Space wrap>
          <Button
            onClick={() => runExport("excel")}
            disabled={!projectCode || selectedRecordIds.length === 0}
            loading={exportMutation.isPending}
          >
            선택 항목 Excel 다운로드
          </Button>
          <Button
            onClick={() => runExport("pdf")}
            disabled={!projectCode || selectedRecordIds.length === 0}
            loading={exportMutation.isPending}
          >
            선택 항목 PDF 다운로드
          </Button>
              <Button
                onClick={() => runExport("excel", true)}
                disabled={!projectCode}
                loading={exportMutation.isPending}
              >
                전체 다운로드
              </Button>
              <Button type="primary" onClick={handleWriteHandoff} disabled={selectedRecordIds.length === 0}>
                선택 항목 Write 전달
              </Button>
            </Space>
          </Card>
        </Space>
      );
}

export default ReviewPage;
