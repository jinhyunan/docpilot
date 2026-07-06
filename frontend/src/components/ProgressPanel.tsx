import { Alert, Col, Progress, Row, Space, Statistic, Typography } from "antd";
import type { ReactNode } from "react";
import type { RunStatusResponse } from "../types";
import StatusBadge from "./StatusBadge";

interface ProgressPanelProps {
  runStatus?: RunStatusResponse;
  estimatedSeconds?: number;
  actions?: ReactNode;
}

const statusMessage: Record<string, string> = {
  ready: "준비되었습니다. 입력값을 확인한 뒤 실행할 수 있습니다.",
  running: "작업을 수행 중입니다.",
  completed: "작업이 완료되었습니다. 결과를 확인하거나 저장할 수 있습니다.",
  failed: "작업 중 오류가 발생했습니다. 오류 내용을 확인한 뒤 다시 실행할 수 있습니다."
};

function ProgressPanel({ runStatus, estimatedSeconds, actions }: ProgressPanelProps) {
  if (!runStatus) {
    return null;
  }

  const progressPercent =
    runStatus.total_rows > 0
      ? Math.round((runStatus.processed_rows / runStatus.total_rows) * 100)
      : 0;

  const message = statusMessage[runStatus.status] ?? "작업 상태를 확인할 수 없습니다.";
  const estimateMinutes = estimatedSeconds
    ? Math.max(1, Math.ceil(estimatedSeconds / 60))
    : undefined;
  const errorSummary = runStatus.error_summary?.trim();

  return (
    <Space direction="vertical" style={{ width: "100%" }} size={12}>
      <Alert
        type={runStatus.status === "failed" ? "error" : "info"}
        showIcon
        message={
          <Space>
            <StatusBadge status={runStatus.status} />
            <Typography.Text>{message}</Typography.Text>
          </Space>
        }
        description={
          runStatus.status === "running"
            ? `${runStatus.processed_rows}/${runStatus.total_rows}개 처리 완료`
            : undefined
        }
      />

      {errorSummary ? (
        <Alert
          type="error"
          showIcon
          message="오류 상세"
          description={
            <Typography.Paragraph
              copyable={{ text: errorSummary }}
              style={{
                marginBottom: 0,
                marginTop: 4,
                whiteSpace: "pre-wrap",
                wordBreak: "break-word"
              }}
            >
              {errorSummary}
            </Typography.Paragraph>
          }
        />
      ) : null}

      <Progress
        percent={progressPercent}
        status={runStatus.status === "failed" ? "exception" : "active"}
      />

      <Row gutter={16}>
        <Col span={6}>
          <Statistic title="전체" value={runStatus.total_rows} />
        </Col>
        <Col span={6}>
          <Statistic title="처리 완료" value={runStatus.processed_rows} />
        </Col>
        <Col span={6}>
          <Statistic title="성공" value={runStatus.success_rows} />
        </Col>
        <Col span={6}>
          <Statistic title="실패" value={runStatus.failed_rows} />
        </Col>
      </Row>

      {estimateMinutes ? (
        <Typography.Text type="secondary">예상 시간: 약 {estimateMinutes}분</Typography.Text>
      ) : null}

      {actions}
    </Space>
  );
}

export default ProgressPanel;
