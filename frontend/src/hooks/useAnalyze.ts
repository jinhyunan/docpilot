import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../api/client";
import { endpoints } from "../api/endpoints";
import type { AnalyzeRunRequest, RunStartResponse, RunStatusResponse } from "../types";

export function useAnalyzeStart() {
  return useMutation({
    mutationFn: async (payload: AnalyzeRunRequest) => {
      const { data } = await apiClient.post<RunStartResponse>(endpoints.analyzeRun, payload);
      return data;
    }
  });
}

export function useAnalyzeStatus(runId?: string) {
  return useQuery({
    queryKey: ["analyze-status", runId],
    queryFn: async () => {
      const { data } = await apiClient.get<RunStatusResponse>(endpoints.analyzeStatus(runId!));
      return data;
    },
    enabled: Boolean(runId),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === "running" ? 2000 : false;
    }
  });
}

export function useAnalyzeCancel() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (runId: string) => {
      const { data } = await apiClient.post<RunStatusResponse>(endpoints.analyzeCancel(runId));
      return data;
    },
    onSuccess: (_data, runId) => {
      void queryClient.invalidateQueries({ queryKey: ["analyze-status", runId] });
    }
  });
}
