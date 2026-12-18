import React, { useEffect, useRef, useState } from "react";
import {
  BookmarkPlus,
  Check,
  ChevronLeft,
  ChevronRight,
  Download,
  ExternalLink,
  FolderOpen,
  PackageCheck,
  Search,
  Star,
  X,
} from "lucide-react";
import type {
  CollectionItem,
  PaperFilterState,
  PapersResponse,
  SubscriptionSummary,
} from "../types";
import { formatBytes, TIER_LABELS, tierBadgeClass } from "../lib/format";

interface ExplorerViewProps {
  filters: PaperFilterState;
  onChangeFilters: (next: PaperFilterState) => void;
  subscriptions: SubscriptionSummary[];
  collections: CollectionItem[];
  data: PapersResponse | null;
  loading: boolean;
  page: number;
  onChangePage: (page: number) => void;
  selectedUids: Set<string>;
  onToggleSelect: (uid: string) => void;
  onSelectPage: (uids: string[], checked: boolean) => void;
  onClearSelection: () => void;
  onStarPapers: (uids: string[], starred: boolean) => void;
  onDownloadSelected: () => void;
  onDownloadAllFiltered: () => void;
  onDownloadSingle: (uid: string, title: string) => void;
  onExportFiltered: () => void;
  onSaveAsCollection: () => void;
  onOpenFolder: (path: string) => void;
  searchFocusToken: number;
}

