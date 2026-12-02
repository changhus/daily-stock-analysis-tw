import apiClient from './index';
import { toCamelCase } from './utils';
import { resolveActiveUiLanguage } from '../utils/format';

export type ExtractItem = {
  code?: string | null;
  name?: string | null;
  confidence: string;
};

export type ExtractFromImageResponse = {
  codes: string[];
  items?: ExtractItem[];
  rawText?: string;
};

export type StockKLineItem = {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume?: number | null;
  amount?: number | null;
  changePercent?: number | null;
};

export type StockHistoryResponse = {
  stockCode: string;
  stockName?: string | null;
  period: string;
  data: StockKLineItem[];
  priceAdjustment?: 'forward' | 'backward' | 'unadjusted' | 'unknown' | null;
  ohlcSynthesized?: boolean | null;
};

export type WatchlistBoardItem = {
  stockCode: string;
  baseCode: string;
  stockName: string;
  marketBadge: string;
  price?: number | null;
  preClose?: number | null;
  changeAmount?: number | null;
  changePct?: number | null;
  open?: number | null;
  high?: number | null;
  low?: number | null;
  volumeLots?: number | null;
  quoteTime?: string | null;
  quoteDate?: string | null;
  quoteSource?: string | null;
  peRatio?: number | null;
  pbRatio?: number | null;
  dividendYield?: number | null;
  foreignNetLots?: number | null;
  trustNetLots?: number | null;
  dealerNetLots?: number | null;
  instTotalLots?: number | null;
  instDate?: string | null;
  mopsCount: number;
  mopsLatestTitle?: string | null;
  mopsLatestDate?: string | null;
  sparkline: number[];
  ma5?: number | null;
  biasMa5?: number | null;
  recordId?: number | null;
  queryId?: string | null;
  sentimentScore?: number | null;
  operationAdvice?: string | null;
  action?: 'buy' | 'hold' | 'sell' | null;
  actionLabel?: string | null;
  trendPrediction?: string | null;
  confidenceLevel?: string | null;
  idealBuy?: number | null;
  secondaryBuy?: number | null;
  stopLoss?: number | null;
  takeProfit?: number | null;
  oneSentence?: string | null;
  modelUsed?: string | null;
  analyzedAt?: string | null;
  analyzedToday: boolean;
  taskStatus?: 'pending' | 'processing' | null;
  taskProgress?: number | null;
  taskMessage?: string | null;
  yahooUrl: string;
  twseUrl: string;
  mopsUrl: string;
};

export type WatchlistBoardSummary = {
  analyzedToday: number;
  pendingToday: number;
  buyCount: number;
  holdCount: number;
  sellCount: number;
  risingCount: number;
  fallingCount: number;
  runningTasks: number;
};

export type WatchlistBoardLlmEngine = {
  primaryModel: string;
  strataEnabled: boolean;
  strataOnline: boolean;
  strataReachable: boolean;
  strataMaxConcurrency: number;
  groqOverflowEnabled: boolean;
  groqModelCount: number;
  maxWorkers: number;
};

export type WatchlistBoardResponse = {
  updatedAt: string;
  total: number;
  summary: WatchlistBoardSummary;
  llmEngine: WatchlistBoardLlmEngine;
  items: WatchlistBoardItem[];
};

export type SmartImportItem = {
  stockCode: string;
  baseCode: string;
  stockName: string;
  marketBadge: string;
  matchedText: string;
  matchedBy: 'exact_code' | 'name_match' | 'ai_semantic' | 'image_vision';
  confidence: string;
  alreadyInWatchlist: boolean;
};

export type SmartImportResponse = {
  items: SmartImportItem[];
  total: number;
  newCount: number;
  existingCount: number;
  aiUsed: boolean;
  message: string;
};

export type BatchWatchlistAddResponse = {
  stockCodes: string[];
  addedCodes: string[];
  skippedCodes: string[];
  message: string;
};

export type RadarSnapshotMeta = {
  snapshotId: string;
  tradeDate: string;
  sourceName: string;
  scope: string;
  pickCount: number;
  universeScanned: number;
  passedLiquidity: number;
  redFlagExcluded: number;
  disposalCount?: number;
  noticeCount?: number;
  createdAt?: string | null;
};

