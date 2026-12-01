import type { UiLanguage } from '../i18n/uiText';

export interface BacktestQuantText {
  panelTitle: string;
  portfolioScope: string;
  stockScopePrefix: string;
  collapsePanel: string;
  expandPanel: string;
  cumulativeReturn: string;
  profitFactor: string;
  expectancyPerTrade: string;
  payoffRatio: string;
  sharpeAndSortino: string;
  maxDrawdownAndCalmar: string;
  avgWinLoss: string;
  bestWorstTrade: string;
  streakRecord: string;
  sampleTrades: string;
  equityCurveTitle: string;
  equityCurveStart: string;
  equityCurveLatest: string;
  exitBreakdownTitle: string;
  adviceBreakdownTitle: string;
  legacyMetricsHint: string;
  outcomeFilterLabel: string;
  filterAll: string;
  filterWin: string;
  filterLoss: string;
  filterNeutral: string;
  sortLabel: string;
  sortDefault: string;
  sortSimDesc: string;
  sortSimAsc: string;
  sortStockDesc: string;
  noFilteredRows: string;
  resetLocalFilter: string;
  expandDetailAria: string;
  collapseDetailAria: string;
  replayTitle: string;
  simEntryExit: string;
  exitReason: string;
  simReturn: string;
  riskTargets: string;
  firstHitDetail: string;
  excursionRange: string;
  mfeMaeLabel: string;
  openReportAction: string;
  daysUnit: string;
  streakUnit: string;
  tradesCountUnit: string;
  equityCurveWindowHint: string;
  adviceLabels: Record<string, string>;
  exitReasons: Record<string, string>;
}

