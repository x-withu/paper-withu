export interface OverviewMetrics {
  total_venues: number;
  total_collections: number;
  total_papers: number;
  downloaded_papers: number;
  top_tier_papers: number;
  starred_papers: number;
  total_disk_bytes: number;
  library_root: string;
}

export interface SubscriptionSummary {
  slug: string;
  venue: string;
  year: number;
  raw_spec: string;
  source: string;
  resolved_source: string;
  all_tracks: boolean;
  tracks: string[];
  tiers: string[];
  group_by_track: boolean;
  group_by_decision: boolean;
  status: "synced" | "syncing" | "idle" | "error";
  last_synced_at: string | null;
  last_error: string | null;
  total_papers: number;
  downloaded_papers: number;
  failed_papers: number;
  top_tier_papers: number;
  starred_papers: number;
  disk_bytes: number;
  tier_breakdown: Record<string, number>;
  folder_path: string;
}

export interface CollectionItem {
  id: string;
  name: string;
  description: string;
  color: string;
  query_text: string;
  venues: string[];
  tracks: string[];
  tiers: string[];
  starred_only: boolean;
  pinned_uids: string[];
  excluded_uids: string[];
  export_dir: string | null;
  last_exported_at: string | null;
  created_at: string;
  updated_at: string;
  matched_papers: number;
  downloaded_papers: number;
}

export interface PaperItem {
  uid: string;
  subscription_slug: string;
  paper_id: string;
  title: string;
  venue: string;
  year: number;
  source: string;
  authors: string[];
  track: string;
  decision: string;
  tier_bucket: string;
  awards: string[];
  pdf_url: string | null;
  supp_url: string | null;
  abstract: string;
  openreview_id: string | null;
  local_pdf_path: string | null;
  local_pdf_abs: string | null;
  pdf_size_bytes: number;
  download_status: "downloaded" | "pending" | "failed" | "missing_url";
  download_error: string | null;
  starred: boolean;
}

export interface FacetBucket {
  key: string;
  count: number;
}

export interface PapersResponse {
  total: number;
  downloaded_total: number;
  page: number;
  page_size: number;
  items: PaperItem[];
  facets: {
    venues: FacetBucket[];
    tiers: FacetBucket[];
    tracks: FacetBucket[];
    statuses: FacetBucket[];
  };
}

export interface TaskItem {
  id: string;
  kind: "sync" | "download";
  title: string;
  status: "queued" | "running" | "cancelling" | "completed" | "failed" | "cancelled";
  total: number;
  completed: number;
  downloaded: number;
  skipped: number;
  failed: number;
  message: string;
  subscription_slug: string | null;
  failures: Array<{ paper_id: string; title: string; reason: string }>;
  created_at: string;
  updated_at: string;
}

export interface AuthStatus {
  openreview: "active" | "expired" | "credentials_only" | "unconfigured";
  expires_at: string | null;
  hf_token: boolean;
}

export interface OverviewResponse {
  metrics: OverviewMetrics;
  subscriptions: SubscriptionSummary[];
  collections: CollectionItem[];
  tasks: TaskItem[];
  auth: AuthStatus;
  supported_venues: string[];
  sources: string[];
}

export interface AppSettings {
  concurrency: number;
  group_by_track: boolean;
  group_by_decision: boolean;
  fallback_arxiv: boolean;
  include_supp: boolean;
  theme: "system" | "light" | "dark";
  library_root: string;
}

export interface ExportResult {
  name: string;
  output_dir: string;
  manifest_path: string;
  metadata_path: string;
  bibtex_path: string;
  pdfs_dir: string;
  total_papers: number;
  copied_pdfs: number;
  missing_pdfs: number;
  agent_context: string;
}

export interface PaperFilterState {
  q: string;
  venues: string[];
  tracks: string[];
  tiers: string[];
  status: string;
  starred_only: boolean;
  collection_id: string | null;
  sort: string;
}