export type RadarImportAckResponse = {
  snapshotId: string;
  tradeDate: string;
  sourceName: string;
  scope: string;
  pickCount: number;
  universeScanned: number;
  disposalCount: number;
  noticeCount: number;
  filePath?: string | null;
  message: string;
};

export type RadarCompareItem = {
  stockCode: string;
  baseCode: string;
  stockName: string;
  marketBadge: string;
  inPersonalWatchlist: boolean;
  price?: number | null;
  changePct?: number | null;
  sparkline: number[];
  instStreakDays?: number | null;
  instStreakLabel?: string | null;
  priceUpStreak?: number | null;
  riskRewardRatio?: number | null;
  distanceToIdealBuyPct?: number | null;
  orangeHighlight: boolean;
  orangeScore: number;
  orangeChecks?: {
    priceUpThreeDays?: boolean;
    healthyQuality?: boolean;
    rrAboveOne?: boolean;
    revYoyThirty?: boolean;
    revCumYoyTwenty?: boolean;
  };
  consensusScore?: number | null;
  consensusTier:
    | 's_consensus'
    | 'radar_strong_overheated'
    | 'neutral_overlap'
    | 'dsa_strong_only'
    | 'pending_dsa'
    | 'veto_disposal'
    | string;
  consensusLabel: string;
  isDisposal: boolean;
  isNotice: boolean;
  inRadar: boolean;
  radarRank?: number | null;
  radarScore?: number | null;
  radarRecommendation?: string | null;
  radarIndustry?: string | null;
  radarPe?: number | null;
  radarPb?: number | null;
  radarYield?: number | null;
  radarRevYoy?: number | null;
  radarRevCumYoy?: number | null;
  radarForeign5D?: number | null;
  radarTrust5D?: number | null;
  radarTurnoverM?: number | null;
  radarRiskLevel?: string | null;
  radarReasons: string[];
  radarThemeTags: string[];
  dsaCovered: boolean;
  dsaRecordId?: number | null;
  dsaScore?: number | null;
  dsaAction?: 'buy' | 'hold' | 'sell' | null;
  dsaActionLabel?: string | null;
  dsaBiasMa5?: number | null;
  dsaIdealBuy?: number | null;
  dsaStopLoss?: number | null;
  dsaTakeProfit?: number | null;
  dsaOneSentence?: string | null;
  dsaModelUsed?: string | null;
  dsaAnalyzedAt?: string | null;
  dsaAnalyzedToday: boolean;
  taskStatus?: string | null;
  taskProgress?: number | null;
  yahooUrl: string;
  twseUrl: string;
  mopsUrl: string;
};

export type RadarCompareSummary = {
  radarTotal: number;
  dsaCovered: number;
  pendingDsa: number;
  sConsensusCount: number;
  overheatedCount: number;
  dsaOnlyCount: number;
  vetoCount: number;
  top35Count: number;
  top100Count: number;
  orangeHighlightCount: number;
  nearOrangeCount: number;
  instBuyStreakCount: number;
  instSellStreakCount: number;
  runningTasks: number;
};

export type RadarCompareResponse = {
  hasSnapshot: boolean;
  localRadarDetected: boolean;
  localRadarPath?: string | null;
  snapshots: RadarSnapshotMeta[];
  activeSnapshot?: RadarSnapshotMeta | null;
  radarWeight: number;
  availableIndustries: string[];
  summary: RadarCompareSummary;
  pendingRadarTop35Codes: string[];
  pendingRadarTop100Codes: string[];
  pendingRadarAllCodes: string[];
  top35: RadarCompareItem[];
  top100: RadarCompareItem[];
  allItems: RadarCompareItem[];
};

export type AccuracyHorizonMetrics = {
  evaluatedCount: number;
  pendingCount: number;
  winRatePct?: number | null;
  avgReturnPct?: number | null;
  medianReturnPct?: number | null;
  bestReturnPct?: number | null;
  worstReturnPct?: number | null;
};

export type AccuracyEngineSummary = {
  label: string;
  byHorizon: Record<string, AccuracyHorizonMetrics>;
};

