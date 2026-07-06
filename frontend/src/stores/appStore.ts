import { create } from "zustand";
import { apiClient } from "../api/client";
import { endpoints } from "../api/endpoints";
import type {
  ActiveRun,
  ActiveRunsResponse,
  AnalyzeRunRequest,
  FilePreviewResponse,
  ReviewExportRequest,
  ReviewExportResponse,
  ReviewRecordsResponse,
  ReviewSummaryResponse,
  RunStartResponse,
  RunStatusResponse,
  SetHeaderRequest,
  TranslateRunRequest,
  UploadAssetResponse,
  WriteFromReviewRequest,
  WriteRunRequest
} from "../types";

type ConnectionState = "unknown" | "ok" | "error";
type FlowModule = "translate" | "analyze" | "write" | string;
type RunStatusValue = ActiveRun["status"];

interface ReviewRecordsParams {
  projectCode: string;
  page: number;
  pageSize: number;
  status?: string;
  search?: string;
}

interface FilePreviewConfig {
  sheet_name?: string | null;
  header_row: number;
  rows: number;
}

type FilePreviewCache = Record<string, FilePreviewResponse>;
type FilePreviewConfigMap = Record<string, FilePreviewConfig>;
type ActiveRunsMap = Record<string, ActiveRun>;

interface AppStore {
  lastModule: string;
  lastProjectCode: string;
  connectionState: ConnectionState;
  activeRuns: ActiveRunsMap;
  filePreviewConfigs: FilePreviewConfigMap;
  filePreviewCache: FilePreviewCache;

  setLastModule: (value: string) => void;
  setLastProjectCode: (value: string) => void;
  setConnectionState: (value: ConnectionState) => void;

  getRun: (runId: string) => ActiveRun | undefined;
  getRunsByModule: (module: FlowModule) => ActiveRun[];
  addRun: (run: ActiveRun) => void;
  updateRunProgress: (runId: string, progress: number, status?: RunStatusValue) => void;
  updateRunStatus: (runId: string, patch: Partial<ActiveRun>) => void;
  removeRun: (runId: string) => void;
  refreshActiveRuns: () => Promise<ActiveRunsResponse>;

  setFilePreviewConfig: (assetId: string, patch: Partial<FilePreviewConfig>) => void;
  fetchFilePreview: (
    assetId: string,
    rows?: number,
    options?: {
      sheetName?: string | null;
      headerRow?: number;
    }
  ) => Promise<FilePreviewResponse>;
  setFileHeader: (payload: SetHeaderRequest) => Promise<UploadAssetResponse>;
  clearFilePreviewCache: (assetId?: string) => void;

  startAnalyze: (payload: AnalyzeRunRequest) => Promise<RunStartResponse>;
  startTranslate: (payload: TranslateRunRequest) => Promise<RunStartResponse>;
  retryTranslate: (runId: string) => Promise<RunStartResponse>;
  startWrite: (payload: WriteRunRequest) => Promise<RunStartResponse>;
  startWriteFromReview: (payload: WriteFromReviewRequest) => Promise<RunStartResponse>;
  fetchAnalyzeStatus: (runId: string) => Promise<RunStatusResponse>;
  fetchTranslateStatus: (runId: string) => Promise<RunStatusResponse>;
  fetchWriteStatus: (runId: string) => Promise<RunStatusResponse>;

  fetchReviewSummary: (projectCode: string) => Promise<ReviewSummaryResponse>;
  fetchReviewRecords: (params: ReviewRecordsParams) => Promise<ReviewRecordsResponse>;
  exportReview: (projectCode: string, payload: ReviewExportRequest) => Promise<ReviewExportResponse>;
}

function buildPreviewCacheKey(assetId: string, rows: number, sheetName?: string | null, headerRow?: number) {
  return `${assetId}|rows=${rows}|sheet=${sheetName ?? ""}|header=${headerRow ?? ""}`;
}

function buildActiveRunFromStart(
  module: "analyze" | "translate" | "write",
  payload: { runId: string; status: string; totalRows: number; projectCode: string; projectName: string }
): ActiveRun {
  return {
    run_id: payload.runId,
    module,
    project_code: payload.projectCode,
    project_name: payload.projectName,
    status: payload.status,
    progress: 0,
    total: payload.totalRows,
    processed: 0,
    started_at: new Date().toISOString()
  };
}