export const ExplorerView: React.FC<ExplorerViewProps> = ({
  filters,
  onChangeFilters,
  subscriptions,
  collections,
  data,
  loading,
  page,
  onChangePage,
  selectedUids,
  onToggleSelect,
  onSelectPage,
  onClearSelection,
  onStarPapers,
  onDownloadSelected,
  onDownloadAllFiltered,
  onDownloadSingle,
  onExportFiltered,
  onSaveAsCollection,
  onOpenFolder,
  searchFocusToken,
}) => {
  const [expandedUid, setExpandedUid] = useState<string | null>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (searchFocusToken > 0) {
      searchInputRef.current?.focus();
    }
  }, [searchFocusToken]);

  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const pageSize = data?.page_size ?? 50;
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const allOnPageSelected = items.length > 0 && items.every((p) => selectedUids.has(p.uid));

  const activeTierKey =
    filters.tiers.length === 0
      ? ""
      : filters.tiers.length === 4 &&
          ["oral", "spotlight", "highlight", "award"].every((t) => filters.tiers.includes(t))
        ? "top"
        : filters.tiers[0];

  const activeCollection = filters.collection_id
    ? collections.find((c) => c.id === filters.collection_id) ?? null
    : null;

  const setTier = (key: string) => {
    const nextTiers =
      key === "" ? [] : key === "top" ? ["oral", "spotlight", "highlight", "award"] : [key];
    onChangeFilters({ ...filters, tiers: nextTiers });
  };

  return (
    <div className="space-y-5">
      {/* Unified, calm single-bar search & filter controls */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-[#8C877E]" />
          <input
            ref={searchInputRef}
            type="text"
            value={filters.q}
            onChange={(e) => onChangeFilters({ ...filters, q: e.target.value })}
            placeholder="搜索论文标题、摘要或作者..."
            className="h-11 w-full rounded-xl border border-[#E6E2D8] bg-white pr-9 pl-10 text-[15px] text-[#1F1E1C] outline-none transition placeholder:text-[#9C978E] focus:border-[#D97757] dark:border-[#36332F] dark:bg-[#232220] dark:text-[#F2EFE9]"
          />
          {filters.q && (
            <button
              type="button"
              onClick={() => onChangeFilters({ ...filters, q: "" })}
              className="absolute top-1/2 right-3 -translate-y-1/2 rounded p-1 text-[#8C877E] hover:text-[#1F1E1C] dark:hover:text-[#F2EFE9]"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={filters.venues[0] ?? ""}
            onChange={(e) =>
              onChangeFilters({
                ...filters,
                venues: e.target.value ? [e.target.value] : [],
                tracks: [],
              })
            }
            className="h-11 rounded-xl border border-[#E6E2D8] bg-white px-3.5 text-[14px] text-[#3D3B37] outline-none focus:border-[#D97757] dark:border-[#36332F] dark:bg-[#232220] dark:text-[#DDD8CE]"
          >
            <option value="">全部会议</option>
            {subscriptions.map((s) => (
              <option key={s.slug} value={s.slug}>
                {s.venue.toUpperCase()} {s.year}
              </option>
            ))}
          </select>

          <select
            value={activeTierKey}
            onChange={(e) => setTier(e.target.value)}
            className="h-11 rounded-xl border border-[#E6E2D8] bg-white px-3.5 text-[14px] text-[#3D3B37] outline-none focus:border-[#D97757] dark:border-[#36332F] dark:bg-[#232220] dark:text-[#DDD8CE]"
          >
            <option value="">全部等级</option>
            <option value="top">Top 等级</option>
            <option value="award">Award</option>
            <option value="oral">Oral</option>
            <option value="spotlight">Spotlight</option>
            <option value="highlight">Highlight</option>
            <option value="findings">Findings</option>
            <option value="poster">Poster</option>
          </select>

          <select
            value={filters.status}
            onChange={(e) => onChangeFilters({ ...filters, status: e.target.value })}
            className="h-11 rounded-xl border border-[#E6E2D8] bg-white px-3.5 text-[14px] text-[#3D3B37] outline-none focus:border-[#D97757] dark:border-[#36332F] dark:bg-[#232220] dark:text-[#DDD8CE]"
          >
            <option value="all">全部状态</option>
            <option value="downloaded">已下载</option>
            <option value="pending">未下载</option>
            <option value="failed">失败</option>
          </select>

          <button
            type="button"
            onClick={() => onChangeFilters({ ...filters, starred_only: !filters.starred_only })}
            className={`inline-flex h-11 items-center gap-1.5 rounded-xl border px-3.5 text-[14px] font-medium transition ${
              filters.starred_only
                ? "border-[#D4915A]/50 bg-[#F4EAE0] text-[#83542C] dark:border-[#D4915A]/40 dark:bg-[#372C21] dark:text-[#DDB38A]"
                : "border-[#E6E2D8] bg-white text-[#5C5850] hover:bg-[#F3F1EA] dark:border-[#36332F] dark:bg-[#232220] dark:text-[#B5B0A6]"
            }`}
          >
            <Star className={`h-4 w-4 ${filters.starred_only ? "fill-current" : ""}`} />
            星标
          </button>
        </div>
      </div>

      {/* Active topic pill if viewing a saved collection */}
      {activeCollection && (
        <div className="flex items-center gap-2 text-[14px] text-[#6B675E] dark:text-[#9F9A90]">
          <span>当前专题：</span>
          <span className="inline-flex items-center gap-2 rounded-lg bg-[#F4E3DC] px-3 py-1 font-medium text-[#94472B] dark:bg-[#3A2720] dark:text-[#E5A48B]">
            {activeCollection.name}
            <button
              type="button"
              onClick={() => onChangeFilters({ ...filters, collection_id: null })}
              className="hover:opacity-70"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </span>
        </div>
      )}

      {/* Main Results Table Card */}
      <section className="overflow-hidden rounded-2xl border border-[#E6E2D8] bg-white dark:border-[#34322F] dark:bg-[#232220]">
        {/* Simple action bar */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#ECE8DF] bg-[#FAF9F5]/80 px-6 py-3.5 dark:border-[#32302D] dark:bg-[#1E1D1B]">
          <div className="flex items-center gap-3 text-[14px] text-[#5C5850] dark:text-[#ABA69C]">
            <label className="inline-flex cursor-pointer items-center gap-2.5">
              <input
                type="checkbox"
                checked={allOnPageSelected}
                onChange={(e) =>
                  onSelectPage(
                    items.map((i) => i.uid),
                    e.target.checked,
                  )
                }
                className="h-4 w-4 rounded border-[#CFCAC0] accent-[#D97757]"
              />
              <span className="tabular-nums">
                命中 <strong className="font-semibold text-[#1F1E1C] dark:text-[#F2EFE9]">{total.toLocaleString()}</strong> 篇
              </span>
            </label>

            {selectedUids.size > 0 && (
              <span className="inline-flex items-center gap-1.5 rounded-md bg-[#F4E3DC] px-2.5 py-0.5 text-[14px] font-medium text-[#94472B] dark:bg-[#3A2720] dark:text-[#E5A48B]">
                已选 {selectedUids.size} 篇
                <button type="button" onClick={onClearSelection} className="hover:opacity-70">
                  <X className="h-3.5 w-3.5" />
                </button>
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={onSaveAsCollection}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[#E6E2D8] bg-white px-3.5 text-[14px] font-medium text-[#3D3B37] transition hover:bg-[#F3F1EA] dark:border-[#3A3733] dark:bg-[#2A2825] dark:text-[#DDD8CE]"
            >
              <BookmarkPlus className="h-4 w-4 text-[#D97757]" />
              存为专题
            </button>

            <button
              type="button"
              disabled={total === 0}
              onClick={selectedUids.size > 0 ? onDownloadSelected : onDownloadAllFiltered}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[#E6E2D8] bg-white px-3.5 text-[14px] font-medium text-[#3D3B37] transition hover:bg-[#F3F1EA] disabled:opacity-40 dark:border-[#3A3733] dark:bg-[#2A2825] dark:text-[#DDD8CE]"
            >
              <Download className="h-4 w-4" />
              {selectedUids.size > 0 ? `下载已选 (${selectedUids.size})` : "下载全部"}
            </button>

            <button
              type="button"
              disabled={total === 0}
              onClick={onExportFiltered}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#D97757] px-4 text-[14px] font-medium text-white transition hover:bg-[#C96747] disabled:opacity-40"
            >
              <PackageCheck className="h-4 w-4" />
              导出给 Agent
            </button>
          </div>
        </div>

        {/* Clean, airy paper rows */}
        <div className="divide-y divide-[#EFECE4] dark:divide-[#2F2D2A]">
          {loading && items.length === 0 ? (
            <div className="py-16 text-center text-[15px] text-[#6B675E]">正在检索...</div>
          ) : items.length === 0 ? (
            <div className="py-16 text-center text-[15px] text-[#6B675E]">
              当前条件下没有匹配的论文。
            </div>
          ) : (
            items.map((paper) => {
              const checked = selectedUids.has(paper.uid);
              const expanded = expandedUid === paper.uid;
              return (
                <div
                  key={paper.uid}
                  className={`px-6 py-4 transition ${
                    checked
                      ? "bg-[#F4E3DC]/25 dark:bg-[#3A2720]/25"
                      : "hover:bg-[#FAF9F5] dark:hover:bg-[#2A2825]"
                  }`}
                >
                  <div className="flex items-start gap-3.5">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => onToggleSelect(paper.uid)}
                      className="mt-1.5 h-4 w-4 shrink-0 rounded border-[#CFCAC0] accent-[#D97757]"
                    />

                    <button
                      type="button"
                      onClick={() => onStarPapers([paper.uid], !paper.starred)}
                      className="mt-1 shrink-0 text-[#B5AFA6] transition hover:text-[#D4915A]"
                    >
                      <Star
                        className={`h-4 w-4 ${paper.starred ? "fill-[#D4915A] text-[#D4915A]" : ""}`}
                      />
                    </button>

                    <div className="min-w-0 flex-1">
                      <button
                        type="button"
                        onClick={() => setExpandedUid(expanded ? null : paper.uid)}
                        className="text-left text-[15px] font-medium leading-snug text-[#1F1E1C] transition hover:text-[#B85838] dark:text-[#F2EFE9] dark:hover:text-[#E5A48B]"
                      >
                        {paper.title}
                      </button>

                      <div className="mt-1 truncate text-[14px] text-[#78746B] dark:text-[#9F9A90]">
                        {paper.authors.slice(0, 5).join(", ")}
                        {paper.authors.length > 5 ? ` 等 ${paper.authors.length} 位作者` : ""}
                      </div>

                      {expanded && (
                        <div className="mt-3 rounded-xl border border-[#ECE8DF] bg-[#FAF9F5] p-4 dark:border-[#34322F] dark:bg-[#1B1A18]">
                          <p className="text-[14px] leading-relaxed text-[#4A4741] dark:text-[#CFCAC0]">
                            {paper.abstract || "该来源未提供摘要。"}
                          </p>
                          <div className="mt-3 flex flex-wrap items-center gap-4 text-[14px] text-[#78746B] dark:text-[#9F9A90]">
                            <span>Track：{paper.track}</span>
                            {paper.pdf_url && (
                              <a
                                href={paper.pdf_url}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex items-center gap-1 text-[#C96747] hover:underline dark:text-[#E5A48B]"
                              >
                                查看原文链接
                                <ExternalLink className="h-3.5 w-3.5" />
                              </a>
                            )}
                          </div>
                        </div>
                      )}
                    </div>

                    <div className="flex shrink-0 items-center gap-2.5 whitespace-nowrap">
                      <span className="hidden text-[14px] text-[#6B675E] sm:inline dark:text-[#A39F97]">
                        {paper.venue.toUpperCase()} {paper.year}
                      </span>

                      <span
                        className={`inline-flex rounded-md px-2.5 py-0.5 text-[14px] font-medium ${tierBadgeClass(paper.tier_bucket)}`}
                      >
                        {TIER_LABELS[paper.tier_bucket] ?? paper.tier_bucket}
                      </span>

                      {paper.download_status === "downloaded" ? (
                        <div className="inline-flex items-center gap-1.5">
                          <span className="inline-flex items-center gap-1 rounded-md bg-[#E9EFE7] px-2.5 py-0.5 text-[14px] font-medium text-[#4E5E49] tabular-nums dark:bg-[#282F27] dark:text-[#B2C0AC]">
                            <Check className="h-3.5 w-3.5" />
                            {formatBytes(paper.pdf_size_bytes)}
                          </span>
                          {paper.local_pdf_abs && (
                            <button
                              type="button"
                              title="打开所在目录"
                              onClick={() => onOpenFolder(paper.local_pdf_abs!)}
                              className="rounded-lg p-1.5 text-[#78746B] hover:bg-[#EFECE4] hover:text-[#1F1E1C] dark:text-[#9F9A90] dark:hover:bg-[#34322F]"
                            >
                              <FolderOpen className="h-4 w-4" />
                            </button>
                          )}
                        </div>
                      ) : (
                        <button
                          type="button"
                          onClick={() => onDownloadSingle(paper.uid, paper.title)}
                          className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[#E6E2D8] px-3 text-[14px] font-medium text-[#4A4741] hover:border-[#D97757] hover:text-[#C96747] dark:border-[#3A3733] dark:text-[#CFCAC0]"
                        >
                          <Download className="h-3.5 w-3.5" />
                          下载
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              );
            })
          )}
        </div>

        {/* Clean pagination footer */}
        <div className="flex items-center justify-between border-t border-[#ECE8DF] px-6 py-3.5 text-[14px] text-[#6B675E] dark:border-[#32302D] dark:text-[#9F9A90]">
          <span className="tabular-nums">
            第 {page} / {totalPages} 页
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => onChangePage(page - 1)}
              className="inline-flex h-9 items-center gap-1 rounded-lg border border-[#E6E2D8] px-3 text-[14px] disabled:opacity-40 dark:border-[#36332F]"
            >
              <ChevronLeft className="h-4 w-4" />
              上一页
            </button>
            <button
              type="button"
              disabled={page >= totalPages}
              onClick={() => onChangePage(page + 1)}
              className="inline-flex h-9 items-center gap-1 rounded-lg border border-[#E6E2D8] px-3 text-[14px] disabled:opacity-40 dark:border-[#36332F]"
            >
              下一页
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>
        </div>
      </section>
    </div>
  );
};
