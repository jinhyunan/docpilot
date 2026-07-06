import { Tag } from "antd";

interface StatusBadgeProps {
  status: string;
}

const statusMeta: Record<string, { color: string; label: string }> = {
  ready: { color: "default", label: "준비" },
  running: { color: "processing", label: "진행 중" },
  completed: { color: "success", label: "완료" },
  failed: { color: "error", label: "실패" },
  success: { color: "success", label: "성공" },
  skipped: { color: "warning", label: "건너뜀" },
  draft: { color: "default", label: "초안" },
  analyzed: { color: "processing", label: "분석 완료" },
  review_ready: { color: "success", label: "검토 가능" }
};

function StatusBadge({ status }: StatusBadgeProps) {
  const meta = statusMeta[status] ?? { color: "default", label: status };
  return <Tag color={meta.color}>{meta.label}</Tag>;
}

export default StatusBadge;
