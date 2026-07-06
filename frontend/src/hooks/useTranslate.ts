import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../api/client";
import { endpoints } from "../api/endpoints";
import type {
  FilePreviewResponse,
  RunStartResponse,
  RunStatusResponse,
  TranslateRunRequest,
  TranslateTextRequest,
  TranslateTextResponse
} from "../types";

type FilePreviewOptions = {
  sheetName?: string | null;
  headerRow?: number;
};

export function useTranslateStart() {
  return useMutation({
    mutationFn: async (payload: TranslateRunRequest) => {
      const { data } = await apiClient.post<RunStartResponse>(endpoints.translateRun, payload);
      return data;
    }
  });
}

export function useTranslateText() {
  return useMutation({
    mutationFn: async (payload: TranslateTextRequest) => {
      const { data } = await apiClient.post<TranslateTextResponse>(
        endpoints.translateText,
        payload
      );
      return data;
    }
  });
}

export function useTranslateStatus(runId?: string) {
  return useQuery({
    queryKey: ["translate-status", runId],
    queryFn: async () => {
      const { data } = await apiClient.get<RunStatusResponse>(endpoints.translateStatus(runId!));
      return data;
    },
    enabled: Boolean(runId),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === "running" ? 2000 : false;
    }
  });
}

export function useTranslateRetry() {
  return useMutation({
    mutationFn: async (runId: string) => {
      const { data } = await apiClient.post<RunStartResponse>(endpoints.translateRetry(runId));
      return data;
    }
  });
}

export function useTranslateCancel() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (runId: string) => {
      const { data } = await apiClient.post<RunStatusResponse>(endpoints.translateCancel(runId));
      return data;
    },
    onSuccess: (_data, runId) => {
      void queryClient.invalidateQueries({ queryKey: ["translate-status", runId] });
    }
  });
}

export function useFilePreview(assetId?: string, rows = 20, options: FilePreviewOptions = {}) {
  return useQuery({
    queryKey: ["file-preview", assetId, rows, options.sheetName, options.headerRow],
    queryFn: async () => {
      const { data } = await apiClient.get<FilePreviewResponse>(endpoints.filesPreview(assetId!), {
        params: {
          rows,
          sheet_name: options.sheetName,
          header_row: options.headerRow
        }
      });
      return data;
    },
    enabled: Boolean(assetId),
    staleTime: 0
  });
}
