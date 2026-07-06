import { Button, Checkbox, Empty, Form, Space } from "antd";
import type { CheckboxOptionType } from "antd/es/checkbox";

interface SheetSelectorProps {
  sheetNames: string[];
  selectedSheets: string[];
  disabled?: boolean;
  onChange: (selectedSheets: string[]) => void;
}

function SheetSelector({ sheetNames, selectedSheets, disabled = false, onChange }: SheetSelectorProps) {
  const hasSheets = sheetNames.length > 0;

  if (!hasSheets) {
    return (
      <Form.Item label="시트 선택" style={{ marginBottom: 12 }}>
        <Empty description="시트 목록이 없습니다. CSV 파일은 시트 선택을 건너뜁니다." />
      </Form.Item>
    );
  }

  const options: CheckboxOptionType[] = sheetNames.map((name) => ({ label: name, value: name }));
  const allSelected = selectedSheets.length === sheetNames.length;

  return (
    <Form.Item label="시트 선택" style={{ marginBottom: 12 }}>
      <Space direction="vertical" style={{ width: "100%" }}>
        <Space wrap>
          <Button
            size="small"
            disabled={disabled}
            onClick={() => {
              onChange([...sheetNames]);
            }}
          >
            모두 선택
          </Button>
          <Button
            size="small"
            disabled={disabled}
            onClick={() => {
              onChange([]);
            }}
          >
            모두 해제
          </Button>
          <Checkbox
            checked={allSelected}
            disabled={disabled}
            onChange={(event) => {
              onChange(event.target.checked ? [...sheetNames] : []);
            }}
          >
            전체 토글
          </Checkbox>
        </Space>

        <Checkbox.Group
          options={options}
          value={selectedSheets}
          disabled={disabled}
          onChange={(values) => {
            onChange(values as string[]);
          }}
        />
      </Space>
    </Form.Item>
  );
}

export default SheetSelector;
