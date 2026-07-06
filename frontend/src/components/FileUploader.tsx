import { InboxOutlined } from "@ant-design/icons";
import { useMutation } from "@tanstack/react-query";
import { message, Upload } from "antd";
import type { UploadProps } from "antd";
import type { UploadAssetResponse } from "../types";
import { apiClient, extractErrorMessage } from "../api/client";
import { endpoints } from "../api/endpoints";

interface FileUploaderProps {
  projectCode?: string;
  disabled?: boolean;
  onUploaded: (asset: UploadAssetResponse) => void;
}

function FileUploader({ projectCode, disabled, onUploaded }: FileUploaderProps) {
  const uploadMutation = useMutation({
    mutationFn: async (file: File) => {
      const formData = new FormData();
      formData.append("file", file);
      if (projectCode) {
        formData.append("project_code", projectCode);
      }
      const { data } = await apiClient.post<UploadAssetResponse>(endpoints.filesUpload, formData, {
        headers: { "Content-Type": "multipart/form-data" }
      });
      return data;
    },
    onSuccess: (data) => {
      onUploaded(data);
      message.success(`파일 업로드 완료: ${data.filename}`);
    },
    onError: (error) => {
      message.error(extractErrorMessage(error));
    }
  });

  const uploadProps: UploadProps = {
    name: "file",
    accept: ".xlsx,.xls,.csv",
    multiple: false,
    showUploadList: true,
    disabled: disabled || uploadMutation.isPending,
    customRequest: async (options) => {
      try {
        const result = await uploadMutation.mutateAsync(options.file as File);
        options.onSuccess?.(result);
      } catch (error) {
        options.onError?.(error as Error);
      }
    }
  };

  return (
    <Upload.Dragger {...uploadProps}>
      <p className="ant-upload-drag-icon">
        <InboxOutlined />
      </p>
      <p className="ant-upload-text">Excel 또는 CSV 파일을 여기에 드롭하거나 클릭해 업로드하세요.</p>
      <p className="ant-upload-hint">지원 형식: .xlsx, .xls, .csv</p>
    </Upload.Dragger>
  );
}

export default FileUploader;
