import type React from 'react';
import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useTheme } from 'next-themes';
import {
  Activity,
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  Bell,
  CheckCircle2,
  Clock3,
  Columns3,
  Cpu,
  Crosshair,
  Download,
  ExternalLink,
  FileText,
  FolderPlus,
  LayoutGrid,
  Loader2,
  Play,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Table2,
  Tag,
  Target,
  Trash2,
  TrendingDown,
  TrendingUp,
  Wand2,
  X,
} from 'lucide-react';
import { analysisApi, DuplicateTaskError } from '../api/analysis';
import { getParsedApiError, type ParsedApiError } from '../api/error';
import {
  stocksApi,
  type WatchlistBoardItem,
  type WatchlistBoardResponse,
  type WatchlistGroupItem,
} from '../api/stocks';
import { systemConfigApi } from '../api/systemConfig';
import { ApiErrorAlert, Badge, Button, InlineAlert, ScoreGauge } from '../components/common';
import { StockAutocomplete } from '../components/StockAutocomplete';
import { SmartWatchlistImportModal } from '../components/watchlist/SmartWatchlistImportModal';
import { useUiLanguage } from '../contexts/UiLanguageContext';
import { getSentimentLabel } from '../types/analysis';

const COCKPIT_GROUP_COLORS: Record<string, string> = {
  sky: 'border-sky-500/45 bg-sky-500/15 text-sky-700 dark:text-sky-300',
  rose: 'border-rose-500/45 bg-rose-500/15 text-rose-600 dark:text-rose-300',
  amber: 'border-amber-500/45 bg-amber-500/15 text-amber-700 dark:text-amber-300',
  violet: 'border-violet-500/45 bg-violet-500/15 text-violet-700 dark:text-violet-300',
  green: 'border-green-500/45 bg-green-500/15 text-green-600 dark:text-green-400',
  cyan: 'border-cyan-500/45 bg-cyan-500/15 text-cyan-600 dark:text-cyan-300',
  orange: 'border-orange-500/45 bg-orange-500/15 text-orange-600 dark:text-orange-300',
};

function cockpitStockGroupIds(code: string, stockGroupMap: Record<string, number[]>): number[] {
  const upper = code.trim().toUpperCase();
  const base = upper.includes('.') ? upper.split('.')[0] : upper;
  return stockGroupMap[upper] ?? stockGroupMap[base] ?? [];
}

type CockpitViewMode = 'heatmap' | 'table' | 'kanban' | 'scatter';
type FilterMode = 'all' | 'buy' | 'hold' | 'sell' | 'pending' | 'rising' | 'falling' | 'mops';
type SortField =
  | 'buyRecommended'
  | 'sentimentScore'
  | 'changePct'
  | 'changePctAsc'
  | 'price'
  | 'biasMa5'
  | 'instTotalLots'
  | 'peRatio'
  | 'dividendYield'
  | 'volumeLots';

const VIEW_STORAGE_KEY = 'dsa.watchlist.cockpitView';
const AUTO_REFRESH_MS = 30000;
const RUNNING_POLL_MS = 5000;

function readInitialView(): CockpitViewMode {
  if (typeof window === 'undefined') return 'heatmap';
  try {
    const saved = window.localStorage.getItem(VIEW_STORAGE_KEY);
    if (saved === 'heatmap' || saved === 'table' || saved === 'kanban' || saved === 'scatter') {
      return saved;
    }
  } catch {
    // Ignore storage errors.
  }
  return 'heatmap';
}

function fmtPrice(value?: number | null): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  if (value >= 1000) return value.toFixed(0);
  if (value >= 100) return value.toFixed(1);
  return value.toFixed(2);
}

function fmtPct(value?: number | null): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  const sign = value > 0 ? '+' : '';
  return `${sign}${value.toFixed(2)}%`;
}

function fmtLots(value?: number | null): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  const sign = value > 0 ? '+' : '';
  return `${sign}${value.toLocaleString('zh-TW')}`;
}

function fmtVolumeLots(value?: number | null): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  return `${value.toLocaleString('zh-TW')} 張`;
}

function actionPriorityTier(item: WatchlistBoardItem): number {
  if (item.action === 'buy') return 3;
  if (item.action === 'hold') return 2;
  if (item.action === 'sell') return 1;
  return 0;
}

function compareByBuyRecommended(a: WatchlistBoardItem, b: WatchlistBoardItem): number {
  const tierDiff = actionPriorityTier(b) - actionPriorityTier(a);
  if (tierDiff !== 0) return tierDiff;
  const scoreA = typeof a.sentimentScore === 'number' ? a.sentimentScore : -1;
  const scoreB = typeof b.sentimentScore === 'number' ? b.sentimentScore : -1;
  if (scoreB !== scoreA) return scoreB - scoreA;
  const instA = typeof a.instTotalLots === 'number' ? a.instTotalLots : -1e12;
  const instB = typeof b.instTotalLots === 'number' ? b.instTotalLots : -1e12;
  if (instB !== instA) return instB - instA;
  const chgA = typeof a.changePct === 'number' ? a.changePct : -1e9;
  const chgB = typeof b.changePct === 'number' ? b.changePct : -1e9;
  return chgB - chgA;
}

function computeIdealBuyGapPct(item: WatchlistBoardItem): number | null {
  if (
    typeof item.price !== 'number' ||
    typeof item.idealBuy !== 'number' ||
    item.idealBuy <= 0
  ) {
    return null;
  }
  return ((item.price - item.idealBuy) / item.idealBuy) * 100;
}

/** Taiwan stock convention: red for rising, green for falling. */
function twChangeTextClass(pct?: number | null): string {
  if (pct === null || pct === undefined || Number.isNaN(pct) || pct === 0) {
    return 'text-secondary-text';
  }
  return pct > 0 ? 'text-rose-500 dark:text-rose-400' : 'text-green-600 dark:text-green-400';
}

function twHeatTileStyle(pct?: number | null): React.CSSProperties {
  if (pct === null || pct === undefined || Number.isNaN(pct) || pct === 0) {
    return {};
  }
  const intensity = Math.min(0.22, Math.max(0.05, (Math.abs(pct) / 9) * 0.2));
  if (pct > 0) {
    return {
      backgroundImage: `linear-gradient(145deg, rgba(244, 63, 94, ${intensity}), rgba(244, 63, 94, 0.02))`,
      borderColor: `rgba(244, 63, 94, ${Math.min(0.48, intensity + 0.14)})`,
    };
  }
  return {
    backgroundImage: `linear-gradient(145deg, rgba(16, 185, 129, ${intensity}), rgba(16, 185, 129, 0.02))`,
    borderColor: `rgba(16, 185, 129, ${Math.min(0.48, intensity + 0.14)})`,
  };
}

function actionPillClasses(action?: string | null): string {
  if (action === 'buy') {
    return 'border-emerald-500/40 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300';
  }
  if (action === 'sell') {
    return 'border-rose-500/40 bg-rose-500/15 text-rose-600 dark:text-rose-300';
  }
  if (action === 'hold') {
    return 'border-amber-500/40 bg-amber-500/15 text-amber-700 dark:text-amber-300';
  }
  return 'border-subtle bg-base/60 text-muted-text';
}

function scoreColorHex(action?: string | null, score?: number | null): string {
  if (action === 'buy' || (score !== null && score !== undefined && score >= 70)) return '#10b981';
  if (action === 'sell' || (score !== null && score !== undefined && score < 40)) return '#f43f5e';
  if (score !== null && score !== undefined) return '#f59e0b';
  return '#64748b';
}

/**
 * Lightweight glowing 270-degree Market Sentiment arc gauge matching the full AI
 * decision report's ScoreGauge (uses React useId for collision-free SVG gradients).
 */
const CompactSentimentGauge: React.FC<{
  score?: number | null;
  size?: number;
  showSubLabel?: boolean;
  isEn?: boolean;
}> = ({ score, size = 90, showSubLabel = true, isEn = false }) => {
  const uid = useId().replace(/:/g, '');
  const { resolvedTheme } = useTheme();
  const isDark = resolvedTheme === 'dark';

  const hasScore = typeof score === 'number' && !Number.isNaN(score);
  const clamped = hasScore ? Math.max(0, Math.min(100, Math.round(score))) : 0;
  const stroke = size >= 84 ? 8 : size >= 60 ? 6.5 : 4.5;
  const radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;
  const arcLength = circumference * 0.75;
  const progress = (clamped / 100) * arcLength;

  const palette = !hasScore
    ? {
        dark: '#64748b',
        lightStart: '#cbd5e1',
        lightEnd: '#94a3b8',
        glow: 'rgba(148, 163, 184, 0.25)',
      }
    : clamped >= 60
      ? {
          dark: '#00d4ff',
          lightStart: '#22d3ee',
          lightEnd: '#0891b2',
          glow: 'rgba(0, 212, 255, 0.45)',
        }
      : clamped >= 40
        ? {
            dark: '#a855f7',
            lightStart: '#c084fc',
            lightEnd: '#9333ea',
            glow: 'rgba(168, 85, 247, 0.42)',
          }
        : {
            dark: '#ff4466',
            lightStart: '#fb7185',
            lightEnd: '#e11d48',
            glow: 'rgba(255, 68, 102, 0.45)',
          };

  const label = hasScore
    ? getSentimentLabel(clamped, isEn ? 'en' : 'zh-tw')
    : isEn
      ? 'N/A'
      : '待分析';

  const scoreTextClass =
    size >= 84
      ? 'text-2xl font-extrabold leading-none'
      : size >= 60
        ? 'text-lg font-extrabold leading-none'
        : 'text-xs font-extrabold leading-none';

  const labelTextClass =
    size >= 84 ? 'text-xs font-bold mt-1' : 'text-[10px] font-bold mt-0.5';

  return (
    <div
      className="relative inline-flex shrink-0 items-center justify-center"
      style={{ width: size, height: size }}
      title={hasScore ? `市場情緒分數：${clamped}（${label}）` : '尚未分析'}
    >
      <svg
        width={size}
        height={size}
        viewBox={`0 0 ${size} ${size}`}
        className="overflow-visible"
        style={
          hasScore
            ? { filter: `drop-shadow(0 0 ${size >= 84 ? 6 : 3}px ${palette.glow})` }
            : undefined
        }
        aria-hidden="true"
      >
        <defs>
          <linearGradient id={`sg-grad-${uid}`} x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor={isDark ? palette.dark : palette.lightStart} stopOpacity={isDark ? 0.65 : 0.92} />
            <stop offset="100%" stopColor={isDark ? palette.dark : palette.lightEnd} stopOpacity={1} />
          </linearGradient>
        </defs>

        {/* Background 270-degree track */}
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={isDark ? 'rgba(255, 255, 255, 0.08)' : 'rgba(148, 163, 184, 0.24)'}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={`${arcLength} ${circumference}`}
          transform={`rotate(135 ${size / 2} ${size / 2})`}
        />

        {/* Progress arc */}
        {hasScore ? (
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            stroke={`url(#sg-grad-${uid})`}
            strokeWidth={stroke}
            strokeLinecap="round"
            strokeDasharray={`${progress} ${circumference}`}
            transform={`rotate(135 ${size / 2} ${size / 2})`}
          />
        ) : null}
      </svg>

      <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
        <span className={`font-mono tabular-nums ${scoreTextClass} ${isDark ? 'text-white' : 'text-foreground'}`}>
          {hasScore ? clamped : '—'}
        </span>
        {showSubLabel ? (
          <span
            className={`${labelTextClass} leading-none`}
            style={{ color: isDark ? palette.dark : palette.lightEnd }}
          >
            {label}
          </span>
        ) : null}
      </div>
    </div>
  );
};

