import { Form, InputNumber, Space, Button, Typography } from "antd";

interface HeaderRowPickerProps {
  value: number;
  disabled?: boolean;
  loading?: boolean;
  min?: number;
  max?: number;
  sheetName?: string;
  applyLabel?: string;
  onChange: (value: number) => void;
  onApply?: (value: number) => void;
}

function HeaderRowPicker({
  value,
  disabled = false,
  loading = false,
  min = 1,
  max = 20000,
  sheetName,
  applyLabel = "헤더 행 적용",
  onChange,
  onApply
}: HeaderRowPickerProps) {
  const label = sheetName ? `헤더 행 (${sheetName})` : "헤더 행";

  return (
    <Form.Item label={label} style={{ marginBottom: 12 }}>
      <Space wrap>
        <InputNumber
          min={min}
          max={max}
          value={value}
          disabled={disabled || loading}
          onChange={(next) => {
            if (typeof next === "number") {
              onChange(Math.max(min, next));
            }
          }}
          style={{ width: 110 }}
        />
        <Button
          type="primary"
          size="middle"
          loading={loading}
          disabled={disabled || loading}
          onClick={() => onApply?.(value)}
        >
          {applyLabel}
        </Button>
        <Typography.Text type="secondary">1부터 시작(예: 1 = 첫 행)</Typography.Text>
      </Space>
    </Form.Item>
  );
}

export default HeaderRowPicker;
