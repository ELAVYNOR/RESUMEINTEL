import axios from "axios";

export type RunMode = "jd" | "title" | "default";

export type RunEvent = {
  run_id: string;
  sequence: number;
  stage: string;
  state: "queued" | "active" | "done" | "failed" | "cancelled";
  task_id?: string;
  attempt?: number;
  revision: number;
  timestamp: number;
  message: string;
};

export type RunStatus =
  | "queued"
  | "running"
  | "canceling"
  | "canceled"
  | "optimized"
  | "partial"
  | "fallback"
  | "failed";

export type QitoTrace = {
  kind: "dispatch" | "usage" | "cache_hit" | "semantic_pass" | "semantic_fallback" | "retry" | "failure";
  provider: string; attempt?: number; status?: number | null; kind_of_failure?: string; task?: string;
  before?: number; after?: number; input?: number | null; output?: number | null;
  total?: number | null; reasoning?: number | null; model?: string | null;
  timestamp: number;
};
export type QitoMetrics = {
  retries?: number; failures?: number;
  cache_hits?: number; semantic_passes?: number; semantic_fallbacks?: number;
  dispatches: number; before: number; after: number; input: number; output: number;
  total?: number; total_reports?: number; reasoning?: number; reasoning_reports?: number;
  timings_ms?: Record<string, number>; timing_counts?: Record<string, number>;
  input_reports: number; output_reports: number; image_dispatches: number; trace: QitoTrace[];
};
export type RunView = {
  qito?: QitoMetrics;
  run_id: string;
  status: RunStatus;
  terminal: boolean;
  events: RunEvent[];
  result: any;
  error: { status: number; detail: any } | null;
};

export const startRun = async (
  mode: RunMode,
  payload: Record<string, unknown>,
  client_request_id: string
): Promise<RunView> => {
  const res = await axios.post("/generate/runs", { mode, payload, client_request_id });
  return res.data;
};

export const getRun = async (runId: string, after: number): Promise<RunView> => {
  const res = await axios.get(`/generate/runs/${runId}`, { params: { after } });
  return res.data;
};

export const cancelRun = async (runId: string): Promise<RunView> => {
  const res = await axios.delete(`/generate/runs/${runId}`);
  return res.data;
};
