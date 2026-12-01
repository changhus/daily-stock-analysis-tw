import type { UiLanguage } from '../i18n/uiText';

export interface ScreeningQuantText {
  blueprintTitle: string;
  dailyFeaturesRequired: string;
  hardFiltersLabel: string;
  filtersCount: string;
  holdingPeriodLabel: string;
  riskStyleLabel: string;
  regimeLabel: string;
  filterInputPlaceholder: string;
  filterInputAria: string;
  riskAll: string;
  riskLow: string;
  riskMedium: string;
  riskHigh: string;
  sortLabel: string;
  sortDefault: string;
  sortScoreDesc: string;
  sortLlmDesc: string;
  sortChangeDesc: string;
  sortMomentumDesc: string;
  sortValueDesc: string;
  sortStabilityDesc: string;
  sortLiquidityDesc: string;
  exportCsv: string;
  filteredCandidateCount: string;
  noFilteredCandidates: string;
  resetCandidateFilters: string;
  compareAdd: string;
  compareAdded: string;
  compareRemove: string;
  compareSelectedProgress: string;
  compareLimitHint: string;
  compareTitle: string;
  compareClear: string;
  compareMetric: string;
  compareScore: string;
  compareFactorScore: string;
  compareLlmScore: string;
  compareChange: string;
  compareRisk: string;
  riskProfiles: Record<string, string>;
  holdingPeriods: Record<string, string>;
  marketRegimes: Record<string, string>;
}

export const SCREENING_QUANT_TEXT: Record<UiLanguage, ScreeningQuantText> = {
  zh: {
    blueprintTitle: '策略因子權重與畫像藍圖',
    dailyFeaturesRequired: '日K量化特徵增強',
    hardFiltersLabel: '硬性過濾條件',
    filtersCount: '{count} 項風控/閾值門檻',
    holdingPeriodLabel: '持股週期',
    riskStyleLabel: '風險風格',
    regimeLabel: '適配環境',
    filterInputPlaceholder: '搜尋代號 / 名稱 / 行業...',
    filterInputAria: '按代號、名稱或行業過濾候選',
    riskAll: '全部風險',
    riskLow: '僅低風險',
    riskMedium: '僅中風險',
    riskHigh: '僅高風險',
    sortLabel: '候選排序',
    sortDefault: '預設綜合排名',
    sortScoreDesc: '綜合因子分 ↓',
    sortLlmDesc: 'AI 評分 ↓',
    sortChangeDesc: '當日漲跌幅 ↓',
    sortMomentumDesc: '動量因子 ↓',
    sortValueDesc: '估值因子 ↓',
    sortStabilityDesc: '穩定性因子 ↓',
    sortLiquidityDesc: '流動性因子 ↓',
    exportCsv: '匯出 CSV',
    filteredCandidateCount: '顯示 {visible} / {total} 只候選',
    noFilteredCandidates: '當前過濾條件下沒有匹配的候選股',
    resetCandidateFilters: '清除過濾條件',
    compareAdd: '+ 對比',
    compareAdded: '已選對比',
    compareRemove: '移除對比',
    compareSelectedProgress: '已選 {count}/3 只對比，再選 1 只展開因子矩陣',
    compareLimitHint: '最多同時對比 3 只候選',
    compareTitle: '候選量化多因子橫向對比矩陣',
    compareClear: '清空對比',
    compareMetric: '評估維度',
    compareScore: '綜合得分',
    compareFactorScore: '綜合因子分',
    compareLlmScore: 'AI 重排分',
    compareChange: '今日漲跌幅',
    compareRisk: '風險等級',
    riskProfiles: {
      defensive: '穩健防守',
      balanced: '攻守均衡',
      aggressive: '高彈性進攻',
    },
    holdingPeriods: {
      short_term: '短線動量',
      swing: '波段持有',
      position: '中長線配置',
      watchlist: '持續觀察',
    },
    marketRegimes: {
      neutral: '均衡震盪',
      rotation: '族群輪動',
      risk_off: '防禦避險',
      range_bound: '區間震盪',
      low_rate: '低利率紅利',
      risk_on: '風險偏好上行',
      high_liquidity: '高流動性活躍',
      low_volatility: '低波穩健',
      trend: '趨勢延續',
      oversold_repair: '超跌修復',
      high_volume: '帶量突破',
    },
  },
  en: {
    blueprintTitle: 'Strategy Factor Weights & Profile Blueprint',
    dailyFeaturesRequired: 'Daily-Bar Quant Enriched',
    hardFiltersLabel: 'Hard Filters',
    filtersCount: '{count} active thresholds',
    holdingPeriodLabel: 'Horizon',
    riskStyleLabel: 'Risk Profile',
    regimeLabel: 'Regimes',
    filterInputPlaceholder: 'Filter code / name / industry...',
    filterInputAria: 'Filter candidates by code, name, or industry',
    riskAll: 'All risks',
    riskLow: 'Low risk only',
    riskMedium: 'Medium risk only',
    riskHigh: 'High risk only',
    sortLabel: 'Sort candidates',
    sortDefault: 'Default rank',
    sortScoreDesc: 'Factor Score ↓',
    sortLlmDesc: 'AI Score ↓',
    sortChangeDesc: 'Change % ↓',
    sortMomentumDesc: 'Momentum Factor ↓',
    sortValueDesc: 'Value Factor ↓',
    sortStabilityDesc: 'Stability Factor ↓',
    sortLiquidityDesc: 'Liquidity Factor ↓',
    exportCsv: 'Export CSV',
    filteredCandidateCount: 'Showing {visible} / {total} candidates',
    noFilteredCandidates: 'No candidates match the active filter criteria.',
    resetCandidateFilters: 'Reset filters',
    compareAdd: '+ Compare',
    compareAdded: 'Compared',
    compareRemove: 'Remove',
    compareSelectedProgress: '{count}/3 selected — pick 1 more to compare',
    compareLimitHint: 'Select up to 3 candidates',
    compareTitle: 'Multi-Candidate Quant Factor Comparison Matrix',
    compareClear: 'Clear compare',
    compareMetric: 'Metric / Factor',
    compareScore: 'Composite Score',
    compareFactorScore: 'Factor Score',
    compareLlmScore: 'AI Score',
    compareChange: 'Daily Change',
    compareRisk: 'Risk Level',
    riskProfiles: {
      defensive: 'Defensive',
      balanced: 'Balanced',
      aggressive: 'Aggressive',
    },
    holdingPeriods: {
      short_term: 'Short-Term',
      swing: 'Swing',
      position: 'Position',
      watchlist: 'Watchlist',
    },
    marketRegimes: {
      neutral: 'Neutral',
      rotation: 'Rotation',
      risk_off: 'Risk-Off',
      range_bound: 'Range-Bound',
      low_rate: 'Low-Rate Income',
      risk_on: 'Risk-On',
      high_liquidity: 'High Liquidity',
      low_volatility: 'Low Volatility',
      trend: 'Trending',
      oversold_repair: 'Oversold Rebound',
      high_volume: 'High Volume',
    },
  },
};
