import type React from 'react';
import { useEffect, useId, useMemo, useRef, useState } from 'react';
import {
  ArrowDownWideNarrow,
  CalendarDays,
  CheckCircle2,
  CircleAlert,
  Clock3,
  ExternalLink,
  FolderPlus,
  LayoutGrid,
  Loader2,
  Play,
  Plus,
  RefreshCw,
  Star,
  Tag,
  Trash2,
  Wand2,
  X,
} from 'lucide-react';
import { analysisApi } from '../../api/analysis';
import { stocksApi, type WatchlistGroupItem } from '../../api/stocks';
import { Badge, Button, InlineAlert, ScrollArea, StatusDot } from '../common';
import { StockAutocomplete } from '../StockAutocomplete';
import { SmartWatchlistImportModal } from './SmartWatchlistImportModal';
import { DashboardPanelHeader, DashboardStateBlock } from '../dashboard';
import { DailyHistoryPanel } from '../history';
import type { StockBarItem, TaskInfo } from '../../types/analysis';
import { getSentimentColor } from '../../types/analysis';
import { buildDecisionActionLabelMap, getDecisionActionLabel } from '../../utils/decisionAction';
import { formatDateTime } from '../../utils/format';
import { areAssetAwareCodesEquivalent, toAssetAwareCodeKey, type AssetAwareAssetType } from '../../utils/stockCode';
import { truncateStockName } from '../../utils/stockName';
import { useUiLanguage } from '../../contexts/UiLanguageContext';
import type { UiTextKey, UiTextParams } from '../../i18n/uiText';
import { isWatchlistRowPendingAnalysis } from './watchlistRowState';

export type HomeWorkspaceTab = 'watchlist' | 'today' | 'history';
export type WatchlistAnalyzeMode = 'all' | 'pending';

export interface HomeWatchlistRow {
  code: string;
  assetType?: AssetAwareAssetType;
  /**
   * Asset-aware identity key already resolved by HomePage from the stock index
   * registry (canonical for registered indices, e.g. `sh000016` for a raw
   * watchlist string `000016.SH`). Row-selection compares against this key
   * FIRST instead of re-parsing the raw alias, so a canonical selected report
   * always selects its own alias-form row and never a same-code stock row.
   */
  identityKey?: string;
  latestItem?: StockBarItem;
  analyzedToday: boolean;
  isTodayStatusLoading?: boolean;
  isTodayStatusUnknown?: boolean;
  activeTask?: TaskInfo;
}

interface BatchStatus {
  variant: 'success' | 'warning' | 'danger';
  message: string;
}

type WatchlistSignalTone = 'success' | 'warning' | 'danger' | 'info' | 'neutral';

interface WatchlistSignal {
  label: string;
  value: string;
  tone: WatchlistSignalTone;
  pulse?: boolean;
}

interface WatchlistRowSignals {
  change: WatchlistSignal;
  state: WatchlistSignal;
  nextAction: WatchlistSignal;
}

function buildSignalDescription(
  signals: WatchlistSignal[],
  t: (key: UiTextKey, params?: UiTextParams) => string,
) {
  return signals
    .map((signal) => t('watchlist.signalSummaryItem', { label: signal.label, value: signal.value }))
    .join(t('watchlist.signalSummarySeparator'));
}

interface HomeStockWorkspaceProps {
  activeTab: HomeWorkspaceTab;
  onTabChange: (tab: HomeWorkspaceTab) => void;
  watchlistRows: HomeWatchlistRow[];
  watchlistLoading: boolean;
  watchlistActioning: boolean;
  watchlistMessage: string | null;
  onAddToWatchlist: (code: string) => Promise<void>;
  onRemoveFromWatchlist: (code: string) => Promise<void>;
  onRefreshWatchlist: () => Promise<void>;
  onAnalyzeWatchlist: (mode: WatchlistAnalyzeMode) => Promise<void>;
  isBatchAnalyzing: boolean;
  batchStatus: BatchStatus | null;
  todayItems: StockBarItem[];
  isLoadingTodayItems: boolean;
  todayLoadError: boolean;
  watchlistAnalyzedTodayCount: number;
  selectedStockCode?: string;
  selectedAssetType?: AssetAwareAssetType | null;
  selectedRecordId?: number;
  onHistoryItemClick: (recordId: number) => void;
  /** issue #1661 OR-COR-278fd558：日期狀態寄存在 HomePage，抽屜卸載重開不回跳今天 */
  dailyHistoryDate?: string;
  onDailyHistoryDateChange?: (dateKey: string) => void;
  /** issue #1661 OR-COR-278fd558：各日期捲動位置同樣寄存在 HomePage，抽屜重開回到原位置 */
  dailyHistoryScrollMemory?: { current: Record<string, number> };
  /** issue #1661 OR-COM-91cc3feb：最近一份大盤復盤入口（替代舊 MARKET 歷史行） */
  marketReviewEntry?: { id: number; name: string; createdAt?: string } | null;
  onOpenCockpit?: () => void;
  className?: string;
}

function getTaskStatusLabel(task: TaskInfo | undefined, t: (key: UiTextKey, params?: UiTextParams) => string) {
  if (!task) return '';
  if (task.status === 'processing') return t('taskPanel.processing');
  if (task.status === 'pending') return t('taskPanel.pending');
  if (task.status === 'cancel_requested') return t('taskPanel.cancelRequested');
  return task.status;
}