export type AccuracyTradeRow = {
  engine: string;
  horizon: number;
  tradeDate: string;
  stockCode: string;
  stockName: string;
  radarScore?: number | null;
  dsaScore?: number | null;
  entryPrice?: number | null;
  exitPrice?: number | null;
  exitDate?: string | null;
  returnPct: number;
};

export type RadarAccuracyShowdownResponse = {
  snapshotsTotal: number;
  topN: number;
  horizons: number[];
  engines: Record<string, AccuracyEngineSummary>;
  recentTrades: AccuracyTradeRow[];
  note: string;
};

export type WatchlistGroupItem = {
  id: number;
  name: string;
  color: string;
  sortOrder: number;
  stockCodes: string[];
  stockCount: number;
};

export type WatchlistGroupsResponse = {
  groups: WatchlistGroupItem[];
  stockGroupMap: Record<string, number[]>;
  createdId?: number | null;
};

export const stocksApi = {
  async extractFromImage(file: File): Promise<ExtractFromImageResponse> {
    const formData = new FormData();
    formData.append('file', file);

    const headers: { [key: string]: string | undefined } = { 'Content-Type': undefined };
    const response = await apiClient.post(
      '/api/v1/stocks/extract-from-image',
      formData,
      {
        headers,
        timeout: 60000, // Vision API can be slow; 60s
      },
    );

    const data = response.data as { codes?: string[]; items?: ExtractItem[]; raw_text?: string };
    return {
      codes: data.codes ?? [],
      items: data.items,
      rawText: data.raw_text,
    };
  },

  async parseImport(file?: File, text?: string): Promise<ExtractFromImageResponse> {
    if (file) {
      const formData = new FormData();
      formData.append('file', file);
      const headers: { [key: string]: string | undefined } = { 'Content-Type': undefined };
      const response = await apiClient.post('/api/v1/stocks/parse-import', formData, { headers });
      const data = response.data as { codes?: string[]; items?: ExtractItem[] };
      return { codes: data.codes ?? [], items: data.items };
    }
    if (text) {
      const response = await apiClient.post('/api/v1/stocks/parse-import', { text });
      const data = response.data as { codes?: string[]; items?: ExtractItem[] };
      return { codes: data.codes ?? [], items: data.items };
    }
    throw new Error(
      resolveActiveUiLanguage() === 'en'
        ? 'Please provide a file or paste text'
        : '請提供檔案或貼上文字',
    );
  },

  async getHistory(
    stockCode: string,
    days = 60,
    period: 'daily' | 'weekly' | 'monthly' = 'daily',
  ): Promise<StockHistoryResponse> {
    const response = await apiClient.get<Record<string, unknown>>(
      `/api/v1/stocks/${encodeURIComponent(stockCode)}/history`,
      { params: { period, days } },
    );
    return toCamelCase<StockHistoryResponse>(response.data);
  },

  async getWatchlistBoard(forceRefresh = false): Promise<WatchlistBoardResponse> {
    const response = await apiClient.get<Record<string, unknown>>(
      '/api/v1/stocks/watchlist/board',
      {
        params: { force_refresh: forceRefresh },
        timeout: 30000,
      },
    );
    return toCamelCase<WatchlistBoardResponse>(response.data);
  },

  async smartImport(options: {
    text?: string;
    file?: File;
    useAi?: boolean;
  }): Promise<SmartImportResponse> {
    if (options.file) {
      const formData = new FormData();
      formData.append('file', options.file);
      if (options.text?.trim()) {
        formData.append('text', options.text.trim());
      }
      formData.append('use_ai', String(options.useAi ?? true));
      const headers: { [key: string]: string | undefined } = { 'Content-Type': undefined };
      const response = await apiClient.post<Record<string, unknown>>(
        '/api/v1/stocks/smart-import',
        formData,
        { headers, timeout: 60000 },
      );
      return toCamelCase<SmartImportResponse>(response.data);
    }
    const response = await apiClient.post<Record<string, unknown>>(
      '/api/v1/stocks/smart-import',
      {
        text: options.text ?? '',
        use_ai: options.useAi ?? true,
      },
      { timeout: 45000 },
    );
    return toCamelCase<SmartImportResponse>(response.data);
  },

  async batchAddWatchlist(stockCodes: string[]): Promise<BatchWatchlistAddResponse> {
    const response = await apiClient.post<Record<string, unknown>>(
      '/api/v1/stocks/watchlist/batch-add',
      { stock_codes: stockCodes },
      { timeout: 20000 },
    );
    return toCamelCase<BatchWatchlistAddResponse>(response.data);
  },

  async getRadarCompare(params?: {
    snapshotId?: string;
    radarWeight?: number;
    industry?: string;
    forceRefresh?: boolean;
  }): Promise<RadarCompareResponse> {
    const response = await apiClient.get<Record<string, unknown>>(
      '/api/v1/stocks/radar-compare',
      {
        params: {
          ...(params?.snapshotId ? { snapshot_id: params.snapshotId } : {}),
          radar_weight: params?.radarWeight ?? 0.5,
          industry: params?.industry ?? 'all',
          force_refresh: params?.forceRefresh ?? false,
        },
        timeout: 30000,
      },
    );
    return toCamelCase<RadarCompareResponse>(response.data);
  },

  async importRadarSnapshot(file: File): Promise<RadarImportAckResponse> {
    const formData = new FormData();
    formData.append('file', file);
    const headers: { [key: string]: string | undefined } = { 'Content-Type': undefined };
    const response = await apiClient.post<Record<string, unknown>>(
      '/api/v1/stocks/radar-compare/import',
      formData,
      { headers, timeout: 30000 },
    );
    return toCamelCase<RadarImportAckResponse>(response.data);
  },

  async syncLocalRadar(): Promise<RadarImportAckResponse> {
    const response = await apiClient.post<Record<string, unknown>>(
      '/api/v1/stocks/radar-compare/sync-local',
      {},
      { timeout: 20000 },
    );
    return toCamelCase<RadarImportAckResponse>(response.data);
  },

  async getRadarAccuracy(radarWeight = 0.5, topN: 35 | 100 = 35): Promise<RadarAccuracyShowdownResponse> {
    const response = await apiClient.get<Record<string, unknown>>(
      '/api/v1/stocks/radar-compare/accuracy',
      {
        params: { radar_weight: radarWeight, top_n: topN },
        timeout: 20000,
      },
    );
    return toCamelCase<RadarAccuracyShowdownResponse>(response.data);
  },

  async getWatchlistGroups(): Promise<WatchlistGroupsResponse> {
    const response = await apiClient.get<Record<string, unknown>>('/api/v1/stocks/watchlist/groups');
    return toCamelCase<WatchlistGroupsResponse>(response.data);
  },

  async createWatchlistGroup(name: string, color = 'sky'): Promise<WatchlistGroupsResponse> {
    const response = await apiClient.post<Record<string, unknown>>('/api/v1/stocks/watchlist/groups', {
      name,
      color,
    });
    return toCamelCase<WatchlistGroupsResponse>(response.data);
  },

  async updateWatchlistGroup(groupId: number, payload: { name?: string; color?: string }): Promise<WatchlistGroupsResponse> {
    const response = await apiClient.patch<Record<string, unknown>>(
      `/api/v1/stocks/watchlist/groups/${groupId}`,
      payload,
    );
    return toCamelCase<WatchlistGroupsResponse>(response.data);
  },

  async deleteWatchlistGroup(groupId: number): Promise<WatchlistGroupsResponse> {
    const response = await apiClient.delete<Record<string, unknown>>(
      `/api/v1/stocks/watchlist/groups/${groupId}`,
    );
    return toCamelCase<WatchlistGroupsResponse>(response.data);
  },

  async assignWatchlistStockGroups(payload: {
    stockCode: string;
    groupIds?: number[];
    toggleGroupId?: number;
  }): Promise<WatchlistGroupsResponse> {
    const response = await apiClient.post<Record<string, unknown>>('/api/v1/stocks/watchlist/groups/assign', {
      stock_code: payload.stockCode,
      ...(payload.groupIds !== undefined ? { group_ids: payload.groupIds } : {}),
      ...(payload.toggleGroupId !== undefined ? { toggle_group_id: payload.toggleGroupId } : {}),
    });
    return toCamelCase<WatchlistGroupsResponse>(response.data);
  },
};
