import type React from 'react';
import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useTheme } from 'next-themes';
import {
  AlertTriangle,
  Award,
  BarChart3,
  Check,
  CheckCircle2,
  Download,
  ExternalLink,
  FileText,
  Flame,
  GitCompareArrows,
  Loader2,
  Play,
  RefreshCw,
  Scale,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Star,
  Trophy,
  Upload,
  X,
  Zap,
} from 'lucide-react';
import { analysisApi, DuplicateTaskError } from '../api/analysis';
import { getParsedApiError, type ParsedApiError } from '../api/error';
import {
  stocksApi,
  type RadarAccuracyShowdownResponse,
  type RadarCompareItem,
  type RadarCompareResponse,
} from '../api/stocks';
import { ApiErrorAlert, Badge, Button, InlineAlert } from '../components/common';
import { useUiLanguage } from '../contexts/UiLanguageContext';
import { getSentimentLabel } from '../types/analysis';

type CompareTab = 'top100' | 'divergence' | 'accuracy';
type TopFilter = 'all' | 'orange' | 'near_orange' | 'inst_buy' | 'inst_sell' | 'rr_ok';
type TopSort = 'default' | 'consensus' | 'inst_streak' | 'rr' | 'rev_yoy' | 'radar' | 'dsa';
type TierFilter =
  | 'all'
  | 's_consensus'
  | 'radar_strong_overheated'
  | 'dsa_strong_only'
  | 'pending_dsa'
  | 'veto_disposal';

function fmtNum(val?: number | null, digits = 1): string {
  if (val === null || val === undefined || Number.isNaN(val)) return '—';
  return val.toFixed(digits);
}

function fmtPrice(val?: number | null): string {
  if (val === null || val === undefined || Number.isNaN(val)) return '—';
  if (val >= 1000) return val.toFixed(0);
  if (val >= 100) return val.toFixed(1);
  return val.toFixed(2);
}

function fmtPct(val?: number | null): string {
  if (val === null || val === undefined || Number.isNaN(val)) return '—';
  return `${val > 0 ? '+' : ''}${val.toFixed(2)}%`;
}

function fmtLots(val?: number | null): string {
  if (val === null || val === undefined || Number.isNaN(val)) return '—';
  return `${val > 0 ? '+' : ''}${val.toLocaleString('zh-TW')}`;
}

function twChangeClass(pct?: number | null): string {
  if (pct === null || pct === undefined || Number.isNaN(pct) || pct === 0) {
    return 'text-secondary-text';
  }
  return pct > 0 ? 'text-rose-600 dark:text-rose-400' : 'text-green-600 dark:text-green-400';
}

function twSignClass(val?: number | null): string {
  if (val === null || val === undefined || Number.isNaN(val) || val === 0) {
    return 'text-foreground';
  }
  return val > 0 ? 'text-rose-600 dark:text-rose-400' : 'text-green-600 dark:text-green-400';
}

const InstStreakBadge: React.FC<{ label?: string | null; days?: number | null; compact?: boolean }> = ({
  label,
  days,
  compact = false,
}) => {
  if (!label || !days || Math.abs(days) < 2) return null;
  const isBuy = days > 0;
  return (
    <span
      title={
        isBuy
          ? `三大法人合計連續買超 ${days} 個交易日`
          : `三大法人合計連續賣超 ${Math.abs(days)} 個交易日`
      }
      className={`inline-flex items-center rounded-md border font-mono font-extrabold leading-none ${
        compact ? 'px-1.5 py-0.5 text-[11px]' : 'px-2 py-0.5 text-xs'
      } ${
        isBuy
          ? 'border-rose-500/45 bg-rose-500/15 text-rose-600 dark:text-rose-300'
          : 'border-emerald-500/45 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
      }`}
    >
      {label}
    </span>
  );
};

const OrangeCriteriaStrip: React.FC<{ item: RadarCompareItem }> = ({ item }) => {
  const c = item.orangeChecks;
  const pills = [
    {
      label: item.priceUpStreak && item.priceUpStreak >= 3 ? `連${item.priceUpStreak}漲` : '連3漲',
      ok: Boolean(c?.priceUpThreeDays),
    },
    { label: '體質≥70', ok: Boolean(c?.healthyQuality) },
    {
      label: item.riskRewardRatio != null ? `風報${item.riskRewardRatio.toFixed(1)}x` : '風報>1',
      ok: Boolean(c?.rrAboveOne),
    },
    { label: '月營+30%', ok: Boolean(c?.revYoyThirty) },
    { label: '累計+20%', ok: Boolean(c?.revCumYoyTwenty) },
  ];
  return (
    <div className="flex flex-wrap items-center gap-1.5 rounded-xl border border-subtle/80 bg-base/40 px-2.5 py-1.5 text-[11px]">
      <span
        className={`mr-0.5 font-bold ${
          item.orangeHighlight
            ? 'text-orange-600 dark:text-orange-400'
            : item.orangeScore === 4
              ? 'text-amber-600 dark:text-amber-300'
              : 'text-muted-text'
        }`}
      >
        橘框條件 {item.orangeScore}/5
      </span>
      {pills.map((p) => (
        <span
          key={p.label}
          className={`inline-flex items-center gap-0.5 rounded-md px-1.5 py-0.5 font-mono font-semibold ${
            p.ok
              ? item.orangeHighlight
                ? 'bg-orange-500/20 text-orange-700 dark:text-orange-300'
                : 'bg-emerald-500/14 text-emerald-700 dark:text-emerald-300'
              : 'bg-card/70 text-muted-text'
          }`}
        >
          <span>{p.ok ? '✓' : '·'}</span>
          <span>{p.label}</span>
        </span>
      ))}
    </div>
  );
};

function tierBadgeClass(tier: string): string {
  if (tier === 's_consensus') {
    return 'border-emerald-500/45 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300';
  }
  if (tier === 'radar_strong_overheated') {
    return 'border-amber-500/45 bg-amber-500/15 text-amber-700 dark:text-amber-300';
  }
  if (tier === 'dsa_strong_only') {
    return 'border-violet-500/45 bg-violet-500/15 text-violet-700 dark:text-violet-300';
  }
  if (tier === 'veto_disposal') {
    return 'border-rose-500/45 bg-rose-500/15 text-rose-600 dark:text-rose-300';
  }
  return 'border-subtle bg-base/60 text-secondary-text';
}

const MiniArcGauge: React.FC<{ score?: number | null; size?: number; isEn?: boolean }> = ({
  score,
  size = 76,
  isEn = false,
}) => {
  const uid = useId().replace(/:/g, '');
  const { resolvedTheme } = useTheme();
  const isDark = resolvedTheme === 'dark';
  const has = typeof score === 'number' && !Number.isNaN(score);
  const clamped = has ? Math.max(0, Math.min(100, Math.round(score))) : 0;
  const stroke = size >= 70 ? 7 : 5;
  const r = (size - stroke) / 2;
  const circ = 2 * Math.PI * r;
  const arc = circ * 0.75;
  const prog = (clamped / 100) * arc;
  const colors = !has
    ? { dark: '#64748b', ls: '#cbd5e1', le: '#94a3b8' }
    : clamped >= 60
      ? { dark: '#00d4ff', ls: '#22d3ee', le: '#0891b2' }
      : clamped >= 40
        ? { dark: '#a855f7', ls: '#c084fc', le: '#9333ea' }
        : { dark: '#ff4466', ls: '#fb7185', le: '#e11d48' };
  const label = has ? getSentimentLabel(clamped, isEn ? 'en' : 'zh-tw') : '待覆核';

  return (
    <div className="relative inline-flex shrink-0 items-center justify-center" style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} className="overflow-visible" aria-hidden="true">
        <defs>
          <linearGradient id={`cmp-g-${uid}`} x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor={isDark ? colors.dark : colors.ls} stopOpacity={0.9} />
            <stop offset="100%" stopColor={isDark ? colors.dark : colors.le} stopOpacity={1} />
          </linearGradient>
        </defs>
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke={isDark ? 'rgba(255,255,255,0.08)' : 'rgba(148,163,184,0.24)'}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={`${arc} ${circ}`}
          transform={`rotate(135 ${size / 2} ${size / 2})`}
        />
        {has ? (
          <circle
            cx={size / 2}
            cy={size / 2}
            r={r}
            fill="none"
            stroke={`url(#cmp-g-${uid})`}
            strokeWidth={stroke}
            strokeLinecap="round"
            strokeDasharray={`${prog} ${circ}`}
            transform={`rotate(135 ${size / 2} ${size / 2})`}
          />
        ) : null}
      </svg>
      <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
        <span className={`font-mono font-extrabold leading-none ${size >= 70 ? 'text-xl' : 'text-sm'} ${isDark ? 'text-white' : 'text-foreground'}`}>
          {has ? clamped : '—'}
        </span>
        {size >= 70 ? (
          <span className="mt-1 text-[10px] font-bold leading-none" style={{ color: isDark ? colors.dark : colors.le }}>
            {label}
          </span>
        ) : null}
      </div>
    </div>
  );
};

