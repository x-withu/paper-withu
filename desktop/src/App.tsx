import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Activity, Moon, Settings, Sun } from "lucide-react";
import { api, getApiBase } from "./lib/api";
import type {
  AppSettings,
  CollectionItem,
  OverviewResponse,
  PaperFilterState,
  PapersResponse,
  SubscriptionSummary,
  TaskItem,
} from "./types";
import { BrandLogo } from "./components/BrandLogo";
import { HubView } from "./components/HubView";
import { ExplorerView } from "./components/ExplorerView";
import { CollectionsView } from "./components/CollectionsView";
import {
  AddVenueModal,
  CollectionModal,
  ExportCorpusModal,
  SettingsModal,
  TaskQueueDrawer,
} from "./components/Modals";

type ActiveTab = "hub" | "explorer" | "collections";

const EMPTY_FILTERS: PaperFilterState = {
  q: "",
  venues: [],
  tracks: [],
  tiers: [],
  status: "all",
  starred_only: false,
  collection_id: null,
  sort: "tier",
};

export const App: React.FC = () => {
  const [tab, setTab] = useState<ActiveTab>("hub");
  const [dark, setDark] = useState<boolean>(() => {
    const saved = localStorage.getItem("paper-withu-theme");
    if (saved === "dark") return true;
    if (saved === "light") return false;
    return false;
  });

  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [filters, setFilters] = useState<PaperFilterState>(EMPTY_FILTERS);
  const [page, setPage] = useState(1);
  const [papersData, setPapersData] = useState<PapersResponse | null>(null);
  const [papersLoading, setPapersLoading] = useState(false);
  const [selectedUids, setSelectedUids] = useState<Set<string>>(new Set());
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [rescanning, setRescanning] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [searchFocusToken, setSearchFocusToken] = useState(0);

  const [showAddVenue, setShowAddVenue] = useState(false);
  const [showQueue, setShowQueue] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const [collectionDraft, setCollectionDraft] = useState<Partial<CollectionItem> | null>(null);
  const [exportSpec, setExportSpec] = useState<{
    defaultName: string;
    countLabel: string;
    uids?: string[];
    filters?: Omit<PaperFilterState, "sort">;
    collectionId?: string | null;
  } | null>(null);

  const notify = useCallback((msg: string) => {
    setToast(msg);
    window.setTimeout(() => {
      setToast((curr) => (curr === msg ? null : curr));
    }, 3200);
  }, []);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    localStorage.setItem("paper-withu-theme", dark ? "dark" : "light");
  }, [dark]);

  const loadOverview = useCallback(async () => {
    const data = await api.getOverview();
    setOverview(data);
    setTasks(data.tasks);
  }, []);

  const loadPapers = useCallback(async () => {
    setPapersLoading(true);
    try {
      const res = await api.queryPapers(filters, page, 50);
      setPapersData(res);
    } finally {
      setPapersLoading(false);
    }
  }, [filters, page]);

  useEffect(() => {
    void loadOverview();
    void api.getSettings().then((r) => setSettings(r.settings));
  }, [loadOverview]);

  useEffect(() => {
    if (tab === "explorer") {
      void loadPapers();
    }
  }, [tab, loadPapers]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setTab("explorer");
        setSearchFocusToken((n) => n + 1);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const refreshRef = useRef({ loadOverview, loadPapers, tab });
  refreshRef.current = { loadOverview, loadPapers, tab };

  useEffect(() => {
    const source = new EventSource(`${getApiBase()}/api/events`);
    source.addEventListener("task", (evt) => {
      const task = JSON.parse((evt as MessageEvent).data) as TaskItem;
      setTasks((prev) => {
        const rest = prev.filter((item) => item.id !== task.id);
        return [task, ...rest].slice(0, 25);
      });
    });
    source.addEventListener("refresh", () => {
      void refreshRef.current.loadOverview();
      if (refreshRef.current.tab === "explorer") {
        void refreshRef.current.loadPapers();
      }
    });
    return () => source.close();
  }, []);

  const runningCount = useMemo(
    () => tasks.filter((t) => t.status === "running" || t.status === "queued").length,
    [tasks],
  );

  const openExplorerWith = (next: Partial<PaperFilterState>) => {
    setFilters({ ...EMPTY_FILTERS, ...next });
    setPage(1);
    setSelectedUids(new Set());
    setTab("explorer");
  };

  const handleRescan = async () => {
    setRescanning(true);
    try {
      const res = await api.rescanLocal();
      setOverview(res.overview);
      notify(`已刷新 ${res.scanned.venues} 个会议，共 ${res.scanned.papers} 篇论文`);
    } catch (err) {
      notify(err instanceof Error ? err.message : "扫描失败");
    } finally {
      setRescanning(false);
    }
  };

  const handleOpenFolder = async (path: string) => {
    try {
      await api.openFolder(path);
    } catch (err) {
      notify(err instanceof Error ? err.message : "打开目录失败");
    }
  };

  return (
    <div className="min-h-screen bg-[#FAF9F5] text-[#1F1E1C] dark:bg-[#1A1917] dark:text-[#F2EFE9]">
      {/* Minimalist Claude + Beszel top bar: Brand + 3 core tabs + minimal utility controls */}
      <header className="sticky top-0 z-30 h-16 border-b border-[#E8E4DA] bg-[#FAF9F5]/90 backdrop-blur-md dark:border-[#2F2D2A] dark:bg-[#1A1917]/90">
        <div className="mx-auto flex h-full max-w-[1180px] items-center justify-between px-5 sm:px-8">
          <div className="flex items-center gap-8">
            <button
              type="button"
              onClick={() => setTab("hub")}
              className="flex items-center gap-2.5"
            >
              <BrandLogo className="h-7 w-auto" />
              <span className="font-editorial text-[19px] font-medium tracking-tight text-[#1F1E1C] dark:text-[#F2EFE9]">
                Paper WithU
              </span>
            </button>

            <nav className="flex items-center gap-1.5">
              <NavTab active={tab === "hub"} onClick={() => setTab("hub")} label="会议" />
              <NavTab active={tab === "explorer"} onClick={() => setTab("explorer")} label="筛选" />
              <NavTab
                active={tab === "collections"}
                onClick={() => setTab("collections")}
                label="专题"
              />
            </nav>
          </div>

          <div className="flex items-center gap-2">
            {(runningCount > 0 || tasks.length > 0) && (
              <button
                type="button"
                onClick={() => setShowQueue(true)}
                className="inline-flex h-9 items-center gap-2 rounded-lg border border-[#E6E2D8] bg-white px-3 text-[14px] text-[#4A4741] transition hover:bg-[#F3F1EA] dark:border-[#36332F] dark:bg-[#232220] dark:text-[#CFCAC0]"
              >
                <Activity
                  className={`h-4 w-4 ${runningCount > 0 ? "animate-pulse text-[#D97757]" : "text-[#8C877E]"}`}
                />
                <span>{runningCount > 0 ? `进行中 ${runningCount}` : "任务"}</span>
              </button>
            )}

            <button
              type="button"
              onClick={() => setDark((d) => !d)}
              title="切换浅色 / 深色"
              className="inline-flex h-9 w-9 items-center justify-center rounded-lg text-[#6B675E] transition hover:bg-[#EFECE4] hover:text-[#1F1E1C] dark:text-[#9F9A90] dark:hover:bg-[#2A2825] dark:hover:text-[#F2EFE9]"
            >
              {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>

            <button
              type="button"
              onClick={() => setShowSettings(true)}
              title="设置"
              className="inline-flex h-9 w-9 items-center justify-center rounded-lg text-[#6B675E] transition hover:bg-[#EFECE4] hover:text-[#1F1E1C] dark:text-[#9F9A90] dark:hover:bg-[#2A2825] dark:hover:text-[#F2EFE9]"
            >
              <Settings className="h-4 w-4" />
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-[1180px] px-5 py-8 sm:px-8">
        {!overview ? (
          <div className="py-24 text-center text-[15px] text-[#6B675E]">正在加载本地论文库...</div>
        ) : tab === "hub" ? (
          <HubView
            metrics={overview.metrics}
            subscriptions={overview.subscriptions}
            rescanning={rescanning}
            onRescan={handleRescan}
            onOpenAddVenue={() => setShowAddVenue(true)}
            onSyncVenue={async (slug) => {
              try {
                await api.syncSubscription(slug);
                setShowQueue(true);
                notify(`已开始同步 ${slug}`);
              } catch (err) {
                notify(err instanceof Error ? err.message : "同步失败");
              }
            }}
            onDeleteVenue={async (slug) => {
              if (!window.confirm(`确认从列表移除 ${slug}？（本地 PDF 文件将保留）`)) return;
              await api.deleteSubscription(slug, false);
              await loadOverview();
              notify(`已移除 ${slug}`);
            }}
            onBrowseVenue={(slug) => openExplorerWith({ venues: [slug] })}
            onExportVenue={(sub: SubscriptionSummary) =>
              setExportSpec({
                defaultName: `${sub.slug}_corpus`,
                countLabel: `${sub.venue.toUpperCase()} ${sub.year}（${sub.total_papers} 篇）`,
                filters: { ...EMPTY_FILTERS, venues: [sub.slug] },
              })
            }
            onOpenFolder={handleOpenFolder}
          />
        ) : tab === "explorer" ? (
          <ExplorerView
            filters={filters}
            onChangeFilters={(next) => {
              setFilters(next);
              setPage(1);
            }}
            subscriptions={overview.subscriptions}
            collections={overview.collections}
            data={papersData}
            loading={papersLoading}
            page={page}
            onChangePage={setPage}
            selectedUids={selectedUids}
            onToggleSelect={(uid) =>
              setSelectedUids((prev) => {
                const next = new Set(prev);
                if (next.has(uid)) next.delete(uid);
                else next.add(uid);
                return next;
              })
            }
            onSelectPage={(uids, checked) =>
              setSelectedUids((prev) => {
                const next = new Set(prev);
                for (const uid of uids) {
                  if (checked) next.add(uid);
                  else next.delete(uid);
                }
                return next;
              })
            }
            onClearSelection={() => setSelectedUids(new Set())}
            onStarPapers={async (uids, starred) => {
              await api.starPapers(uids, starred);
              await Promise.all([loadPapers(), loadOverview()]);
            }}
            onDownloadSelected={async () => {
              await api.downloadPapers({
                uids: Array.from(selectedUids),
                title: `下载已选 ${selectedUids.size} 篇`,
              });
              setShowQueue(true);
            }}
            onDownloadAllFiltered={async () => {
              const { sort: _sort, ...filterBody } = filters;
              await api.downloadPapers({
                filters: filterBody,
                title: `下载全部命中（${papersData?.total ?? 0} 篇）`,
              });
              setShowQueue(true);
            }}
            onDownloadSingle={async (uid, title) => {
              await api.downloadPapers({ uids: [uid], title: `下载：${title.slice(0, 42)}` });
              setShowQueue(true);
            }}
            onExportFiltered={() => {
              const { sort: _sort, ...filterBody } = filters;
              if (selectedUids.size > 0) {
                setExportSpec({
                  defaultName: filters.q.trim() || "selected_papers",
                  countLabel: `已选 ${selectedUids.size} 篇论文`,
                  uids: Array.from(selectedUids),
                });
              } else {
                setExportSpec({
                  defaultName: filters.q.trim() || filters.venues[0] || "filtered_corpus",
                  countLabel: `当前命中 ${papersData?.total ?? 0} 篇论文`,
                  filters: filterBody,
                });
              }
            }}
            onSaveAsCollection={() =>
              setCollectionDraft({
                name: filters.q.trim() || "",
                query_text: filters.q,
                venues: filters.venues,
                tracks: filters.tracks,
                tiers: filters.tiers,
                starred_only: filters.starred_only,
              })
            }
            onOpenFolder={handleOpenFolder}
            searchFocusToken={searchFocusToken}
          />
        ) : (
          <CollectionsView
            collections={overview.collections}
            onCreate={() => setCollectionDraft({})}
            onEdit={(col) => setCollectionDraft(col)}
            onDelete={async (id) => {
              await api.deleteCollection(id);
              await loadOverview();
              notify("已删除专题");
            }}
            onBrowse={(col) => openExplorerWith({ collection_id: col.id })}
            onDownloadMissing={async (col) => {
              try {
                await api.downloadPapers({
                  filters: { ...EMPTY_FILTERS, collection_id: col.id, status: "pending" },
                  title: `补齐专题 PDF · ${col.name}`,
                });
                setShowQueue(true);
              } catch (err) {
                notify(err instanceof Error ? err.message : "该专题下 PDF 已全部在本地");
              }
            }}
            onExport={(col) =>
              setExportSpec({
                defaultName: col.name,
                countLabel: `专题「${col.name}」（${col.matched_papers} 篇）`,
                collectionId: col.id,
              })
            }
            onOpenFolder={handleOpenFolder}
          />
        )}
      </main>

      {showAddVenue && overview && (
        <AddVenueModal
          sources={overview.sources}
          onClose={() => setShowAddVenue(false)}
          onSubmit={async (payload) => {
            await api.createSubscription(payload);
            await loadOverview();
            if (payload.sync_immediately) setShowQueue(true);
            notify(`已订阅 ${payload.spec}`);
          }}
        />
      )}

      {collectionDraft !== null && overview && (
        <CollectionModal
          initial={collectionDraft}
          subscriptions={overview.subscriptions}
          onClose={() => setCollectionDraft(null)}
          onSubmit={async (payload) => {
            if (payload.id) {
              await api.updateCollection(payload.id, payload);
              notify(`已更新专题「${payload.name}」`);
            } else {
              await api.createCollection(payload);
              notify(`已创建专题「${payload.name}」`);
            }
            await loadOverview();
          }}
        />
      )}

      {exportSpec && (
        <ExportCorpusModal
          defaultName={exportSpec.defaultName}
          countLabel={exportSpec.countLabel}
          onClose={() => setExportSpec(null)}
          onExport={async (name, groupBy) => {
            const res = await api.exportCorpus({
              name,
              uids: exportSpec.uids,
              filters: exportSpec.filters,
              group_by: groupBy,
              collection_id: exportSpec.collectionId,
            });
            await loadOverview();
            return res;
          }}
          onOpenFolder={handleOpenFolder}
        />
      )}

      {showQueue && (
        <TaskQueueDrawer
          tasks={tasks}
          onClose={() => setShowQueue(false)}
          onCancel={async (id) => {
            await api.cancelTask(id);
          }}
        />
      )}

      {showSettings && settings && overview && (
        <SettingsModal
          settings={settings}
          auth={overview.auth}
          onClose={() => setShowSettings(false)}
          onSaveSettings={async (updates) => {
            const res = await api.updateSettings(updates);
            setSettings(res.settings);
            notify("设置已保存");
          }}
          onSaveCredentials={async (creds) => {
            await api.updateCredentials(creds);
            await loadOverview();
            notify("凭据已保存");
          }}
        />
      )}

      {toast && (
        <div className="fixed right-6 bottom-6 z-50 rounded-xl bg-[#1F1E1C] px-4 py-2.5 text-[14px] font-medium text-[#FAF9F5] shadow-lg dark:bg-[#F2EFE9] dark:text-[#1F1E1C]">
          {toast}
        </div>
      )}
    </div>
  );
};

const NavTab: React.FC<{
  active: boolean;
  onClick: () => void;
  label: string;
}> = ({ active, onClick, label }) => (
  <button
    type="button"
    onClick={onClick}
    className={`h-9 rounded-lg px-4 text-[15px] font-medium transition ${
      active
        ? "bg-[#EFECE4] text-[#1F1E1C] dark:bg-[#2E2C29] dark:text-[#F2EFE9]"
        : "text-[#6B675E] hover:bg-[#EFECE4]/60 hover:text-[#1F1E1C] dark:text-[#9F9A90] dark:hover:bg-[#2A2825] dark:hover:text-[#F2EFE9]"
    }`}
  >
    {label}
  </button>
);