function buildWatchlistRowSignals({
  row,
  canOpenDetail,
  isLatestDetailLoading,
  isLatestDetailUnavailable,
  taskLabel,
  t,
}: {
  row: HomeWatchlistRow;
  canOpenDetail: boolean;
  isLatestDetailLoading: boolean;
  isLatestDetailUnavailable: boolean;
  taskLabel: string;
  t: (key: UiTextKey, params?: UiTextParams) => string;
}): WatchlistRowSignals {
  let change: Omit<WatchlistSignal, 'label'>;
  let state: Omit<WatchlistSignal, 'label'>;
  let nextAction: Omit<WatchlistSignal, 'label'>;

  if (isLatestDetailLoading) {
    change = { value: t('watchlist.changeLoading'), tone: 'info', pulse: true };
    state = { value: t('watchlist.stateLoading'), tone: 'info', pulse: true };
    nextAction = { value: t('watchlist.nextWaitStatus'), tone: 'info', pulse: true };
  } else if (isLatestDetailUnavailable) {
    change = { value: t('watchlist.changeUnknown'), tone: 'warning' };
    state = { value: t('watchlist.stateUnknown'), tone: 'warning' };
    nextAction = { value: t('watchlist.nextRefresh'), tone: 'warning' };
  } else {
    if (row.analyzedToday) {
      change = { value: t('watchlist.changeAnalyzedToday'), tone: 'success' };
      state = { value: t('watchlist.stateAnalyzed'), tone: 'success' };
      nextAction = {
        value: canOpenDetail ? t('watchlist.nextOpenLatest') : t('watchlist.nextRefresh'),
        tone: canOpenDetail ? 'success' : 'warning',
      };
    } else if (row.latestItem) {
      change = { value: t('watchlist.changeHasLatest'), tone: 'info' };
      state = { value: t('watchlist.statePending'), tone: 'warning' };
      nextAction = { value: t('watchlist.nextAnalyze'), tone: 'warning' };
    } else {
      change = { value: t('watchlist.changeNoReport'), tone: 'neutral' };
      state = { value: t('watchlist.statePending'), tone: 'warning' };
      nextAction = { value: t('watchlist.nextAnalyze'), tone: 'warning' };
    }
  }

  if (row.activeTask) {
    state = {
      value: t('watchlist.stateTask', { status: taskLabel }),
      tone: row.activeTask.status === 'processing' ? 'info' : 'neutral',
      pulse: row.activeTask.status === 'processing',
    };
    nextAction = {
      value: t('watchlist.nextWaitTask'),
      tone: row.activeTask.status === 'processing' ? 'info' : 'neutral',
      pulse: row.activeTask.status === 'processing',
    };
  }

  return {
    change: { label: t('watchlist.change'), ...change },
    state: { label: t('watchlist.state'), ...state },
    nextAction: { label: t('watchlist.nextAction'), ...nextAction },
  };
}

function rowHasSelectedIdentity(
  row: HomeWatchlistRow,
  selectedStockCode: string | null | undefined,
  selectedAssetType: AssetAwareAssetType | null | undefined,
): boolean {
  // The registry-derived canonical identity (HomePage) wins: an alias-form raw
  // watchlist code (e.g. `000016.SH`) whose identityKey is `sh000016` must
  // match the canonical selected report without re-parsing the raw alias, and
  // must never fold with the bare `000016` stock row.
  if (row.identityKey) {
    return toAssetAwareCodeKey(selectedStockCode, selectedAssetType) === row.identityKey;
  }
  return areAssetAwareCodesEquivalent(selectedStockCode, selectedAssetType, row.code, row.assetType);
}

const ScoreBadge: React.FC<{ item?: StockBarItem }> = ({ item }) => {
  const { t } = useUiLanguage();
  const score = typeof item?.sentimentScore === 'number' ? item.sentimentScore : null;
  const color = score !== null ? getSentimentColor(score) : null;
  if (score === null || !color) {
    return <span className="text-[11px] text-muted-text">{t('common.noData')}</span>;
  }

  const actionLabels = buildDecisionActionLabelMap(t);
  const operationLabel = getDecisionActionLabel(
    item?.action,
    item?.actionLabel,
    item?.operationAdvice,
    t('history.sentiment'),
    actionLabels,
  );

  return (
    <Badge
      variant="default"
      size="sm"
      className="shrink-0 shadow-none text-[11px] font-semibold leading-none"
      style={{
        color,
        borderColor: `${color}30`,
        backgroundColor: `${color}10`,
      }}
    >
      {operationLabel} {score}
    </Badge>
  );
};

function getYahooTwQuoteUrl(code: string): string | null {
  const upper = code.trim().toUpperCase();
  if (upper.endsWith('.TW') || upper.endsWith('.TWO')) {
    return `https://tw.stock.yahoo.com/quote/${encodeURIComponent(upper)}`;
  }
  return null;
}

const GROUP_COLOR_CLASSES: Record<string, string> = {
  sky: 'border-sky-500/40 bg-sky-500/12 text-sky-600 dark:text-sky-300',
  rose: 'border-rose-500/40 bg-rose-500/12 text-rose-600 dark:text-rose-300',
  amber: 'border-amber-500/40 bg-amber-500/12 text-amber-700 dark:text-amber-300',
  violet: 'border-violet-500/40 bg-violet-500/12 text-violet-600 dark:text-violet-300',
  green: 'border-green-500/40 bg-green-500/12 text-green-600 dark:text-green-400',
  cyan: 'border-cyan-500/40 bg-cyan-500/12 text-cyan-600 dark:text-cyan-300',
  orange: 'border-orange-500/40 bg-orange-500/12 text-orange-600 dark:text-orange-300',
};

const GROUP_COLOR_CHOICES = ['sky', 'rose', 'amber', 'violet', 'green', 'orange'] as const;

