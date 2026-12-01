import type React from 'react';
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { History } from 'lucide-react';
import { historyApi } from '../../api/history';
import { Badge } from '../common';
import { DashboardStateBlock } from '../dashboard';
import { useUiLanguage } from '../../contexts/UiLanguageContext';
import type { DailyHistoryItem } from '../../types/analysis';
import { getSentimentColor } from '../../types/analysis';
import { getTodayInShanghai } from '../../utils/format';
import {
  buildDecisionActionLabelMap,
  getDecisionActionLabel,
  getDecisionActionTone,
} from '../../utils/decisionAction';
import { truncateStockName } from '../../utils/stockName';

/** 各日期清單上次捲動到的位置（issue #1661 OR-COR-278fd558）。 */
interface DailyHistoryScrollMemory {
  current: Record<string, number>;
}

interface DailyHistoryPanelProps {
  selectedRecordId?: number | null;
  onSelectRecord: (recordId: number) => void;
  /**
   * 受控日期（issue #1661 OR-COR-278fd558）：首頁歷史抽屜在手機上隨行點擊關閉
   * 卸載，日期狀態必須寄存在不卸載的父級（HomePage），重開抽屜才不回跳今天。
   * 缺省時退回元件內部狀態（獨立使用/測試）。
   */
  dateKey?: string;
  onDateKeyChange?: (dateKey: string) => void;
  /**
   * 捲動位置存儲（issue #1661 OR-COR-278fd558）：與日期同理，抽屜卸載會連帶丟掉
   * 清單的捲動位置，須寄存在不卸載的父級（HomePage），重開抽屜才能回到原位置。
   * 隱藏的桌面實例與抽屜實例共享同一份。缺省時退回元件內部存儲（獨立使用/測試）。
   */
  scrollMemory?: DailyHistoryScrollMemory;
  /**
   * 最近一份大盤復盤入口（OR-COM-91cc3feb）：舊個股欄把 MARKET 行注入歷史區，
   * 換成按日清單後由 HomePage 傳入最新復盤，保住「重開已儲存復盤」的入口。
   */
  marketReviewEntry?: { id: number; name: string; createdAt?: string } | null;
  className?: string;
}

/** 單頁條數：面板自動翻頁取滿 total（OR-COR-899887df），僅超長日才發後續請求 */
const DAILY_PAGE_SIZE = 100;
/** 防禦上限：超過該頁數視為異常回應，停止翻頁避免死循環 */
const DAILY_MAX_PAGES = 50;
/**
 * 自動翻頁重取上限（OR-COR-e9d99614）：後端每次請求重新排序並按偏移量切頁，翻頁
 * 期間有新報告寫入/刪除時頁邊界會移動（後一頁重複前一頁末尾的行、新報告無入口）。
 * 檢測到邊界移動即從第 1 頁重取；持續寫入時收尾於按紀錄去重後的結果。
 */
const DAILY_MAX_RESYNC_ATTEMPTS = 2;

/**
 * 第 1 頁快照權杖（OR-COR-e9d99614 總數恆定的替換競態）：按序拼接的紀錄 ID 串。
 * 翻頁期間「刪一條 + 新增一條」不改變 total，只有首頁內容（ID 序列）能證明
 * 各頁是否取自同一快照。
 */
const dailyFirstPageToken = (items: DailyHistoryItem[]): string =>
  items.map((item) => item.id).join(',');

/**
 * 首頁歷史區「日期回看」面板（issue #1661，G1a 方案一）。
 * 日期口徑 = 北京時間（Asia/Shanghai）的分析生成日期；同股同日多份取最新一份
 * （analysis_count 標註份數，逐份下鑽留待下期）；清單按日期 key 重掛載 +
 * 請求序號/AbortController 守衛競態；唯讀，無刪除/寫操作入口。
 */
