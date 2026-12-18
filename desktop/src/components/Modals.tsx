import React, { useState } from "react";
import {
  Check,
  Copy,
  FolderOpen,
  Loader2,
  PackageCheck,
  ShieldCheck,
  Square,
  X,
} from "lucide-react";
import type {
  AppSettings,
  AuthStatus,
  CollectionItem,
  ExportResult,
  SubscriptionSummary,
  TaskItem,
} from "../types";

const ModalShell: React.FC<{
  title: string;
  subtitle?: string;
  onClose: () => void;
  children: React.ReactNode;
}> = ({ title, subtitle, onClose, children }) => (
  <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 backdrop-blur-[2px]">
    <div className="w-full max-w-lg overflow-hidden rounded-2xl border border-[#E6E2D8] bg-white shadow-2xl dark:border-[#36332F] dark:bg-[#232220]">
      <div className="flex items-start justify-between border-b border-[#ECE8DF] px-6 py-4 dark:border-[#32302D]">
        <div>
          <h3 className="font-editorial text-[19px] font-medium text-[#1F1E1C] dark:text-[#F2EFE9]">
            {title}
          </h3>
          {subtitle && (
            <p className="mt-0.5 text-[14px] text-[#6B675E] dark:text-[#9F9A90]">{subtitle}</p>
          )}
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded-lg p-1.5 text-[#8C877E] hover:bg-[#F3F1EA] hover:text-[#1F1E1C] dark:hover:bg-[#32302D] dark:hover:text-[#F2EFE9]"
        >
          <X className="h-4 w-4" />
        </button>
      </div>
      <div className="p-6">{children}</div>
    </div>
  </div>
);

const QUICK_VENUES = [
  "NeurIPS 26",
  "ICLR 27",
  "ICML 26",
  "ACL 26",
  "EMNLP 26",
  "CVPR 26",
  "COLM 26",
];

export const AddVenueModal: React.FC<{
  sources: string[];
  onClose: () => void;
  onSubmit: (payload: {
    spec: string;
    source: string;
    all_tracks: boolean;
    tracks: string[];
    tiers: string[];
    group_by_track: boolean;
    group_by_decision: boolean;
    sync_immediately: boolean;
  }) => Promise<void>;
}> = ({ sources, onClose, onSubmit }) => {
  const [spec, setSpec] = useState("");
  const [source, setSource] = useState("auto");
  const [tierPreset, setTierPreset] = useState("");
  const [syncImmediately, setSyncImmediately] = useState(true);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!spec.trim()) return;
    setSubmitting(true);
    try {
      await onSubmit({
        spec: spec.trim(),
        source,
        all_tracks: true,
        tracks: [],
        tiers: tierPreset ? [tierPreset] : [],
        group_by_track: true,
        group_by_decision: true,
        sync_immediately: syncImmediately,
      });
      onClose();
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <ModalShell
      title="订阅会议"
      subtitle="先同步轻量论文目录，筛选后再按需下载 PDF"
      onClose={onClose}
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label className="mb-1.5 block text-[14px] font-medium text-[#3D3B37] dark:text-[#DDD8CE]">
            会议与年份
          </label>
          <input
            type="text"
            required
            value={spec}
            onChange={(e) => setSpec(e.target.value)}
            placeholder="例如：NeurIPS 26、ICLR 2027"
            className="h-10 w-full rounded-xl border border-[#E6E2D8] bg-[#FAF9F5] px-3.5 text-[15px] outline-none focus:border-[#D97757] focus:bg-white dark:border-[#36332F] dark:bg-[#1B1A18] dark:text-[#F2EFE9]"
          />
          <div className="mt-2.5 flex flex-wrap gap-1.5">
            {QUICK_VENUES.map((v) => (
              <button
                key={v}
                type="button"
                onClick={() => setSpec(v)}
                className="rounded-lg border border-[#E6E2D8] bg-[#FAF9F5] px-2.5 py-1 text-[13px] text-[#5C5850] hover:border-[#D97757] hover:text-[#C96747] dark:border-[#36332F] dark:bg-[#1B1A18] dark:text-[#ABA69C]"
              >
                {v}
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="mb-1.5 block text-[14px] font-medium text-[#3D3B37] dark:text-[#DDD8CE]">
              数据源
            </label>
            <select
              value={source}
              onChange={(e) => setSource(e.target.value)}
              className="h-10 w-full rounded-xl border border-[#E6E2D8] bg-[#FAF9F5] px-3 text-[14px] outline-none dark:border-[#36332F] dark:bg-[#1B1A18] dark:text-[#DDD8CE]"
            >
              <option value="auto">自动匹配</option>
              {sources.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1.5 block text-[14px] font-medium text-[#3D3B37] dark:text-[#DDD8CE]">
              默认等级
            </label>
            <select
              value={tierPreset}
              onChange={(e) => setTierPreset(e.target.value)}
              className="h-10 w-full rounded-xl border border-[#E6E2D8] bg-[#FAF9F5] px-3 text-[14px] outline-none dark:border-[#36332F] dark:bg-[#1B1A18] dark:text-[#DDD8CE]"
            >
              <option value="">全部录用</option>
              <option value="top">仅 Top 等级</option>
              <option value="oral">仅 Oral</option>
              <option value="spotlight">仅 Spotlight</option>
              <option value="award">仅获奖论文</option>
            </select>
          </div>
        </div>

        <label className="flex items-center gap-2.5 pt-1 text-[14px] text-[#5C5850] dark:text-[#ABA69C]">
          <input
            type="checkbox"
            checked={syncImmediately}
            onChange={(e) => setSyncImmediately(e.target.checked)}
            className="h-4 w-4 rounded accent-[#D97757]"
          />
          订阅后立即拉取元数据
        </label>

        <div className="flex justify-end gap-2.5 pt-2">
          <button
            type="button"
            onClick={onClose}
            className="h-10 rounded-lg border border-[#E6E2D8] px-4 text-[14px] font-medium text-[#5C5850] dark:border-[#36332F] dark:text-[#ABA69C]"
          >
            取消
          </button>
          <button
            type="submit"
            disabled={submitting || !spec.trim()}
            className="inline-flex h-10 items-center gap-1.5 rounded-lg bg-[#D97757] px-5 text-[14px] font-medium text-white hover:bg-[#C96747] disabled:opacity-50"
          >
            {submitting && <Loader2 className="h-4 w-4 animate-spin" />}
            确认订阅
          </button>
        </div>
      </form>
    </ModalShell>
  );
};

export const CollectionModal: React.FC<{
  initial?: Partial<CollectionItem>;
  subscriptions: SubscriptionSummary[];
  onClose: () => void;
  onSubmit: (payload: {
    id?: string;
    name: string;
    description: string;
    color: string;
    query_text: string;
    venues: string[];
    tracks: string[];
    tiers: string[];
    starred_only: boolean;
  }) => Promise<void>;
}> = ({ initial, subscriptions, onClose, onSubmit }) => {
  const [name, setName] = useState(initial?.name ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [queryText, setQueryText] = useState(initial?.query_text ?? "");
  const [venues, setVenues] = useState<string[]>(initial?.venues ?? []);
  const [tiers, setTiers] = useState<string[]>(initial?.tiers ?? []);
  const [starredOnly, setStarredOnly] = useState(Boolean(initial?.starred_only));
  const [saving, setSaving] = useState(false);

  const toggleItem = (list: string[], value: string, setter: (v: string[]) => void) => {
    setter(list.includes(value) ? list.filter((i) => i !== value) : [...list, value]);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    setSaving(true);
    try {
      await onSubmit({
        id: initial?.id,
        name: name.trim(),
        description: description.trim(),
        color: "#D97757",
        query_text: queryText.trim(),
        venues,
        tracks: initial?.tracks ?? [],
        tiers,
        starred_only: starredOnly,
      });
      onClose();
    } finally {
      setSaving(false);
    }
  };

  return (
    <ModalShell title={initial?.id ? "编辑专题" : "新建专题"} onClose={onClose}>
      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label className="mb-1.5 block text-[14px] font-medium text-[#3D3B37] dark:text-[#DDD8CE]">
            专题名称
          </label>
          <input
            type="text"
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="例如：LLM Reasoning 2026"
            className="h-10 w-full rounded-xl border border-[#E6E2D8] bg-[#FAF9F5] px-3.5 text-[15px] outline-none focus:border-[#D97757] dark:border-[#36332F] dark:bg-[#1B1A18] dark:text-[#F2EFE9]"
          />
        </div>

        <div>
          <label className="mb-1.5 block text-[14px] font-medium text-[#3D3B37] dark:text-[#DDD8CE]">
            关键词（可选，支持 OR / AND）
          </label>
          <input
            type="text"
            value={queryText}
            onChange={(e) => setQueryText(e.target.value)}
            placeholder='例如：reasoning OR "test-time"'
            className="h-10 w-full rounded-xl border border-[#E6E2D8] bg-[#FAF9F5] px-3.5 text-[14px] outline-none focus:border-[#D97757] dark:border-[#36332F] dark:bg-[#1B1A18] dark:text-[#F2EFE9]"
          />
        </div>

        <div>
          <label className="mb-1.5 block text-[14px] font-medium text-[#3D3B37] dark:text-[#DDD8CE]">
            限定会议（留空覆盖全部）
          </label>
          <div className="flex flex-wrap gap-2">
            {subscriptions.map((s) => {
              const active = venues.includes(s.slug);
              return (
                <button
                  key={s.slug}
                  type="button"
                  onClick={() => toggleItem(venues, s.slug, setVenues)}
                  className={`rounded-lg px-3 py-1 text-[13px] font-medium transition ${
                    active
                      ? "bg-[#1F1E1C] text-white dark:bg-[#F2EFE9] dark:text-[#1F1E1C]"
                      : "bg-[#F3F1EA] text-[#5C5850] dark:bg-[#2E2C29] dark:text-[#ABA69C]"
                  }`}
                >
                  {s.venue.toUpperCase()} {s.year}
                </button>
              );
            })}
          </div>
        </div>

        <div>
          <label className="mb-1.5 block text-[14px] font-medium text-[#3D3B37] dark:text-[#DDD8CE]">
            限定等级
          </label>
          <div className="flex flex-wrap gap-2">
            {["award", "oral", "spotlight", "highlight", "findings", "poster"].map((t) => {
              const active = tiers.includes(t);
              return (
                <button
                  key={t}
                  type="button"
                  onClick={() => toggleItem(tiers, t, setTiers)}
                  className={`rounded-lg px-3 py-1 text-[13px] font-medium capitalize transition ${
                    active
                      ? "bg-[#D97757] text-white"
                      : "bg-[#F3F1EA] text-[#5C5850] dark:bg-[#2E2C29] dark:text-[#ABA69C]"
                  }`}
                >
                  {t}
                </button>
              );
            })}
          </div>
        </div>

        <label className="flex items-center gap-2 text-[14px] text-[#5C5850] dark:text-[#ABA69C]">
          <input
            type="checkbox"
            checked={starredOnly}
            onChange={(e) => setStarredOnly(e.target.checked)}
            className="h-4 w-4 rounded accent-[#D97757]"
          />
          仅包含星标论文
        </label>

        <input
          type="text"
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          placeholder="备注（可选）"
          className="h-10 w-full rounded-xl border border-[#E6E2D8] bg-[#FAF9F5] px-3.5 text-[14px] outline-none dark:border-[#36332F] dark:bg-[#1B1A18] dark:text-[#F2EFE9]"
        />

        <div className="flex justify-end gap-2.5 pt-2">
          <button
            type="button"
            onClick={onClose}
            className="h-10 rounded-lg border border-[#E6E2D8] px-4 text-[14px] text-[#5C5850] dark:border-[#36332F] dark:text-[#ABA69C]"
          >
            取消
          </button>
          <button
            type="submit"
            disabled={saving || !name.trim()}
            className="inline-flex h-10 items-center gap-1.5 rounded-lg bg-[#D97757] px-5 text-[14px] font-medium text-white hover:bg-[#C96747] disabled:opacity-50"
          >
            {saving && <Loader2 className="h-4 w-4 animate-spin" />}
            保存专题
          </button>
        </div>
      </form>
    </ModalShell>
  );
};

export const ExportCorpusModal: React.FC<{
  defaultName: string;
  countLabel: string;
  onClose: () => void;
  onExport: (name: string, groupBy: string) => Promise<ExportResult>;
  onOpenFolder: (path: string) => void;
}> = ({ defaultName, countLabel, onClose, onExport, onOpenFolder }) => {
  const [name, setName] = useState(defaultName);
  const [groupBy, setGroupBy] = useState("venue_tier");
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<ExportResult | null>(null);
  const [copied, setCopied] = useState(false);

  const handleRun = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    setRunning(true);
    try {
      const res = await onExport(name.trim(), groupBy);
      setResult(res);
    } finally {
      setRunning(false);
    }
  };

  const copyContext = async () => {
    if (!result) return;
    await navigator.clipboard.writeText(result.agent_context);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <ModalShell
      title="导出给 AI Agent"
      subtitle={`${countLabel} · 生成 manifest.json、metadata.jsonl、papers.bib 与 pdfs/`}
      onClose={onClose}
    >
      {!result ? (
        <form onSubmit={handleRun} className="space-y-4">
          <div>
            <label className="mb-1.5 block text-[14px] font-medium text-[#3D3B37] dark:text-[#DDD8CE]">
              导出目录名
            </label>
            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="h-10 w-full rounded-xl border border-[#E6E2D8] bg-[#FAF9F5] px-3.5 text-[15px] outline-none focus:border-[#D97757] dark:border-[#36332F] dark:bg-[#1B1A18] dark:text-[#F2EFE9]"
            />
          </div>

          <div>
            <label className="mb-1.5 block text-[14px] font-medium text-[#3D3B37] dark:text-[#DDD8CE]">
              PDF 分组方式
            </label>
            <select
              value={groupBy}
              onChange={(e) => setGroupBy(e.target.value)}
              className="h-10 w-full rounded-xl border border-[#E6E2D8] bg-[#FAF9F5] px-3 text-[14px] outline-none dark:border-[#36332F] dark:bg-[#1B1A18] dark:text-[#DDD8CE]"
            >
              <option value="venue_tier">按 会议 / 等级 分层</option>
              <option value="track_tier">按 Track / 等级 分层</option>
              <option value="venue">按会议分层</option>
              <option value="tier">按等级分层</option>
              <option value="flat">平铺目录</option>
            </select>
          </div>

          <div className="flex justify-end gap-2.5 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="h-10 rounded-lg border border-[#E6E2D8] px-4 text-[14px] text-[#5C5850] dark:border-[#36332F] dark:text-[#ABA69C]"
            >
              取消
            </button>
            <button
              type="submit"
              disabled={running || !name.trim()}
              className="inline-flex h-10 items-center gap-1.5 rounded-lg bg-[#D97757] px-5 text-[14px] font-medium text-white hover:bg-[#C96747] disabled:opacity-50"
            >
              {running ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <PackageCheck className="h-4 w-4" />
              )}
              开始导出
            </button>
          </div>
        </form>
      ) : (
        <div className="space-y-4">
          <div className="rounded-xl bg-[#E9EFE7] p-3.5 text-[14px] text-[#4E5E49] dark:bg-[#282F27] dark:text-[#B2C0AC]">
            已完成导出：共 {result.total_papers} 篇元数据，含 {result.copied_pdfs} 份本地 PDF。
          </div>

          <pre className="max-h-48 overflow-auto rounded-xl border border-[#E6E2D8] bg-[#FAF9F5] p-3.5 font-mono text-[13px] leading-relaxed text-[#4A4741] dark:border-[#36332F] dark:bg-[#1B1A18] dark:text-[#CFCAC0]">
            {result.agent_context}
          </pre>

          <div className="flex justify-end gap-2.5">
            <button
              type="button"
              onClick={() => onOpenFolder(result.output_dir)}
              className="inline-flex h-10 items-center gap-1.5 rounded-lg border border-[#E6E2D8] px-4 text-[14px] font-medium text-[#3D3B37] dark:border-[#36332F] dark:text-[#DDD8CE]"
            >
              <FolderOpen className="h-4 w-4" />
              打开目录
            </button>
            <button
              type="button"
              onClick={copyContext}
              className="inline-flex h-10 items-center gap-1.5 rounded-lg bg-[#D97757] px-4 text-[14px] font-medium text-white hover:bg-[#C96747]"
            >
              {copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
              {copied ? "已复制" : "复制路径与上下文"}
            </button>
          </div>
        </div>
      )}
    </ModalShell>
  );
};

export const TaskQueueDrawer: React.FC<{
  tasks: TaskItem[];
  onClose: () => void;
  onCancel: (id: string) => void;
}> = ({ tasks, onClose, onCancel }) => (
  <div className="fixed inset-0 z-50 flex justify-end bg-black/35 backdrop-blur-[1px]">
    <div className="flex h-full w-full max-w-md flex-col border-l border-[#E6E2D8] bg-white shadow-2xl dark:border-[#36332F] dark:bg-[#232220]">
      <div className="flex items-center justify-between border-b border-[#ECE8DF] px-6 py-4 dark:border-[#32302D]">
        <h3 className="font-editorial text-[19px] font-medium text-[#1F1E1C] dark:text-[#F2EFE9]">
          任务进度
        </h3>
        <button
          type="button"
          onClick={onClose}
          className="rounded-lg p-1.5 text-[#8C877E] hover:bg-[#F3F1EA] dark:hover:bg-[#32302D]"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="flex-1 space-y-3 overflow-y-auto p-5">
        {tasks.length === 0 ? (
          <div className="py-12 text-center text-[15px] text-[#6B675E]">当前没有任务记录。</div>
        ) : (
          tasks.map((task) => {
            const pct = task.total > 0 ? Math.round((task.completed / task.total) * 100) : 0;
            const active = task.status === "running" || task.status === "queued";
            return (
              <div
                key={task.id}
                className="rounded-xl border border-[#ECE8DF] bg-[#FAF9F5] p-4 dark:border-[#34322F] dark:bg-[#1B1A18]"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="text-[15px] font-medium text-[#1F1E1C] dark:text-[#F2EFE9]">
                      {task.title}
                    </div>
                    <div className="mt-1 text-[14px] text-[#6B675E] dark:text-[#9F9A90]">
                      {task.message}
                    </div>
                  </div>
                  {active && (
                    <button
                      type="button"
                      onClick={() => onCancel(task.id)}
                      className="inline-flex items-center gap-1 rounded-lg bg-[#F4E3DC] px-2.5 py-1 text-[13px] font-medium text-[#94472B] dark:bg-[#3A2720] dark:text-[#E5A48B]"
                    >
                      <Square className="h-3 w-3 fill-current" />
                      停止
                    </button>
                  )}
                </div>

                {task.total > 0 && (
                  <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-[#ECE8DF] dark:bg-[#353330]">
                    <div
                      className="h-full rounded-full transition-all"
                      style={{
                        width: `${pct}%`,
                        backgroundColor: task.status === "completed" ? "#6E977B" : "#D97757",
                      }}
                    />
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  </div>
);

export const SettingsModal: React.FC<{
  settings: AppSettings;
  auth: AuthStatus;
  onClose: () => void;
  onSaveSettings: (updates: Partial<AppSettings>) => Promise<void>;
  onSaveCredentials: (payload: {
    openreview_token?: string;
    hf_token?: string;
  }) => Promise<void>;
}> = ({ settings, auth, onClose, onSaveSettings, onSaveCredentials }) => {
  const [concurrency, setConcurrency] = useState(settings.concurrency);
  const [groupByTrack, setGroupByTrack] = useState(settings.group_by_track);
  const [groupByDecision, setGroupByDecision] = useState(settings.group_by_decision);
  const [fallbackArxiv, setFallbackArxiv] = useState(settings.fallback_arxiv);
  const [orToken, setOrToken] = useState("");
  const [hfToken, setHfToken] = useState("");
  const [saving, setSaving] = useState(false);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await onSaveSettings({
        concurrency,
        group_by_track: groupByTrack,
        group_by_decision: groupByDecision,
        fallback_arxiv: fallbackArxiv,
      });
      if (orToken.trim() || hfToken.trim()) {
        await onSaveCredentials({
          openreview_token: orToken.trim() || undefined,
          hf_token: hfToken.trim() || undefined,
        });
      }
      onClose();
    } finally {
      setSaving(false);
    }
  };

  return (
    <ModalShell title="设置" subtitle={`本地库位置：${settings.library_root}`} onClose={onClose}>
      <form onSubmit={handleSave} className="space-y-5">
        <div className="space-y-2">
          <div className="flex items-center justify-between text-[14px]">
            <span className="font-medium text-[#3D3B37] dark:text-[#DDD8CE]">并发下载数</span>
            <span className="font-medium text-[#C96747] tabular-nums">{concurrency}</span>
          </div>
          <input
            type="range"
            min={1}
            max={20}
            value={concurrency}
            onChange={(e) => setConcurrency(Number(e.target.value))}
            className="w-full accent-[#D97757]"
          />
        </div>

        <div className="space-y-2.5 text-[14px] text-[#4A4741] dark:text-[#CFCAC0]">
          <label className="flex items-center gap-2.5">
            <input
              type="checkbox"
              checked={groupByTrack}
              onChange={(e) => setGroupByTrack(e.target.checked)}
              className="h-4 w-4 rounded accent-[#D97757]"
            />
            按 Track 分目录存放 PDF
          </label>
          <label className="flex items-center gap-2.5">
            <input
              type="checkbox"
              checked={groupByDecision}
              onChange={(e) => setGroupByDecision(e.target.checked)}
              className="h-4 w-4 rounded accent-[#D97757]"
            />
            按录用等级分目录存放 PDF
          </label>
          <label className="flex items-center gap-2.5">
            <input
              type="checkbox"
              checked={fallbackArxiv}
              onChange={(e) => setFallbackArxiv(e.target.checked)}
              className="h-4 w-4 rounded accent-[#D97757]"
            />
            官方直链缺失时自动匹配 arXiv 预印本
          </label>
        </div>

        <div className="space-y-3 border-t border-[#ECE8DF] pt-4 dark:border-[#32302D]">
          <div className="flex items-center gap-2 text-[14px] font-medium text-[#3D3B37] dark:text-[#DDD8CE]">
            <ShieldCheck className="h-4 w-4 text-[#6E977B]" />
            <span>OpenReview：{auth.openreview} · HF Token：{auth.hf_token ? "已配置" : "未配置"}</span>
          </div>
          <input
            type="password"
            value={orToken}
            onChange={(e) => setOrToken(e.target.value)}
            placeholder="填写 OPENREVIEW_TOKEN（留空保持不变）"
            className="h-10 w-full rounded-xl border border-[#E6E2D8] bg-[#FAF9F5] px-3.5 text-[14px] outline-none dark:border-[#36332F] dark:bg-[#1B1A18] dark:text-[#F2EFE9]"
          />
          <input
            type="password"
            value={hfToken}
            onChange={(e) => setHfToken(e.target.value)}
            placeholder="填写 HF_TOKEN（可选）"
            className="h-10 w-full rounded-xl border border-[#E6E2D8] bg-[#FAF9F5] px-3.5 text-[14px] outline-none dark:border-[#36332F] dark:bg-[#1B1A18] dark:text-[#F2EFE9]"
          />
        </div>

        <div className="flex justify-end gap-2.5 pt-1">
          <button
            type="button"
            onClick={onClose}
            className="h-10 rounded-lg border border-[#E6E2D8] px-4 text-[14px] text-[#5C5850] dark:border-[#36332F] dark:text-[#ABA69C]"
          >
            取消
          </button>
          <button
            type="submit"
            disabled={saving}
            className="inline-flex h-10 items-center gap-1.5 rounded-lg bg-[#D97757] px-5 text-[14px] font-medium text-white hover:bg-[#C96747]"
          >
            {saving && <Loader2 className="h-4 w-4 animate-spin" />}
            保存
          </button>
        </div>
      </form>
    </ModalShell>
  );
};
