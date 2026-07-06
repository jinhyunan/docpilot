import { useMutation, useQuery } from "@tanstack/react-query";
import { apiClient } from "../api/client";
import { endpoints } from "../api/endpoints";
import type {
  ReviewExportRequest,
  ReviewExportResponse,
  ReviewRecordsResponse,
  ReviewSummaryResponse
} from "../types";

export function useReviewSummary(projectCode?: string) {
  return useQuery({
    queryKey: ["review-summary", projectCode],
    queryFn: async () => {
      const { data } = await apiClient.get<ReviewSummaryResponse>(endpoints.reviewSummary(projectCode!));
      return data;
    },
    enabled: Boolean(projectCode)
  });
}

interface UseReviewRecordsParams {
  projectCode?: string;
  page: number;
  pageSize: number;
  status?: string;
  search?: string;
}

export function useReviewRecords(params: UseReviewRecordsParams) {
  const { projectCode, page, pageSize, status, search } = params;
  return useQuery({
    queryKey: ["review-records", projectCode, page, pageSize, status, search],
    queryFn: async () => {
      const { data } = await apiClient.get<ReviewRecordsResponse>(endpoints.reviewRecords(projectCode!), {
        params: {
          page,
          page_size: pageSize,
          status: status && status !== "all" ? status : undefined,
          search: search || undefined
        }
      });
      return data;
    },
    enabled: Boolean(projectCode)
  });
}

export function useReviewExport(projectCode?: string) {
  return useMutation({
    mutationFn: async (payload: ReviewExportRequest): Promise<ReviewExportResponse> => {
      if (!projectCode) {
        throw new Error("프로젝트 코드가 필요합니다.");
      }
      const { data } = await apiClient.post<ReviewExportResponse>(endpoints.reviewExport(projectCode), payload);
      return data;
    }
  });
}
