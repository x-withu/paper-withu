import type {
  AppSettings,
  AuthStatus,
  CollectionItem,
  ExportResult,
  OverviewResponse,
  PaperFilterState,
  PapersResponse,
  TaskItem,
} from "../types";

declare global {
  interface Window {
    __PAPER_WITHU_API__?: string;
  }
}

export function getApiBase(): string {
  if (typeof window !== "undefined" && window.__PAPER_WITHU_API__) {
    return window.__PAPER_WITHU_API__.replace(/\/+$/, "");
  }
  return "";
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${getApiBase()}${path}`, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = (await response.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      // Keep status text fallback when response body is not JSON.
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export const api = {
  getOverview: () => request<OverviewResponse>("/api/overview"),

  rescanLocal: () =>
    request<{ scanned: { venues: number; papers: number; pdfs: number }; overview: OverviewResponse }>(
      "/api/rescan",
      { method: "POST" },
    ),

  createSubscription: (payload: {
    spec: string;
    source: string;
    all_tracks: boolean;
    tracks: string[];
    tiers: string[];
    group_by_track: boolean;
    group_by_decision: boolean;
    sync_immediately: boolean;
  }) =>
    request<{ subscription: string; task: TaskItem | null }>("/api/subscriptions", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  syncSubscription: (slug: string) =>
    request<TaskItem>(`/api/subscriptions/${encodeURIComponent(slug)}/sync`, {
      method: "POST",
    }),

  downloadSubscription: (slug: string, onlyMissing = true) =>
    request<TaskItem | { message: string; total: number }>(
      `/api/subscriptions/${encodeURIComponent(slug)}/download?only_missing=${onlyMissing}`,
      { method: "POST" },
    ),

  deleteSubscription: (slug: string, deleteFiles = false) =>
    request<{ deleted: string }>(
      `/api/subscriptions/${encodeURIComponent(slug)}?delete_files=${deleteFiles}`,
      { method: "DELETE" },
    ),

  queryPapers: (filters: PaperFilterState, page = 1, pageSize = 50) => {
    const params = new URLSearchParams();
    if (filters.q.trim()) params.set("q", filters.q.trim());
    for (const v of filters.venues) params.append("venue", v);
    for (const t of filters.tracks) params.append("track", t);
    for (const r of filters.tiers) params.append("tier", r);
    if (filters.status && filters.status !== "all") params.set("status", filters.status);
    if (filters.starred_only) params.set("starred", "true");
    if (filters.collection_id) params.set("collection_id", filters.collection_id);
    params.set("sort", filters.sort || "tier");
    params.set("page", String(page));
    params.set("page_size", String(pageSize));
    return request<PapersResponse>(`/api/papers?${params.toString()}`);
  },

  starPapers: (uids: string[], starred: boolean) =>
    request<{ updated: number }>("/api/papers/star", {
      method: "POST",
      body: JSON.stringify({ uids, starred }),
    }),

  downloadPapers: (payload: {
    uids?: string[];
    filters?: Omit<PaperFilterState, "sort">;
    title: string;
  }) =>
    request<TaskItem>("/api/papers/download", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  createCollection: (payload: {
    name: string;
    description: string;
    color: string;
    query_text: string;
    venues: string[];
    tracks: string[];
    tiers: string[];
    starred_only: boolean;
  }) =>
    request<CollectionItem>("/api/collections", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateCollection: (
    id: string,
    payload: {
      name: string;
      description: string;
      color: string;
      query_text: string;
      venues: string[];
      tracks: string[];
      tiers: string[];
      starred_only: boolean;
    },
  ) =>
    request<CollectionItem>(`/api/collections/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  deleteCollection: (id: string) =>
    request<{ deleted: string }>(`/api/collections/${encodeURIComponent(id)}`, {
      method: "DELETE",
    }),

  exportCorpus: (payload: {
    name: string;
    uids?: string[];
    filters?: Omit<PaperFilterState, "sort">;
    group_by: string;
    collection_id?: string | null;
  }) =>
    request<ExportResult>("/api/export", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  cancelTask: (taskId: string) =>
    request<{ cancelled: string }>(`/api/tasks/${encodeURIComponent(taskId)}/cancel`, {
      method: "POST",
    }),

  getSettings: () => request<{ settings: AppSettings; auth: AuthStatus }>("/api/settings"),

  updateSettings: (payload: Partial<AppSettings>) =>
    request<{ settings: AppSettings }>("/api/settings", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  updateCredentials: (payload: {
    openreview_token?: string;
    openreview_username?: string;
    openreview_password?: string;
    hf_token?: string;
  }) =>
    request<{ updated: string[]; auth: AuthStatus }>("/api/auth/credentials", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  openFolder: (path: string) =>
    request<{ opened: string }>("/api/system/open-folder", {
      method: "POST",
      body: JSON.stringify({ path }),
    }),
};
