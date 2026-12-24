import type { DisplayWindow } from "./viewer";

export type Phase = "venous" | "arterial" | "noncontrast" | "unknown";
export type RunStatus = "waiting" | "processing" | "complete" | "error";

export interface Run {
  id: string;
  study_id: string;
  phase: Phase;
  requested_adapter_phase: Exclude<Phase, "unknown"> | null;
  status: RunStatus;
  created_at: string;
  completed_at: string | null;
  mode: string | null;
  error: string | null;
  has_result: boolean;
  has_areas: boolean | null;
}

export interface Study {
  id: string;
  filename: string;
  created_at: string;
  size_bytes: number;
  width: number;
  height: number;
  slices: number;
  window_low: number;
  window_high: number;
  latest_run: Run | null;
  runs?: Run[];
}

export type StudySummary = Pick<Study, "id" | "created_at" | "latest_run">;

export type DemoLayer = "ct" | "pancreas" | "lesion" | "probability";
export interface DemoCase {
  id: string;
  phase: Phase;
  width: number;
  height: number;
  slices: number;
  initial_slice: number;
  scenario: string;
  model: string;
  mode: string;
  lesion_volume_mm3: number;
  lesion_voxels: number;
  max_probability: number;
}

const base = import.meta.env.VITE_API_BASE_URL || "";

export class ApiError extends Error {
  constructor(public readonly code: string, message: string, public readonly status: number) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${base}${path}`, init);
  } catch {
    throw new ApiError("NETWORK_ERROR", "Нет связи с локальным сервером. Проверьте, что приложение запущено, и повторите действие.", 0);
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new ApiError(data?.code || "REQUEST_FAILED", data?.detail || "Не удалось выполнить запрос. Повторите действие.", response.status);
  }
  return data as T;
}

export const api = {
  demoCases: () => request<DemoCase[]>("/api/demo/cases"),
  studies: () => request<StudySummary[]>("/api/studies"),
  study: (id: string) => request<Study>(`/api/studies/${encodeURIComponent(id)}`),
  upload: (files: File[]) => {
    const form = new FormData();
    for (const file of files) form.append("files", file);
    return request<Study>("/api/studies", { method: "POST", body: form });
  },
  startRun: (id: string, phase: Phase) => request<Run>(`/api/studies/${encodeURIComponent(id)}/runs`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ phase }),
  }),
  importResult: (runId: string, high: File, review: File, mode: string) => {
    const form = new FormData();
    form.append("high_mask", high);
    form.append("review_mask", review);
    form.append("mode", mode);
    return request<Run>(`/api/runs/${encodeURIComponent(runId)}/result`, { method: "POST", body: form });
  },
};

function withDisplayWindow(url: string, window?: DisplayWindow): string {
  if (!window) return url;
  const query = new URLSearchParams({ window_level: String(window.level), window_width: String(window.width) });
  return `${url}${url.includes('?') ? '&' : '?'}${query}`;
}
export const sliceUrl = (studyId: string, index: number, window?: DisplayWindow) => withDisplayWindow(`${base}/api/studies/${encodeURIComponent(studyId)}/slices/${index}`, window);
export const maskUrl = (runId: string, layer: "high" | "review", index: number) => `${base}/api/runs/${encodeURIComponent(runId)}/masks/${layer}/${index}`;
export const maskFileUrl = (runId: string, layer: "high" | "review") => `${base}/api/runs/${encodeURIComponent(runId)}/files/${layer}`;
export const demoSliceUrl = (id: string, index: number, layer: DemoLayer, window?: DisplayWindow) => withDisplayWindow(`${base}/api/demo/cases/${encodeURIComponent(id)}/slices/${index}?layer=${layer}`, window);
export const demoFileUrl = (id: string, layer: DemoLayer) => `${base}/api/demo/cases/${encodeURIComponent(id)}/files/${layer}`;
export const demoSurfaceUrl = (id: string, layer: "pancreas" | "lesion") => `${base}/api/demo/cases/${encodeURIComponent(id)}/surfaces/${layer}`;
export const studyVolumeUrl = (id: string) => `${base}/api/studies/${encodeURIComponent(id)}/file`;
export const resultSurfaceUrl = (id: string, layer: "high" | "review") => `${base}/api/runs/${encodeURIComponent(id)}/surfaces/${layer}`;
