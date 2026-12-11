/**
 * TanStack React Query hooks with smart lifecycle polling.
 * Polling runs ONLY while at least one run is in `pending` or `running` status
 * and automatically stops as soon as all tracked runs reach `completed` or `failed`.
 */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiClient } from "./client";
import type {
  ClaimRunRecord,
  RunExecutionOptions,
  SubmitClaimRequest,
} from "./types";

const ACTIVE_POLL_INTERVAL_MS = 1200;

export const queryKeys = {
  systemStatus: ["system", "status"] as const,
  dashboardSummary: ["dashboard", "summary"] as const,
  policies: ["policies"] as const,
  fixtures: ["fixtures", "claims"] as const,
  runsAll: ["runs"] as const,
  runsPage: (limit: number, offset: number) => ["runs", { limit, offset }] as const,
  runDetail: (runId: string) => ["runs", "detail", runId] as const,
};

function isActiveStatus(status: ClaimRunRecord["status"]): boolean {
  return status === "pending" || status === "running";
}

export function useSystemStatus() {
  return useQuery({
    queryKey: queryKeys.systemStatus,
    queryFn: () => apiClient.getSystemStatus(),
    staleTime: 30_000,
    retry: 1,
  });
}

export function useDashboardSummary(hasActiveRuns = false) {
  return useQuery({
    queryKey: queryKeys.dashboardSummary,
    queryFn: () => apiClient.getDashboardSummary(),
    refetchInterval: (query) => {
      const data = query.state.data;
      const pending = data?.status_counts?.pending ?? 0;
      const running = data?.status_counts?.running ?? 0;
      return hasActiveRuns || pending > 0 || running > 0 ? ACTIVE_POLL_INTERVAL_MS : false;
    },
    retry: 1,
  });
}

export function usePolicies() {
  return useQuery({
    queryKey: queryKeys.policies,
    queryFn: () => apiClient.getPolicies(),
    staleTime: 60_000,
    retry: 1,
  });
}

export function useFixtureClaims() {
  return useQuery({
    queryKey: queryKeys.fixtures,
    queryFn: () => apiClient.getFixtureClaims(),
    staleTime: 60_000,
    retry: 1,
  });
}

export function useRuns(params: { limit: number; offset: number }) {
  return useQuery({
    queryKey: queryKeys.runsPage(params.limit, params.offset),
    queryFn: () => apiClient.getRuns(params),
    refetchInterval: (query) => {
      const runs = query.state.data?.runs ?? [];
      return runs.some((run) => isActiveStatus(run.status)) ? ACTIVE_POLL_INTERVAL_MS : false;
    },
    retry: 1,
  });
}

export function useRunDetail(runId: string | null) {
  return useQuery({
    queryKey: runId ? queryKeys.runDetail(runId) : ["runs", "detail", "none"],
    queryFn: () => {
      if (!runId) {
        throw new Error("Missing runId");
      }
      return apiClient.getRun(runId);
    },
    enabled: Boolean(runId),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status && isActiveStatus(status) ? ACTIVE_POLL_INTERVAL_MS : false;
    },
    retry: 1,
  });
}

export function useCreateFixtureRun() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({
      claimId,
      options,
    }: {
      claimId: string;
      options?: RunExecutionOptions;
    }) => apiClient.createFixtureRun(claimId, options),
    onSuccess: (createdRun) => {
      queryClient.setQueryData(queryKeys.runDetail(createdRun.run_id), createdRun);
      void queryClient.invalidateQueries({ queryKey: queryKeys.runsAll });
      void queryClient.invalidateQueries({ queryKey: queryKeys.dashboardSummary });
    },
  });
}

export function useSubmitClaimRun() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (input: SubmitClaimRequest) => apiClient.submitClaimRun(input),
    onSuccess: (createdRun) => {
      queryClient.setQueryData(queryKeys.runDetail(createdRun.run_id), createdRun);
      void queryClient.invalidateQueries({ queryKey: queryKeys.runsAll });
      void queryClient.invalidateQueries({ queryKey: queryKeys.dashboardSummary });
    },
  });
}
