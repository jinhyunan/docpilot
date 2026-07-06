import { useEffect } from "react";
import { Alert, Button, Card, Form, Input, Space, Typography, message } from "antd";
import {
  hasMinimumSettings,
  useSaveSettings,
  useSettings,
  useTestConnection
} from "../hooks/useSettings";
import { useAppStore } from "../stores/appStore";
import { extractErrorMessage } from "../api/client";

interface SettingsFormValues {
  base_url: string;
  api_key: string;
  model_id: string;
  user_email: string;
  default_prompt_template: string;
}

function formatUpdatedAt(value?: string) {
  if (!value) {
    return "-";
  }
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return value;
  }
  return parsed.toLocaleString("ko-KR");
}

function SettingsPage() {
  const [form] = Form.useForm<SettingsFormValues>();
  const { data: settings } = useSettings();
  const saveMutation = useSaveSettings();
  const testMutation = useTestConnection();
  const setConnectionState = useAppStore((state) => state.setConnectionState);
  const setLastModule = useAppStore((state) => state.setLastModule);

  useEffect(() => {
    setLastModule("settings");
  }, [setLastModule]);

  useEffect(() => {
    if (!settings) {
      return;
    }
    form.setFieldsValue({
      base_url: settings.base_url || "",
      model_id: settings.model_id || "",
      user_email: settings.user_email || "",
      default_prompt_template: settings.default_prompt_template || "",
      api_key: ""
    });
  }, [form, settings]);

  const onSave = async () => {
    try {
      const values = await form.validateFields();
      // Strip empty key fields so the backend can distinguish "leave the
      // stored secret alone" from "clear it". The form blanks keys by
      // default for safety; submitting empty strings previously risked
      // overwriting secrets.enc with empty values.
      const { api_key, ...rest } = values;
      const payload = {
        ...rest,
        ...(api_key ? { api_key } : {})
      };
      await saveMutation.mutateAsync(payload);
      message.success("설정이 저장되었습니다.");
    } catch (error) {
      message.error(extractErrorMessage(error));
    }
  };

  const onTestConnection = async () => {
    try {
      const result = await testMutation.mutateAsync();
      if (result.success) {
        setConnectionState("ok");
        message.success(result.message);
      } else {
        setConnectionState("error");
        message.error(result.message);
      }
    } catch (error) {
      setConnectionState("error");
      message.error(extractErrorMessage(error));
    }
  };

  const settingsDone = hasMinimumSettings(settings);

  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }}>
      {settingsDone ? (
        <Alert showIcon type="success" message="기본 API 설정이 완료되어 있습니다." />
      ) : (
        <Alert showIcon type="warning" message="API 설정이 완료되지 않았습니다." />
      )}

      <Form form={form} layout="vertical">
        <Card title="API 설정">
          <Form.Item
            label="Base URL"
            name="base_url"
            rules={[{ required: true, message: "Base URL을 입력해주세요." }]}
          >
            <Input placeholder="https://..." />
          </Form.Item>

          <Form.Item label="OpenRouter API Key" name="api_key">
            <Input.Password placeholder={settings?.api_key_set ? "기존 값 유지됨" : ""} />
          </Form.Item>

          <Form.Item
            label="Model ID"
            name="model_id"
            rules={[{ required: true, message: "Model ID를 입력해주세요." }]}
          >
            <Input />
          </Form.Item>

          <Form.Item label="User Email" name="user_email">
            <Input />
          </Form.Item>
        </Card>

        <Card title="기본 프롬프트 템플릿">
          <Form.Item name="default_prompt_template">
            <Input.TextArea rows={8} />
          </Form.Item>
        </Card>
      </Form>

      <Card>
        <Space>
          <Button type="primary" onClick={onSave} loading={saveMutation.isPending}>
            저장
          </Button>
          <Button onClick={onTestConnection} loading={testMutation.isPending}>
            연결 테스트
          </Button>
        </Space>
        <div style={{ marginTop: 12 }}>
          <Typography.Text type="secondary">
            인증 정보는 로컬 암호화 파일에 저장됩니다.
          </Typography.Text>
          <br />
          <Typography.Text type="secondary">
            마지막 저장: {formatUpdatedAt(settings?.updated_at)}
          </Typography.Text>
        </div>
      </Card>
    </Space>
  );
}

export default SettingsPage;