const DailyHistoryPanel: React.FC<DailyHistoryPanelProps> = ({
  selectedRecordId = null,
  onSelectRecord,
  dateKey: controlledDateKey,
  onDateKeyChange,
  scrollMemory: controlledScrollMemory,
  marketReviewEntry = null,
  className = '',
}) => {
  const { t } = useUiLanguage();
  const [internalDateKey, setInternalDateKey] = useState(() => getTodayInShanghai());
  const dateKey = controlledDateKey ?? internalDateKey;
  const internalScrollMemory = useRef<Record<string, number>>({});
  const scrollMemory = controlledScrollMemory ?? internalScrollMemory;

  const changeDate = (nextDateKey: string) => {
    setInternalDateKey(nextDateKey);
    onDateKeyChange?.(nextDateKey);
  };

  return (
    <div data-testid="daily-history-panel" className={`flex min-h-0 flex-col gap-2 ${className}`}>
      <div className="flex items-center justify-between gap-2">
        <label className="flex min-w-0 items-center gap-1.5 text-xs font-medium text-secondary-text">
          <History className="h-3.5 w-3.5 shrink-0 text-primary" aria-hidden="true" />
          {t('historyDaily.dateLabel')}
        </label>
        <input
          type="date"
          data-testid="daily-history-date-input"
          value={dateKey}
          onChange={(event) => {
            if (event.target.value) changeDate(event.target.value);
          }}
          aria-label={t('historyDaily.dateLabel')}
          className="h-8 rounded-lg border border-subtle bg-base/40 px-2 text-xs text-foreground focus:border-primary/50 focus:outline-none"
        />
      </div>
      <p className="text-[10px] leading-snug text-muted-text">{t('historyDaily.tzHint')}</p>
      {marketReviewEntry ? (
        <button
          type="button"
          data-testid={`daily-history-market-entry-${marketReviewEntry.id}`}
          aria-pressed={selectedRecordId === marketReviewEntry.id}
          className={`home-subpanel flex min-w-0 w-full cursor-pointer items-center gap-2 px-3 py-2 text-left transition-colors ${
            selectedRecordId === marketReviewEntry.id ? 'home-subpanel-selected' : ''
          }`}
          onClick={() => onSelectRecord(marketReviewEntry.id)}
        >
          <span className="min-w-0 flex-1 truncate text-sm font-semibold text-foreground">
            {marketReviewEntry.name}
          </span>
          {marketReviewEntry.createdAt ? (
            <span className="shrink-0 font-mono text-[11px] text-muted-text">
              {marketReviewEntry.createdAt.slice(0, 10)}
            </span>
          ) : null}
        </button>
      ) : null}
      <DailyHistoryList
        // 按日期 key 重掛載：狀態初始化即重置，舊日期的遲到回應落在新掛載之外，天然隔離
        key={dateKey}
        dateKey={dateKey}
        selectedRecordId={selectedRecordId}
        onSelectRecord={onSelectRecord}
        scrollMemory={scrollMemory}
        className="flex-1"
      />
    </div>
  );
};

