import { Alert, List, Progress, Space, Tag, Typography } from "antd";
import { type ReactNode } from "react";
import type { ActiveRun } from "../types";
import StatusBadge from "./StatusBadge";

interface ActiveRunListProps {
  runs: ActiveRun[];
  onRunSelect?: (run: ActiveRun) => void;
  emptyText?: string;
}

function formatModuleName(module: string): string {
  if (module === "translate") {
    return "번역";
  }
  if (module === "analyze") {
    return "분석";
  }
  if (module === "write") {
    return "작성";
  }
  return module;
}

function ActiveRunList({ runs, onRunSelect, emptyText = "실행 중인 작업이 없습니다." }: ActiveRunListProps) {
  if (!runs.length) {
    return <Alert type="info" showIcon message={emptyText} />;
  }

  const items: ReactNode = (
    <List
      dataSource={runs}
      size="small"
      renderItem={(run) => {
        const percent = Number(run.progress);
        return (
          <List.Item
            key={run.run_id}
            style={{ cursor: onRunSelect ? "pointer" : "default" }}
            onClick={() => onRunSelect?.(run)}
            actions={[
              <Tag color="blue" key="module">
                {formatModuleName(run.module)}
              </Tag>,
              <StatusBadge status={run.status} key="status" />
            ]}
          >
            <List.Item.Meta
              title={`${run.project_code} ${run.project_name ? `- ${run.project_name}` : ""}`}
              description={
                <Space direction="vertical" style={{ width: "100%" }} size={4}>
                  <Typography.Text type="secondary">
                    {run.processed}/{run.total} 처리
                  </Typography.Text>
                  <Progress percent={Number.isFinite(percent) ? percent : 0} size="small" />
                </Space>
              }
            />
          </List.Item>
        );
      }}
    />
  );

  return <Alert type="info" showIcon message="현재 실행 상태" description={items} />;
}

export default ActiveRunList;
