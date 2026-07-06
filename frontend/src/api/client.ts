import axios from "axios";

const errorCodeMap: Record<string, string> = {
  AUTH_FAILED: "인증에 실패했습니다. API Key를 확인해주세요.",
  TIMEOUT: "AI 서버 응답 시간이 초과되었습니다. 네트워크 상태를 확인해주세요.",
  RATE_LIMITED: "AI 서버 요청 한도에 도달했습니다. 잠시 후 자동으로 재시도합니다.",
  INVALID_FILE: "지원하지 않는 파일 형식입니다. Excel 또는 CSV 파일을 사용해주세요.",
  MISSING_REQUIRED: "필수 입력값을 확인해주세요.",
  SAVE_FAILED: "파일을 저장하지 못했습니다. 다른 프로그램에서 열려 있는지 확인해주세요.",
  SERVER_ERROR: "AI 서버 처리 중 문제가 발생했습니다. 잠시 후 다시 시도해주세요.",
  COLUMN_MISSING: "필수 컬럼이 누락되었습니다. 컬럼 매핑을 다시 확인해주세요.",
  CONNECTION_FAILED: "AI 서버 연결에 실패했습니다. Base URL과 API Key를 확인해주세요.",
  INVALID_PATH: "요청한 파일 경로가 올바르지 않습니다.",
  INVALID_PROJECT_CODE: "프로젝트 코드는 영문/숫자 4글자여야 합니다.",
  CLIENT_CLOSED: "AI 클라이언트 연결이 종료되었습니다. 잠시 후 다시 시도해주세요.",
  FILTER_BLOCKED:
    "AI 서버가 응답을 필터로 차단했습니다. 프롬프트 내용을 확인하거나 관리자에게 문의해주세요.",
  TRUNCATED:
    "응답이 길이 제한에 도달해 잘렸습니다. max_new_tokens을 늘리거나 입력을 줄여주세요.",
  PROVIDER_STATUS:
    "AI 서버가 비정상 상태 코드를 반환했습니다. 상세 내용은 실행 상세의 error_summary를 확인해주세요.",
  EMPTY_CONTENT:
    "AI 응답에 content가 비어 있었습니다. API 응답 형식이 예상과 다를 수 있습니다 — error_summary의 원본 샘플을 확인해주세요.",
  PROVIDER_HTTP:
    "AI 서버가 비정상 HTTP 상태를 반환했습니다. Base URL과 요청 형식을 확인해주세요."
};

export const apiClient = axios.create({
  baseURL: "/api",
  timeout: 120000
});

export function extractErrorMessage(error: unknown): string {
  if (!axios.isAxiosError(error)) {
    return "요청 처리 중 문제가 발생했습니다.";
  }

  const data = error.response?.data ?? {};
  const errorCode = data.error_code as string | undefined;
  const message = data.message as string | undefined;

  if (errorCode && errorCodeMap[errorCode]) {
    return errorCodeMap[errorCode];
  }

  if (message && typeof message === "string") {
    return message;
  }

  if (error.code === "ECONNABORTED") {
    return "요청 시간이 초과되었습니다. 잠시 후 다시 시도해주세요.";
  }

  return "서버와 통신 중 문제가 발생했습니다.";
}
