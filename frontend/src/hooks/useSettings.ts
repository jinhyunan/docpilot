import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../api/client";
import { endpoints } from "../api/endpoints";
import type { SettingsPayload, SettingsResponse, TestConnectionResponse } from "../types";

export function hasMinimumSettings(settings?: SettingsResponse) {
  if (!settings) {
    return false;
  }
  return Boolean(
    settings.base_url &&
      settings.model_id &&
      settings.api_key_set
  );
}

export function useSettings() {
  return useQuery({
    queryKey: ["settings"],
    queryFn: async () => {
      const { data } = await apiClient.get<SettingsResponse>(endpoints.settings);
      return data;
    }
  });
}

export function useSaveSettings() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: SettingsPayload) => {
      const { data } = await apiClient.post<{ success: boolean }>(endpoints.settings, payload);
      return data;
    },
    onSuccess: (_data, variables) => {
      const savedAt = new Date().toISOString();

      queryClient.setQueryData<SettingsResponse | undefined>(["settings"], (prev) => {
        const base = prev ?? {
          base_url: "",
          model_id: "",
          user_email: "",
          api_key_set: false,
          default_prompt_template: "",
          last_module: "",
          last_project_code: ""
        };

        return {
          ...base,
          base_url: variables.base_url,
          model_id: variables.model_id,
          user_email: variables.user_email,
          api_key_set: Boolean(variables.api_key) || base.api_key_set,
          default_prompt_template: variables.default_prompt_template,
          updated_at: savedAt
        };
      });
      return queryClient.invalidateQueries({ queryKey: ["settings"] });
    }
  });
}

export function useTestConnection() {
  return useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<TestConnectionResponse>(
        endpoints.settingsTestConnection
      );
      return data;
    }
  });
}