function getStockGroupIds(code: string, stockGroupMap: Record<string, number[]>): number[] {
  const upper = code.trim().toUpperCase();
  const base = upper.includes('.') ? upper.split('.')[0] : upper;
  return stockGroupMap[upper] ?? stockGroupMap[base] ?? [];
}

const WatchlistRowItem: React.FC<{
  row: HomeWatchlistRow;
  onRemove: (code: string) => Promise<void>;
  onOpenDetail: (row: HomeWatchlistRow) => void;
  disabled: boolean;
  selected: boolean;
  groups: WatchlistGroupItem[];
  assignedGroupIds: number[];
  onToggleGroup: (code: string, groupId: number) => Promise<void>;
}> = ({ row, onRemove, onOpenDetail, disabled, selected, groups, assignedGroupIds, onToggleGroup }) => {
  const { t } = useUiLanguage();
  const signalDescriptionId = useId();
  const [tagPickerOpen, setTagPickerOpen] = useState(false);
  const taskLabel = getTaskStatusLabel(row.activeTask, t);
  const isLatestDetailLoading = Boolean(row.isTodayStatusLoading);
  const isLatestDetailUnavailable = !isLatestDetailLoading && Boolean(row.isTodayStatusUnknown);
  const item = isLatestDetailLoading || isLatestDetailUnavailable ? undefined : row.latestItem;
  const stockName = row.latestItem?.stockName || row.code;
  const canOpenDetail = typeof item?.id === 'number';
  const yahooUrl = getYahooTwQuoteUrl(row.code);
  const assignedGroups = groups.filter((g) => assignedGroupIds.includes(g.id));
  const signals = buildWatchlistRowSignals({
    row,
    canOpenDetail,
    isLatestDetailLoading,
    isLatestDetailUnavailable,
    taskLabel,
    t,
  });
  const signalDescription = buildSignalDescription([signals.change, signals.state, signals.nextAction], t);

  const handleOpenDetail = () => {
    onOpenDetail(row);
  };

  return (
    <div
      className={`home-subpanel group flex min-w-0 flex-col gap-1.5 px-2.5 py-2 text-left transition-colors ${
        selected
          ? 'border-primary/40 bg-primary/10'
          : 'hover:border-subtle-hover hover:bg-base/65'
      }`}
      data-testid={`watchlist-row-${row.code}`}
    >
      <div className="grid min-w-0 grid-cols-[minmax(0,1fr)_auto] items-center gap-1.5">
        <button
          type="button"
          aria-pressed={selected}
          aria-label={canOpenDetail
            ? t('watchlist.openLatestDetailAria', { code: row.code })
            : isLatestDetailLoading
              ? t('watchlist.latestDetailLoadingAria', { code: row.code })
              : isLatestDetailUnavailable
                ? t('watchlist.latestDetailUnavailableAria', { code: row.code })
              : t('watchlist.noLatestDetailAria', { code: row.code })}
          aria-describedby={signalDescriptionId}
          className="min-w-0 cursor-pointer rounded-md text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan/30"
          onClick={handleOpenDetail}
        >
          <span id={signalDescriptionId} className="sr-only">
            {signalDescription}
          </span>
          <div className="flex min-w-0 items-center gap-1.5">
            <span className="truncate text-[13px] font-semibold text-foreground">
              {truncateStockName(stockName)}
            </span>
            {row.activeTask ? (
              <StatusDot
                tone={row.activeTask.status === 'processing' ? 'info' : 'neutral'}
                pulse={row.activeTask.status === 'processing'}
                className="h-1.5 w-1.5 shrink-0"
              />
            ) : row.isTodayStatusLoading ? (
              <Loader2 className="h-3 w-3 shrink-0 animate-spin text-muted-text" aria-label={t('watchlist.todayStatusLoading')} />
            ) : row.isTodayStatusUnknown ? (
              <CircleAlert className="h-3 w-3 shrink-0 text-warning" aria-label={t('watchlist.todayStatusUnavailable')} />
            ) : row.analyzedToday ? (
              <CheckCircle2 className="h-3 w-3 shrink-0 text-success" aria-label={t('watchlist.analyzedToday')} />
            ) : (
              <Clock3 className="h-3 w-3 shrink-0 text-muted-text" aria-label={t('watchlist.notAnalyzedToday')} />
            )}
          </div>
          <div className="mt-0.5 flex min-w-0 items-center gap-1.5 text-[11px] text-secondary-text">
            <span className="shrink-0 font-mono">{row.code}</span>
            {row.activeTask ? (
              <span className="truncate text-primary">{t('watchlist.taskRunning', { status: taskLabel })}</span>
            ) : item?.lastAnalysisTime ? (
              <span className="truncate text-muted-text">{formatDateTime(item.lastAnalysisTime)}</span>
            ) : (
              <span className={`truncate ${isLatestDetailLoading ? 'text-muted-text' : 'text-warning'}`}>
                {signals.state.value}
              </span>
            )}
          </div>
        </button>
        <div className="flex shrink-0 items-center gap-0.5">
          <ScoreBadge item={item} />
          <button
            type="button"
            title="設定自選分類"
            aria-label={`分類 ${row.code}`}
            onClick={() => setTagPickerOpen((prev) => !prev)}
            className={`inline-flex h-6 w-6 items-center justify-center rounded-md transition-colors ${
              tagPickerOpen || assignedGroups.length > 0
                ? 'bg-primary/12 text-primary'
                : 'text-muted-text hover:bg-hover hover:text-foreground'
            }`}
          >
            <Tag className="h-3 w-3" aria-hidden="true" />
          </button>
          {yahooUrl ? (
            <a
              href={yahooUrl}
              target="_blank"
              rel="noreferrer"
              title="Yahoo 奇摩股市"
              aria-label={`Yahoo 奇摩股市 ${row.code}`}
              className="inline-flex h-6 w-6 items-center justify-center rounded-md text-muted-text transition-colors hover:bg-hover hover:text-violet-500"
            >
              <ExternalLink className="h-3 w-3" aria-hidden="true" />
            </a>
          ) : null}
          <Button
            type="button"
            variant="ghost"
            size="xsm"
            className="h-6 w-6 px-0"
            disabled={disabled}
            aria-label={t('watchlist.removeAria', { code: row.code })}
            onClick={() => void onRemove(row.code)}
          >
            <Trash2 className="h-3 w-3 text-danger" aria-hidden="true" />
          </Button>
        </div>
      </div>

      {assignedGroups.length > 0 && !tagPickerOpen ? (
        <div className="flex flex-wrap gap-1">
          {assignedGroups.map((g) => (
            <span
              key={g.id}
              className={`inline-flex items-center rounded-md border px-1.5 py-0.5 text-[10px] font-semibold leading-none ${
                GROUP_COLOR_CLASSES[g.color] ?? GROUP_COLOR_CLASSES.sky
              }`}
            >
              {g.name}
            </span>
          ))}
        </div>
      ) : null}

      {tagPickerOpen && groups.length > 0 ? (
        <div className="flex flex-wrap items-center gap-1 border-t border-subtle/70 pt-1.5">
          {groups.map((g) => {
            const active = assignedGroupIds.includes(g.id);
            return (
              <button
                key={g.id}
                type="button"
                onClick={() => void onToggleGroup(row.code, g.id)}
                className={`inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-[10px] font-semibold transition-colors ${
                  active
                    ? (GROUP_COLOR_CLASSES[g.color] ?? GROUP_COLOR_CLASSES.sky)
                    : 'border-subtle bg-base/50 text-muted-text hover:text-foreground'
                }`}
              >
                <span>{active ? '✓' : '+'}</span>
                <span>{g.name}</span>
              </button>
            );
          })}
        </div>
      ) : null}
    </div>
  );
};