const SparklineSvg: React.FC<{
  points: number[];
  changePct?: number | null;
  width?: number;
  height?: number;
}> = ({ points, changePct, width = 96, height = 28 }) => {
  if (!points || points.length < 2) {
    return <span className="text-xs text-muted-text">—</span>;
  }
  const min = Math.min(...points);
  const max = Math.max(...points);
  const span = max - min || 1;
  const pad = 2.5;
  const innerW = width - pad * 2;
  const innerH = height - pad * 2;
  const coords = points
    .map((val, idx) => {
      const x = pad + (idx / (points.length - 1)) * innerW;
      const y = pad + innerH - ((val - min) / span) * innerH;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(' ');
  const rising =
    changePct !== null && changePct !== undefined
      ? changePct >= 0
      : points[points.length - 1] >= points[0];
  const stroke = rising ? '#f43f5e' : '#10b981';

  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      className="shrink-0 overflow-visible"
      aria-hidden="true"
    >
      <polyline
        fill="none"
        stroke={stroke}
        strokeWidth="2.2"
        strokeLinecap="round"
        strokeLinejoin="round"
        points={coords}
      />
    </svg>
  );
};

function exportWatchlistBoardCsv(rows: WatchlistBoardItem[]) {
  const headers = [
    '股票代號',
    '股票名稱',
    '市場別',
    '最新價',
    '漲跌幅(%)',
    'AI操作建議',
    '市場情緒分數',
    'MA5乖離率(%)',
    '理想買點',
    '嚴格停損',
    '三大法人合計(張)',
    '外資(張)',
    '投信(張)',
    '官方本益比',
    '官方殖利率(%)',
    '一句話核心結論',
    'Yahoo股市連結',
  ];
  const escapeCell = (val: unknown) => {
    const s = val === null || val === undefined ? '' : String(val);
    return `"${s.replace(/"/g, '""')}"`;
  };
  const lines = [
    headers.map(escapeCell).join(','),
    ...rows.map((item) =>
      [
        item.stockCode,
        item.stockName,
        item.marketBadge,
        item.price ?? '',
        item.changePct ?? '',
        item.actionLabel ?? item.operationAdvice ?? '',
        item.sentimentScore ?? '',
        item.biasMa5 ?? '',
        item.idealBuy ?? '',
        item.stopLoss ?? '',
        item.instTotalLots ?? '',
        item.foreignNetLots ?? '',
        item.trustNetLots ?? '',
        item.peRatio ?? '',
        item.dividendYield ?? '',
        item.oneSentence ?? '',
        item.yahooUrl,
      ]
        .map(escapeCell)
        .join(','),
    ),
  ];
  // UTF-8 BOM ensures Microsoft Excel renders Traditional Chinese cleanly.
  const blob = new Blob([`\uFEFF${lines.join('\r\n')}`], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  const today = new Date().toISOString().slice(0, 10);
  anchor.href = url;
  anchor.download = `台股自選戰情室_${today}.csv`;
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  URL.revokeObjectURL(url);
}

export const WatchlistCockpitPage: React.FC = () => {
  const navigate = useNavigate();
  const { language } = useUiLanguage();
  const isEn = language === 'en';

  const [board, setBoard] = useState<WatchlistBoardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<ParsedApiError | null>(null);
  const [viewMode, setViewMode] = useState<CockpitViewMode>(readInitialView);
  const [filterMode, setFilterMode] = useState<FilterMode>('all');
  const [searchTerm, setSearchTerm] = useState('');
  const [sortField, setSortField] = useState<SortField>('buyRecommended');
  const [sortAsc, setSortAsc] = useState(false);
  const [selectedCode, setSelectedCode] = useState<string | null>(null);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [draftCode, setDraftCode] = useState('');
  const [actionBusy, setActionBusy] = useState(false);
  const [smartImportOpen, setSmartImportOpen] = useState(false);
  const [groups, setGroups] = useState<WatchlistGroupItem[]>([]);
  const [stockGroupMap, setStockGroupMap] = useState<Record<string, number[]>>({});
  const [activeGroupFilter, setActiveGroupFilter] = useState<'all' | 'ungrouped' | number>('all');
  const [addingGroup, setAddingGroup] = useState(false);
  const [newGroupName, setNewGroupName] = useState('');
  const [notice, setNotice] = useState<{ variant: 'success' | 'warning' | 'danger'; text: string } | null>(null);
  const [submittingBatch, setSubmittingBatch] = useState(false);
  const [submittingCode, setSubmittingCode] = useState<string | null>(null);
  const mountedRef = useRef(true);

  const loadBoard = useCallback(async (forceRefresh = false, silent = false) => {
    if (!silent) {
      if (forceRefresh) {
        setRefreshing(true);
      } else {
        setLoading((prev) => prev || !board);
      }
    }
    try {
      const data = await stocksApi.getWatchlistBoard(forceRefresh);
      if (!mountedRef.current) return;
      setBoard(data);
      setError(null);
      setSelectedCode((prev) => {
        if (prev && data.items.some((item) => item.stockCode === prev)) return prev;
        const ranked = [...data.items].sort(compareByBuyRecommended);
        return ranked[0]?.stockCode ?? null;
      });
    } catch (err) {
      if (!mountedRef.current) return;
      setError(getParsedApiError(err));
    } finally {
      if (mountedRef.current) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, [board]);

  const loadGroups = useCallback(async () => {
    try {
      const res = await stocksApi.getWatchlistGroups();
      if (!mountedRef.current) return;
      setGroups(res.groups);
      setStockGroupMap(res.stockGroupMap);
    } catch {
      // Non-fatal
    }
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    void loadBoard(false, false);
    void loadGroups();
    return () => {
      mountedRef.current = false;
    };
    // Initial load once on mount.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    try {
      window.localStorage.setItem(VIEW_STORAGE_KEY, viewMode);
    } catch {
      // Ignore storage errors.
    }
  }, [viewMode]);

  const runningTasks = board?.summary.runningTasks ?? 0;

  useEffect(() => {
    if (!autoRefresh && runningTasks === 0) return;
    const intervalMs = runningTasks > 0 ? RUNNING_POLL_MS : AUTO_REFRESH_MS;
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') {
        void loadBoard(runningTasks === 0, true);
      }
    }, intervalMs);
    return () => window.clearInterval(timer);
  }, [autoRefresh, runningTasks, loadBoard]);

  const showTempNotice = useCallback(
    (variant: 'success' | 'warning' | 'danger', text: string) => {
      setNotice({ variant, text });
    },
    [],
  );

  const handleAddCode = useCallback(
    async (raw: string) => {
      const code = raw.trim();
      if (!code || actionBusy) return;
      setActionBusy(true);
      try {
        await systemConfigApi.addToWatchlist(code);
        setDraftCode('');
        showTempNotice('success', isEn ? `Added ${code} to watchlist` : `已加入自選：${code}`);
        await loadBoard(true, true);
      } catch (err) {
        const parsed = getParsedApiError(err);
        showTempNotice('danger', parsed.message || (isEn ? 'Failed to add stock' : '加入自選失敗'));
      } finally {
        setActionBusy(false);
      }
    },
    [actionBusy, isEn, loadBoard, showTempNotice],
  );

  const handleRemoveCode = useCallback(
    async (stockCode: string) => {
      if (actionBusy) return;
      setActionBusy(true);
      try {
        await systemConfigApi.removeFromWatchlist(stockCode);
        showTempNotice('warning', isEn ? `Removed ${stockCode}` : `已移出自選：${stockCode}`);
        await loadBoard(false, true);
      } catch (err) {
        const parsed = getParsedApiError(err);
        showTempNotice('danger', parsed.message || (isEn ? 'Failed to remove stock' : '移出自選失敗'));
      } finally {
        setActionBusy(false);
      }
    },
    [actionBusy, isEn, loadBoard, showTempNotice],
  );

  const handleAnalyzeBatch = useCallback(
    async (mode: 'all' | 'pending') => {
      if (!board || submittingBatch) return;
      const targets = board.items
        .filter((item) => (mode === 'all' ? true : !item.analyzedToday))
        .map((item) => item.stockCode);
      if (targets.length === 0) {
        showTempNotice('warning', isEn ? 'All watchlist stocks are already analyzed today' : '今日自選股皆已完成分析');
        return;
      }
      setSubmittingBatch(true);
      try {
        const chunks: string[][] = [];
        for (let i = 0; i < targets.length; i += 50) {
          chunks.push(targets.slice(i, i + 50));
        }
        let accepted = 0;
        let duplicates = 0;
        for (const chunk of chunks) {
          const resp = await analysisApi.analyzeAsync({
            stockCodes: chunk,
            reportType: 'detailed',
            forceRefresh: mode === 'all',
            selectionSource: 'manual',
          });
          if ('accepted' in resp && Array.isArray(resp.accepted)) {
            accepted += resp.accepted.length;
            duplicates += Array.isArray(resp.duplicates) ? resp.duplicates.length : 0;
          } else {
            accepted += 1;
          }
        }
        showTempNotice(
          'success',
          isEn
            ? `Queued ${accepted} stock(s) for parallel AI analysis (${duplicates} already running)`
            : `已送出 ${accepted} 檔並行 AI 分析任務${duplicates > 0 ? `（${duplicates} 檔已在執行中）` : ''}`,
        );
        await loadBoard(false, true);
      } catch (err) {
        const parsed = getParsedApiError(err);
        showTempNotice('danger', parsed.message || (isEn ? 'Batch analysis failed' : '批次分析提交失敗'));
      } finally {
        setSubmittingBatch(false);
      }
    },
    [board, isEn, loadBoard, showTempNotice, submittingBatch],
  );

  const handleAnalyzeSingle = useCallback(
    async (item: WatchlistBoardItem) => {
      setSubmittingCode(item.stockCode);
      try {
        await analysisApi.analyzeAsync({
          stockCode: item.stockCode,
          stockName: item.stockName,
          reportType: 'detailed',
          forceRefresh: true,
          selectionSource: 'manual',
        });
        showTempNotice(
          'success',
          isEn
            ? `Started AI analysis for ${item.stockName} (${item.stockCode})`
            : `已啟動 ${item.stockName}（${item.baseCode}）即時分析`,
        );
        await loadBoard(false, true);
      } catch (err) {
        if (err instanceof DuplicateTaskError) {
          showTempNotice('warning', isEn ? `${item.stockCode} is already analyzing` : `${item.stockName} 正在分析中`);
        } else {
          const parsed = getParsedApiError(err);
          showTempNotice('danger', parsed.message || (isEn ? 'Analysis failed' : '分析提交失敗'));
        }
      } finally {
        setSubmittingCode(null);
      }
    },
    [isEn, loadBoard, showTempNotice],
  );

  const handleToggleStockGroup = useCallback(
    async (stockCode: string, groupId: number) => {
      try {
        const res = await stocksApi.assignWatchlistStockGroups({
          stockCode,
          toggleGroupId: groupId,
        });
        setGroups(res.groups);
        setStockGroupMap(res.stockGroupMap);
      } catch (err) {
        showTempNotice('danger', getParsedApiError(err).message || '更新分類失敗');
      }
    },
    [showTempNotice],
  );

  const handleCreateGroup = useCallback(
    async (event: React.FormEvent) => {
      event.preventDefault();
      const clean = newGroupName.trim();
      if (!clean) return;
      try {
        const res = await stocksApi.createWatchlistGroup(clean, 'sky');
        setGroups(res.groups);
        setStockGroupMap(res.stockGroupMap);
        setNewGroupName('');
        setAddingGroup(false);
        if (res.createdId) setActiveGroupFilter(res.createdId);
        showTempNotice('success', `已新增分類「${clean}」`);
      } catch (err) {
        showTempNotice('danger', getParsedApiError(err).message || '新增分類失敗');
      }
    },
    [newGroupName, showTempNotice],
  );

  const handleDeleteGroup = useCallback(
    async (groupId: number, groupName: string) => {
      try {
        const res = await stocksApi.deleteWatchlistGroup(groupId);
        setGroups(res.groups);
        setStockGroupMap(res.stockGroupMap);
        if (activeGroupFilter === groupId) setActiveGroupFilter('all');
        showTempNotice('warning', `已刪除分類「${groupName}」（不移除自選股）`);
      } catch (err) {
        showTempNotice('danger', getParsedApiError(err).message || '刪除分類失敗');
      }
    },
    [activeGroupFilter, showTempNotice],
  );

  const items = useMemo(() => board?.items ?? [], [board]);
  const mopsTotal = useMemo(() => items.filter((item) => item.mopsCount > 0).length, [items]);
  const ungroupedTotal = useMemo(
    () => items.filter((item) => cockpitStockGroupIds(item.stockCode, stockGroupMap).length === 0).length,
    [items, stockGroupMap],
  );

  const filteredItems = useMemo(() => {
    const keyword = searchTerm.trim().toLowerCase();
    const list = items.filter((item) => {
      if (activeGroupFilter === 'ungrouped') {
        if (cockpitStockGroupIds(item.stockCode, stockGroupMap).length > 0) return false;
      } else if (typeof activeGroupFilter === 'number') {
        if (!cockpitStockGroupIds(item.stockCode, stockGroupMap).includes(activeGroupFilter)) return false;
      }
      if (filterMode === 'buy' && item.action !== 'buy') return false;
      if (filterMode === 'hold' && item.action !== 'hold') return false;
      if (filterMode === 'sell' && item.action !== 'sell') return false;
      if (filterMode === 'pending' && item.analyzedToday) return false;
      if (filterMode === 'rising' && (item.changePct === null || item.changePct === undefined || item.changePct <= 0)) {
        return false;
      }
      if (filterMode === 'falling' && (item.changePct === null || item.changePct === undefined || item.changePct >= 0)) {
        return false;
      }
      if (filterMode === 'mops' && item.mopsCount <= 0) return false;

      if (keyword) {
        const hay = `${item.stockCode} ${item.baseCode} ${item.stockName}`.toLowerCase();
        if (!hay.includes(keyword)) return false;
      }
      return true;
    });

    const sorted = [...list].sort((a, b) => {
      if (sortField === 'buyRecommended') {
        const cmp = compareByBuyRecommended(a, b);
        return sortAsc ? -cmp : cmp;
      }
      if (sortField === 'changePctAsc') {
        const aNum = typeof a.changePct === 'number' && !Number.isNaN(a.changePct) ? a.changePct : 1e9;
        const bNum = typeof b.changePct === 'number' && !Number.isNaN(b.changePct) ? b.changePct : 1e9;
        return aNum - bNum;
      }
      const av = a[sortField];
      const bv = b[sortField];
      const aNum = typeof av === 'number' && !Number.isNaN(av) ? av : -1e12;
      const bNum = typeof bv === 'number' && !Number.isNaN(bv) ? bv : -1e12;
      return sortAsc ? aNum - bNum : bNum - aNum;
    });
    return sorted;
  }, [items, activeGroupFilter, stockGroupMap, filterMode, searchTerm, sortField, sortAsc]);

  const selectedItem = useMemo(
    () => items.find((item) => item.stockCode === selectedCode) ?? filteredItems[0] ?? null,
    [items, selectedCode, filteredItems],
  );

  const toggleSort = (field: SortField) => {
    if (sortField === field) {
      setSortAsc((prev) => !prev);
    } else {
      setSortField(field);
      setSortAsc(field === 'biasMa5');
    }
  };

  const renderSortIcon = (field: SortField) => {
    if (sortField !== field) return <ArrowUpDown className="h-3.5 w-3.5 opacity-45" />;
    return sortAsc ? <ArrowUp className="h-3.5 w-3.5 text-primary" /> : <ArrowDown className="h-3.5 w-3.5 text-primary" />;
  };

  const openFullReport = (item: WatchlistBoardItem) => {
    if (item.recordId) {
      navigate(`/?recordId=${item.recordId}`);
    } else {
      navigate(`/?stock=${encodeURIComponent(item.stockCode)}`);
    }
  };

  const kanbanColumns = useMemo(() => {
    const buy: WatchlistBoardItem[] = [];
    const hold: WatchlistBoardItem[] = [];
    const sell: WatchlistBoardItem[] = [];
    const pending: WatchlistBoardItem[] = [];
    for (const item of filteredItems) {
      if (!item.analyzedToday || item.sentimentScore === null || item.sentimentScore === undefined) {
        pending.push(item);
      } else if (item.action === 'buy') {
        buy.push(item);
      } else if (item.action === 'sell') {
        sell.push(item);
      } else {
        hold.push(item);
      }
    }
    return [
      {
        key: 'buy',
        title: isEn ? 'Priority Buy' : '優先佈局 / 買進',
        tone: 'border-emerald-500/35 bg-emerald-500/5',
        badge: 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-300',
        items: buy,
      },
      {
        key: 'hold',
        title: isEn ? 'Hold / Watch' : '續抱 / 觀望追蹤',
        tone: 'border-amber-500/35 bg-amber-500/5',
        badge: 'bg-amber-500/15 text-amber-600 dark:text-amber-300',
        items: hold,
      },
      {
        key: 'sell',
        title: isEn ? 'Reduce / Alert' : '減碼 / 風險警戒',
        tone: 'border-rose-500/35 bg-rose-500/5',
        badge: 'bg-rose-500/15 text-rose-600 dark:text-rose-300',
        items: sell,
      },
      {
        key: 'pending',
        title: isEn ? 'Pending Today' : '今日待分析',
        tone: 'border-subtle bg-base/40',
        badge: 'bg-subtle text-secondary-text',
        items: pending,
      },
    ];
  }, [filteredItems, isEn]);

  const scatterData = useMemo(() => {
    const plotted: WatchlistBoardItem[] = [];
    const unplotted: WatchlistBoardItem[] = [];
    for (const item of filteredItems) {
      if (
        typeof item.sentimentScore === 'number' &&
        typeof item.biasMa5 === 'number' &&
        !Number.isNaN(item.biasMa5)
      ) {
        plotted.push(item);
      } else {
        unplotted.push(item);
      }
    }
    return { plotted, unplotted };
  }, [filteredItems]);

  const engine = board?.llmEngine;
  const summary = board?.summary;
  const selectedBuyGap = selectedItem ? computeIdealBuyGapPct(selectedItem) : null;

  return (
    <div className="mx-auto flex w-full max-w-[1720px] flex-col gap-3.5 px-3 py-3.5 sm:px-5 lg:px-6">
      {/* Top Command & Engine Status Bar */}
      <section className="glass-card rounded-2xl border border-subtle p-4 sm:p-5">
        <div className="flex flex-col gap-3.5 xl:flex-row xl:items-center xl:justify-between">
          <div className="min-w-0 space-y-1.5">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-2xl font-extrabold tracking-tight text-foreground sm:text-3xl">
                {isEn ? 'Taiwan Watchlist Cockpit' : '台股自選戰情室'}
              </h1>
              <Badge variant="default" className="px-2.5 py-1 text-sm font-bold">
                {board?.total ?? 0} {isEn ? 'stocks' : '檔自選'}
              </Badge>
              {engine ? (
                engine.strataEnabled ? (
                  engine.strataOnline ? (
                    <span
                      className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/35 bg-emerald-500/12 px-3 py-1 text-xs font-semibold text-emerald-700 dark:text-emerald-300"
                      title={`Strata (${engine.primaryModel}, 1 槽主力) + Groq ${engine.groqModelCount} 模型併發溢流`}
                    >
                      <Cpu className="h-4 w-4" />
                      {isEn
                        ? `Strata Primary + Groq Overflow (${engine.maxWorkers} threads)`
                        : `Strata 主力 + Groq ${engine.groqModelCount}模型併發溢流 · ${engine.maxWorkers}線`}
                    </span>
                  ) : (
                    <span
                      className="inline-flex items-center gap-1.5 rounded-full border border-amber-500/35 bg-amber-500/12 px-3 py-1 text-xs font-semibold text-amber-700 dark:text-amber-300"
                      title="本機 Strata (127.0.0.1:8080) 尚未啟動，目前自動由 Groq 雲端高速接手；啟動 Strata 後 30 秒內自動切回主力"
                    >
                      <Sparkles className="h-4 w-4" />
                      {isEn
                        ? `Groq Cloud Active · Strata Offline (${engine.maxWorkers} threads)`
                        : `Groq 雲端接手加速中 · 本機 Strata 待啟動 (${engine.maxWorkers}線)`}
                    </span>
                  )
                ) : (
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-primary/30 bg-primary/10 px-3 py-1 text-xs font-semibold text-primary">
                    <Cpu className="h-4 w-4" />
                    {engine.primaryModel} · {engine.maxWorkers}線
                  </span>
                )
              ) : null}
              {runningTasks > 0 ? (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-cyan-500/35 bg-cyan-500/12 px-3 py-1 text-xs font-semibold text-cyan-600 dark:text-cyan-300">
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  {isEn ? `${runningTasks} analyzing` : `${runningTasks} 檔並行分析中`}
                </span>
              ) : null}
            </div>
            <p className="text-sm text-secondary-text">
              {isEn
                ? 'Sorted by Top Buy Recommendation · Live TWSE MIS Quotes · Market Sentiment Gauge · Institutional Flows'
                : '預設依最高買進推薦評分排序 · 證交所即時報價 · 市場情緒弧形儀表 · 三大法人與 MOPS 重訊'}
              {board?.updatedAt ? (
                <span className="ml-2 font-mono text-xs text-muted-text">
                  ({isEn ? 'Updated' : '更新'} {board.updatedAt.slice(11, 19)})
                </span>
              ) : null}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="home-action-ai"
              size="sm"
              className="h-9 gap-1.5 px-3.5 text-sm font-bold"
              onClick={() => setSmartImportOpen(true)}
            >
              <Wand2 className="h-4 w-4" />
              {isEn ? 'AI Smart Import' : 'AI 聰明匯入'}
            </Button>

            <Button
              type="button"
              variant="secondary"
              size="sm"
              className="h-9 gap-1.5 px-3 text-sm font-medium"
              disabled={refreshing}
              onClick={() => void loadBoard(true, false)}
            >
              <RefreshCw className={`h-4 w-4 ${refreshing ? 'animate-spin' : ''}`} />
              {isEn ? 'Live TWSE' : '證交所即時刷新'}
            </Button>

            <button
              type="button"
              onClick={() => setAutoRefresh((prev) => !prev)}
              className={`inline-flex h-9 items-center gap-2 rounded-xl border px-3 text-sm font-semibold transition-colors ${
                autoRefresh
                  ? 'border-emerald-500/40 bg-emerald-500/12 text-emerald-700 dark:text-emerald-300'
                  : 'border-subtle bg-base/50 text-secondary-text hover:text-foreground'
              }`}
              title={isEn ? 'Toggle 30-second live refresh' : '開關 30 秒自動刷新證交所報價'}
            >
              <span
                className={`h-2.5 w-2.5 rounded-full ${
                  autoRefresh ? 'animate-pulse bg-emerald-500' : 'bg-muted-text/50'
                }`}
              />
              {isEn ? '30s Auto' : '30秒自動'}
            </button>

            <Button
              type="button"
              variant="home-action-report"
              size="sm"
              className="h-9 gap-1.5 px-3 text-sm font-semibold"
              disabled={submittingBatch || !board || board.total === 0}
              isLoading={submittingBatch}
              onClick={() => void handleAnalyzeBatch('all')}
            >
              <Play className="h-4 w-4" />
              {isEn ? `Analyze All (${board?.total ?? 0})` : `分析全部 (${board?.total ?? 0})`}
            </Button>

            {summary && summary.pendingToday > 0 ? (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                className="h-9 gap-1.5 px-3 text-sm font-semibold"
                disabled={submittingBatch}
                onClick={() => void handleAnalyzeBatch('pending')}
              >
                <CheckCircle2 className="h-4 w-4" />
                {isEn ? `Pending (${summary.pendingToday})` : `僅未分析 (${summary.pendingToday})`}
              </Button>
            ) : null}

            <Button
              type="button"
              variant="secondary"
              size="sm"
              className="h-9 gap-1.5 px-3 text-sm font-medium"
              disabled={filteredItems.length === 0}
              onClick={() => exportWatchlistBoardCsv(filteredItems)}
              title={isEn ? 'Export current list as Excel-ready CSV' : '匯出目前清單為 Excel CSV（UTF-8）'}
            >
              <Download className="h-4 w-4" />
              CSV
            </Button>
          </div>
        </div>

        {/* Custom Watchlist Category Bar */}
        <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-subtle/80 pt-3">
          <span className="inline-flex items-center gap-1 pr-1 text-xs font-bold text-secondary-text">
            <Tag className="h-3.5 w-3.5 text-primary" />
            自選分類：
          </span>
          <button
            type="button"
            onClick={() => setActiveGroupFilter('all')}
            className={`inline-flex h-7 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-bold transition-colors ${
              activeGroupFilter === 'all'
                ? 'border-primary/50 bg-primary/15 text-primary'
                : 'border-subtle bg-base/55 text-secondary-text hover:text-foreground'
            }`}
          >
            <span>全部分類</span>
            <span className="font-mono opacity-80">{items.length}</span>
          </button>
          {groups.map((g) => {
            const count = items.filter((item) => cockpitStockGroupIds(item.stockCode, stockGroupMap).includes(g.id)).length;
            const active = activeGroupFilter === g.id;
            return (
              <span key={g.id} className="inline-flex items-center">
                <button
                  type="button"
                  onClick={() => setActiveGroupFilter(g.id)}
                  className={`inline-flex h-7 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-bold transition-colors ${
                    active
                      ? (COCKPIT_GROUP_COLORS[g.color] ?? COCKPIT_GROUP_COLORS.sky)
                      : 'border-subtle bg-base/55 text-secondary-text hover:text-foreground'
                  }`}
                >
                  <span>{g.name}</span>
                  <span className="font-mono opacity-80">{count}</span>
                </button>
                {active ? (
                  <button
                    type="button"
                    title={`刪除分類「${g.name}」`}
                    onClick={() => void handleDeleteGroup(g.id, g.name)}
                    className="ml-0.5 inline-flex h-6 w-6 items-center justify-center rounded-md text-muted-text hover:text-danger"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                ) : null}
              </span>
            );
          })}
          <button
            type="button"
            onClick={() => setActiveGroupFilter('ungrouped')}
            className={`inline-flex h-7 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-bold transition-colors ${
              activeGroupFilter === 'ungrouped'
                ? 'border-primary/50 bg-primary/15 text-primary'
                : 'border-subtle bg-base/55 text-secondary-text hover:text-foreground'
            }`}
          >
            <span>未分類</span>
            <span className="font-mono opacity-80">{ungroupedTotal}</span>
          </button>
          {addingGroup ? (
            <form onSubmit={(e) => void handleCreateGroup(e)} className="inline-flex items-center gap-1">
              <input
                type="text"
                value={newGroupName}
                onChange={(e) => setNewGroupName(e.target.value)}
                placeholder="新分類名稱（如 AI半導體）"
                maxLength={24}
                className="h-7 w-44 rounded-lg border border-primary/50 bg-card px-2.5 text-xs text-foreground focus:outline-none"
              />
              <button
                type="submit"
                className="h-7 rounded-lg bg-primary px-2.5 text-xs font-bold text-primary-foreground"
              >
                建立
              </button>
              <button
                type="button"
                onClick={() => {
                  setAddingGroup(false);
                  setNewGroupName('');
                }}
                className="inline-flex h-7 w-7 items-center justify-center rounded-lg border border-subtle text-muted-text hover:text-foreground"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </form>
          ) : (
            <button
              type="button"
              onClick={() => setAddingGroup(true)}
              className="inline-flex h-7 items-center gap-1 rounded-lg border border-dashed border-primary/45 bg-primary/5 px-2.5 text-xs font-bold text-primary hover:bg-primary/15"
            >
              <FolderPlus className="h-3.5 w-3.5" />
              新增分類
            </button>
          )}
        </div>

        {/* Second Row: KPI Filters + Universal Sort + Search + Quick Add + 4-View Switcher */}
        <div className="mt-3.5 flex flex-col gap-3 border-t border-subtle/80 pt-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2.5">
            {/* KPI Filter Pills */}
            <div className="flex flex-wrap items-center gap-1.5">
              {(
                [
                  { key: 'all', label: isEn ? 'All' : '全部', count: board?.total ?? 0, activeCls: 'border-primary/45 bg-primary/15 text-primary' },
                  { key: 'buy', label: isEn ? 'Buy' : '優先買進', count: summary?.buyCount ?? 0, activeCls: 'border-emerald-500/45 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300' },
                  { key: 'hold', label: isEn ? 'Watch' : '續抱觀望', count: summary?.holdCount ?? 0, activeCls: 'border-amber-500/45 bg-amber-500/15 text-amber-700 dark:text-amber-300' },
                  { key: 'sell', label: isEn ? 'Sell' : '減碼賣出', count: summary?.sellCount ?? 0, activeCls: 'border-rose-500/45 bg-rose-500/15 text-rose-600 dark:text-rose-300' },
                  { key: 'pending', label: isEn ? 'Pending' : '待分析', count: summary?.pendingToday ?? 0, activeCls: 'border-cyan-500/45 bg-cyan-500/15 text-cyan-600 dark:text-cyan-300' },
                  { key: 'rising', label: isEn ? 'Up' : '上漲', count: summary?.risingCount ?? 0, activeCls: 'border-rose-500/45 bg-rose-500/15 text-rose-600 dark:text-rose-300' },
                  { key: 'falling', label: isEn ? 'Down' : '下跌', count: summary?.fallingCount ?? 0, activeCls: 'border-emerald-500/45 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300' },
                  { key: 'mops', label: isEn ? 'MOPS' : '有重訊', count: mopsTotal, activeCls: 'border-violet-500/45 bg-violet-500/15 text-violet-700 dark:text-violet-300' },
                ] as Array<{ key: FilterMode; label: string; count: number; activeCls: string }>
              ).map((pill) => {
                const active = filterMode === pill.key;
                return (
                  <button
                    key={pill.key}
                    type="button"
                    onClick={() => setFilterMode(pill.key)}
                    className={`inline-flex h-8 items-center gap-1.5 rounded-xl border px-3 text-sm font-semibold transition-colors ${
                      active
                        ? pill.activeCls
                        : 'border-subtle bg-base/55 text-secondary-text hover:border-subtle-hover hover:text-foreground'
                    }`}
                  >
                    <span>{pill.label}</span>
                    <span className="font-mono text-xs opacity-85">{pill.count}</span>
                  </button>
                );
              })}
            </div>

            {/* 4-View Switcher */}
            <div
              className="inline-flex items-center gap-1 rounded-xl border border-subtle bg-base/65 p-1"
              role="tablist"
              aria-label={isEn ? 'Watchlist view mode' : '自選戰情室視圖切換'}
            >
              {(
                [
                  { id: 'heatmap', label: isEn ? 'Heatmap' : '熱力戰情牆', icon: LayoutGrid },
                  { id: 'table', label: isEn ? 'Quant Table' : '高密度看盤表', icon: Table2 },
                  { id: 'kanban', label: isEn ? 'Kanban' : '決策分流看板', icon: Columns3 },
                  { id: 'scatter', label: isEn ? 'Sniper Radar' : '黃金狙擊象限', icon: Crosshair },
                ] as Array<{ id: CockpitViewMode; label: string; icon: React.ComponentType<{ className?: string }> }>
              ).map((tab) => {
                const Icon = tab.icon;
                const active = viewMode === tab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    onClick={() => setViewMode(tab.id)}
                    className={`inline-flex h-8 items-center gap-1.5 rounded-lg px-3 text-sm font-semibold transition-all ${
                      active
                        ? 'bg-primary text-primary-foreground shadow-sm'
                        : 'text-secondary-text hover:bg-hover hover:text-foreground'
                    }`}
                  >
                    <Icon className="h-4 w-4" />
                    <span className="hidden sm:inline">{tab.label}</span>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Third compact strip: Universal Sort + Filter + Quick Add */}
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="inline-flex items-center gap-2 rounded-xl border border-subtle bg-base/60 px-3 py-1">
              <ArrowUpDown className="h-4 w-4 text-primary" />
              <label htmlFor="cockpit-sort-select" className="text-xs font-semibold text-secondary-text">
                {isEn ? 'Sort:' : '排序：'}
              </label>
              <select
                id="cockpit-sort-select"
                value={sortField}
                onChange={(e) => {
                  const next = e.target.value as SortField;
                  setSortField(next);
                  setSortAsc(next === 'biasMa5');
                }}
                className="bg-transparent text-sm font-semibold text-foreground focus:outline-none"
              >
                <option value="buyRecommended">{isEn ? 'Top Buy Score (Default)' : '買進推薦評分最高（預設）'}</option>
                <option value="sentimentScore">{isEn ? 'Market Sentiment Score' : '市場情緒分數（高 → 低）'}</option>
                <option value="changePct">{isEn ? 'Top Gainers' : '今日漲幅（高 → 低）'}</option>
                <option value="changePctAsc">{isEn ? 'Top Losers' : '今日跌幅（深 → 淺）'}</option>
                <option value="instTotalLots">{isEn ? 'Institutional Buy' : '三大法人買超（多 → 少）'}</option>
                <option value="biasMa5">{isEn ? 'Lowest MA5 Bias' : 'MA5 乖離率（低 → 高）'}</option>
                <option value="dividendYield">{isEn ? 'Dividend Yield' : '官方殖利率（高 → 低）'}</option>
              </select>
            </div>

            <div className="relative w-52 sm:w-60">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-text" />
              <input
                type="text"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder={isEn ? 'Filter code/name' : '篩選代號或名稱'}
                className="h-9 w-full rounded-xl border border-subtle bg-base/60 pl-9 pr-7 text-sm text-foreground placeholder:text-muted-text focus:border-primary/50 focus:outline-none"
              />
              {searchTerm ? (
                <button
                  type="button"
                  onClick={() => setSearchTerm('')}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-text hover:text-foreground"
                  aria-label="Clear filter"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              ) : null}
            </div>

            <form
              className="flex items-center gap-1.5"
              onSubmit={(e) => {
                e.preventDefault();
                void handleAddCode(draftCode);
              }}
            >
              <div className="w-52 sm:w-56">
                <StockAutocomplete
                  value={draftCode}
                  onChange={setDraftCode}
                  onSubmit={(code) => void handleAddCode(code)}
                  placeholder={isEn ? 'Add single TW code...' : '快速單檔加入台股...'}
                  ariaLabel={isEn ? 'Add Taiwan stock to watchlist' : '新增台股至自選戰情室'}
                />
              </div>
              <Button
                type="submit"
                variant="secondary"
                size="sm"
                className="h-9 px-3 text-sm"
                disabled={actionBusy || !draftCode.trim()}
              >
                <Plus className="h-4 w-4" />
              </Button>
            </form>
          </div>
        </div>

        {notice ? (
          <div className="mt-3">
            <InlineAlert variant={notice.variant} message={notice.text} />
          </div>
        ) : null}
      </section>

      {error ? <ApiErrorAlert error={error} /> : null}

      {/* Main Split Workspace: Full-Width View + Sticky Live Inspector */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_380px]">
        {/* Left Main View Canvas */}
        <div className="min-w-0">
          {loading && !board ? (
            <div className="glass-card flex h-72 flex-col items-center justify-center gap-3 rounded-2xl border border-subtle">
              <Loader2 className="h-8 w-8 animate-spin text-primary" />
              <p className="text-base text-secondary-text">
                {isEn ? 'Fetching live TWSE/TPEx quotes & institutional flows...' : '正在並行載入證交所即時報價、官方估值與三大法人籌碼...'}
              </p>
            </div>
          ) : filteredItems.length === 0 ? (
            <div className="glass-card flex h-56 flex-col items-center justify-center gap-3 rounded-2xl border border-subtle p-6 text-center">
              <Activity className="h-9 w-9 text-muted-text" />
              <p className="text-base font-semibold text-foreground">
                {isEn ? 'No matching stocks in current filter' : '目前篩選條件下沒有符合的自選股'}
              </p>
              <Button type="button" variant="secondary" size="sm" onClick={() => { setFilterMode('all'); setSearchTerm(''); }}>
                {isEn ? 'Reset Filters' : '重設篩選條件'}
              </Button>
            </div>
          ) : viewMode === 'heatmap' ? (
            /* ==================== VIEW 1: ENLARGED HEATMAP WALL WITH MARKET SENTIMENT GAUGES ==================== */
            <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-3">
              {filteredItems.map((item) => {
                const isSelected = selectedItem?.stockCode === item.stockCode;
                const isAnalyzing = Boolean(item.taskStatus);
                const buyGap = computeIdealBuyGapPct(item);
                const inBuyZone = buyGap !== null && buyGap <= 1.5;

                return (
                  <button
                    key={item.stockCode}
                    type="button"
                    onClick={() => setSelectedCode(item.stockCode)}
                    style={twHeatTileStyle(item.changePct)}
                    className={`group relative flex flex-col justify-between rounded-2xl border bg-card/90 p-4 text-left shadow-sm transition-all hover:-translate-y-0.5 hover:shadow-lg ${
                      isSelected ? 'ring-2 ring-primary ring-offset-2 ring-offset-background' : 'border-subtle'
                    }`}
                  >
                    {/* Header: Big Stock Name + Code + Market Badge + MOPS + Status */}
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="truncate text-xl font-extrabold leading-tight text-foreground">
                            {item.stockName}
                          </span>
                          {item.mopsCount > 0 ? (
                            <span
                              className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-violet-500/20 text-violet-600 dark:text-violet-300"
                              title={item.mopsLatestTitle || '有重大訊息'}
                            >
                              <Bell className="h-3 w-3" />
                            </span>
                          ) : null}
                        </div>
                        <div className="mt-1 flex flex-wrap items-center gap-1.5 font-mono text-sm font-medium text-secondary-text">
                          <span className="whitespace-nowrap">{item.baseCode}</span>
                          <span className="whitespace-nowrap rounded-md bg-base/80 px-1.5 py-0.5 text-xs font-semibold text-muted-text">
                            {item.marketBadge}
                          </span>
                          {inBuyZone ? (
                            <span className="inline-flex items-center gap-0.5 whitespace-nowrap rounded-md bg-emerald-500/15 px-1.5 py-0.5 text-xs font-bold text-emerald-700 dark:text-emerald-300">
                              <Target className="h-3 w-3 shrink-0" /> 狙擊買區
                            </span>
                          ) : buyGap !== null ? (
                            <span className="whitespace-nowrap text-xs text-muted-text">
                              距買點 {buyGap > 0 ? `+${buyGap.toFixed(1)}%` : `${buyGap.toFixed(1)}%`}
                            </span>
                          ) : null}
                        </div>
                      </div>

                      {isAnalyzing ? (
                        <Loader2 className="h-5 w-5 shrink-0 animate-spin text-cyan-500" />
                      ) : item.analyzedToday ? (
                        <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-500" />
                      ) : (
                        <Clock3 className="h-5 w-5 shrink-0 text-muted-text/60" />
                      )}
                    </div>

                    {/* Middle Body: Left Price/Change/Sparkline + Right Market Sentiment Arc Gauge */}
                    <div className="my-3 flex items-center justify-between gap-3">
                      <div className="min-w-0 space-y-1.5">
                        <div className="font-mono text-3xl font-extrabold leading-none tabular-nums text-foreground">
                          {fmtPrice(item.price)}
                        </div>
                        <div className={`font-mono text-base font-bold tabular-nums ${twChangeTextClass(item.changePct)}`}>
                          {fmtPct(item.changePct)}
                        </div>
                        <div className="pt-1">
                          <SparklineSvg points={item.sparkline} changePct={item.changePct} width={84} height={24} />
                        </div>
                      </div>

                      {/* Full-Report Style Circular Market Sentiment Gauge */}
                      <div className="flex shrink-0 flex-col items-center">
                        <span className="mb-1 text-[11px] font-semibold tracking-wide text-muted-text">
                          {isEn ? 'Sentiment' : '市場情緒'}
                        </span>
                        <CompactSentimentGauge score={item.sentimentScore} size={86} isEn={isEn} />
                      </div>
                    </div>

                    {/* Footer: Big Action Badge + Three-Institutional Lots */}
                    <div className="flex items-center justify-between gap-2 border-t border-subtle/70 pt-2.5 text-sm">
                      <span className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-sm font-extrabold ${actionPillClasses(item.action)}`}>
                        {item.actionLabel || (isEn ? 'Pending' : '待分析')}
                      </span>
                      <span
                        className={`truncate font-mono text-sm font-bold tabular-nums ${
                          item.instTotalLots && item.instTotalLots > 0
                            ? 'text-rose-500 dark:text-rose-400'
                            : item.instTotalLots && item.instTotalLots < 0
                              ? 'text-green-600 dark:text-green-400'
                              : 'text-muted-text'
                        }`}
                        title={isEn ? 'Three-Institutional Net (Lots)' : '三大法人合計買賣超（張）'}
                      >
                        {item.instTotalLots !== null && item.instTotalLots !== undefined
                          ? `法人 ${fmtLots(item.instTotalLots)}張`
                          : item.biasMa5 !== null && item.biasMa5 !== undefined
                            ? `乖離 ${fmtPct(item.biasMa5)}`
                            : '—'}
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>
          ) : viewMode === 'table' ? (
            /* ==================== VIEW 2: QUANT MATRIX TABLE (ENLARGED + MINI GAUGE) ==================== */
            <div className="glass-card overflow-hidden rounded-2xl border border-subtle">
              <div className="overflow-x-auto">
                <table className="w-full min-w-[1000px] border-collapse text-left text-sm">
                  <thead className="sticky top-0 z-10 whitespace-nowrap border-b border-subtle bg-base/95 text-xs font-bold text-secondary-text backdrop-blur">
                    <tr>
                      <th className="px-3.5 py-3">{isEn ? 'Stock' : '股票'}</th>
                      <th className="px-2.5 py-3 text-right">
                        <button type="button" className="inline-flex items-center gap-1 whitespace-nowrap hover:text-foreground" onClick={() => toggleSort('price')}>
                          {isEn ? 'Price' : '現價'} {renderSortIcon('price')}
                        </button>
                      </th>
                      <th className="px-2.5 py-3 text-right">
                        <button type="button" className="inline-flex items-center gap-1 whitespace-nowrap hover:text-foreground" onClick={() => toggleSort('changePct')}>
                          {isEn ? 'Chg%' : '漲跌幅'} {renderSortIcon('changePct')}
                        </button>
                      </th>
                      <th className="px-2.5 py-3 text-center">{isEn ? '7D Trend' : '7日走勢'}</th>
                      <th className="px-2.5 py-3">
                        <button type="button" className="inline-flex items-center gap-1 whitespace-nowrap hover:text-foreground" onClick={() => toggleSort('buyRecommended')}>
                          {isEn ? 'Sentiment / Advice' : '情緒分數 / 建議'} {renderSortIcon('buyRecommended')}
                        </button>
                      </th>
                      <th className="px-2.5 py-3 text-right">
                        <button type="button" className="inline-flex items-center gap-1 whitespace-nowrap hover:text-foreground" onClick={() => toggleSort('biasMa5')}>
                          {isEn ? 'MA5 Bias' : 'MA5 乖離'} {renderSortIcon('biasMa5')}
                        </button>
                      </th>
                      <th className="px-2.5 py-3 text-right">
                        <button type="button" className="inline-flex items-center gap-1 whitespace-nowrap hover:text-foreground" onClick={() => toggleSort('instTotalLots')}>
                          {isEn ? 'Inst (Lots)' : '法人(張)'} {renderSortIcon('instTotalLots')}
                        </button>
                      </th>
                      <th className="px-2.5 py-3 text-right">
                        <button type="button" className="inline-flex items-center gap-1 whitespace-nowrap hover:text-foreground" onClick={() => toggleSort('peRatio')}>
                          {isEn ? 'PE / Yield' : 'PE / 殖利率'} {renderSortIcon('peRatio')}
                        </button>
                      </th>
                      <th className="px-2.5 py-3 text-right">{isEn ? 'Buy / Stop' : '買點 / 停損'}</th>
                      <th className="px-3.5 py-3 text-right">{isEn ? 'Actions' : '操作與外連'}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-subtle/60">
                    {filteredItems.map((item) => {
                      const isSelected = selectedItem?.stockCode === item.stockCode;
                      const biasHigh = typeof item.biasMa5 === 'number' && item.biasMa5 > 5;
                      return (
                        <tr
                          key={item.stockCode}
                          onClick={() => setSelectedCode(item.stockCode)}
                          className={`cursor-pointer transition-colors ${
                            isSelected ? 'bg-primary/10' : 'hover:bg-hover/60'
                          }`}
                        >
                          <td className="px-3.5 py-2.5">
                            <div className="flex items-center gap-1.5">
                              <span className="text-base font-bold text-foreground">{item.stockName}</span>
                              {item.mopsCount > 0 ? (
                                <span
                                  className="inline-flex h-4 w-4 items-center justify-center rounded-full bg-violet-500/20 text-violet-500"
                                  title={item.mopsLatestTitle || '有重大訊息'}
                                >
                                  <Bell className="h-2.5 w-2.5" />
                                </span>
                              ) : null}
                            </div>
                            <div className="flex items-center gap-1.5 font-mono text-xs text-muted-text">
                              <span>{item.baseCode}</span>
                              <span>{item.marketBadge}</span>
                            </div>
                          </td>
                          <td className="px-2.5 py-2.5 text-right font-mono text-base font-bold tabular-nums text-foreground">
                            {fmtPrice(item.price)}
                          </td>
                          <td className={`px-2.5 py-2.5 text-right font-mono text-sm font-bold tabular-nums ${twChangeTextClass(item.changePct)}`}>
                            {fmtPct(item.changePct)}
                          </td>
                          <td className="px-2.5 py-2.5">
                            <div className="flex justify-center">
                              <SparklineSvg points={item.sparkline} changePct={item.changePct} width={76} height={24} />
                            </div>
                          </td>
                          <td className="whitespace-nowrap px-2.5 py-2.5">
                            <div className="flex items-center gap-2">
                              <CompactSentimentGauge score={item.sentimentScore} size={42} showSubLabel={false} isEn={isEn} />
                              <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded-lg border px-2 py-0.5 text-xs font-bold ${actionPillClasses(item.action)}`}>
                                {item.actionLabel || '待分析'}
                              </span>
                              {item.taskStatus ? (
                                <Loader2 className="h-3.5 w-3.5 animate-spin text-cyan-500" />
                              ) : null}
                            </div>
                          </td>
                          <td className="px-2.5 py-2.5 text-right font-mono text-sm tabular-nums">
                            {item.biasMa5 !== null && item.biasMa5 !== undefined ? (
                              <span
                                className={
                                  biasHigh
                                    ? 'rounded bg-amber-500/15 px-1.5 py-0.5 font-bold text-amber-700 dark:text-amber-300'
                                    : item.biasMa5 <= 3 && item.biasMa5 >= -2
                                      ? 'font-semibold text-green-600 dark:text-green-400'
                                      : 'text-secondary-text'
                                }
                              >
                                {fmtPct(item.biasMa5)}
                              </span>
                            ) : (
                              '—'
                            )}
                          </td>
                          <td
                            className={`px-2.5 py-2.5 text-right font-mono text-sm font-semibold tabular-nums ${
                              item.instTotalLots && item.instTotalLots > 0
                                ? 'text-rose-500 dark:text-rose-400'
                                : item.instTotalLots && item.instTotalLots < 0
                                  ? 'text-green-600 dark:text-green-400'
                                  : 'text-muted-text'
                            }`}
                          >
                            {fmtLots(item.instTotalLots)}
                          </td>
                          <td className="px-2.5 py-2.5 text-right font-mono text-sm tabular-nums text-secondary-text">
                            <div>{item.peRatio !== null && item.peRatio !== undefined ? item.peRatio.toFixed(1) : '—'}</div>
                            <div className="text-xs text-muted-text">
                              {item.dividendYield !== null && item.dividendYield !== undefined
                                ? `${item.dividendYield.toFixed(2)}%`
                                : '—'}
                            </div>
                          </td>
                          <td className="px-2.5 py-2.5 text-right font-mono text-xs font-semibold tabular-nums">
                            <div className="text-green-600 dark:text-green-400">{fmtPrice(item.idealBuy)}</div>
                            <div className="text-rose-500 dark:text-rose-400">{fmtPrice(item.stopLoss)}</div>
                          </td>
                          <td className="whitespace-nowrap px-3.5 py-2.5 text-right" onClick={(e) => e.stopPropagation()}>
                            <div className="inline-flex items-center gap-1 whitespace-nowrap">
                              {item.recordId ? (
                                <button
                                  type="button"
                                  onClick={() => openFullReport(item)}
                                  className="whitespace-nowrap rounded-lg border border-primary/35 bg-primary/10 px-2 py-1 text-xs font-semibold text-primary hover:bg-primary/20"
                                  title={isEn ? 'Open full report' : '開啟完整 AI 報告'}
                                >
                                  報告
                                </button>
                              ) : null}
                              <button
                                type="button"
                                disabled={submittingCode === item.stockCode}
                                onClick={() => void handleAnalyzeSingle(item)}
                                className="whitespace-nowrap rounded-lg border border-subtle bg-base/70 px-2 py-1 text-xs font-medium text-foreground hover:border-primary/40"
                                title={isEn ? 'Re-analyze now' : '立即分析'}
                              >
                                {submittingCode === item.stockCode ? '...' : '分析'}
                              </button>
                              {item.yahooUrl ? (
                                <a
                                  href={item.yahooUrl}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="rounded-lg border border-subtle bg-base/70 px-2 py-1 text-xs font-bold text-violet-600 hover:border-violet-400 dark:text-violet-300"
                                  title="Yahoo 奇摩股市"
                                >
                                  Y!
                                </a>
                              ) : null}
                              {item.twseUrl ? (
                                <a
                                  href={item.twseUrl}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="rounded-lg border border-subtle bg-base/70 px-2 py-1 text-xs font-bold text-sky-600 hover:border-sky-400 dark:text-sky-300"
                                  title="證交所即時五檔"
                                >
                                  證
                                </a>
                              ) : null}
                              <button
                                type="button"
                                onClick={() => void handleRemoveCode(item.stockCode)}
                                className="rounded-lg p-1.5 text-muted-text hover:bg-rose-500/10 hover:text-rose-500"
                                aria-label={`移除 ${item.stockCode}`}
                              >
                                <Trash2 className="h-4 w-4" />
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          ) : viewMode === 'kanban' ? (
            /* ==================== VIEW 3: ACTION KANBAN (ENLARGED + GAUGE) ==================== */
            <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2 2xl:grid-cols-4">
              {kanbanColumns.map((col) => (
                <div key={col.key} className={`flex flex-col rounded-2xl border p-3.5 ${col.tone}`}>
                  <div className="mb-3 flex items-center justify-between">
                    <h2 className="text-base font-extrabold text-foreground">{col.title}</h2>
                    <span className={`rounded-full px-2.5 py-0.5 font-mono text-xs font-bold ${col.badge}`}>
                      {col.items.length}
                    </span>
                  </div>
                  <div className="flex max-h-[70vh] flex-col gap-2.5 overflow-y-auto pr-0.5">
                    {col.items.length === 0 ? (
                      <div className="rounded-xl border border-dashed border-subtle p-5 text-center text-sm text-muted-text">
                        {isEn ? 'Empty' : '暫無個股'}
                      </div>
                    ) : (
                      col.items.map((item) => {
                        const isSelected = selectedItem?.stockCode === item.stockCode;
                        return (
                          <button
                            key={item.stockCode}
                            type="button"
                            onClick={() => setSelectedCode(item.stockCode)}
                            className={`rounded-2xl border bg-card/95 p-3.5 text-left transition-all hover:border-primary/40 ${
                              isSelected ? 'border-primary ring-2 ring-primary' : 'border-subtle'
                            }`}
                          >
                            <div className="flex items-center justify-between gap-2">
                              <div className="min-w-0">
                                <div className="truncate text-lg font-extrabold text-foreground">{item.stockName}</div>
                                <div className="font-mono text-xs text-muted-text">{item.baseCode} · {item.marketBadge}</div>
                                <div className="mt-1.5 flex items-baseline gap-2 font-mono tabular-nums">
                                  <span className="text-xl font-extrabold text-foreground">{fmtPrice(item.price)}</span>
                                  <span className={`text-sm font-bold ${twChangeTextClass(item.changePct)}`}>
                                    {fmtPct(item.changePct)}
                                  </span>
                                </div>
                              </div>
                              <CompactSentimentGauge score={item.sentimentScore} size={66} isEn={isEn} />
                            </div>
                            {item.oneSentence ? (
                              <p className="mt-2.5 line-clamp-2 text-xs leading-relaxed text-secondary-text">
                                {item.oneSentence}
                              </p>
                            ) : null}
                            <div className="mt-2.5 flex items-center justify-between border-t border-subtle/60 pt-2 text-xs font-semibold">
                              <span className={`rounded-md border px-2 py-0.5 font-bold ${actionPillClasses(item.action)}`}>
                                {item.actionLabel || '待分析'}
                              </span>
                              <span className="font-mono text-muted-text">
                                {item.biasMa5 !== null && item.biasMa5 !== undefined ? `乖離 ${fmtPct(item.biasMa5)}` : ''}
                              </span>
                            </div>
                          </button>
                        );
                      })
                    )}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            /* ==================== VIEW 4: GOLDEN SNIPER RADAR SCATTER (ENLARGED) ==================== */
            <div className="glass-card rounded-2xl border border-subtle p-5">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-lg font-extrabold text-foreground">
                    {isEn ? 'Golden Sniper Quadrant (AI Score vs. MA5 Bias %)' : '黃金狙擊象限雷達（市場情緒分數 × MA5 乖離率）'}
                  </h2>
                  <p className="text-sm text-secondary-text">
                    {isEn
                      ? 'Top-left zone (Score >= 60, MA5 Bias <= 5%) highlights strong trend setups without chasing overextended stocks.'
                      : '左上角「評分 ≥ 60 且 MA5 乖離 ≤ 5%」為最佳狙擊區；右側「乖離 > 5%」提醒切勿追高、等回踩。點擊圓點檢視詳情。'}
                  </p>
                </div>
                <div className="flex items-center gap-4 text-sm font-semibold text-secondary-text">
                  <span className="inline-flex items-center gap-1.5"><span className="h-3 w-3 rounded-full bg-emerald-500" />買進</span>
                  <span className="inline-flex items-center gap-1.5"><span className="h-3 w-3 rounded-full bg-amber-500" />觀望</span>
                  <span className="inline-flex items-center gap-1.5"><span className="h-3 w-3 rounded-full bg-rose-500" />減碼/賣</span>
                </div>
              </div>

              <div className="w-full overflow-x-auto">
                <svg viewBox="0 0 880 460" className="h-auto w-full min-w-[640px] select-none">
                  {(() => {
                    const padL = 68;
                    const padR = 844;
                    const padT = 34;
                    const padB = 404;
                    const xMin = -10;
                    const xMax = 12;
                    const toX = (bias: number) => {
                      const clamped = Math.max(xMin, Math.min(xMax, bias));
                      return padL + ((clamped - xMin) / (xMax - xMin)) * (padR - padL);
                    };
                    const toY = (score: number) => {
                      const clamped = Math.max(0, Math.min(100, score));
                      return padB - (clamped / 100) * (padB - padT);
                    };
                    const xBias5 = toX(5);
                    const yScore60 = toY(60);

                    return (
                      <>
                        {/* Quadrant Shading */}
                        <rect x={padL} y={padT} width={xBias5 - padL} height={yScore60 - padT} fill="rgba(16,185,129,0.09)" />
                        <rect x={xBias5} y={padT} width={padR - xBias5} height={yScore60 - padT} fill="rgba(245,158,11,0.09)" />
                        <rect x={padL} y={yScore60} width={xBias5 - padL} height={padB - yScore60} fill="rgba(148,163,184,0.04)" />
                        <rect x={xBias5} y={yScore60} width={padR - xBias5} height={padB - yScore60} fill="rgba(244,63,94,0.06)" />

                        {/* Gridlines */}
                        {[0, 20, 40, 60, 80, 100].map((sc) => (
                          <g key={`y-${sc}`}>
                            <line
                              x1={padL}
                              y1={toY(sc)}
                              x2={padR}
                              y2={toY(sc)}
                              stroke="currentColor"
                              strokeOpacity={sc === 60 ? 0.35 : 0.12}
                              strokeDasharray={sc === 60 ? '5 4' : undefined}
                            />
                            <text x={padL - 10} y={toY(sc) + 5} textAnchor="end" fontSize="13" fill="currentColor" opacity="0.72">
                              {sc}
                            </text>
                          </g>
                        ))}
                        {[-10, -5, 0, 5, 10].map((bx) => (
                          <g key={`x-${bx}`}>
                            <line
                              x1={toX(bx)}
                              y1={padT}
                              x2={toX(bx)}
                              y2={padB}
                              stroke={bx === 5 ? '#f59e0b' : 'currentColor'}
                              strokeOpacity={bx === 5 ? 0.75 : bx === 0 ? 0.3 : 0.12}
                              strokeDasharray={bx === 5 || bx === 0 ? '5 4' : undefined}
                            />
                            <text x={toX(bx)} y={padB + 22} textAnchor="middle" fontSize="13" fill="currentColor" opacity="0.72">
                              {bx > 0 ? `+${bx}%` : `${bx}%`}
                            </text>
                          </g>
                        ))}

                        {/* Quadrant Labels */}
                        <text x={padL + 14} y={padT + 22} fontSize="14" fontWeight="700" fill="#10b981">
                          🎯 黃金狙擊區（評分 ≥ 60 · 乖離 ≤ 5%）
                        </text>
                        <text x={xBias5 + 12} y={padT + 22} fontSize="14" fontWeight="700" fill="#f59e0b">
                          ⚠️ 過熱勿追高（乖離 &gt; 5%）
                        </text>
                        <text x={padL + 14} y={padB - 14} fontSize="13" fill="currentColor" opacity="0.6">
                          低檔整理 / 觀察區
                        </text>
                        <text x={xBias5 + 12} y={padB - 14} fontSize="13" fill="#f43f5e" opacity="0.8">
                          弱勢反彈警戒
                        </text>
                        <text x={(padL + padR) / 2} y={448} textAnchor="middle" fontSize="13" fontWeight="600" fill="currentColor" opacity="0.75">
                          MA5 乖離率 (%) →
                        </text>
                        <text x={20} y={(padT + padB) / 2} textAnchor="middle" fontSize="13" fontWeight="600" fill="currentColor" opacity="0.75" transform={`rotate(-90 20 ${(padT + padB) / 2})`}>
                          市場情緒評分 →
                        </text>

                        {/* Plotted Stocks with greedy label de-overlap */}
                        {(() => {
                          const placedBoxes: Array<{ x1: number; y1: number; x2: number; y2: number }> = [];
                          const prioritized = [...scatterData.plotted].sort((a, b) => {
                            const aSel = selectedItem?.stockCode === a.stockCode ? 1 : 0;
                            const bSel = selectedItem?.stockCode === b.stockCode ? 1 : 0;
                            if (aSel !== bSel) return bSel - aSel;
                            return compareByBuyRecommended(a, b);
                          });

                          const labelPos = new Map<string, { lx: number; ly: number; show: boolean }>();
                          for (const item of prioritized) {
                            const cx = toX(item.biasMa5 ?? 0);
                            const cy = toY(item.sentimentScore ?? 50);
                            const isSelected = selectedItem?.stockCode === item.stockCode;
                            const estW = Math.max(36, item.stockName.length * 13 + 10);
                            const estH = 16;
                            const candidates = [
                              { lx: cx + 11, ly: cy + 4.5 },
                              { lx: cx + 11, ly: cy - 11 },
                              { lx: cx + 11, ly: cy + 19 },
                              { lx: cx - estW - 9, ly: cy + 4.5 },
                              { lx: cx - estW - 9, ly: cy - 11 },
                            ];
                            let chosen: { lx: number; ly: number } | null = null;
                            for (const cand of candidates) {
                              if (cand.lx < padL + 2 || cand.lx + estW > padR - 2 || cand.ly - estH < padT || cand.ly > padB) {
                                continue;
                              }
                              const box = { x1: cand.lx, y1: cand.ly - estH, x2: cand.lx + estW, y2: cand.ly + 2 };
                              const collides = placedBoxes.some(
                                (b) => !(box.x2 < b.x1 || box.x1 > b.x2 || box.y2 < b.y1 || box.y1 > b.y2),
                              );
                              if (!collides) {
                                placedBoxes.push(box);
                                chosen = cand;
                                break;
                              }
                            }
                            if (chosen) {
                              labelPos.set(item.stockCode, { ...chosen, show: true });
                            } else if (isSelected) {
                              labelPos.set(item.stockCode, { lx: cx + 11, ly: cy - 12, show: true });
                            } else {
                              labelPos.set(item.stockCode, { lx: cx + 11, ly: cy + 4.5, show: false });
                            }
                          }

                          return scatterData.plotted.map((item) => {
                            const cx = toX(item.biasMa5 ?? 0);
                            const cy = toY(item.sentimentScore ?? 50);
                            const isSelected = selectedItem?.stockCode === item.stockCode;
                            const fill = scoreColorHex(item.action, item.sentimentScore);
                            const lp = labelPos.get(item.stockCode);
                            return (
                              <g
                                key={item.stockCode}
                                className="cursor-pointer"
                                onClick={() => setSelectedCode(item.stockCode)}
                              >
                                {isSelected ? (
                                  <circle cx={cx} cy={cy} r={15} fill={fill} fillOpacity={0.22} stroke={fill} strokeWidth={2.2} />
                                ) : null}
                                <circle
                                  cx={cx}
                                  cy={cy}
                                  r={isSelected ? 9 : 7}
                                  fill={fill}
                                  fillOpacity={isSelected ? 1 : 0.92}
                                  stroke="#ffffff"
                                  strokeWidth={1.6}
                                />
                                {lp?.show ? (
                                  <text
                                    x={lp.lx}
                                    y={lp.ly}
                                    fontSize={isSelected ? '14' : '12.5'}
                                    fontWeight={isSelected ? '800' : '600'}
                                    fill="currentColor"
                                    opacity={isSelected ? 1 : 0.9}
                                  >
                                    {item.stockName}
                                  </text>
                                ) : null}
                                <title>
                                  {`${item.stockName} (${item.baseCode}) | 評分 ${item.sentimentScore} | MA5乖離 ${fmtPct(item.biasMa5)} | 漲跌 ${fmtPct(item.changePct)}`}
                                </title>
                              </g>
                            );
                          });
                        })()}
                      </>
                    );
                  })()}
                </svg>
              </div>

              {scatterData.unplotted.length > 0 ? (
                <div className="mt-3 border-t border-subtle pt-3 text-sm text-muted-text">
                  <span>{isEn ? 'Not yet plotted (missing score/MA5): ' : '尚未落點（缺 AI 評分或 MA5 資料）：'}</span>
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {scatterData.unplotted.map((item) => (
                      <button
                        key={item.stockCode}
                        type="button"
                        onClick={() => setSelectedCode(item.stockCode)}
                        className="rounded-lg border border-subtle bg-base/60 px-2.5 py-1 text-xs font-medium text-secondary-text hover:border-primary/40 hover:text-foreground"
                      >
                        {item.stockName} ({item.baseCode})
                      </button>
                    ))}
                  </div>
                </div>
              ) : null}
            </div>
          )}
        </div>

        {/* Right Sticky Live Detail Inspector (Enlarged + Full ScoreGauge) */}
        <aside className="min-w-0">
          <div className="glass-card sticky top-20 flex flex-col gap-3.5 rounded-2xl border border-subtle p-4 sm:p-5">
            {selectedItem ? (
              <>
                {/* Header */}
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <h2 className="truncate text-2xl font-extrabold text-foreground">{selectedItem.stockName}</h2>
                      <Badge variant="default" size="sm" className="text-xs font-bold">
                        {selectedItem.marketBadge}
                      </Badge>
                    </div>
                    <p className="mt-0.5 font-mono text-sm text-secondary-text">
                      {selectedItem.stockCode}
                      {selectedItem.quoteTime ? ` · ${selectedItem.quoteTime}` : selectedItem.quoteDate ? ` · ${selectedItem.quoteDate}` : ''}
                    </p>
                  </div>
                  <div className="text-right font-mono tabular-nums">
                    <div className="text-3xl font-extrabold leading-none text-foreground">{fmtPrice(selectedItem.price)}</div>
                    <div className={`mt-1 flex items-center justify-end gap-1 text-base font-bold ${twChangeTextClass(selectedItem.changePct)}`}>
                      {selectedItem.changePct && selectedItem.changePct > 0 ? (
                        <TrendingUp className="h-4 w-4" />
                      ) : selectedItem.changePct && selectedItem.changePct < 0 ? (
                        <TrendingDown className="h-4 w-4" />
                      ) : null}
                      <span>{fmtPct(selectedItem.changePct)}</span>
                    </div>
                  </div>
                </div>

                {/* One-Click Watchlist Category Assignment */}
                {groups.length > 0 ? (
                  <div className="flex flex-wrap items-center gap-1.5 rounded-xl border border-subtle bg-base/45 px-2.5 py-2">
                    <span className="inline-flex items-center gap-1 text-[11px] font-bold text-secondary-text">
                      <Tag className="h-3 w-3 text-primary" />
                      歸類：
                    </span>
                    {groups.map((g) => {
                      const active = cockpitStockGroupIds(selectedItem.stockCode, stockGroupMap).includes(g.id);
                      return (
                        <button
                          key={g.id}
                          type="button"
                          onClick={() => void handleToggleStockGroup(selectedItem.stockCode, g.id)}
                          className={`inline-flex items-center gap-1 rounded-lg border px-2 py-0.5 text-xs font-bold transition-colors ${
                            active
                              ? (COCKPIT_GROUP_COLORS[g.color] ?? COCKPIT_GROUP_COLORS.sky)
                              : 'border-subtle bg-card/70 text-muted-text hover:text-foreground'
                          }`}
                        >
                          <span>{active ? '✓' : '+'}</span>
                          <span>{g.name}</span>
                        </button>
                      );
                    })}
                  </div>
                ) : null}

                {/* One-Click External Exchange & Yahoo Links */}
                <div className="grid grid-cols-3 gap-2">
                  <a
                    href={selectedItem.yahooUrl}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center justify-center gap-1 rounded-xl border border-violet-500/35 bg-violet-500/12 px-2 py-2 text-xs font-bold text-violet-700 transition-colors hover:bg-violet-500/20 dark:text-violet-300"
                  >
                    Yahoo股市 <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                  <a
                    href={selectedItem.twseUrl || selectedItem.yahooUrl}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center justify-center gap-1 rounded-xl border border-sky-500/35 bg-sky-500/12 px-2 py-2 text-xs font-bold text-sky-700 transition-colors hover:bg-sky-500/20 dark:text-sky-300"
                  >
                    證交所五檔 <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                  <a
                    href={selectedItem.mopsUrl || selectedItem.yahooUrl}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center justify-center gap-1 rounded-xl border border-amber-500/35 bg-amber-500/12 px-2 py-2 text-xs font-bold text-amber-700 transition-colors hover:bg-amber-500/20 dark:text-amber-300"
                  >
                    MOPS重訊 <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                </div>

                {/* Intraday Quote Mini Grid */}
                <div className="grid grid-cols-4 gap-1.5 rounded-xl border border-subtle bg-base/55 p-3 text-center font-mono text-xs">
                  <div>
                    <div className="text-[11px] text-muted-text">開盤</div>
                    <div className="mt-0.5 text-sm font-bold text-foreground">{fmtPrice(selectedItem.open)}</div>
                  </div>
                  <div>
                    <div className="text-[11px] text-muted-text">最高</div>
                    <div className="mt-0.5 text-sm font-bold text-rose-500">{fmtPrice(selectedItem.high)}</div>
                  </div>
                  <div>
                    <div className="text-[11px] text-muted-text">最低</div>
                    <div className="mt-0.5 text-sm font-bold text-green-600 dark:text-green-400">{fmtPrice(selectedItem.low)}</div>
                  </div>
                  <div>
                    <div className="text-[11px] text-muted-text">成交量</div>
                    <div className="mt-0.5 text-sm font-bold text-foreground">{fmtVolumeLots(selectedItem.volumeLots)}</div>
                  </div>
                </div>

                {/* AI Decision Card with Full-Report Glowing ScoreGauge */}
                <div className="rounded-xl border border-subtle bg-base/45 p-3.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-bold text-foreground">市場情緒與 AI 決策洞察</span>
                    <span className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-0.5 text-sm font-extrabold ${actionPillClasses(selectedItem.action)}`}>
                      {selectedItem.actionLabel || '尚未分析'}
                    </span>
                  </div>

                  {typeof selectedItem.sentimentScore === 'number' ? (
                    <div className="my-3 flex justify-center">
                      <ScoreGauge
                        score={selectedItem.sentimentScore}
                        size="sm"
                        showLabel
                        language={isEn ? 'en' : 'zh-tw'}
                      />
                    </div>
                  ) : null}

                  <p className="text-sm leading-relaxed text-secondary-text">
                    {selectedItem.oneSentence || (isEn ? 'No AI report yet. Click Analyze to generate.' : '尚無分析報告，點擊下方「立即重新分析」立即產出。')}
                  </p>
                  <div className="mt-2 flex flex-wrap items-center justify-between gap-1 text-xs text-muted-text">
                    {selectedItem.modelUsed ? <span className="truncate">模型：{selectedItem.modelUsed}</span> : <span />}
                    <span>MA5 乖離：{fmtPct(selectedItem.biasMa5)}</span>
                  </div>

                  {/* Sniper Points + Distance to Ideal Buy */}
                  <div className="mt-3 grid grid-cols-2 gap-2 border-t border-subtle/70 pt-3 font-mono text-xs">
                    <div className="rounded-xl bg-base/75 px-2.5 py-2">
                      <div className="flex items-center justify-between text-[11px] text-muted-text">
                        <span>理想買點</span>
                        {selectedBuyGap !== null ? (
                          <span className={selectedBuyGap <= 1.5 ? 'font-bold text-green-600 dark:text-green-400' : ''}>
                            {selectedBuyGap <= 1.5 ? '🎯買區' : `${selectedBuyGap > 0 ? '+' : ''}${selectedBuyGap.toFixed(1)}%`}
                          </span>
                        ) : null}
                      </div>
                      <div className="mt-0.5 text-base font-extrabold text-green-600 dark:text-green-400">
                        {fmtPrice(selectedItem.idealBuy)}
                      </div>
                    </div>
                    <div className="rounded-xl bg-base/75 px-2.5 py-2">
                      <span className="text-[11px] text-muted-text">次優買點</span>
                      <div className="mt-0.5 text-base font-extrabold text-sky-600 dark:text-sky-400">
                        {fmtPrice(selectedItem.secondaryBuy)}
                      </div>
                    </div>
                    <div className="rounded-xl bg-base/75 px-2.5 py-2">
                      <span className="text-[11px] text-muted-text">目標停利</span>
                      <div className="mt-0.5 text-base font-extrabold text-amber-600 dark:text-amber-300">
                        {fmtPrice(selectedItem.takeProfit)}
                      </div>
                    </div>
                    <div className="rounded-xl bg-base/75 px-2.5 py-2">
                      <span className="text-[11px] text-muted-text">嚴格停損</span>
                      <div className="mt-0.5 text-base font-extrabold text-rose-500">
                        {fmtPrice(selectedItem.stopLoss)}
                      </div>
                    </div>
                  </div>
                </div>

                {/* Official Valuation & Three-Institutional Card */}
                <div className="rounded-xl border border-subtle bg-base/45 p-3.5">
                  <div className="mb-2 flex items-center justify-between">
                    <span className="text-sm font-bold text-foreground">官方估值與三大法人（張）</span>
                    {selectedItem.instDate ? (
                      <span className="font-mono text-xs text-muted-text">{selectedItem.instDate}</span>
                    ) : null}
                  </div>
                  <div className="grid grid-cols-3 gap-2 text-center font-mono text-xs">
                    <div className="rounded-xl bg-base/75 py-2">
                      <div className="text-[11px] text-muted-text">本益比</div>
                      <div className="mt-0.5 text-sm font-bold text-foreground">
                        {selectedItem.peRatio !== null && selectedItem.peRatio !== undefined ? selectedItem.peRatio.toFixed(2) : '—'}
                      </div>
                    </div>
                    <div className="rounded-xl bg-base/75 py-2">
                      <div className="text-[11px] text-muted-text">淨值比</div>
                      <div className="mt-0.5 text-sm font-bold text-foreground">
                        {selectedItem.pbRatio !== null && selectedItem.pbRatio !== undefined ? selectedItem.pbRatio.toFixed(2) : '—'}
                      </div>
                    </div>
                    <div className="rounded-xl bg-base/75 py-2">
                      <div className="text-[11px] text-muted-text">殖利率</div>
                      <div className="mt-0.5 text-sm font-bold text-amber-600 dark:text-amber-300">
                        {selectedItem.dividendYield !== null && selectedItem.dividendYield !== undefined
                          ? `${selectedItem.dividendYield.toFixed(2)}%`
                          : '—'}
                      </div>
                    </div>
                  </div>
                  <div className="mt-2 grid grid-cols-4 gap-1.5 text-center font-mono text-xs">
                    {(
                      [
                        { label: '外資', val: selectedItem.foreignNetLots },
                        { label: '投信', val: selectedItem.trustNetLots },
                        { label: '自營', val: selectedItem.dealerNetLots },
                        { label: '合計', val: selectedItem.instTotalLots },
                      ] as Array<{ label: string; val?: number | null }>
                    ).map((entry) => (
                      <div key={entry.label} className="rounded-xl bg-base/75 px-1 py-2">
                        <div className="text-[11px] text-muted-text">{entry.label}</div>
                        <div
                          className={`mt-0.5 text-xs font-bold ${
                            entry.val && entry.val > 0
                              ? 'text-rose-500'
                              : entry.val && entry.val < 0
                                ? 'text-green-600 dark:text-green-400'
                                : 'text-secondary-text'
                          }`}
                        >
                          {fmtLots(entry.val)}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                {/* MOPS Official Announcement */}
                {selectedItem.mopsLatestTitle ? (
                  <div className="rounded-xl border border-violet-500/35 bg-violet-500/10 p-3 text-sm">
                    <div className="flex items-center justify-between gap-1 font-bold text-violet-700 dark:text-violet-300">
                      <span className="inline-flex items-center gap-1.5">
                        <Bell className="h-4 w-4" />
                        最新 MOPS 重訊（共 {selectedItem.mopsCount} 則）
                      </span>
                      <span className="font-mono text-xs opacity-80">{selectedItem.mopsLatestDate}</span>
                    </div>
                    <p className="mt-1.5 line-clamp-2 text-xs leading-relaxed text-foreground">
                      {selectedItem.mopsLatestTitle}
                    </p>
                  </div>
                ) : null}

                {/* Primary CTAs */}
                <div className="flex flex-col gap-2 pt-1">
                  <Button
                    type="button"
                    variant="home-action-ai"
                    size="sm"
                    className="h-10 w-full gap-1.5 text-sm font-bold"
                    onClick={() => openFullReport(selectedItem)}
                  >
                    <FileText className="h-4 w-4" />
                    {selectedItem.recordId
                      ? (isEn ? 'Open Full AI Report' : '開啟完整 AI 決策報告')
                      : (isEn ? 'Go to Home Workspace' : '前往首頁工作臺')}
                  </Button>
                  <div className="grid grid-cols-2 gap-2">
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      className="h-9 gap-1 text-sm font-semibold"
                      disabled={submittingCode === selectedItem.stockCode}
                      isLoading={submittingCode === selectedItem.stockCode}
                      onClick={() => void handleAnalyzeSingle(selectedItem)}
                    >
                      <RefreshCw className="h-4 w-4" />
                      {isEn ? 'Re-analyze' : '重新分析'}
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      className="h-9 gap-1 border border-rose-500/30 text-sm font-semibold text-rose-500 hover:bg-rose-500/10"
                      disabled={actionBusy}
                      onClick={() => void handleRemoveCode(selectedItem.stockCode)}
                    >
                      <Trash2 className="h-4 w-4" />
                      {isEn ? 'Remove' : '移出自選'}
                    </Button>
                  </div>
                </div>
              </>
            ) : (
              <div className="py-10 text-center text-sm text-muted-text">
                {isEn ? 'Select a stock to inspect details' : '點擊左側任一股票檢視即時詳情'}
              </div>
            )}
          </div>
        </aside>
      </div>

      <SmartWatchlistImportModal
        open={smartImportOpen}
        onClose={() => setSmartImportOpen(false)}
        onImported={async (addedCodes, startedAnalysis) => {
          showTempNotice(
            'success',
            `已透過 AI 聰明匯入新增 ${addedCodes.length} 檔自選股${startedAnalysis ? '，並已啟動背景並行分析！' : '！'}`,
          );
          await loadBoard(true, false);
        }}
      />
    </div>
  );
};

export default WatchlistCockpitPage;
