import React from "react";
import { FolderOpen, PackageCheck, Plus, RefreshCw, Trash2 } from "lucide-react";
import type { OverviewMetrics, SubscriptionSummary } from "../types";
import { formatBytes, formatVenueLabel, TIER_LABELS, tierBadgeClass } from "../lib/format";

interface HubViewProps {
  metrics: OverviewMetrics;
  subscriptions: SubscriptionSummary[];
  rescanning: boolean;
  onRescan: () => void;
  onOpenAddVenue: () => void;
  onSyncVenue: (slug: string) => void;
  onDeleteVenue: (slug: string) => void;
  onBrowseVenue: (slug: string) => void;
  onExportVenue: (sub: SubscriptionSummary) => void;
  onOpenFolder: (path: string) => void;
}

export const HubView: React.FC<HubViewProps> = ({
  metrics,
  subscriptions,
  rescanning,
  onRescan,
  onOpenAddVenue,
  onSyncVenue,
  onDeleteVenue,
  onBrowseVenue,
  onExportVenue,
  onOpenFolder,
}) => (
  <div className="space-y-6">
    {/* Calm page header with single summary line and two clear actions */}
    <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h1 className="font-editorial text-[26px] font-medium tracking-tight text-[#1F1E1C] dark:text-[#F2EFE9]">
          会议
        </h1>
        <p className="mt-1 text-[15px] text-[#6B675E] tabular-nums dark:text-[#9F9A90]">
          已订阅 {metrics.total_venues} 个会议 · 共 {metrics.total_papers.toLocaleString()} 篇论文 · 本地已存{" "}
          {metrics.downloaded_papers.toLocaleString()} 份（{formatBytes(metrics.total_disk_bytes)}）
        </p>
      </div>

      <div className="flex items-center gap-2.5">
        <button
          type="button"
          onClick={onRescan}
          disabled={rescanning}
          className="inline-flex h-10 items-center gap-2 rounded-lg border border-[#E6E2D8] bg-white px-4 text-[14px] font-medium text-[#3D3B37] transition hover:bg-[#F3F1EA] disabled:opacity-50 dark:border-[#36332F] dark:bg-[#232220] dark:text-[#DDD8CE] dark:hover:bg-[#2C2A27]"
        >
          <RefreshCw className={`h-4 w-4 ${rescanning ? "animate-spin" : ""}`} />
          扫描本地
        </button>

        <button
          type="button"
          onClick={onOpenAddVenue}
          className="inline-flex h-10 items-center gap-1.5 rounded-lg bg-[#D97757] px-4 text-[14px] font-medium text-white transition hover:bg-[#C96747]"
        >
          <Plus className="h-4 w-4" />
          订阅会议
        </button>
      </div>
    </div>

    {/* Clean Beszel-proportioned venue list */}
    <section className="overflow-hidden rounded-2xl border border-[#E6E2D8] bg-white dark:border-[#34322F] dark:bg-[#232220]">
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left">
          <thead>
            <tr className="border-b border-[#ECE8DF] bg-[#FAF9F5]/80 text-[14px] font-medium text-[#6B675E] dark:border-[#32302D] dark:bg-[#1E1D1B] dark:text-[#9F9A90]">
              <th className="py-3.5 pr-4 pl-6">会议</th>
              <th className="px-4 py-3.5">本地 PDF</th>
              <th className="px-4 py-3.5">等级分布</th>
              <th className="px-4 py-3.5 text-right">占用</th>
              <th className="py-3.5 pr-6 pl-4 text-right">操作</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#EFECE4] dark:divide-[#2F2D2A]">
            {subscriptions.length === 0 ? (
              <tr>
                <td colSpan={5} className="py-16 text-center text-[15px] text-[#6B675E] dark:text-[#9F9A90]">
                  还没有订阅会议，点击右上角「订阅会议」或「扫描本地」开始收集。
                </td>
              </tr>
            ) : (
              subscriptions.map((sub) => {
                const pct =
                  sub.total_papers > 0
                    ? Math.round((sub.downloaded_papers / sub.total_papers) * 100)
                    : 0;
                const dotColor =
                  sub.status === "syncing"
                    ? "bg-[#D4915A] animate-pulse"
                    : sub.status === "error"
                      ? "bg-[#C26552]"
                      : sub.total_papers > 0
                        ? "bg-[#6E977B]"
                        : "bg-[#B5AFA6]";
                const topTiers = Object.entries(sub.tier_breakdown)
                  .sort((a, b) => b[1] - a[1])
                  .slice(0, 2);

                return (
                  <tr
                    key={sub.slug}
                    onClick={() => onBrowseVenue(sub.slug)}
                    className="group cursor-pointer transition hover:bg-[#FAF9F5] dark:hover:bg-[#2A2825]"
                  >
                    <td className="py-4 pr-4 pl-6">
                      <div className="flex items-center gap-3">
                        <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${dotColor}`} />
                        <div>
                          <div className="text-[15px] font-medium text-[#1F1E1C] dark:text-[#F2EFE9]">
                            {formatVenueLabel(sub.venue, sub.year)}
                          </div>
                          {sub.last_error && (
                            <div className="mt-0.5 max-w-[260px] truncate text-[13px] text-[#B85845]">
                              {sub.last_error}
                            </div>
                          )}
                        </div>
                      </div>
                    </td>

                    <td className="px-4 py-4">
                      <div className="flex items-center gap-3 whitespace-nowrap">
                        <div className="h-2 w-24 overflow-hidden rounded-full bg-[#ECE8DF] dark:bg-[#353330]">
                          <div
                            className="h-full rounded-full transition-all duration-300"
                            style={{
                              width: `${pct}%`,
                              backgroundColor: pct === 100 ? "#6E977B" : "#D97757",
                            }}
                          />
                        </div>
                        <span className="text-[14px] text-[#4A4741] tabular-nums dark:text-[#CFCAC0]">
                          {sub.downloaded_papers} / {sub.total_papers}
                        </span>
                      </div>
                    </td>

                    <td className="px-4 py-4">
                      <div className="flex flex-wrap items-center gap-2">
                        {topTiers.map(([tier, cnt]) => (
                          <span
                            key={tier}
                            className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-0.5 text-[14px] font-medium ${tierBadgeClass(tier)}`}
                          >
                            <span>{TIER_LABELS[tier] ?? tier}</span>
                            <span className="tabular-nums opacity-80">{cnt}</span>
                          </span>
                        ))}
                      </div>
                    </td>

                    <td className="px-4 py-4 text-right text-[14px] text-[#6B675E] tabular-nums whitespace-nowrap dark:text-[#A39F97]">
                      {formatBytes(sub.disk_bytes)}
                    </td>

                    <td
                      className="py-4 pr-6 pl-4 text-right whitespace-nowrap"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <div className="inline-flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => onSyncVenue(sub.slug)}
                          className="inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-[14px] text-[#5C5850] transition hover:bg-[#EFECE4] hover:text-[#1F1E1C] dark:text-[#ABA69C] dark:hover:bg-[#34322F] dark:hover:text-[#F2EFE9]"
                        >
                          <RefreshCw
                            className={`h-3.5 w-3.5 ${sub.status === "syncing" ? "animate-spin text-[#D97757]" : ""}`}
                          />
                          同步
                        </button>
                        <button
                          type="button"
                          onClick={() => onExportVenue(sub)}
                          className="inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-[14px] text-[#A84E30] transition hover:bg-[#F4E3DC]/70 dark:text-[#E5A48B] dark:hover:bg-[#3A2720]"
                        >
                          <PackageCheck className="h-3.5 w-3.5" />
                          导出
                        </button>
                        <button
                          type="button"
                          title="打开目录"
                          onClick={() => onOpenFolder(sub.folder_path)}
                          className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-[#6B675E] transition hover:bg-[#EFECE4] hover:text-[#1F1E1C] dark:text-[#9F9A90] dark:hover:bg-[#34322F]"
                        >
                          <FolderOpen className="h-4 w-4" />
                        </button>
                        <button
                          type="button"
                          title="移除订阅"
                          onClick={() => onDeleteVenue(sub.slug)}
                          className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-[#9F9A90] opacity-0 transition group-hover:opacity-100 hover:bg-[#F4E3DC] hover:text-[#A84E30] dark:hover:bg-[#3A2720]"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </section>
  </div>
);