function exportTop100Csv(items: RadarCompareItem[], tradeDate: string) {
  const headers = [
    '共識排名',
    '股票代號',
    '股票名稱',
    '官方產業',
    '橘框突破(5/5)',
    '法人連買賣',
    '連漲天數',
    '共識狀態',
    '雙引擎共識分',
    'Radar分數',
    'Radar分級',
    '月營收YoY(%)',
    '累計營收YoY(%)',
    '5日外資(張)',
    '5日投信(張)',
    'DSA情緒分數',
    'DSA建議',
    '風報比(R/R)',
    '距理想買點(%)',
    'MA5乖離(%)',
    '最新價',
    '漲跌幅(%)',
    'DSA理想買點',
    'DSA停損價',
    'DSA止盈目標',
    '一句話核心洞察',
  ];
  const esc = (v: unknown) => `"${String(v ?? '').replace(/"/g, '""')}"`;
  const lines = [
    headers.map(esc).join(','),
    ...items.map((it, idx) =>
      [
        idx + 1,
        it.stockCode,
        it.stockName,
        it.radarIndustry ?? '',
        it.orangeHighlight ? '是 (5/5)' : `${it.orangeScore}/5`,
        it.instStreakLabel ?? '',
        it.priceUpStreak ?? '',
        it.consensusLabel,
        it.consensusScore ?? '',
        it.radarScore ?? '',
        it.radarRecommendation ?? '',
        it.radarRevYoy ?? '',
        it.radarRevCumYoy ?? '',
        it.radarForeign5D ?? '',
        it.radarTrust5D ?? '',
        it.dsaScore ?? '',
        it.dsaActionLabel ?? '',
        it.riskRewardRatio ?? '',
        it.distanceToIdealBuyPct ?? '',
        it.dsaBiasMa5 ?? '',
        it.price ?? '',
        it.changePct ?? '',
        it.dsaIdealBuy ?? '',
        it.dsaStopLoss ?? '',
        it.dsaTakeProfit ?? '',
        it.dsaOneSentence ?? '',
      ]
        .map(esc)
        .join(','),
    ),
  ];
  const blob = new Blob([`\uFEFF${lines.join('\r\n')}`], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `雙引擎比對超精選Top100_${tradeDate || new Date().toISOString().slice(0, 10)}.csv`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

export const DualEngineComparePage: React.FC = () => {
  const navigate = useNavigate();
  const { language } = useUiLanguage();
  const isEn = language === 'en';

  const [data, setData] = useState<RadarCompareResponse | null>(null);
  const [accuracy, setAccuracy] = useState<RadarAccuracyShowdownResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<ParsedApiError | null>(null);
  const [notice, setNotice] = useState<{ variant: 'success' | 'warning' | 'danger'; text: string } | null>(null);
  const [activeTab, setActiveTab] = useState<CompareTab>('top100');
  const [topFilter, setTopFilter] = useState<TopFilter>('all');
  const [topSort, setTopSort] = useState<TopSort>('default');
  const [accuracyTopN, setAccuracyTopN] = useState<35 | 100>(35);
  const [tierFilter, setTierFilter] = useState<TierFilter>('all');
  const [searchTerm, setSearchTerm] = useState('');
  const [snapshotId, setSnapshotId] = useState<string>('');
  const [industry, setIndustry] = useState<string>('all');
  const [radarWeight, setRadarWeight] = useState<number>(0.5);
  const [checkedCodes, setCheckedCodes] = useState<Set<string>>(new Set());
  const [batchAdding, setBatchAdding] = useState(false);
  const [runningBatch, setRunningBatch] = useState(false);
  const [singleCodeBusy, setSingleCodeBusy] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const loadComparison = useCallback(
    async (opts?: { snapId?: string; weight?: number; ind?: string; forceRefresh?: boolean; silent?: boolean }) => {
      if (!opts?.silent) setLoading((prev) => prev || !data);
      try {
        const resp = await stocksApi.getRadarCompare({
          snapshotId: opts?.snapId !== undefined ? opts.snapId : snapshotId || undefined,
          radarWeight: opts?.weight ?? radarWeight,
          industry: opts?.ind ?? industry,
          forceRefresh: opts?.forceRefresh ?? false,
        });
        setData(resp);
        setError(null);
        if (resp.activeSnapshot?.snapshotId && !snapshotId) {
          setSnapshotId(resp.activeSnapshot.snapshotId);
        }
      } catch (err) {
        setError(getParsedApiError(err));
      } finally {
        setLoading(false);
      }
    },
    [data, industry, radarWeight, snapshotId],
  );

  const loadAccuracy = useCallback(
    async (weight?: number, topN?: 35 | 100) => {
      try {
        const resp = await stocksApi.getRadarAccuracy(weight ?? radarWeight, topN ?? accuracyTopN);
        setAccuracy(resp);
      } catch {
        // Non-fatal
      }
    },
    [accuracyTopN, radarWeight],
  );

  useEffect(() => {
    void loadComparison();
    void loadAccuracy();
    // Initial mount load
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const runningTasks = data?.summary.runningTasks ?? 0;
  useEffect(() => {
    if (runningTasks <= 0) return;
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') {
        void loadComparison({ silent: true });
      }
    }, 5000);
    return () => window.clearInterval(timer);
  }, [runningTasks, loadComparison]);

  const handleSyncLocal = async () => {
    setSyncing(true);
    setNotice(null);
    try {
      const ack = await stocksApi.syncLocalRadar();
      setSnapshotId(ack.snapshotId);
      setIndustry('all');
      setNotice({ variant: 'success', text: ack.message });
      await loadComparison({ snapId: ack.snapshotId, ind: 'all', forceRefresh: true });
      await loadAccuracy();
    } catch (err) {
      const parsed = getParsedApiError(err);
      setNotice({ variant: 'danger', text: parsed.message || '同步本機 Radar 快照失敗' });
    } finally {
      setSyncing(false);
    }
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    setUploading(true);
    setNotice(null);
    try {
      const ack = await stocksApi.importRadarSnapshot(file);
      setSnapshotId(ack.snapshotId);
      setIndustry('all');
      setNotice({ variant: 'success', text: ack.message });
      await loadComparison({ snapId: ack.snapshotId, ind: 'all', forceRefresh: true });
      await loadAccuracy();
    } catch (err) {
      const parsed = getParsedApiError(err);
      setNotice({ variant: 'danger', text: parsed.message || '匯入 Radar 檔案失敗' });
    } finally {
      setUploading(false);
    }
  };

  const handleWeightChange = (nextPct: number) => {
    const w = Math.round(nextPct) / 100;
    setRadarWeight(w);
    void loadComparison({ weight: w, silent: true });
    if (activeTab === 'accuracy') {
      void loadAccuracy(w, accuracyTopN);
    }
  };

  const handleAccuracyTopNChange = (nextN: 35 | 100) => {
    setAccuracyTopN(nextN);
    void loadAccuracy(radarWeight, nextN);
  };

  const handleBatchAnalyzePending = async (codes: string[], label: string) => {
    if (!codes.length || runningBatch) return;
    setRunningBatch(true);
    setNotice(null);
    try {
      let accepted = 0;
      for (let i = 0; i < codes.length; i += 50) {
        const resp = await analysisApi.analyzeAsync({
          stockCodes: codes.slice(i, i + 50),
          reportType: 'detailed',
          forceRefresh: false,
          selectionSource: 'import',
        });
        if ('accepted' in resp && Array.isArray(resp.accepted)) {
          accepted += resp.accepted.length;
        } else {
          accepted += 1;
        }
      }
      setNotice({
        variant: 'success',
        text: `已提交 ${label}（${accepted} 檔）至背景並行覆核！分析結果僅寫入資料庫，絕不改動您的個人自選清單。`,
      });
      await loadComparison({ silent: true });
    } catch (err) {
      const parsed = getParsedApiError(err);
      setNotice({ variant: 'danger', text: parsed.message || '提交背景覆核失敗' });
    } finally {
      setRunningBatch(false);
    }
  };

  const handleAnalyzeSingle = async (item: RadarCompareItem) => {
    setSingleCodeBusy(item.stockCode);
    try {
      await analysisApi.analyzeAsync({
        stockCode: item.stockCode,
        stockName: item.stockName,
        reportType: 'detailed',
        forceRefresh: true,
        selectionSource: 'import',
      });
      setNotice({ variant: 'success', text: `已啟動 ${item.stockName}（${item.baseCode}）深度覆核` });
      await loadComparison({ silent: true });
    } catch (err) {
      if (err instanceof DuplicateTaskError) {
        setNotice({ variant: 'warning', text: `${item.stockName} 已在分析佇列中` });
      } else {
        setNotice({ variant: 'danger', text: getParsedApiError(err).message || '分析失敗' });
      }
    } finally {
      setSingleCodeBusy(null);
    }
  };

  const toggleChecked = (code: string) => {
    setCheckedCodes((prev) => {
      const next = new Set(prev);
      if (next.has(code)) next.delete(code);
      else next.add(code);
      return next;
    });
  };

  const handleBatchAddToWatchlist = async () => {
    const targets = Array.from(checkedCodes);
    if (!targets.length || batchAdding) return;
    setBatchAdding(true);
    try {
      const resp = await stocksApi.batchAddWatchlist(targets);
      setNotice({ variant: 'success', text: resp.message });
      setCheckedCodes(new Set());
      await loadComparison({ silent: true });
    } catch (err) {
      setNotice({ variant: 'danger', text: getParsedApiError(err).message || '加入個人自選失敗' });
    } finally {
      setBatchAdding(false);
    }
  };

  const top100Base = useMemo(() => data?.top100 ?? data?.top35 ?? [], [data]);

  const top100Stats = useMemo(() => {
    let orange = 0;
    let nearOrange = 0;
    let instBuy = 0;
    let instSell = 0;
    let rrOk = 0;
    for (const it of top100Base) {
      if (it.orangeHighlight) orange += 1;
      if (it.orangeScore === 4) nearOrange += 1;
      if (it.instStreakDays != null && it.instStreakDays >= 2) instBuy += 1;
      if (it.instStreakDays != null && it.instStreakDays <= -2) instSell += 1;
      if (it.riskRewardRatio != null && it.riskRewardRatio > 1) rrOk += 1;
    }
    return { orange, nearOrange, instBuy, instSell, rrOk };
  }, [top100Base]);

  const filteredTop100 = useMemo(() => {
    const list = top100Base.filter((it) => {
      if (topFilter === 'orange') return it.orangeHighlight;
      if (topFilter === 'near_orange') return it.orangeScore >= 4;
      if (topFilter === 'inst_buy') return it.instStreakDays != null && it.instStreakDays >= 2;
      if (topFilter === 'inst_sell') return it.instStreakDays != null && it.instStreakDays <= -2;
      if (topFilter === 'rr_ok') return it.riskRewardRatio != null && it.riskRewardRatio > 1;
      return true;
    });
    if (topSort === 'default') return list;
    return [...list].sort((a, b) => {
      if (topSort === 'consensus') return (b.consensusScore ?? -1) - (a.consensusScore ?? -1);
      if (topSort === 'inst_streak') return (b.instStreakDays ?? -99) - (a.instStreakDays ?? -99);
      if (topSort === 'rr') return (b.riskRewardRatio ?? -99) - (a.riskRewardRatio ?? -99);
      if (topSort === 'rev_yoy') return (b.radarRevYoy ?? -999) - (a.radarRevYoy ?? -999);
      if (topSort === 'radar') return (b.radarScore ?? -1) - (a.radarScore ?? -1);
      if (topSort === 'dsa') return (b.dsaScore ?? -1) - (a.dsaScore ?? -1);
      return 0;
    });
  }, [top100Base, topFilter, topSort]);

  const filteredAllItems = useMemo(() => {
    const kw = searchTerm.trim().toLowerCase();
    return (data?.allItems ?? []).filter((it) => {
      if (tierFilter !== 'all' && it.consensusTier !== tierFilter) return false;
      if (kw) {
        const hay = `${it.stockCode} ${it.baseCode} ${it.stockName} ${it.radarIndustry ?? ''}`.toLowerCase();
        if (!hay.includes(kw)) return false;
      }
      return true;
    });
  }, [data, tierFilter, searchTerm]);

  const summary = data?.summary;
  const activeSnap = data?.activeSnapshot;

  return (
    <div className="mx-auto flex w-full max-w-[1720px] flex-col gap-4 px-3 py-4 sm:px-5 lg:px-6">
      {/* Header Control Bar */}
      <section className="glass-card rounded-2xl border border-subtle p-4 sm:p-5">
        <div className="flex flex-col gap-3.5 xl:flex-row xl:items-center xl:justify-between">
          <div className="min-w-0 space-y-1.5">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="flex items-center gap-2 text-2xl font-extrabold tracking-tight text-foreground sm:text-3xl">
                <GitCompareArrows className="h-7 w-7 text-primary" />
                {isEn ? 'Dual-Engine Compare (Radar x DSA Top 100)' : '雙引擎比對：Radar × DSA 超精選 100 檔'}
              </h1>
              <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/35 bg-emerald-500/12 px-3 py-1 text-xs font-bold text-emerald-700 dark:text-emerald-300">
                <ShieldCheck className="h-4 w-4" />
                獨立比對池 · 絕不汙染個人自選
              </span>
              {runningTasks > 0 ? (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-cyan-500/40 bg-cyan-500/12 px-3 py-1 text-xs font-bold text-cyan-600 dark:text-cyan-300">
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  {runningTasks} 檔並行覆核中
                </span>
              ) : null}
            </div>
            <p className="text-sm text-secondary-text">
              結合 <strong className="text-foreground">tw_stock_radar（全市場財報成長＋60日法人＋處置排雷）</strong> 與{' '}
              <strong className="text-foreground">DSA（技術乖離＋新聞／MOPS＋AI 狙擊點位）</strong>，交叉鎖定高度共識標的並追蹤 T+5／T+10／T+20 真實勝率。
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <input
              ref={fileInputRef}
              type="file"
              accept=".json,.csv"
              onChange={(e) => void handleFileUpload(e)}
              className="hidden"
            />
            <Button
              type="button"
              variant="home-action-ai"
              size="sm"
              className="h-10 gap-1.5 px-4 text-sm font-bold"
              disabled={syncing}
              isLoading={syncing}
              loadingText="同步中..."
              onClick={() => void handleSyncLocal()}
            >
              <Zap className="h-4 w-4" />
              一鍵同步本機最新 Radar
            </Button>

            <Button
              type="button"
              variant="secondary"
              size="sm"
              className="h-10 gap-1.5 px-3.5 text-sm font-semibold"
              disabled={uploading}
              isLoading={uploading}
              loadingText="匯入中..."
              onClick={() => fileInputRef.current?.click()}
            >
              <Upload className="h-4 w-4" />
              上傳 Radar 檔 (JSON/CSV)
            </Button>

            <Button
              type="button"
              variant="secondary"
              size="sm"
              className="h-10 gap-1.5 px-3 text-sm"
              onClick={() => {
                void loadComparison({ forceRefresh: true });
                void loadAccuracy();
              }}
            >
              <RefreshCw className="h-4 w-4" />
              刷新
            </Button>
          </div>
        </div>

        {/* Snapshot & Industry & Weight Controls */}
        {data?.hasSnapshot && activeSnap ? (
          <div className="mt-4 flex flex-col gap-3 border-t border-subtle/80 pt-3.5 lg:flex-row lg:items-center lg:justify-between">
            <div className="flex flex-wrap items-center gap-2.5 text-sm">
              <div className="inline-flex items-center gap-2 rounded-xl border border-subtle bg-base/60 px-3 py-1.5">
                <span className="text-xs font-semibold text-secondary-text">快照：</span>
                <select
                  value={activeSnap.snapshotId}
                  onChange={(e) => {
                    const nextId = e.target.value;
                    setSnapshotId(nextId);
                    setIndustry('all');
                    void loadComparison({ snapId: nextId, ind: 'all' });
                  }}
                  className="bg-transparent text-sm font-bold text-foreground focus:outline-none"
                >
                  {data.snapshots.map((s) => (
                    <option key={s.snapshotId} value={s.snapshotId}>
                      {s.tradeDate} · {s.pickCount} 檔 ({s.sourceName})
                    </option>
                  ))}
                </select>
              </div>

              {data.availableIndustries.length > 0 ? (
                <div className="inline-flex items-center gap-2 rounded-xl border border-subtle bg-base/60 px-3 py-1.5">
                  <span className="text-xs font-semibold text-secondary-text">產業範圍：</span>
                  <select
                    value={industry}
                    onChange={(e) => {
                      const nextInd = e.target.value;
                      setIndustry(nextInd);
                      void loadComparison({ ind: nextInd });
                    }}
                    className="bg-transparent text-sm font-bold text-foreground focus:outline-none"
                  >
                    <option value="all">全市場精選（全部）</option>
                    {data.availableIndustries.map((ind) => (
                      <option key={ind} value={ind}>
                        {ind} Top 35
                      </option>
                    ))}
                  </select>
                </div>
              ) : null}

              {/* Dynamic Weight Slider */}
              <div className="inline-flex items-center gap-2.5 rounded-xl border border-subtle bg-base/60 px-3 py-1.5">
                <Scale className="h-4 w-4 text-primary" />
                <span className="whitespace-nowrap text-xs font-bold text-sky-600 dark:text-sky-300">
                  Radar {Math.round(radarWeight * 100)}%
                </span>
                <input
                  type="range"
                  min={20}
                  max={80}
                  step={5}
                  value={Math.round(radarWeight * 100)}
                  onChange={(e) => handleWeightChange(Number(e.target.value))}
                  className="w-24 accent-primary"
                  aria-label="調整 Radar 與 DSA 權重比例"
                />
                <span className="whitespace-nowrap text-xs font-bold text-violet-600 dark:text-violet-300">
                  DSA {Math.round((1 - radarWeight) * 100)}%
                </span>
              </div>
            </div>

            {/* Batch DSA Review Triggers */}
            <div className="flex flex-wrap items-center gap-2">
              {data.pendingRadarTop35Codes.length > 0 ? (
                <Button
                  type="button"
                  variant="home-action-ai"
                  size="sm"
                  className="h-9 gap-1.5 px-3.5 text-sm font-bold"
                  disabled={runningBatch}
                  isLoading={runningBatch}
                  onClick={() => void handleBatchAnalyzePending(data.pendingRadarTop35Codes, 'Radar 前 35 強')}
                >
                  <Play className="h-4 w-4" />
                  補跑 Radar 前 35 強 ({data.pendingRadarTop35Codes.length} 檔)
                </Button>
              ) : null}

              {(data.pendingRadarTop100Codes?.length ?? data.pendingRadarAllCodes.length) > data.pendingRadarTop35Codes.length ? (
                <Button
                  type="button"
                  variant="home-action-report"
                  size="sm"
                  className="h-9 gap-1.5 px-3.5 text-sm font-semibold"
                  disabled={runningBatch}
                  onClick={() =>
                    void handleBatchAnalyzePending(
                      data.pendingRadarTop100Codes?.length ? data.pendingRadarTop100Codes : data.pendingRadarAllCodes,
                      '前 100 強待覆核 Radar 候選',
                    )
                  }
                >
                  <Flame className="h-4 w-4" />
                  補跑前 100 強 ({data.pendingRadarTop100Codes?.length || data.pendingRadarAllCodes.length} 檔)
                </Button>
              ) : null}
            </div>
          </div>
        ) : null}

        {notice ? (
          <div className="mt-3">
            <InlineAlert variant={notice.variant} message={notice.text} />
          </div>
        ) : null}
      </section>

      {error ? <ApiErrorAlert error={error} /> : null}

      {/* Empty State when no Radar Snapshot Imported Yet */}
      {loading && !data ? (
        <div className="glass-card flex h-72 flex-col items-center justify-center gap-3 rounded-2xl border border-subtle">
          <Loader2 className="h-8 w-8 animate-spin text-primary" />
          <p className="text-base text-secondary-text">正在載入雙引擎比對資料...</p>
        </div>
      ) : !data?.hasSnapshot ? (
        <div className="glass-card flex flex-col items-center justify-center gap-4 rounded-2xl border border-subtle p-10 text-center">
          <span className="inline-flex h-16 w-16 items-center justify-center rounded-2xl bg-primary/15 text-primary">
            <GitCompareArrows className="h-9 w-9" />
          </span>
          <div className="max-w-xl space-y-1.5">
            <h2 className="text-2xl font-extrabold text-foreground">尚未匯入 tw_stock_radar 初篩快照</h2>
            <p className="text-sm leading-relaxed text-secondary-text">
              您可以點擊下方按鈕{' '}
              <strong className="text-foreground">一鍵直讀本機 tw_stock_radar 最新輸出</strong>，或在{' '}
              <code className="rounded bg-base/80 px-1.5 py-0.5 font-mono text-xs text-foreground">tw_stock_radar</code>{' '}
              網頁的 02 區塊點「📤 匯出 DSA 比對檔 (JSON)」後上傳，系統會立刻與 DSA 深度分析交叉比對並產出{' '}
              <strong className="text-foreground">比對超精選 Top 100</strong>！
            </p>
            {data?.localRadarDetected && data.localRadarPath ? (
              <p className="font-mono text-xs text-green-600 dark:text-green-400">
                ✓ 已偵測到本機檔案：{data.localRadarPath}
              </p>
            ) : null}
          </div>
          <div className="flex flex-wrap items-center justify-center gap-3">
            <Button
              type="button"
              variant="home-action-ai"
              size="sm"
              className="h-11 gap-2 px-5 text-base font-bold"
              disabled={syncing}
              isLoading={syncing}
              onClick={() => void handleSyncLocal()}
            >
              <Zap className="h-5 w-5" />
              一鍵同步本機最新 Radar 快照
            </Button>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              className="h-11 gap-2 px-5 text-base font-semibold"
              onClick={() => fileInputRef.current?.click()}
            >
              <Upload className="h-5 w-5" />
              手動上傳 JSON / CSV
            </Button>
          </div>
        </div>
      ) : (
        <>
          {/* 5 KPI Summary Cards */}
          <section className="grid grid-cols-2 gap-3 lg:grid-cols-5">
            <div className="glass-card rounded-2xl border border-orange-500/45 bg-orange-500/8 p-4">
              <div className="text-xs font-bold text-orange-600 dark:text-orange-300">🔥 橘框突破 (5/5 達標)</div>
              <div className="mt-1 flex items-baseline gap-2 font-mono">
                <span className="text-3xl font-extrabold text-foreground">{summary?.orangeHighlightCount ?? 0}</span>
                <span className="text-xs font-bold text-amber-600 dark:text-amber-300">
                  準突破 {summary?.nearOrangeCount ?? 0}
                </span>
              </div>
              <div className="mt-0.5 text-xs text-secondary-text">連3漲·體質·風報&gt;1·月+30%·累+20%</div>
            </div>
            <div className="glass-card rounded-2xl border border-emerald-500/35 bg-emerald-500/8 p-4">
              <div className="text-xs font-bold text-emerald-700 dark:text-emerald-300">🏆 雙引擎高度共識 (S級)</div>
              <div className="mt-1 font-mono text-3xl font-extrabold text-foreground">{summary?.sConsensusCount ?? 0}</div>
              <div className="mt-0.5 text-xs text-secondary-text">Radar 強勢 ∩ DSA 偏多 ∩ 不追高</div>
            </div>
            <div className="glass-card rounded-2xl border border-primary/35 bg-primary/8 p-4">
              <div className="text-xs font-bold text-primary">🎯 比對超精選名單</div>
              <div className="mt-1 font-mono text-3xl font-extrabold text-foreground">
                {summary?.top100Count ?? top100Base.length}
                <span className="ml-1 text-base font-semibold text-muted-text">/ 100</span>
              </div>
              <div className="mt-0.5 text-xs text-secondary-text">最高 100 檔雙引擎重疊精選</div>
            </div>
            <div className="glass-card rounded-2xl border border-subtle p-4">
              <div className="text-xs font-bold text-secondary-text">✅ DSA 深度覆核進度</div>
              <div className="mt-1 font-mono text-3xl font-extrabold text-foreground">
                {summary?.dsaCovered ?? 0} <span className="text-lg text-muted-text">/ {summary?.radarTotal ?? 0}</span>
              </div>
              <div className="mt-0.5 text-xs text-secondary-text">待覆核 {summary?.pendingDsa ?? 0} 檔</div>
            </div>
            <div className="glass-card rounded-2xl border border-rose-500/25 bg-rose-500/5 p-4">
              <div className="text-xs font-bold text-secondary-text">📊 法人連續買賣 / 排雷</div>
              <div className="mt-1 flex items-baseline gap-2.5 font-mono text-2xl font-extrabold">
                <span className="text-rose-600 dark:text-rose-400">連買 {summary?.instBuyStreakCount ?? 0}</span>
                <span className="text-green-600 dark:text-green-400">連賣 {summary?.instSellStreakCount ?? 0}</span>
              </div>
              <div className="mt-0.5 text-xs text-secondary-text">
                🛡️ 處置排雷 {summary?.vetoCount ?? 0} · 觀望/過熱 {summary?.overheatedCount ?? 0}
              </div>
            </div>
          </section>

          {/* Main 3 Tabs Bar */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="inline-flex items-center gap-1 rounded-2xl border border-subtle bg-card/85 p-1">
              <button
                type="button"
                onClick={() => setActiveTab('top100')}
                className={`inline-flex h-10 items-center gap-2 rounded-xl px-4 text-sm font-bold transition-all ${
                  activeTab === 'top100'
                    ? 'bg-primary text-primary-foreground shadow-sm'
                    : 'text-secondary-text hover:bg-hover hover:text-foreground'
                }`}
              >
                <Trophy className="h-4 w-4" />
                比對超精選 Top 100 ({top100Base.length})
              </button>
              <button
                type="button"
                onClick={() => setActiveTab('divergence')}
                className={`inline-flex h-10 items-center gap-2 rounded-xl px-4 text-sm font-bold transition-all ${
                  activeTab === 'divergence'
                    ? 'bg-primary text-primary-foreground shadow-sm'
                    : 'text-secondary-text hover:bg-hover hover:text-foreground'
                }`}
              >
                <Scale className="h-4 w-4" />
                全名單與分歧雷達 ({data.allItems.length})
              </button>
              <button
                type="button"
                onClick={() => {
                  setActiveTab('accuracy');
                  void loadAccuracy(radarWeight, accuracyTopN);
                }}
                className={`inline-flex h-10 items-center gap-2 rounded-xl px-4 text-sm font-bold transition-all ${
                  activeTab === 'accuracy'
                    ? 'bg-primary text-primary-foreground shadow-sm'
                    : 'text-secondary-text hover:bg-hover hover:text-foreground'
                }`}
              >
                <BarChart3 className="h-4 w-4" />
                三方勝率實證對決（T+5/10/20）
              </button>
            </div>

            {activeTab === 'top100' ? (
              <div className="flex flex-wrap items-center gap-2">
                {checkedCodes.size > 0 ? (
                  <Button
                    type="button"
                    variant="home-action-ai"
                    size="sm"
                    className="h-9 gap-1.5 px-3.5 text-sm font-bold"
                    disabled={batchAdding}
                    isLoading={batchAdding}
                    onClick={() => void handleBatchAddToWatchlist()}
                  >
                    <Star className="h-4 w-4" />
                    將勾選加入個人自選（{checkedCodes.size} 檔）
                  </Button>
                ) : null}
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  className="h-9 gap-1.5 px-3 text-sm font-semibold"
                  disabled={filteredTop100.length === 0}
                  onClick={() => exportTop100Csv(filteredTop100, activeSnap?.tradeDate ?? '')}
                >
                  <Download className="h-4 w-4" />
                  匯出超精選 CSV
                </Button>
              </div>
            ) : null}
          </div>

          {/* ==================== TAB 1: SUPER-SELECTED TOP 100 ==================== */}
          {activeTab === 'top100' ? (
            top100Base.length === 0 ? (
              <div className="glass-card flex flex-col items-center justify-center gap-3 rounded-2xl border border-subtle p-10 text-center">
                <Sparkles className="h-10 w-10 text-primary" />
                <h3 className="text-xl font-extrabold text-foreground">
                  已載入 {summary?.radarTotal ?? 0} 檔 Radar 精選，尚待 DSA 完成深度覆核
                </h3>
                <p className="max-w-lg text-sm text-secondary-text">
                  點擊下方按鈕，由 Strata 主力 ＋ Groq 雲端並行補跑 Radar 精選的技術面與即時新聞分析，完成後立刻自動生成「雙引擎比對超精選 Top 100」！
                </p>
                {data.pendingRadarTop35Codes.length > 0 ? (
                  <Button
                    type="button"
                    variant="home-action-ai"
                    size="sm"
                    className="h-10 gap-2 px-5 text-sm font-bold"
                    disabled={runningBatch}
                    isLoading={runningBatch}
                    onClick={() => void handleBatchAnalyzePending(data.pendingRadarTop35Codes, 'Radar 前 35 強')}
                  >
                    <Play className="h-4 w-4" />
                    立即補跑 Radar 前 35 強（{data.pendingRadarTop35Codes.length} 檔）
                  </Button>
                ) : null}
              </div>
            ) : (
              <div className="space-y-3">
                {/* Top 100 Quick Filters & Sort Toolbar */}
                <div className="flex flex-wrap items-center justify-between gap-2.5">
                  <div className="flex flex-wrap items-center gap-1.5">
                    {(
                      [
                        { key: 'all', label: '全部', count: top100Base.length },
                        { key: 'orange', label: '🔥 橘框 5/5', count: top100Stats.orange },
                        { key: 'near_orange', label: '⚡ 4/5 準突破', count: top100Stats.nearOrange + top100Stats.orange },
                        { key: 'inst_buy', label: '🔴 法人連買 (連2+)', count: top100Stats.instBuy },
                        { key: 'inst_sell', label: '🟢 法人連賣 (跑2+)', count: top100Stats.instSell },
                        { key: 'rr_ok', label: '🎯 風報比 > 1', count: top100Stats.rrOk },
                      ] as Array<{ key: TopFilter; label: string; count: number }>
                    ).map((f) => (
                      <button
                        key={f.key}
                        type="button"
                        onClick={() => setTopFilter(f.key)}
                        className={`inline-flex h-8 items-center gap-1.5 rounded-xl border px-3 text-xs font-bold transition-colors ${
                          topFilter === f.key
                            ? f.key === 'orange'
                              ? 'border-orange-500 bg-orange-500 text-white'
                              : 'border-primary/50 bg-primary/15 text-primary'
                            : 'border-subtle bg-card/75 text-secondary-text hover:text-foreground'
                        }`}
                      >
                        <span>{f.label}</span>
                        <span className="font-mono opacity-85">{f.count}</span>
                      </button>
                    ))}
                  </div>

                  <div className="inline-flex items-center gap-2 rounded-xl border border-subtle bg-card/80 px-3 py-1 text-xs">
                    <span className="font-semibold text-secondary-text">排序：</span>
                    <select
                      value={topSort}
                      onChange={(e) => setTopSort(e.target.value as TopSort)}
                      className="bg-transparent text-xs font-bold text-foreground focus:outline-none"
                    >
                      <option value="default">橘框優先 → 共識分</option>
                      <option value="consensus">雙引擎共識分高 → 低</option>
                      <option value="inst_streak">法人連買天數高 → 低</option>
                      <option value="rr">風報比 (R/R) 高 → 低</option>
                      <option value="rev_yoy">月營收 YoY 高 → 低</option>
                      <option value="radar">Radar 量化分高 → 低</option>
                      <option value="dsa">DSA 評分高 → 低</option>
                    </select>
                  </div>
                </div>

                {filteredTop100.length === 0 ? (
                  <div className="glass-card rounded-2xl border border-subtle p-8 text-center text-sm text-secondary-text">
                    目前篩選條件下尚無符合標的，請切換其他篩選或按「全部」檢視完整 Top 100 名單。
                  </div>
                ) : (
                  <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
                    {filteredTop100.map((item, idx) => {
                      const checked = checkedCodes.has(item.stockCode);
                      const cardFrameClass = item.orangeHighlight
                        ? 'border-2 border-orange-500 ring-2 ring-orange-500/25 bg-orange-50/75 dark:bg-orange-500/[0.08] shadow-[0_6px_26px_rgba(249,115,22,0.22)]'
                        : item.consensusTier === 's_consensus'
                          ? 'border-emerald-500/45 bg-emerald-500/[0.03]'
                          : 'border-subtle';

                      return (
                        <div
                          key={item.stockCode}
                          className={`glass-card flex flex-col justify-between gap-3 rounded-2xl border p-4 sm:p-5 transition-all ${cardFrameClass}`}
                        >
                          {/* Top Header */}
                          <div className="flex flex-wrap items-start justify-between gap-3">
                            <div className="flex min-w-0 flex-1 items-start gap-2.5">
                              <span
                                className={`inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl font-mono text-sm font-extrabold ${
                                  item.orangeHighlight
                                    ? 'bg-orange-500 text-white'
                                    : 'bg-primary/15 text-primary'
                                }`}
                              >
                                #{idx + 1}
                              </span>
                              <div className="min-w-0">
                                <div className="flex flex-wrap items-center gap-1.5">
                                  <span className="text-xl font-extrabold text-foreground">{item.stockName}</span>
                                  <span className="font-mono text-sm font-semibold text-secondary-text">{item.baseCode}</span>
                                  <Badge variant="default" size="sm" className="text-xs font-semibold">
                                    {item.radarIndustry || item.marketBadge}
                                  </Badge>
                                  <InstStreakBadge label={item.instStreakLabel} days={item.instStreakDays} />
                                  {item.priceUpStreak != null && item.priceUpStreak >= 3 ? (
                                    <span
                                      title={`股價已連續 ${item.priceUpStreak} 個交易日收紅上漲`}
                                      className="inline-flex items-center rounded-md border border-orange-500/45 bg-orange-500/15 px-1.5 py-0.5 font-mono text-xs font-extrabold text-orange-600 dark:text-orange-300"
                                    >
                                      連{item.priceUpStreak}漲
                                    </span>
                                  ) : null}
                                  {item.orangeHighlight ? (
                                    <span className="inline-flex items-center gap-0.5 rounded-lg bg-orange-500 px-2 py-0.5 text-xs font-extrabold text-white shadow-sm">
                                      🔥 橘框突破 5/5
                                    </span>
                                  ) : item.orangeScore === 4 ? (
                                    <span className="inline-flex items-center gap-0.5 rounded-lg border border-amber-500/50 bg-amber-500/15 px-2 py-0.5 text-xs font-bold text-amber-700 dark:text-amber-300">
                                      ⚡ 4/5 準突破
                                    </span>
                                  ) : null}
                                  <span className={`inline-flex items-center gap-1 rounded-lg border px-2 py-0.5 text-xs font-bold ${tierBadgeClass(item.consensusTier)}`}>
                                    {item.consensusTier === 's_consensus' ? <Award className="h-3.5 w-3.5" /> : null}
                                    {item.consensusLabel}
                                  </span>
                                  {item.isNotice ? (
                                    <span className="inline-flex items-center gap-0.5 rounded-lg border border-amber-500/40 bg-amber-500/15 px-1.5 py-0.5 text-xs font-bold text-amber-700 dark:text-amber-300">
                                      <AlertTriangle className="h-3 w-3" /> 注意股
                                    </span>
                                  ) : null}
                                  {item.inPersonalWatchlist ? (
                                    <span className="rounded-lg bg-primary/12 px-2 py-0.5 text-xs font-semibold text-primary">
                                      ★ 已在自選
                                    </span>
                                  ) : null}
                                </div>
                              </div>
                            </div>

                            <div className="flex shrink-0 items-center gap-3">
                              <div className="rounded-xl border border-emerald-500/35 bg-emerald-500/10 px-2.5 py-1 text-center font-mono">
                                <div className="text-[10px] font-bold leading-none text-emerald-700 dark:text-emerald-300">雙引擎共識</div>
                                <div className="mt-0.5 text-2xl font-extrabold leading-none text-green-600 dark:text-green-400">
                                  {fmtNum(item.consensusScore, 1)}
                                </div>
                              </div>
                              <div className="text-right font-mono tabular-nums">
                                <div className="text-2xl font-extrabold leading-none text-foreground">{fmtPrice(item.price)}</div>
                                <div className={`mt-1 text-sm font-bold ${twChangeClass(item.changePct)}`}>{fmtPct(item.changePct)}</div>
                              </div>
                            </div>
                          </div>

                          {/* Head-to-Head Dual Engine Comparison Body (Clean 2-Column Split) */}
                          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                            {/* Left: tw_stock_radar Fundamental + Chips */}
                            <div className="flex flex-col justify-between gap-2.5 rounded-2xl border border-sky-500/20 bg-base/55 p-3.5">
                              <div className="flex items-center justify-between gap-2">
                                <span className="whitespace-nowrap text-xs font-bold text-sky-600 dark:text-sky-300">
                                  📡 Radar 量化
                                </span>
                                <span className="whitespace-nowrap rounded-md bg-sky-500/15 px-2 py-0.5 font-mono text-xs font-extrabold text-sky-700 dark:text-sky-300">
                                  {fmtNum(item.radarScore, 0)} 分 · {item.radarRecommendation}
                                </span>
                              </div>

                              <div className="grid grid-cols-2 gap-1.5 font-mono text-xs">
                                <div className="rounded-lg bg-card/90 px-2.5 py-1.5">
                                  <div className="text-[10px] text-muted-text">月營收 / 累計 YoY</div>
                                  <div className="mt-0.5 flex flex-wrap items-baseline gap-1 font-bold">
                                    <span className={twSignClass(item.radarRevYoy)}>{fmtPct(item.radarRevYoy)}</span>
                                    {item.radarRevCumYoy != null ? (
                                      <>
                                        <span className="text-muted-text">/</span>
                                        <span className={`text-[11px] ${twSignClass(item.radarRevCumYoy)}`}>
                                          {fmtPct(item.radarRevCumYoy)}
                                        </span>
                                      </>
                                    ) : null}
                                  </div>
                                </div>
                                <div className="rounded-lg bg-card/90 px-2.5 py-1.5">
                                  <div className="text-[10px] text-muted-text">PE / 殖利率</div>
                                  <div className="mt-0.5 font-bold text-foreground">
                                    {fmtNum(item.radarPe, 1)} / {item.radarYield != null ? `${item.radarYield.toFixed(1)}%` : '—'}
                                  </div>
                                </div>
                                {/* Compact Institutional 5D Row: tightened gap + Taiwan Red(+)/Green(-) */}
                                <div className="col-span-2 flex flex-wrap items-center gap-2 rounded-lg bg-card/90 px-2.5 py-1.5">
                                  <span className="whitespace-nowrap text-[10px] text-muted-text">5日外資/投信(張)</span>
                                  <span className="inline-flex items-center gap-1 font-bold">
                                    <span className={twSignClass(item.radarForeign5D)}>{fmtLots(item.radarForeign5D)}</span>
                                    <span className="text-muted-text">/</span>
                                    <span className={twSignClass(item.radarTrust5D)}>{fmtLots(item.radarTrust5D)}</span>
                                  </span>
                                </div>
                              </div>

                              {item.radarReasons.length > 0 ? (
                                <div className="flex flex-wrap gap-1">
                                  {item.radarReasons.slice(0, 3).map((r, i) => (
                                    <span key={i} className="rounded-md border border-subtle bg-card/80 px-1.5 py-0.5 text-[11px] text-secondary-text">
                                      {r}
                                    </span>
                                  ))}
                                </div>
                              ) : null}
                            </div>

                            {/* Right: DSA Technical + Sentiment + Risk/Reward + Sniper Levels */}
                            <div className="flex flex-col justify-between gap-2.5 rounded-2xl border border-violet-500/20 bg-base/55 p-3.5">
                              <div className="flex items-center justify-between gap-2">
                                <span className="whitespace-nowrap text-xs font-bold text-violet-600 dark:text-violet-300">
                                  🧠 DSA 技術與狙擊
                                </span>
                                <span className="whitespace-nowrap rounded-md bg-violet-500/15 px-2 py-0.5 text-xs font-extrabold text-violet-700 dark:text-violet-300">
                                  {item.dsaActionLabel || '—'}
                                </span>
                              </div>

                              <div className="flex items-center justify-between gap-3">
                                <div className="min-w-0 flex-1 space-y-1.5 font-mono text-xs">
                                  <div className="flex items-center justify-between gap-2 rounded-lg bg-card/90 px-2.5 py-1">
                                    <span className="whitespace-nowrap text-[10px] text-muted-text">風報比 (R/R)</span>
                                    <span
                                      className={`font-extrabold ${
                                        item.riskRewardRatio == null
                                          ? 'text-muted-text'
                                          : item.riskRewardRatio > 1
                                            ? 'text-orange-600 dark:text-orange-400'
                                            : 'text-amber-600 dark:text-amber-300'
                                      }`}
                                    >
                                      {item.riskRewardRatio != null ? `${item.riskRewardRatio.toFixed(2)}x` : '—'}
                                    </span>
                                  </div>
                                  <div className="flex items-center justify-between gap-2 rounded-lg bg-card/90 px-2.5 py-1">
                                    <span className="whitespace-nowrap text-[10px] text-muted-text">距理想買點</span>
                                    <span
                                      className={`font-bold ${
                                        item.distanceToIdealBuyPct == null
                                          ? 'text-muted-text'
                                          : item.distanceToIdealBuyPct <= 2
                                            ? 'text-green-600 dark:text-green-400'
                                            : item.distanceToIdealBuyPct > 5
                                              ? 'text-amber-600 dark:text-amber-300'
                                              : 'text-foreground'
                                      }`}
                                    >
                                      {item.distanceToIdealBuyPct != null ? fmtPct(item.distanceToIdealBuyPct) : '—'}
                                    </span>
                                  </div>
                                  <div className="flex items-center justify-between gap-2 rounded-lg bg-card/90 px-2.5 py-1">
                                    <span className="whitespace-nowrap text-[10px] text-muted-text">MA5 乖離</span>
                                    <span className={item.dsaBiasMa5 && item.dsaBiasMa5 > 5 ? 'font-bold text-amber-600' : 'font-bold text-green-600 dark:text-green-400'}>
                                      {fmtPct(item.dsaBiasMa5)}
                                    </span>
                                  </div>
                                </div>
                                <MiniArcGauge score={item.dsaScore} size={74} isEn={isEn} />
                              </div>

                              {/* 3-Column Sniper Price Bar: Stop Loss / Ideal Buy / Take Profit */}
                              <div className="grid grid-cols-3 gap-1.5 text-center font-mono text-xs">
                                <div className="rounded-lg bg-card/90 px-1.5 py-1">
                                  <div className="text-[10px] text-muted-text">停損參考</div>
                                  <div className="font-bold text-green-600 dark:text-green-400">{fmtPrice(item.dsaStopLoss)}</div>
                                </div>
                                <div className="rounded-lg bg-card/90 px-1.5 py-1">
                                  <div className="text-[10px] text-muted-text">理想買點</div>
                                  <div className="font-bold text-primary">{fmtPrice(item.dsaIdealBuy)}</div>
                                </div>
                                <div className="rounded-lg bg-card/90 px-1.5 py-1">
                                  <div className="text-[10px] text-muted-text">止盈目標</div>
                                  <div className="font-bold text-rose-600 dark:text-rose-400">{fmtPrice(item.dsaTakeProfit)}</div>
                                </div>
                              </div>
                            </div>
                          </div>

                          {/* 5-Criteria Orange Breakthrough Progress Checklist */}
                          <OrangeCriteriaStrip item={item} />

                      {/* Footer Actions */}
                      <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
                        <button
                          type="button"
                          disabled={item.inPersonalWatchlist}
                          onClick={() => toggleChecked(item.stockCode)}
                          className={`inline-flex h-8 items-center gap-1.5 rounded-xl border px-3 text-xs font-bold transition-colors ${
                            item.inPersonalWatchlist
                              ? 'cursor-default border-subtle bg-base/40 text-muted-text'
                              : checked
                                ? 'border-primary bg-primary/15 text-primary'
                                : 'border-subtle bg-base/60 text-foreground hover:border-primary/50'
                          }`}
                        >
                          <span className={`flex h-4 w-4 items-center justify-center rounded border ${checked ? 'border-primary bg-primary text-primary-foreground' : 'border-subtle'}`}>
                            {checked || item.inPersonalWatchlist ? <Check className="h-3 w-3" /> : null}
                          </span>
                          {item.inPersonalWatchlist ? '已在個人自選' : '勾選加入自選'}
                        </button>

                        <div className="flex flex-wrap items-center gap-1.5">
                          {item.dsaRecordId ? (
                            <Button
                              type="button"
                              variant="secondary"
                              size="sm"
                              className="h-8 gap-1 px-2.5 text-xs font-semibold"
                              onClick={() => navigate(`/?recordId=${item.dsaRecordId}`)}
                            >
                              <FileText className="h-3.5 w-3.5" />
                              完整 AI 報告
                            </Button>
                          ) : null}
                          <Button
                            type="button"
                            variant="secondary"
                            size="sm"
                            className="h-8 gap-1 px-2.5 text-xs"
                            disabled={singleCodeBusy === item.stockCode}
                            onClick={() => void handleAnalyzeSingle(item)}
                          >
                            <RefreshCw className={`h-3.5 w-3.5 ${singleCodeBusy === item.stockCode ? 'animate-spin' : ''}`} />
                            重算
                          </Button>
                          <a
                            href={item.yahooUrl}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex h-8 items-center gap-1 rounded-xl border border-subtle bg-base/60 px-2.5 text-xs font-bold text-violet-600 hover:border-violet-400 dark:text-violet-300"
                          >
                            Yahoo <ExternalLink className="h-3 w-3" />
                          </a>
                          <a
                            href={item.twseUrl}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex h-8 items-center gap-1 rounded-xl border border-subtle bg-base/60 px-2.5 text-xs font-bold text-sky-600 hover:border-sky-400 dark:text-sky-300"
                          >
                            證交所 <ExternalLink className="h-3 w-3" />
                          </a>
                        </div>
                      </div>
                    </div>
                  );
                })}
                  </div>
                )}
              </div>
            )
          ) : activeTab === 'divergence' ? (
            /* ==================== TAB 2: FULL LIST & DIVERGENCE RADAR ==================== */
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2.5">
                <div className="flex flex-wrap items-center gap-1.5">
                  {(
                    [
                      { key: 'all', label: '全部', count: data.allItems.length },
                      { key: 's_consensus', label: '🏆 雙引擎共識', count: summary?.sConsensusCount ?? 0 },
                      { key: 'radar_strong_overheated', label: '⏳ 財報強・過熱/觀望', count: summary?.overheatedCount ?? 0 },
                      { key: 'dsa_strong_only', label: '⚡ 僅 DSA 強勢', count: summary?.dsaOnlyCount ?? 0 },
                      { key: 'pending_dsa', label: '🔬 待 DSA 覆核', count: summary?.pendingDsa ?? 0 },
                      { key: 'veto_disposal', label: '🛡️ 處置排雷', count: summary?.vetoCount ?? 0 },
                    ] as Array<{ key: TierFilter; label: string; count: number }>
                  ).map((f) => (
                    <button
                      key={f.key}
                      type="button"
                      onClick={() => setTierFilter(f.key)}
                      className={`inline-flex h-8 items-center gap-1.5 rounded-xl border px-3 text-sm font-semibold transition-colors ${
                        tierFilter === f.key
                          ? 'border-primary/50 bg-primary/15 text-primary'
                          : 'border-subtle bg-card/70 text-secondary-text hover:text-foreground'
                      }`}
                    >
                      <span>{f.label}</span>
                      <span className="font-mono text-xs opacity-80">{f.count}</span>
                    </button>
                  ))}
                </div>

                <div className="relative w-56">
                  <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-text" />
                  <input
                    type="text"
                    value={searchTerm}
                    onChange={(e) => setSearchTerm(e.target.value)}
                    placeholder="篩選代號、股名或產業"
                    className="h-9 w-full rounded-xl border border-subtle bg-card/80 pl-9 pr-7 text-sm text-foreground focus:border-primary/50 focus:outline-none"
                  />
                  {searchTerm ? (
                    <button type="button" onClick={() => setSearchTerm('')} className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-text">
                      <X className="h-3.5 w-3.5" />
                    </button>
                  ) : null}
                </div>
              </div>

              <div className="glass-card overflow-hidden rounded-2xl border border-subtle">
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[1040px] border-collapse text-left text-sm">
                    <thead className="whitespace-nowrap border-b border-subtle bg-base/90 text-xs font-bold text-secondary-text">
                      <tr>
                        <th className="px-3.5 py-3">標的 / 連買賣 / 產業</th>
                        <th className="px-2.5 py-3">共識與分歧診斷</th>
                        <th className="px-2.5 py-3 text-right">共識分</th>
                        <th className="px-2.5 py-3 text-right">Radar / 月營YoY</th>
                        <th className="px-2.5 py-3 text-right">5日外/投(張)</th>
                        <th className="px-2.5 py-3 text-center">DSA 情緒 / 建議</th>
                        <th className="px-2.5 py-3 text-right">風報比 / 乖離</th>
                        <th className="px-2.5 py-3 text-right">現價 / 漲跌</th>
                        <th className="px-3.5 py-3 text-right">操作</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-subtle/60">
                      {filteredAllItems.map((item) => (
                        <tr
                          key={item.stockCode}
                          className={`hover:bg-hover/60 ${
                            item.orangeHighlight ? 'bg-orange-500/8' : ''
                          }`}
                        >
                          <td className="px-3.5 py-2.5">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="text-base font-bold text-foreground">{item.stockName}</span>
                              <InstStreakBadge label={item.instStreakLabel} days={item.instStreakDays} compact />
                              {item.orangeHighlight ? (
                                <span className="rounded bg-orange-500 px-1.5 py-0.5 text-[10px] font-extrabold text-white">
                                  🔥橘框
                                </span>
                              ) : null}
                              {item.isDisposal ? (
                                <ShieldAlert className="h-4 w-4 text-rose-500" aria-label="處置股" />
                              ) : null}
                            </div>
                            <div className="font-mono text-xs text-muted-text">
                              {item.baseCode} · {item.radarIndustry || item.marketBadge}
                            </div>
                          </td>
                          <td className="whitespace-nowrap px-2.5 py-2.5">
                            <span className={`inline-flex items-center rounded-lg border px-2 py-0.5 text-xs font-bold ${tierBadgeClass(item.consensusTier)}`}>
                              {item.consensusLabel}
                            </span>
                          </td>
                          <td className="px-2.5 py-2.5 text-right font-mono text-base font-extrabold text-green-600 dark:text-green-400">
                            {fmtNum(item.consensusScore, 1)}
                          </td>
                          <td className="px-2.5 py-2.5 text-right font-mono text-xs">
                            <div className="text-sm font-bold text-sky-600 dark:text-sky-300">
                              {item.radarScore != null ? `${item.radarScore.toFixed(0)}分` : '未入百強'}
                            </div>
                            <div className={`font-semibold ${twSignClass(item.radarRevYoy)}`}>
                              YoY {fmtPct(item.radarRevYoy)}
                            </div>
                          </td>
                          <td className="whitespace-nowrap px-2.5 py-2.5 text-right font-mono text-xs font-semibold">
                            {item.radarForeign5D != null || item.radarTrust5D != null ? (
                              <span className="inline-flex items-center gap-1">
                                <span className={twSignClass(item.radarForeign5D)}>{fmtLots(item.radarForeign5D)}</span>
                                <span className="text-muted-text">/</span>
                                <span className={twSignClass(item.radarTrust5D)}>{fmtLots(item.radarTrust5D)}</span>
                              </span>
                            ) : (
                              '—'
                            )}
                          </td>
                          <td className="whitespace-nowrap px-2.5 py-2.5">
                            <div className="flex items-center justify-center gap-2">
                              <MiniArcGauge score={item.dsaScore} size={40} isEn={isEn} />
                              <span className="text-xs font-bold text-foreground">{item.dsaActionLabel || '待覆核'}</span>
                            </div>
                          </td>
                          <td className="whitespace-nowrap px-2.5 py-2.5 text-right font-mono text-xs">
                            <div
                              className={`text-sm font-bold ${
                                item.riskRewardRatio != null && item.riskRewardRatio > 1
                                  ? 'text-orange-600 dark:text-orange-400'
                                  : 'text-foreground'
                              }`}
                            >
                              {item.riskRewardRatio != null ? `R/R ${item.riskRewardRatio.toFixed(2)}x` : '—'}
                            </div>
                            <div className="text-muted-text">乖離 {fmtPct(item.dsaBiasMa5)}</div>
                          </td>
                          <td className="px-2.5 py-2.5 text-right font-mono text-sm">
                            <div className="font-bold text-foreground">{fmtPrice(item.price)}</div>
                            <div className={`text-xs font-bold ${twChangeClass(item.changePct)}`}>{fmtPct(item.changePct)}</div>
                          </td>
                          <td className="whitespace-nowrap px-3.5 py-2.5 text-right">
                            <div className="inline-flex items-center gap-1.5">
                              {item.dsaRecordId ? (
                                <button
                                  type="button"
                                  onClick={() => navigate(`/?recordId=${item.dsaRecordId}`)}
                                  className="rounded-lg border border-primary/35 bg-primary/10 px-2 py-1 text-xs font-bold text-primary hover:bg-primary/20"
                                >
                                  報告
                                </button>
                              ) : null}
                              <button
                                type="button"
                                disabled={singleCodeBusy === item.stockCode || Boolean(item.taskStatus)}
                                onClick={() => void handleAnalyzeSingle(item)}
                                className="rounded-lg border border-subtle bg-base/70 px-2 py-1 text-xs font-semibold text-foreground hover:border-primary/40"
                              >
                                {item.taskStatus ? '覆核中' : item.dsaCovered ? '重算' : '覆核'}
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          ) : (
            /* ==================== TAB 3: THREE-WAY T+5/10/20 ACCURACY SHOWDOWN ==================== */
            <div className="space-y-4">
              <div className="glass-card rounded-2xl border border-subtle p-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-xl font-extrabold text-foreground">
                      📊 三方準確度實證對決（tw_stock_radar vs DSA vs 雙引擎共識）
                    </h2>
                    <p className="mt-1 text-sm text-secondary-text">
                      {accuracy?.note || '每次同步或匯入 Radar 快照都會自動鎖定當日基準價與雙邊評分，並於 T+5 / T+10 / T+20 交易日以真實收盤價結算勝率。'}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <div className="inline-flex items-center gap-1 rounded-xl border border-subtle bg-base/70 p-1">
                      {([35, 100] as const).map((cap) => (
                        <button
                          key={cap}
                          type="button"
                          onClick={() => handleAccuracyTopNChange(cap)}
                          className={`rounded-lg px-3 py-1 text-xs font-extrabold transition-colors ${
                            accuracyTopN === cap
                              ? 'bg-primary text-primary-foreground shadow-sm'
                              : 'text-secondary-text hover:text-foreground'
                          }`}
                        >
                          {cap === 35 ? 'Top 35 精兵' : 'Top 100 全精選'}
                        </button>
                      ))}
                    </div>
                    <Badge variant="default" className="px-3 py-1 text-sm font-bold">
                      已追蹤快照：{accuracy?.snapshotsTotal ?? 0} 份
                    </Badge>
                  </div>
                </div>

                {/* Side-by-Side 3-Engine Scorecards */}
                <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-3">
                  {(
                    [
                      { snakeKey: 'radar_top35', camelKey: 'radarTop35', fallbackLabel: `tw_stock_radar Top ${accuracyTopN}` },
                      { snakeKey: 'dsa_top35', camelKey: 'dsaTop35', fallbackLabel: `DSA 單引擎 Top ${accuracyTopN}` },
                      { snakeKey: 'consensus_top35', camelKey: 'consensusTop35', fallbackLabel: `雙引擎比對超精選 Top ${accuracyTopN}` },
                    ] as const
                  ).map(({ snakeKey, camelKey, fallbackLabel }) => {
                    const eng = accuracy?.engines?.[camelKey] ?? accuracy?.engines?.[snakeKey];
                    const isConsensus = snakeKey === 'consensus_top35';
                    return (
                      <div
                        key={snakeKey}
                        className={`rounded-2xl border p-4 ${
                          isConsensus
                            ? 'border-emerald-500/45 bg-emerald-500/8'
                            : snakeKey === 'radar_top35'
                              ? 'border-sky-500/35 bg-sky-500/5'
                              : 'border-violet-500/35 bg-violet-500/5'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <h3 className="text-base font-extrabold text-foreground">
                            {isConsensus ? '🏆 ' : snakeKey === 'radar_top35' ? '📡 ' : '🧠 '}
                            {eng?.label ?? fallbackLabel}
                          </h3>
                          {isConsensus ? (
                            <span className="rounded-full bg-emerald-500/20 px-2 py-0.5 text-xs font-bold text-emerald-700 dark:text-emerald-300">
                              雙引擎合體
                            </span>
                          ) : null}
                        </div>

                        <div className="mt-3 space-y-2.5">
                          {(accuracy?.horizons ?? [5, 10, 20]).map((h) => {
                            const m = eng?.byHorizon?.[String(h)];
                            return (
                              <div key={h} className="rounded-xl border border-subtle bg-card/85 p-3">
                                <div className="flex items-center justify-between">
                                  <span className="font-mono text-sm font-extrabold text-foreground">T+{h} 交易日</span>
                                  <span className="text-xs text-muted-text">
                                    已結算 {m?.evaluatedCount ?? 0} 筆 · 待滿期 {m?.pendingCount ?? 0} 筆
                                  </span>
                                </div>
                                {m && m.evaluatedCount > 0 ? (
                                  <div className="mt-2 grid grid-cols-3 gap-2 text-center font-mono">
                                    <div>
                                      <div className="text-[11px] text-muted-text">勝率</div>
                                      <div className="text-lg font-extrabold text-green-600 dark:text-green-400">
                                        {m.winRatePct?.toFixed(1)}%
                                      </div>
                                    </div>
                                    <div>
                                      <div className="text-[11px] text-muted-text">平均報酬</div>
                                      <div className={`text-lg font-extrabold ${twChangeClass(m.avgReturnPct)}`}>
                                        {fmtPct(m.avgReturnPct)}
                                      </div>
                                    </div>
                                    <div>
                                      <div className="text-[11px] text-muted-text">中位數</div>
                                      <div className={`text-lg font-extrabold ${twChangeClass(m.medianReturnPct)}`}>
                                        {fmtPct(m.medianReturnPct)}
                                      </div>
                                    </div>
                                  </div>
                                ) : (
                                  <div className="mt-2 flex items-center gap-1.5 text-xs text-secondary-text">
                                    <CheckCircle2 className="h-3.5 w-3.5 text-muted-text" />
                                    <span>尚待累積滿 {h} 個交易日收盤資料（絕不捏造數據）</span>
                                  </div>
                                )}
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              {accuracy && accuracy.recentTrades.length > 0 ? (
                <div className="glass-card overflow-hidden rounded-2xl border border-subtle">
                  <div className="border-b border-subtle px-4 py-3 text-sm font-bold text-foreground">
                    已結算真實績效明細（最近 {accuracy.recentTrades.length} 筆）
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-sm">
                      <thead className="border-b border-subtle bg-base/80 text-xs text-secondary-text">
                        <tr>
                          <th className="px-3.5 py-2.5">引擎</th>
                          <th className="px-2.5 py-2.5">週期</th>
                          <th className="px-2.5 py-2.5">快照日</th>
                          <th className="px-2.5 py-2.5">標的</th>
                          <th className="px-2.5 py-2.5 text-right">基準價 → 結算價</th>
                          <th className="px-3.5 py-2.5 text-right">真實報酬</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-subtle/60 font-mono text-xs">
                        {accuracy.recentTrades.map((tr, i) => (
                          <tr key={`${tr.engine}-${tr.horizon}-${tr.stockCode}-${i}`}>
                            <td className="px-3.5 py-2 font-sans font-semibold">{tr.engine}</td>
                            <td className="px-2.5 py-2">T+{tr.horizon}</td>
                            <td className="px-2.5 py-2">{tr.tradeDate}</td>
                            <td className="px-2.5 py-2 font-sans font-bold text-foreground">
                              {tr.stockName} ({tr.stockCode})
                            </td>
                            <td className="px-2.5 py-2 text-right">
                              {fmtPrice(tr.entryPrice)} → {fmtPrice(tr.exitPrice)}
                            </td>
                            <td className={`px-3.5 py-2 text-right font-bold ${twChangeClass(tr.returnPct)}`}>
                              {fmtPct(tr.returnPct)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              ) : null}
            </div>
          )}
        </>
      )}
    </div>
  );
};

export default DualEngineComparePage;