const DailyHistoryList: React.FC<{
  dateKey: string;
  selectedRecordId?: number | null;
  onSelectRecord: (recordId: number) => void;
  scrollMemory: DailyHistoryScrollMemory;
  className?: string;
}> = ({ dateKey, selectedRecordId = null, onSelectRecord, scrollMemory, className = '' }) => {
  const { t } = useUiLanguage();
  // 初始態即重置態（配合按日期 key 重掛載）
  const [items, setItems] = useState<DailyHistoryItem[]>([]);
  const [total, setTotal] = useState(0);
  const [isLoading, setIsLoading] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);
  const requestSeqRef = useRef(0);
  const listRef = useRef<HTMLDivElement>(null);
  const didRestoreScrollRef = useRef(false);
  const didScrollToSelectedRef = useRef(false);

  useEffect(() => {
    if (!dateKey) {
      return undefined;
    }
    const seq = ++requestSeqRef.current;
    const controller = new AbortController();
    let active = true;

    // 自動翻頁取滿當日全集（OR-COR-899887df/adc0d89a）：面板展示 total 檔股票，
    // 就必須提供 total 個報告入口，不能停留在預設第一頁
    const load = async () => {
      try {
        // 有界重取（OR-COR-e9d99614）：後端按偏移量切頁，翻頁期間有新報告寫入/刪除
        // 會讓頁邊界移動。各頁 total 不一致、或按紀錄去重後不足 total，都說明拼起來
        // 的不是同一快照——從第 1 頁重取，而不是把偏移過的頁直接拼上去。
        // 總數恆定的替換（OR-COR-e9d99614）：翻頁期間「刪一條 + 新增一條」不改變
        // total——新報告按時間倒序排到首位，落在已取過的第 1 頁區間（不會再被
        // 請求），第 2 頁順移補上一條舊紀錄，去重後恰好湊滿 total，拼出的卻是
        // 撕裂快照：已刪紀錄仍可點擊、新股票無入口。因此多頁載入在完成前重取第
        // 1 頁比對快照權杖（首頁 ID 序列簽名）：內容漂移即從第 1 頁重取（有界，
        // 與 boundaryMoved 同一重試上限）；首頁一致即通過——穩態只多一次首頁
        // 請求且僅發生在多頁載入，單頁回應本身原子一致無需驗證，不會無限重取。
        for (let attempt = 0; ; attempt += 1) {
          const collectedById = new Map<number, DailyHistoryItem>();
          let snapshotTotal: number | null = null;
          let firstPageToken: string | null = null;
          let boundaryMoved = false;
          let page = 1;
          while (true) {
            const response = await historyApi.getDaily(dateKey, {
              signal: controller.signal,
              page,
              limit: DAILY_PAGE_SIZE,
            });
            if (!active || seq !== requestSeqRef.current) return;
            if (snapshotTotal === null) {
              snapshotTotal = response.total;
              firstPageToken = dailyFirstPageToken(response.items);
            } else if (response.total !== snapshotTotal) {
              boundaryMoved = true;
              break;
            }
            // 按紀錄去重：頁邊界移動時後一頁會重複前一頁末尾的行
            for (const item of response.items) {
              if (!collectedById.has(item.id)) {
                collectedById.set(item.id, item);
              }
            }
            if (response.items.length === 0 || collectedById.size >= snapshotTotal || page >= DAILY_MAX_PAGES) {
              break;
            }
            page += 1;
          }
          const collected = Array.from(collectedById.values());
          let complete = !boundaryMoved && (
            page >= DAILY_MAX_PAGES || collected.length >= (snapshotTotal ?? 0)
          );
          if (complete && page > 1 && attempt < DAILY_MAX_RESYNC_ATTEMPTS && firstPageToken !== null) {
            const recheck = await historyApi.getDaily(dateKey, {
              signal: controller.signal,
              page: 1,
              limit: DAILY_PAGE_SIZE,
            });
            if (!active || seq !== requestSeqRef.current) return;
            if (recheck.total !== snapshotTotal || dailyFirstPageToken(recheck.items) !== firstPageToken) {
              complete = false;
            }
          }
          if (complete || attempt >= DAILY_MAX_RESYNC_ATTEMPTS) {
            setItems(collected);
            // 計數標籤與實際展示的行數一致（去重後不足 total 時不虛報）
            setTotal(collected.length);
            setIsLoading(false);
            return;
          }
        }
      } catch {
        if (!active || seq !== requestSeqRef.current) return;
        setItems([]);
        setTotal(0);
        setLoadFailed(true);
        setIsLoading(false);
      }
    };
    void load();

    return () => {
      active = false;
      controller.abort();
    };
  }, [dateKey]);

  // 重開抽屜/換日期重掛載後，回到該日期上次捲動到的位置（OR-COR-278fd558）。手機上
  // 點行會關閉並卸載抽屜，位置由不卸載的父級存儲；繪製前恢復，避免先閃一下頂部。
  useLayoutEffect(() => {
    if (didRestoreScrollRef.current || items.length === 0) {
      return;
    }
    const container = listRef.current;
    if (!container) {
      return;
    }
    didRestoreScrollRef.current = true;
    const rememberedScrollTop = scrollMemory.current[dateKey];
    if (rememberedScrollTop !== undefined) {
      container.scrollTop = rememberedScrollTop;
    }
  }, [items, dateKey, scrollMemory]);

  // 讓當前報告所在行可見（OR-COR-278fd558 的捲動定位部分）。行查找限定在本清單容器
  // 內：手機上隱藏的桌面實例與新掛載的抽屜實例在 DOM 中並存且桌面在前，全局
  // document.querySelector 會先命中桌面那份，抽屜自己的選中行反而沒有捲動。
  // block: 'nearest'——行已在恢復的位置裡可見時不改動捲動位置。
  useEffect(() => {
    if (didScrollToSelectedRef.current || selectedRecordId == null || items.length === 0) {
      return;
    }
    const container = listRef.current;
    if (!container) {
      return;
    }
    const selectedRow = container.querySelector<HTMLElement>(
      `[data-testid="daily-history-row-${selectedRecordId}"]`,
    );
    if (selectedRow && typeof selectedRow.scrollIntoView === 'function') {
      didScrollToSelectedRef.current = true;
      selectedRow.scrollIntoView({ block: 'nearest' });
    }
  }, [items, selectedRecordId]);

  const actionLabels = useMemo(() => buildDecisionActionLabelMap(t), [t]);

  if (isLoading) {
    return <DashboardStateBlock loading compact title={t('common.loading')} className={className} />;
  }
  if (loadFailed || total === 0) {
    const testid = loadFailed ? 'daily-history-load-error' : 'daily-history-empty';
    const title = loadFailed ? t('historyDaily.loadErrorTitle') : t('historyDaily.emptyTitle');
    const description = loadFailed
      ? t('historyDaily.loadErrorDescription')
      : t('historyDaily.emptyDescription');
    return (
      <div data-testid={testid} className={className}>
        <DashboardStateBlock compact title={title} description={description} />
      </div>
    );
  }

  return (
    <div
      ref={listRef}
      data-testid="daily-history-list"
      className={`min-h-0 space-y-1.5 overflow-y-auto ${className}`}
      onScroll={(event) => {
        scrollMemory.current[dateKey] = event.currentTarget.scrollTop;
      }}
    >
      <p className="text-[11px] text-muted-text">{t('common.itemsCount', { count: total })}</p>
      {items.map((item) => {
        const stockName = item.name || item.code;
        const score =
          typeof item.sentimentScore === 'number' && Number.isFinite(item.sentimentScore)
            ? item.sentimentScore
            : null;
        const color = score !== null ? getSentimentColor(score) : null;
        const operationLabel = getDecisionActionLabel(
          item.action,
          item.actionLabel,
          item.operationAdvice,
          t('history.sentiment'),
          actionLabels,
        );
        // OR-COR-6ce8b6d4：後端獨立返回操作建議（action / actionLabel / operationAdvice），
        // 即使 sentimentScore 缺失也不能一併隱藏風險動作；僅在分數與建議均缺失時省略徽標。
        const explicitDecisionLabel =
          getDecisionActionLabel(
            item.action,
            item.actionLabel,
            item.operationAdvice,
            null,
            actionLabels,
          ) || item.operationAdvice?.trim() || null;
        const decisionTone = getDecisionActionTone(
          item.action,
          item.actionLabel,
          item.operationAdvice,
        );
        const isSelected = selectedRecordId === item.id;
        return (
          <button
            key={`${item.code}-${item.id}`}
            type="button"
            data-testid={`daily-history-row-${item.id}`}
            aria-pressed={isSelected}
            aria-label={t('history.itemAria', { name: stockName, code: item.code })}
            className={`home-subpanel flex min-w-0 w-full cursor-pointer items-center px-3 py-2 text-left transition-colors ${
              // 選中態用非分層專用類：Tailwind 分層工具類會被 .home-subpanel 的
              // 同屬性非分層規則覆蓋（OR-COR-3a68c9f3）
              isSelected ? 'home-subpanel-selected' : ''
            }`}
            onClick={() => onSelectRecord(item.id)}
          >
            <div className="min-w-0 flex-1">
              <div className="flex min-w-0 items-center gap-2">
                <span className="min-w-0 flex-1 truncate text-sm font-semibold text-foreground">
                  {truncateStockName(stockName)}
                </span>
                <Badge
                  variant="default"
                  size="sm"
                  className={`shrink-0 text-[10px] font-semibold leading-none shadow-none ${
                    item.isLatest
                      ? 'border-success/30 bg-success/10 text-success'
                      : 'border-warning/30 bg-warning/10 text-warning'
                  }`}
                >
                  {item.isLatest ? t('historyDaily.isLatest') : t('historyDaily.superseded')}
                </Badge>
                {color ? (
                  <Badge
                    variant="default"
                    size="sm"
                    className="shrink-0 shadow-none text-[11px] font-semibold leading-none"
                    style={{ color, borderColor: `${color}30`, backgroundColor: `${color}10` }}
                  >
                    {operationLabel} {score}
                  </Badge>
                ) : explicitDecisionLabel ? (
                  <Badge
                    variant={decisionTone}
                    size="sm"
                    className="max-w-[10rem] shrink-0 shadow-none text-[11px] font-semibold leading-none"
                    title={explicitDecisionLabel}
                  >
                    <span className="truncate">{explicitDecisionLabel}</span>
                  </Badge>
                ) : null}
              </div>
              <div className="mt-0.5 flex flex-wrap items-center gap-2 text-[11px] text-muted-text">
                <span className="font-mono">{item.code}</span>
                {/*
                  次級資訊（維護者 spec 1：分析時間、趨勢放次級位置）：欄位缺失自適應精簡。
                */}
                {[
                  item.createdAt ? item.createdAt.slice(11, 16) : '',
                  item.trendPrediction || '',
                  item.analysisCount > 1 ? t('historyDaily.dayCount', { count: item.analysisCount }) : '',
                ]
                  .filter(Boolean)
                  .map((meta, metaIndex) => (
                    <span key={`${item.id}-${metaIndex}`} className="min-w-0 truncate">
                      {meta}
                    </span>
                  ))}
              </div>
            </div>
          </button>
        );
      })}
    </div>
  );
};

export default DailyHistoryPanel;