const TodayItem: React.FC<{ item: StockBarItem; onClick: (recordId: number) => void }> = ({ item, onClick }) => {
  const stockName = item.stockName || item.stockCode;

  return (
    <button
      type="button"
      className="home-subpanel grid w-full min-w-0 grid-cols-[minmax(0,1fr)_auto] items-center gap-2 px-3 py-2.5 text-left"
      onClick={() => onClick(item.id)}
    >
      <div className="min-w-0">
        <span className="block truncate text-sm font-semibold text-foreground">
          {truncateStockName(stockName)}
        </span>
        <span className="mt-1 block truncate font-mono text-[11px] text-secondary-text">
          {item.stockCode}
        </span>
      </div>
      <ScoreBadge item={item} />
    </button>
  );
};

export const HomeStockWorkspace: React.FC<HomeStockWorkspaceProps> = ({
  activeTab,
  onTabChange,
  watchlistRows,
  watchlistLoading,
  watchlistActioning,
  watchlistMessage,
  onAddToWatchlist,
  onRemoveFromWatchlist,
  onRefreshWatchlist,
  onAnalyzeWatchlist,
  isBatchAnalyzing,
  batchStatus,
  todayItems,
  isLoadingTodayItems,
  todayLoadError,
  watchlistAnalyzedTodayCount,
  selectedStockCode,
  selectedAssetType,
  selectedRecordId,
  onHistoryItemClick,
  dailyHistoryDate,
  onDailyHistoryDateChange,
  dailyHistoryScrollMemory,
  marketReviewEntry = null,
  onOpenCockpit,
  className = '',
}) => {
  const { t } = useUiLanguage();
  const [draftCode, setDraftCode] = useState('');
  const [smartImportOpen, setSmartImportOpen] = useState(false);
  const [groups, setGroups] = useState<WatchlistGroupItem[]>([]);
  const [stockGroupMap, setStockGroupMap] = useState<Record<string, number[]>>({});
  const [activeGroupFilter, setActiveGroupFilter] = useState<'all' | 'ungrouped' | number>('all');
  const [addingGroup, setAddingGroup] = useState(false);
  const [newGroupName, setNewGroupName] = useState('');
  const [newGroupColor, setNewGroupColor] = useState<(typeof GROUP_COLOR_CHOICES)[number]>('sky');
  const [groupFeedback, setGroupFeedback] = useState<string | null>(null);
  const [analyzingGroup, setAnalyzingGroup] = useState(false);
  const watchlistViewportRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    let active = true;
    stocksApi.getWatchlistGroups()
      .then((res) => {
        if (!active) return;
        setGroups(res.groups);
        setStockGroupMap(res.stockGroupMap);
      })
      .catch(() => {
        // Best-effort; sidebar still works even if groups API is unavailable.
      });
    return () => {
      active = false;
    };
  }, []);

  const handleToggleStockGroup = async (code: string, groupId: number) => {
    try {
      const res = await stocksApi.assignWatchlistStockGroups({
        stockCode: code,
        toggleGroupId: groupId,
      });
      setGroups(res.groups);
      setStockGroupMap(res.stockGroupMap);
    } catch {
      setGroupFeedback('更新分類失敗，請重試');
    }
  };

  const handleCreateGroup = async (event: React.FormEvent) => {
    event.preventDefault();
    const clean = newGroupName.trim();
    if (!clean) return;
    try {
      const res = await stocksApi.createWatchlistGroup(clean, newGroupColor);
      setGroups(res.groups);
      setStockGroupMap(res.stockGroupMap);
      setNewGroupName('');
      setAddingGroup(false);
      if (res.createdId) setActiveGroupFilter(res.createdId);
      setGroupFeedback(`已新增分類「${clean}」`);
    } catch {
      setGroupFeedback('新增分類失敗（名稱可能已存在）');
    }
  };

  const handleDeleteActiveGroup = async (groupId: number, groupName: string) => {
    try {
      const res = await stocksApi.deleteWatchlistGroup(groupId);
      setGroups(res.groups);
      setStockGroupMap(res.stockGroupMap);
      if (activeGroupFilter === groupId) setActiveGroupFilter('all');
      setGroupFeedback(`已刪除分類「${groupName}」（自選股本體未移除）`);
    } catch {
      setGroupFeedback('刪除分類失敗');
    }
  };

  const visibleWatchlistRows = useMemo(() => {
    if (activeGroupFilter === 'all') return watchlistRows;
    if (activeGroupFilter === 'ungrouped') {
      return watchlistRows.filter((r) => getStockGroupIds(r.code, stockGroupMap).length === 0);
    }
    return watchlistRows.filter((r) => getStockGroupIds(r.code, stockGroupMap).includes(activeGroupFilter));
  }, [activeGroupFilter, stockGroupMap, watchlistRows]);

  const ungroupedCount = useMemo(
    () => watchlistRows.filter((r) => getStockGroupIds(r.code, stockGroupMap).length === 0).length,
    [stockGroupMap, watchlistRows],
  );

  const handleAnalyzeActiveGroup = async () => {
    const codes = visibleWatchlistRows.map((r) => r.code);
    if (!codes.length || analyzingGroup) return;
    setAnalyzingGroup(true);
    try {
      await analysisApi.analyzeAsync({
        stockCodes: codes.slice(0, 50),
        reportType: 'detailed',
        forceRefresh: false,
        selectionSource: 'manual',
      });
      setGroupFeedback(`已送出本分類 ${codes.length} 檔分析任務`);
      await onRefreshWatchlist();
    } catch {
      setGroupFeedback('送出本分類分析失敗');
    } finally {
      setAnalyzingGroup(false);
    }
  };
  const pendingScrollToBottomRef = useRef(false);
  // PR #2312: the notice carries the *triggering row's own* identity
  // (code + assetType). Reusing the candidate row's assetType for the notice
  // code would let an index row and a same-code stock row cross-match (e.g.
  // notice code ``000016.SH`` classified with the stock row's asset type folds
  // to stock ``000016`` and attaches to the wrong row).
  const [workspaceNotice, setWorkspaceNotice] = useState<{ code: string; assetType: AssetAwareAssetType } | null>(null);
  const pendingWatchlistCount = watchlistRows.filter(isWatchlistRowPendingAnalysis).length;
  const isTodayStatusUnavailable = watchlistRows.some((row) => row.isTodayStatusLoading || row.isTodayStatusUnknown);
  const topTodayItem = todayItems[0];
  const tabs: Array<{ key: HomeWorkspaceTab; label: string }> = [
    { key: 'history', label: t('watchlist.tabHistory') },
    { key: 'watchlist', label: t('watchlist.tabWatchlist') },
    { key: 'today', label: t('watchlist.tabToday') },
  ];

  const statusClassName = useMemo(() => {
    if (!batchStatus) return '';
    if (batchStatus.variant === 'danger') return 'border-danger/30 bg-danger/10 text-danger';
    if (batchStatus.variant === 'warning') return 'border-warning/30 bg-warning/10 text-warning';
    return 'border-success/30 bg-success/10 text-success';
  }, [batchStatus]);

  const visibleWorkspaceNotice = useMemo(() => {
    if (!workspaceNotice) return null;
    const row = watchlistRows.find(
      (item) => areAssetAwareCodesEquivalent(item.code, item.assetType, workspaceNotice.code, workspaceNotice.assetType),
    );
    if (!row) return null;
    if (row.isTodayStatusLoading) {
      return { message: t('watchlist.latestDetailLoading') };
    }
    if (row.isTodayStatusUnknown) {
      return { message: t('watchlist.latestDetailUnavailable') };
    }
    if (row.latestItem) return null;
    return { message: t('watchlist.noLatestDetail') };
  }, [t, watchlistRows, workspaceNotice]);

  useEffect(() => {
    if (!pendingScrollToBottomRef.current || activeTab !== 'watchlist') return;
    const viewport = watchlistViewportRef.current;
    if (!viewport) return;
    pendingScrollToBottomRef.current = false;
    viewport.scrollTo({ top: viewport.scrollHeight, behavior: 'smooth' });
  }, [activeTab, watchlistRows.length]);

  const submitWatchlistCode = (rawCode: string) => {
    const code = rawCode.trim();
    if (!code || watchlistActioning) return;
    setWorkspaceNotice(null);
    pendingScrollToBottomRef.current = true;
    void onAddToWatchlist(code).then(() => setDraftCode(''));
  };

  const handleAddSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    submitWatchlistCode(draftCode);
  };

  const handleWatchlistRowOpen = (row: HomeWatchlistRow) => {
    if (row.isTodayStatusLoading || row.isTodayStatusUnknown) {
      setWorkspaceNotice({ code: row.code, assetType: row.assetType ?? 'stock' });
      return;
    }
    const recordId = row.latestItem?.id;
    if (typeof recordId === 'number') {
      setWorkspaceNotice(null);
      onHistoryItemClick(recordId);
      return;
    }
    setWorkspaceNotice({ code: row.code, assetType: row.assetType ?? 'stock' });
  };

  const renderTabs = (
    <div className="grid grid-cols-3 gap-1 rounded-xl border border-subtle bg-base/40 p-1">
      {tabs.map((tab) => {
        const selected = activeTab === tab.key;
        return (
          <button
            key={tab.key}
            type="button"
            aria-pressed={selected}
            className={`h-8 rounded-lg px-2 text-xs font-medium transition-colors ${
              selected ? 'bg-primary/15 text-primary shadow-inner' : 'text-secondary-text hover:bg-hover hover:text-foreground'
            }`}
            onClick={() => {
              setWorkspaceNotice(null);
              onTabChange(tab.key);
            }}
          >
            {tab.label}
          </button>
        );
      })}
    </div>
  );

  if (activeTab === 'history') {
    return (
      <div
        data-testid="home-stock-workspace"
        className={`home-stock-scroll-shell flex min-h-0 flex-1 flex-col gap-2 ${className}`}
      >
        {renderTabs}
        {/*
          issue #1661（G1a 方案一）：歷史區 = 日期選擇器 + 當日每股最新結果輕量清單 +
          行內下鑽。唯讀視圖（不重用「刪除該股票全部歷史」操作），選中高亮與完整報告
          下鑽複用既有選中/報告載入鏈路。
        */}
        <DailyHistoryPanel
          selectedRecordId={selectedRecordId}
          onSelectRecord={onHistoryItemClick}
          dateKey={dailyHistoryDate}
          onDateKeyChange={onDailyHistoryDateChange}
          scrollMemory={dailyHistoryScrollMemory}
          marketReviewEntry={marketReviewEntry}
          className="flex-1"
        />
      </div>
    );
  }

  return (
    <aside
      data-testid="home-stock-workspace"
      className={`glass-card home-stock-scroll-shell flex min-h-0 flex-1 flex-col ${className}`}
    >
      <div className="space-y-2.5 border-b border-subtle px-3 py-3 sm:px-4">
        {renderTabs}

        {activeTab === 'watchlist' ? (
          <>
            <div className="space-y-2">
              <div className="flex items-center justify-between gap-2">
                <div className="flex min-w-0 items-center gap-1.5">
                  <Star className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
                  <span className="whitespace-nowrap text-sm font-semibold text-foreground">{t('watchlist.title')}</span>
                  <span className="whitespace-nowrap text-[11px] font-mono text-muted-text">
                    {t('common.itemsCount', { count: watchlistRows.length })}
                  </span>
                </div>
                <Button
                  type="button"
                  variant="ghost"
                  size="xsm"
                  className="h-7 w-7 shrink-0 px-0"
                  disabled={watchlistLoading}
                  onClick={() => {
                    setWorkspaceNotice(null);
                    void onRefreshWatchlist();
                  }}
                  aria-label={t('watchlist.refreshAria')}
                >
                  <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                </Button>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setSmartImportOpen(true)}
                  className="inline-flex h-7 items-center gap-1 whitespace-nowrap rounded-lg border border-violet-500/35 bg-violet-500/10 px-2 text-[11px] font-semibold text-violet-600 transition-colors hover:bg-violet-500/20 dark:text-violet-300"
                  title="AI 聰明匯入（散亂文字／截圖／檔案）"
                >
                  <Wand2 className="h-3 w-3" aria-hidden="true" />
                  AI匯入
                </button>
                {onOpenCockpit ? (
                  <button
                    type="button"
                    onClick={onOpenCockpit}
                    className="inline-flex h-7 items-center gap-1 whitespace-nowrap rounded-lg border border-primary/35 bg-primary/10 px-2 text-[11px] font-semibold text-primary transition-colors hover:bg-primary/20"
                  >
                    <LayoutGrid className="h-3 w-3" aria-hidden="true" />
                    戰情室
                  </button>
                ) : (
                  <a
                    href="/watchlist"
                    className="inline-flex h-7 items-center gap-1 whitespace-nowrap rounded-lg border border-primary/35 bg-primary/10 px-2 text-[11px] font-semibold text-primary transition-colors hover:bg-primary/20"
                  >
                    <LayoutGrid className="h-3 w-3" aria-hidden="true" />
                    戰情室
                  </a>
                )}
                <button
                  type="button"
                  onClick={() => setAddingGroup((prev) => !prev)}
                  className="inline-flex h-7 items-center gap-1 whitespace-nowrap rounded-lg border border-subtle bg-base/55 px-2 text-[11px] font-semibold text-secondary-text transition-colors hover:border-primary/40 hover:text-foreground"
                >
                  <FolderPlus className="h-3 w-3" aria-hidden="true" />
                  新增分類
                </button>
              </div>
            </div>

            {/* Watchlist Category Filter Strip */}
            <div className="flex flex-wrap items-center gap-1">
              <button
                type="button"
                onClick={() => setActiveGroupFilter('all')}
                className={`inline-flex h-6 items-center gap-1 rounded-lg border px-2 text-[11px] font-semibold transition-colors ${
                  activeGroupFilter === 'all'
                    ? 'border-primary/50 bg-primary/15 text-primary'
                    : 'border-subtle bg-base/45 text-secondary-text hover:text-foreground'
                }`}
              >
                <span>全部</span>
                <span className="font-mono text-[10px] opacity-80">{watchlistRows.length}</span>
              </button>
              {groups.map((g) => {
                const count = watchlistRows.filter((r) => getStockGroupIds(r.code, stockGroupMap).includes(g.id)).length;
                const active = activeGroupFilter === g.id;
                return (
                  <span key={g.id} className="inline-flex items-center">
                    <button
                      type="button"
                      onClick={() => setActiveGroupFilter(g.id)}
                      className={`inline-flex h-6 items-center gap-1 rounded-lg border px-2 text-[11px] font-semibold transition-colors ${
                        active
                          ? (GROUP_COLOR_CLASSES[g.color] ?? GROUP_COLOR_CLASSES.sky)
                          : 'border-subtle bg-base/45 text-secondary-text hover:text-foreground'
                      }`}
                    >
                      <span>{g.name}</span>
                      <span className="font-mono text-[10px] opacity-80">{count}</span>
                    </button>
                    {active ? (
                      <button
                        type="button"
                        title={`刪除分類「${g.name}」`}
                        onClick={() => void handleDeleteActiveGroup(g.id, g.name)}
                        className="ml-0.5 inline-flex h-5 w-5 items-center justify-center rounded text-muted-text hover:text-danger"
                      >
                        <X className="h-3 w-3" />
                      </button>
                    ) : null}
                  </span>
                );
              })}
              <button
                type="button"
                onClick={() => setActiveGroupFilter('ungrouped')}
                className={`inline-flex h-6 items-center gap-1 rounded-lg border px-2 text-[11px] font-semibold transition-colors ${
                  activeGroupFilter === 'ungrouped'
                    ? 'border-primary/50 bg-primary/15 text-primary'
                    : 'border-subtle bg-base/45 text-secondary-text hover:text-foreground'
                }`}
              >
                <span>未分類</span>
                <span className="font-mono text-[10px] opacity-80">{ungroupedCount}</span>
              </button>
            </div>

            {addingGroup ? (
              <form onSubmit={(e) => void handleCreateGroup(e)} className="space-y-1.5 rounded-xl border border-subtle bg-base/55 p-2">
                <div className="flex items-center gap-1.5">
                  <input
                    type="text"
                    value={newGroupName}
                    onChange={(e) => setNewGroupName(e.target.value)}
                    placeholder="分類名稱，如 AI半導體"
                    maxLength={24}
                    className="h-7 min-w-0 flex-1 rounded-lg border border-subtle bg-card px-2 text-xs text-foreground focus:border-primary/50 focus:outline-none"
                  />
                  <button
                    type="submit"
                    className="h-7 rounded-lg bg-primary px-2.5 text-xs font-bold text-primary-foreground"
                  >
                    建立
                  </button>
                </div>
                <div className="flex items-center gap-1.5">
                  {GROUP_COLOR_CHOICES.map((c) => (
                    <button
                      key={c}
                      type="button"
                      onClick={() => setNewGroupColor(c)}
                      className={`rounded-md border px-1.5 py-0.5 text-[10px] font-semibold ${
                        GROUP_COLOR_CLASSES[c]
                      } ${newGroupColor === c ? 'ring-2 ring-primary/50' : 'opacity-65'}`}
                    >
                      {c}
                    </button>
                  ))}
                </div>
              </form>
            ) : null}

            {groupFeedback ? (
              <div className="flex items-center justify-between gap-2 rounded-lg border border-primary/25 bg-primary/10 px-2.5 py-1 text-[11px] text-primary">
                <span className="truncate">{groupFeedback}</span>
                <button type="button" onClick={() => setGroupFeedback(null)}>
                  <X className="h-3 w-3" />
                </button>
              </div>
            ) : null}

            <div className="flex flex-wrap gap-1.5">
              <Badge variant="default" className="gap-1 shadow-none text-[11px]">
                {t('watchlist.todayCoverage')} {watchlistAnalyzedTodayCount}/{watchlistRows.length}
              </Badge>
              <Badge variant="default" className="gap-1 shadow-none text-[11px]">
                {t('watchlist.pendingToday')} {pendingWatchlistCount}
              </Badge>
              {activeGroupFilter !== 'all' && visibleWatchlistRows.length > 0 ? (
                <button
                  type="button"
                  disabled={analyzingGroup}
                  onClick={() => void handleAnalyzeActiveGroup()}
                  className="inline-flex items-center gap-1 rounded-md border border-primary/40 bg-primary/12 px-2 py-0.5 text-[11px] font-bold text-primary hover:bg-primary/20"
                >
                  <Play className="h-3 w-3" />
                  分析本分類 ({visibleWatchlistRows.length})
                </button>
              ) : null}
            </div>
            <div className="flex flex-wrap gap-2">
              <Button
                type="button"
                size="sm"
                variant="home-action-ai"
                className="h-8 flex-1 whitespace-nowrap px-2 text-xs sm:flex-none"
                disabled={watchlistLoading || watchlistRows.length === 0 || isBatchAnalyzing}
                isLoading={isBatchAnalyzing}
                loadingText={t('watchlist.submitting')}
                onClick={() => void onAnalyzeWatchlist('all')}
              >
                <Play className="h-4 w-4" aria-hidden="true" />
                {t('watchlist.analyzeAll')}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="home-action-report"
                className="h-8 flex-1 whitespace-nowrap px-2 text-xs sm:flex-none"
                disabled={watchlistLoading || pendingWatchlistCount === 0 || isTodayStatusUnavailable || isBatchAnalyzing}
                onClick={() => void onAnalyzeWatchlist('pending')}
              >
                <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                {t('watchlist.analyzePending')}
              </Button>
            </div>
            <form className="grid grid-cols-[minmax(0,1fr)_auto] gap-2" onSubmit={handleAddSubmit}>
              <StockAutocomplete
                value={draftCode}
                onChange={setDraftCode}
                onSubmit={(code) => submitWatchlistCode(code)}
                placeholder={t('watchlist.addPlaceholder')}
                ariaLabel={t('watchlist.addPlaceholder')}
                className="h-8 rounded-lg px-3 text-xs"
                disabled={watchlistActioning}
                dropdownMinWidth={280}
              />
              <Button
                type="submit"
                size="sm"
                variant="secondary"
                className="h-8 w-8 px-0"
                disabled={!draftCode.trim() || watchlistActioning}
                isLoading={watchlistActioning}
                aria-label={t('watchlist.add')}
              >
                <Plus className="h-4 w-4" aria-hidden="true" />
              </Button>
            </form>
            {batchStatus ? (
              <div className={`rounded-xl border px-3 py-2 text-xs ${statusClassName}`}>
                {batchStatus.message}
              </div>
            ) : null}
            {watchlistMessage ? (
              <div className="rounded-xl border border-subtle bg-base/35 px-3 py-2 text-xs text-secondary-text">
                {watchlistMessage}
              </div>
            ) : null}
            {visibleWorkspaceNotice ? (
              <InlineAlert
                variant="warning"
                message={visibleWorkspaceNotice.message}
                className="rounded-xl px-3 py-2 text-xs shadow-none"
              />
            ) : null}
          </>
        ) : (
          <>
            <DashboardPanelHeader
              className="mb-0"
              title={t('watchlist.todayTitle')}
              titleClassName="text-sm font-medium"
              leading={<CalendarDays className="h-4 w-4 text-cyan" aria-hidden="true" />}
              actions={<span className="text-[11px] text-muted-text">{t('common.itemsCount', { count: todayItems.length })}</span>}
            />
            <div className="flex flex-wrap gap-1.5">
              <Badge variant="default" className="gap-1 shadow-none text-[11px]">
                {t('watchlist.watchlistCoverage')} {watchlistAnalyzedTodayCount}/{watchlistRows.length}
              </Badge>
              <Badge variant="default" className="gap-1 shadow-none text-[11px]">
                {t('watchlist.topScore')} {topTodayItem?.sentimentScore ?? '-'}
              </Badge>
            </div>
          </>
        )}
      </div>

      <ScrollArea
        viewportRef={watchlistViewportRef}
        viewportClassName="px-3 py-3 sm:px-4 overscroll-y-contain touch-pan-y"
        className="min-h-0 flex-1"
        testId="home-stock-workspace-scroll"
      >
        {activeTab === 'watchlist' ? (
          watchlistLoading ? (
            <DashboardStateBlock loading compact title={t('watchlist.loading')} />
          ) : watchlistRows.length === 0 ? (
            <DashboardStateBlock
              compact
              title={t('watchlist.emptyTitle')}
              description={t('watchlist.emptyDescription')}
            />
          ) : (
            <div className="space-y-1.5">
              <div className="flex items-center gap-2 text-[11px] text-muted-text">
                <ArrowDownWideNarrow className="h-3.5 w-3.5" aria-hidden="true" />
                {t('watchlist.listHint')}
              </div>
              {visibleWatchlistRows.length === 0 ? (
                <div className="rounded-xl border border-subtle bg-base/40 px-3 py-5 text-center text-xs text-secondary-text">
                  此分類目前尚無個股，點擊各股右側「🏷️」即可快速歸類到此分類。
                </div>
              ) : (
                visibleWatchlistRows.map((row) => (
                  <WatchlistRowItem
                    key={row.code}
                    row={row}
                    groups={groups}
                    assignedGroupIds={getStockGroupIds(row.code, stockGroupMap)}
                    onToggleGroup={handleToggleStockGroup}
                    onRemove={async (code) => {
                      setWorkspaceNotice(null);
                      await onRemoveFromWatchlist(code);
                    }}
                    onOpenDetail={handleWatchlistRowOpen}
                    disabled={watchlistActioning}
                    selected={
                      (typeof selectedRecordId === 'number' && selectedRecordId === row.latestItem?.id)
                      || (
                        Boolean(selectedStockCode)
                        && (
                          rowHasSelectedIdentity(row, selectedStockCode, selectedAssetType)
                          || areAssetAwareCodesEquivalent(selectedStockCode ?? '', selectedAssetType, row.latestItem?.stockCode ?? '', row.latestItem?.assetType)
                        )
                      )
                    }
                  />
                ))
              )}
            </div>
          )
        ) : isLoadingTodayItems ? (
          <DashboardStateBlock loading compact title={t('watchlist.loading')} />
        ) : todayLoadError ? (
          <DashboardStateBlock
            compact
            title={t('watchlist.todayLoadErrorTitle')}
            description={t('watchlist.todayLoadErrorDescription')}
          />
        ) : todayItems.length === 0 ? (
          <DashboardStateBlock
            compact
            title={t('watchlist.todayEmptyTitle')}
            description={t('watchlist.todayEmptyDescription')}
          />
        ) : (
          <div className="space-y-2">
            <div className="flex items-center gap-2 text-[11px] text-muted-text">
              <ArrowDownWideNarrow className="h-3.5 w-3.5" aria-hidden="true" />
              {t('watchlist.todaySortHint')}
            </div>
            {todayItems.map((item) => (
              <TodayItem key={`${item.stockCode}-${item.id}`} item={item} onClick={onHistoryItemClick} />
            ))}
          </div>
        )}
      </ScrollArea>

      <SmartWatchlistImportModal
        open={smartImportOpen}
        onClose={() => setSmartImportOpen(false)}
        onImported={async () => {
          await onRefreshWatchlist();
        }}
      />
    </aside>
  );
};

export default HomeStockWorkspace;