export const useAppStore = create<AppStore>((set, get) => ({
  lastModule: "translate",
  lastProjectCode: "",
  connectionState: "unknown",
  activeRuns: {},
  filePreviewConfigs: {},
  filePreviewCache: {},

  setLastModule: (value) => set({ lastModule: value }),
  setLastProjectCode: (value) => set({ lastProjectCode: value }),
  setConnectionState: (value) => set({ connectionState: value }),

  getRun: (runId) => get().activeRuns[runId],

  getRunsByModule: (module) => {
    return Object.values(get().activeRuns).filter((run) => run.module === module);
  },

  addRun: (run) => {
    set((state) => ({
      activeRuns: {
        ...state.activeRuns,
        [run.run_id]: run
      }
    }));
  },

  updateRunProgress: (runId, progress, status) => {
    set((state) => {
      const run = state.activeRuns[runId];
      if (!run) {
        return state;
      }
      return {
        activeRuns: {
          ...state.activeRuns,
          [runId]: {
            ...run,
            progress,
            status: status ?? run.status
          }
        }
      };
    });
  },

  updateRunStatus: (runId, patch) => {
    set((state) => {
      const run = state.activeRuns[runId];
      if (!run) {
        return state;
      }
      return {
        activeRuns: {
          ...state.activeRuns,
          [runId]: {
            ...run,
            ...patch
          }
        }
      };
    });
  },

  removeRun: (runId) => {
    set((state) => {
      if (!state.activeRuns[runId]) {
        return state;
      }
      const activeRuns = { ...state.activeRuns };
      delete activeRuns[runId];
      return { activeRuns };
    });
  },

  refreshActiveRuns: async () => {
    const { data } = await apiClient.get<ActiveRunsResponse>(endpoints.runsActive);
    const nextRuns = data.runs.reduce<ActiveRunsMap>((accumulator, run) => {
      accumulator[run.run_id] = run;
      return accumulator;
    }, {});

    // Only replace the activeRuns map when the set of runs actually changed.
    // Writing a brand-new object every poll cycle would make every selector
    // that subscribes to `state.activeRuns` see a new reference and re-run,
    // which (combined with a useEffect that depends on derived arrays) used
    // to drive an infinite refresh loop.
    set((state) => {
      const prev = state.activeRuns;
      const prevKeys = Object.keys(prev);
      const nextKeys = Object.keys(nextRuns);
      if (prevKeys.length === nextKeys.length) {
        let identical = true;
        for (const key of nextKeys) {
          const a = prev[key];
          const b = nextRuns[key];
          if (
            !a ||
            a.status !== b.status ||
            a.progress !== b.progress ||
            a.processed !== b.processed ||
            a.total !== b.total ||
            a.started_at !== b.started_at ||
            a.project_code !== b.project_code ||
            a.module !== b.module
          ) {
            identical = false;
            break;
          }
        }
        if (identical) {
          return state;
        }
      }
      return { activeRuns: nextRuns };
    });
    return data;
  },

  setFilePreviewConfig: (assetId, patch) => {
    set((state) => {
      const previous = state.filePreviewConfigs[assetId] ?? {
        header_row: 1,
        rows: 20
      };
      return {
        filePreviewConfigs: {
          ...state.filePreviewConfigs,
          [assetId]: {
            ...previous,
            ...patch
          }
        }
      };
    });
  },

  fetchFilePreview: async (assetId, rows = 20, options = {}) => {
    const key = buildPreviewCacheKey(assetId, rows, options.sheetName, options.headerRow);
    const cached = get().filePreviewCache[key];
    if (cached) {
      return cached;
    }

    const response = await apiClient.get<FilePreviewResponse>(endpoints.filesPreview(assetId), {
      params: {
        rows,
        sheet_name: options.sheetName,
        header_row: options.headerRow
      }
    });
    const data = response.data;

    set((state) => ({
      filePreviewCache: {
        ...state.filePreviewCache,
        [key]: data
      },
      filePreviewConfigs: {
        ...state.filePreviewConfigs,
        [assetId]: {
          ...state.filePreviewConfigs[assetId],
          sheet_name: options.sheetName ?? state.filePreviewConfigs[assetId]?.sheet_name,
          header_row: options.headerRow ?? state.filePreviewConfigs[assetId]?.header_row ?? 1,
          rows
        }
      }
    }));

    return data;
  },

  setFileHeader: async (payload) => {
    const response = await apiClient.post<UploadAssetResponse>(endpoints.filesSetHeader, payload);
    const data = response.data;

    set((state) => {
      const filePreviewConfigs = {
        ...state.filePreviewConfigs,
        [data.asset_id]: {
          sheet_name: data.active_sheet ?? payload.sheet_name,
          header_row: data.default_header_row ?? payload.header_row,
          rows: state.filePreviewConfigs[data.asset_id]?.rows ?? 20
        }
      };

      return {
        filePreviewConfigs,
        filePreviewCache: {}
      };
    });

    return data;
  },

  clearFilePreviewCache: (assetId) => {
    if (!assetId) {
      set({ filePreviewCache: {} });
      return;
    }

    set((state) => {
      const filePreviewCache = { ...state.filePreviewCache };
      Object.keys(filePreviewCache).forEach((cacheKey) => {
        if (cacheKey.startsWith(`${assetId}|`)) {
          delete filePreviewCache[cacheKey];
        }
      });
      return { filePreviewCache };
    });
  },

  startAnalyze: async (payload) => {
    const response = await apiClient.post<RunStartResponse>(endpoints.analyzeRun, payload);
    const data = response.data;

    if (data.status === "running") {
      get().addRun(
        buildActiveRunFromStart("analyze", {
          runId: data.run_id,
          status: data.status,
          totalRows: data.total_rows,
          projectCode: payload.project_code,
          projectName: payload.project_name
        })
      );
    }

    return data;
  },

  startTranslate: async (payload) => {
    const response = await apiClient.post<RunStartResponse>(endpoints.translateRun, payload);
    const data = response.data;

    if (data.status === "running") {
      get().addRun(
        buildActiveRunFromStart("translate", {
          runId: data.run_id,
          status: data.status,
          totalRows: data.total_rows,
          projectCode: payload.project_code ?? "",
          projectName: ""
        })
      );
    }

    return data;
  },

  retryTranslate: async (runId) => {
    const response = await apiClient.post<RunStartResponse>(endpoints.translateRetry(runId));
    const data = response.data;
    const run = get().getRun(runId);
    if (run && data.status === "running") {
      get().updateRunStatus(runId, {
        status: data.status,
        progress: run.progress,
        total: data.total_rows,
        processed: run.processed
      });
    }
    return data;
  },

  startWrite: async (payload) => {
    const response = await apiClient.post<RunStartResponse>(endpoints.writeRun, payload);
    const data = response.data;
    if (data.status === "running") {
      get().addRun(
        buildActiveRunFromStart("write", {
          runId: data.run_id,
          status: data.status,
          totalRows: data.total_rows,
          projectCode: payload.project_code,
          projectName: payload.project_name
        })
      );
    }
    return data;
  },

  startWriteFromReview: async (payload) => {
    const response = await apiClient.post<RunStartResponse>(endpoints.writeFromReview, payload);
    const data = response.data;

    if (data.status === "running") {
      get().addRun(
        buildActiveRunFromStart("write", {
          runId: data.run_id,
          status: data.status,
          totalRows: data.total_rows,
          projectCode: payload.project_code,
          projectName: ""
        })
      );
    }

    return data;
  },

  fetchAnalyzeStatus: async (runId) => {
    const { data } = await apiClient.get<RunStatusResponse>(endpoints.analyzeStatus(runId));
    return data;
  },

  fetchTranslateStatus: async (runId) => {
    const { data } = await apiClient.get<RunStatusResponse>(endpoints.translateStatus(runId));
    return data;
  },

  fetchWriteStatus: async (runId) => {
    const { data } = await apiClient.get<RunStatusResponse>(endpoints.writeStatus(runId));
    return data;
  },

  fetchReviewSummary: async (projectCode) => {
    const { data } = await apiClient.get<ReviewSummaryResponse>(endpoints.reviewSummary(projectCode));
    return data;
  },

  fetchReviewRecords: async (params) => {
    const { data } = await apiClient.get<ReviewRecordsResponse>(endpoints.reviewRecords(params.projectCode), {
      params: {
        page: params.page,
        page_size: params.pageSize,
        status: params.status && params.status !== "all" ? params.status : undefined,
        search: params.search || undefined
      }
    });
    return data;
  },

  exportReview: async (projectCode, payload) => {
    const { data } = await apiClient.post<ReviewExportResponse>(
      endpoints.reviewExport(projectCode),
      payload
    );
    return data;
  }
}));
