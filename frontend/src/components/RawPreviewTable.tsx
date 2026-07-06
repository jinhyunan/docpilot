import { Empty, Table } from "antd";
import type { ColumnsType } from "antd/es/table";

interface RawPreviewTableProps {
  rows?: Array<Array<unknown>>;
  titlePrefix?: string;
}

type RowModel = Record<string, unknown> & { __row_index: number };

function RawPreviewTable({ rows, titlePrefix }: RawPreviewTableProps) {
  if (!rows || rows.length === 0) {
    return <Empty description="원본 미리보기가 없습니다." />;
  }

  const columnCount = rows.reduce((acc, row) => Math.max(acc, row.length), 0);
  const tableColumns: ColumnsType<RowModel> = [
    {
      title: "행",
      dataIndex: "__row_index",
      key: "__row_index",
      width: 70,
      fixed: "left"
    },
    ...Array.from({ length: columnCount }).map((_, index) => ({
      title: titlePrefix ? `${titlePrefix} ${index + 1}` : String(index + 1),
      dataIndex: String(index),
      key: String(index),
      render: (value: unknown) => (value === null || value === undefined ? "" : String(value))
    }))
  ];

  const dataSource: RowModel[] = rows.map((row, rowIndex) => {
    const rowData: RowModel = { __row_index: rowIndex + 1 };
    row.forEach((cell, columnIndex) => {
      rowData[String(columnIndex)] = cell;
    });
    return rowData;
  });

  return (
    <Table
      size="small"
      rowKey="__row_index"
      columns={tableColumns}
      dataSource={dataSource}
      pagination={false}
      scroll={{ x: true }}
    />
  );
}

export default RawPreviewTable;
