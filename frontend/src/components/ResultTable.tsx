import { Empty, Table } from "antd";
import type { ColumnsType } from "antd/es/table";
import StatusBadge from "./StatusBadge";

interface ResultTableProps {
  rows: Record<string, unknown>[];
}

function ResultTable({ rows }: ResultTableProps) {
  if (!rows.length) {
    return <Empty description="표시할 결과가 없습니다." />;
  }

  const columns: ColumnsType<Record<string, unknown>> = Object.keys(rows[0]).map((key) => ({
    title: key,
    dataIndex: key,
    key,
    render: (value: unknown) => {
      if (key === "status" && typeof value === "string") {
        return <StatusBadge status={value} />;
      }
      return typeof value === "string" || typeof value === "number"
        ? value
        : JSON.stringify(value);
    }
  }));

  return (
    <Table
      size="small"
      rowKey={(_, index) => `${index}`}
      columns={columns}
      dataSource={rows}
      pagination={{ pageSize: 10 }}
      scroll={{ x: true }}
    />
  );
}

export default ResultTable;