export const BACKTEST_QUANT_TEXT: Record<UiLanguage, BacktestQuantText> = {
  zh: {
    panelTitle: '量化風險績效與模擬淨值',
    portfolioScope: '組合總覽',
    stockScopePrefix: '單股視角',
    collapsePanel: '收起量化看板',
    expandPanel: '展開量化看板',
    cumulativeReturn: '累計模擬收益',
    profitFactor: '獲利因子 (PF)',
    expectancyPerTrade: '單次期望收益',
    payoffRatio: '平均賠率 (盈/虧)',
    sharpeAndSortino: '夏普 / 索提諾',
    maxDrawdownAndCalmar: '最大回撤 / 卡瑪',
    avgWinLoss: '均盈 / 均虧',
    bestWorstTrade: '單次極值 (最優/最差)',
    streakRecord: '連勝 / 連敗極值',
    sampleTrades: '有效樣本',
    equityCurveTitle: '策略順序模擬淨值曲線',
    equityCurveStart: '起點 0.0%',
    equityCurveLatest: '最新',
    exitBreakdownTitle: '模擬離場分佈',
    adviceBreakdownTitle: '按操作建議勝率分佈',
    legacyMetricsHint: '當前彙總缺少擴展量化指標，勾選“強制重跑”可重算完整風險比率與淨值曲線。',
    outcomeFilterLabel: '當前頁模擬盈虧篩選',
    filterAll: '全部',
    filterWin: '僅盈利',
    filterLoss: '僅虧損',
    filterNeutral: '僅中性',
    sortLabel: '排序',
    sortDefault: '預設順序',
    sortSimDesc: '模擬收益 ↓',
    sortSimAsc: '模擬收益 ↑',
    sortStockDesc: '窗口漲幅 ↓',
    noFilteredRows: '當前頁沒有匹配篩選條件的回測紀錄',
    resetLocalFilter: '重置篩選',
    expandDetailAria: '展開回測交易回放詳情',
    collapseDetailAria: '收起回測交易回放詳情',
    replayTitle: '單筆回測執行與波動回放',
    simEntryExit: '模擬入場 / 離場價',
    exitReason: '離場觸發機制',
    simReturn: '模擬策略收益',
    riskTargets: '停損 / 停利位',
    firstHitDetail: '首次觸發與耗時',
    excursionRange: '窗口價格區間 (高 / 低)',
    mfeMaeLabel: '最大順勢浮盈 / 最大逆勢回撤',
    openReportAction: '查看分析工作臺',
    daysUnit: '第 {days} 交易日',
    streakUnit: '{wins}連勝 / {losses}連敗',
    tradesCountUnit: '{count} 筆 ({active} 做多)',
    exitReasons: {
      take_profit: '觸發停利',
      takeProfit: '觸發停利',
      stop_loss: '觸發停損',
      stopLoss: '觸發停損',
      window_end: '窗口期滿平倉',
      windowEnd: '窗口期滿平倉',
      ambiguous_stop_loss: '同日雙觸(按停損)',
      ambiguousStopLoss: '同日雙觸(按停損)',
      cash: '觀望空手',
      invalid_targets: '目標位失效',
      invalidTargets: '目標位失效',
      neither: '未觸發目標',
    },
    equityCurveWindowHint: '展示最近 {count} 筆（起始於 #{start}，未從 0% 原點繪製）',
    adviceLabels: {
      強烈買進: '強烈買進',
      買進: '買進',
      加碼: '加碼',
      持有: '持有',
      觀望: '觀望',
      減碼: '減碼',
      賣出: '賣出',
      強烈賣出: '強烈賣出',
    },
  },
  en: {
    panelTitle: 'Quant Risk Telemetry & Equity Curve',
    portfolioScope: 'Portfolio Scope',
    stockScopePrefix: 'Stock Scope',
    collapsePanel: 'Collapse quant panel',
    expandPanel: 'Expand quant panel',
    cumulativeReturn: 'Cumulative Sim Return',
    profitFactor: 'Profit Factor',
    expectancyPerTrade: 'Expectancy / Trade',
    payoffRatio: 'Payoff Ratio',
    sharpeAndSortino: 'Sharpe / Sortino',
    maxDrawdownAndCalmar: 'Max DD / Calmar',
    avgWinLoss: 'Avg Win / Avg Loss',
    bestWorstTrade: 'Best / Worst Trade',
    streakRecord: 'Max Win / Loss Streak',
    sampleTrades: 'Sample Size',
    equityCurveTitle: 'Chronological Simulated Equity Curve',
    equityCurveStart: 'Start 0.0%',
    equityCurveLatest: 'Latest',
    exitBreakdownTitle: 'Exit Mechanism Breakdown',
    adviceBreakdownTitle: 'Win Rate by Advice Category',
    legacyMetricsHint: 'Extended quant telemetry is unavailable for this cached summary. Enable "Force rerun" to recompute full risk ratios and the equity curve.',
    outcomeFilterLabel: 'Page sim P&L filter',
    filterAll: 'All',
    filterWin: 'Wins',
    filterLoss: 'Losses',
    filterNeutral: 'Neutral',
    sortLabel: 'Sort',
    sortDefault: 'Default order',
    sortSimDesc: 'Sim Return ↓',
    sortSimAsc: 'Sim Return ↑',
    sortStockDesc: 'Window Return ↓',
    noFilteredRows: 'No rows on this page match the current outcome filter.',
    resetLocalFilter: 'Reset filter',
    expandDetailAria: 'Expand trade replay details',
    collapseDetailAria: 'Collapse trade replay details',
    replayTitle: 'Trade Execution & Window Excursion Replay',
    simEntryExit: 'Simulated Entry / Exit',
    exitReason: 'Exit Trigger',
    simReturn: 'Simulated Return',
    riskTargets: 'Stop Loss / Take Profit',
    firstHitDetail: 'First Hit & Timing',
    excursionRange: 'Window High / Low',
    mfeMaeLabel: 'Max Favorable / Adverse Excursion',
    openReportAction: 'Open in Workspace',
    daysUnit: 'Day {days}',
    streakUnit: '{wins}W / {losses}L',
    tradesCountUnit: '{count} evals ({active} long)',
    exitReasons: {
      take_profit: 'Take-Profit Hit',
      takeProfit: 'Take-Profit Hit',
      stop_loss: 'Stop-Loss Hit',
      stopLoss: 'Stop-Loss Hit',
      window_end: 'Window End Exit',
      windowEnd: 'Window End Exit',
      ambiguous_stop_loss: 'Same-Bar Hit (Stop)',
      ambiguousStopLoss: 'Same-Bar Hit (Stop)',
      cash: 'Cash / Stand Aside',
      invalid_targets: 'Invalid Targets',
      invalidTargets: 'Invalid Targets',
      neither: 'No Target Hit',
    },
    equityCurveWindowHint: 'Showing latest {count} trades (starts at #{start}, not 0% origin)',
    adviceLabels: {
      強烈買進: 'Strong Buy',
      買進: 'Buy',
      加碼: 'Add',
      持有: 'Hold',
      觀望: 'Wait',
      減碼: 'Reduce',
      賣出: 'Sell',
      強烈賣出: 'Strong Sell',
    },
  },
};
