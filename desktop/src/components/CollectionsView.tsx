import React from "react";
import { Download, FolderOpen, PackageCheck, Pencil, Plus, Trash2 } from "lucide-react";
import type { CollectionItem } from "../types";
import { TIER_LABELS, tierBadgeClass } from "../lib/format";

interface CollectionsViewProps {
  collections: CollectionItem[];
  onCreate: () => void;
  onEdit: (col: CollectionItem) => void;
  onDelete: (id: string) => void;
  onBrowse: (col: CollectionItem) => void;
  onDownloadMissing: (col: CollectionItem) => void;
  onExport: (col: CollectionItem) => void;
  onOpenFolder: (path: string) => void;
}

export const CollectionsView: React.FC<CollectionsViewProps> = ({
  collections,
  onCreate,
  onEdit,
  onDelete,
  onBrowse,
  onDownloadMissing,
  onExport,
  onOpenFolder,
}) => (
  <div className="space-y-6">
    <div className="flex items-end justify-between gap-4">
      <div>
        <h1 className="font-editorial text-[26px] font-medium tracking-tight text-[#1F1E1C] dark:text-[#F2EFE9]">
          专题
        </h1>
        <p className="mt-1 text-[15px] text-[#6B675E] dark:text-[#9F9A90]">
          保存常用研究方向筛选条件，一键补齐 PDF 并导出给 AI Agent。
        </p>
      </div>
      <button
        type="button"
        onClick={onCreate}
        className="inline-flex h-10 items-center gap-1.5 rounded-lg bg-[#D97757] px-4 text-[14px] font-medium text-white transition hover:bg-[#C96747]"
      >
        <Plus className="h-4 w-4" />
        新建专题
      </button>
    </div>

    {collections.length === 0 ? (
      <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-[#DDD8CC] bg-white py-20 text-center dark:border-[#36332F] dark:bg-[#232220]">
        <p className="text-[16px] font-medium text-[#3D3B37] dark:text-[#DDD8CE]">还没有保存专题</p>
        <p className="mt-2 max-w-md text-[15px] text-[#6B675E] dark:text-[#9F9A90]">
          可以把「Reasoning + Oral」这类筛选条件保存成专题，后续新同步会议会自动命中归集。
        </p>
        <button
          type="button"
          onClick={onCreate}
          className="mt-5 inline-flex h-10 items-center gap-1.5 rounded-lg bg-[#D97757] px-4 text-[14px] font-medium text-white hover:bg-[#C96747]"
        >
          <Plus className="h-4 w-4" />
          新建第一个专题
        </button>
      </div>
    ) : (
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {collections.map((col) => {
          const pct =
            col.matched_papers > 0
              ? Math.round((col.downloaded_papers / col.matched_papers) * 100)
              : 0;
          return (
            <div
              key={col.id}
              className="flex flex-col justify-between rounded-2xl border border-[#E6E2D8] bg-white p-6 dark:border-[#34322F] dark:bg-[#232220]"
            >
              <div>
                <div className="flex items-start justify-between gap-3">
                  <button
                    type="button"
                    onClick={() => onBrowse(col)}
                    className="text-left text-[18px] font-medium text-[#1F1E1C] transition hover:text-[#C96747] dark:text-[#F2EFE9] dark:hover:text-[#E5A48B]"
                  >
                    {col.name}
                  </button>

                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      title="编辑"
                      onClick={() => onEdit(col)}
                      className="rounded-lg p-2 text-[#78746B] hover:bg-[#EFECE4] dark:text-[#9F9A90] dark:hover:bg-[#34322F]"
                    >
                      <Pencil className="h-4 w-4" />
                    </button>
                    <button
                      type="button"
                      title="删除"
                      onClick={() => onDelete(col.id)}
                      className="rounded-lg p-2 text-[#78746B] hover:bg-[#F4E3DC] hover:text-[#94472B] dark:text-[#9F9A90] dark:hover:bg-[#3A2720]"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                </div>

                {col.description && (
                  <p className="mt-1.5 text-[14px] text-[#6B675E] dark:text-[#9F9A90]">
                    {col.description}
                  </p>
                )}

                <div className="mt-3 flex flex-wrap gap-2">
                  {col.query_text && (
                    <span className="rounded-md bg-[#F3F1EA] px-2.5 py-0.5 text-[14px] text-[#4A4741] dark:bg-[#2E2C29] dark:text-[#CFCAC0]">
                      {col.query_text}
                    </span>
                  )}
                  {col.venues.map((v) => (
                    <span
                      key={v}
                      className="rounded-md bg-[#F3F1EA] px-2.5 py-0.5 text-[14px] text-[#5C5850] dark:bg-[#2E2C29] dark:text-[#ABA69C]"
                    >
                      {v}
                    </span>
                  ))}
                  {col.tiers.map((t) => (
                    <span
                      key={t}
                      className={`rounded-md px-2.5 py-0.5 text-[14px] font-medium ${tierBadgeClass(t)}`}
                    >
                      {TIER_LABELS[t] ?? t}
                    </span>
                  ))}
                </div>
              </div>

              <div className="mt-5 space-y-3 border-t border-[#EFECE4] pt-4 dark:border-[#32302D]">
                <div className="flex items-center justify-between text-[14px] text-[#5C5850] tabular-nums dark:text-[#ABA69C]">
                  <span>命中 {col.matched_papers} 篇</span>
                  <span>
                    已存 PDF {col.downloaded_papers} / {col.matched_papers}
                  </span>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full bg-[#ECE8DF] dark:bg-[#353330]">
                  <div
                    className="h-full rounded-full transition-all"
                    style={{
                      width: `${pct}%`,
                      backgroundColor: pct === 100 ? "#6E977B" : "#D97757",
                    }}
                  />
                </div>

                <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
                  {col.export_dir && (
                    <button
                      type="button"
                      onClick={() => onOpenFolder(col.export_dir!)}
                      className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[#E6E2D8] px-3 text-[14px] text-[#4A4741] hover:bg-[#F3F1EA] dark:border-[#3A3733] dark:text-[#CFCAC0]"
                    >
                      <FolderOpen className="h-4 w-4" />
                      目录
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => onDownloadMissing(col)}
                    className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[#E6E2D8] px-3 text-[14px] font-medium text-[#3D3B37] hover:bg-[#F3F1EA] dark:border-[#3A3733] dark:text-[#DDD8CE]"
                  >
                    <Download className="h-4 w-4" />
                    下载缺失
                  </button>
                  <button
                    type="button"
                    onClick={() => onExport(col)}
                    className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#D97757] px-4 text-[14px] font-medium text-white hover:bg-[#C96747]"
                  >
                    <PackageCheck className="h-4 w-4" />
                    导出给 Agent
                  </button>
                </div>
              </div>
            </div>
          );
        })}
      </div>
    )}
  </div>
);
