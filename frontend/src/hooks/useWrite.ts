import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiClient } from "../api/client";
import { endpoints } from "../api/endpoints";
import { useAppStore } from "../stores/appStore";
import type {
  RunStatusResponse,
  WriteFromReviewRequest,
  WriteRunRequest
} from "../types";

export const CLAUSE_NONE_TOKEN = "__NONE__";
export const ANALYSIS_RESULT_TOKEN = "__ANALYSIS_RESULT__";

export function useWriteStart() {
  const startWrite = useAppStore((state) => state.startWrite);
  return useMutation({
    mutationFn: async (payload: WriteRunRequest) => {
      return await startWrite(payload);
    }
  });
}

export function useWriteFromReviewStart() {
  const startWriteFromReview = useAppStore((state) => state.startWriteFromReview);
  return useMutation({
    mutationFn: async (payload: WriteFromReviewRequest) => {
      return await startWriteFromReview(payload);
    }
  });
}

export function useWriteStatus(runId?: string) {
  const fetchWriteStatus = useAppStore((state) => state.fetchWriteStatus);
  return useQuery({
    queryKey: ["write-status", runId],
    queryFn: async () => {
      const data = await fetchWriteStatus(runId!);
      return data;
    },
    enabled: Boolean(runId),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === "running" ? 2000 : false;
    }
  });
}

export function useWriteCancel() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (runId: string) => {
      const { data } = await apiClient.post<RunStatusResponse>(endpoints.writeCancel(runId));
      return data;
    },
    onSuccess: (_data, runId) => {
      void queryClient.invalidateQueries({ queryKey: ["write-status", runId] });
    }
  });
}

export function useWriteActiveRun(preferredRunId?: string) {
  const refreshActiveRuns = useAppStore((state) => state.refreshActiveRuns);

  return useQuery({
    queryKey: ["write-active-run", preferredRunId ?? ""],
    queryFn: async () => {
      const response = await refreshActiveRuns();
      if (preferredRunId) {
        const preferred = response.runs.find((run) => run.run_id === preferredRunId);
        if (preferred) {
          return preferred.run_id;
        }

        return preferredRunId;
      }

      const running = response.runs.find(
        (run) => run.module === "write" && run.status === "running"
      );
      return running?.run_id;
    },
    enabled: true,
    staleTime: 0,
    gcTime: 0
  });
}
