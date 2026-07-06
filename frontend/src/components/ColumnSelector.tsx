import { Form, Select } from "antd";

interface ColumnSelectorProps {
  label: string;
  options: string[];
  value?: string | string[];
  placeholder?: string;
  mode?: "multiple";
  onChange: (value: string | string[]) => void;
}

function ColumnSelector({
  label,
  options,
  value,
  placeholder,
  mode,
  onChange
}: ColumnSelectorProps) {
  return (
    <Form.Item label={label} style={{ marginBottom: 12 }}>
      <Select
        value={value as never}
        mode={mode}
        options={options.map((option) => ({ label: option, value: option }))}
        onChange={onChange as never}
        placeholder={placeholder}
        allowClear
      />
    </Form.Item>
  );
}

export default ColumnSelector;
