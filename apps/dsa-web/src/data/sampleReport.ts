import type { AnalysisReport } from '../types/analysis';
import type { UiLanguage } from '../i18n/uiText';

export function getSampleAnalysisReport(language: UiLanguage): AnalysisReport {
  if (language === 'en') {
    return {
      meta: {
        queryId: 'sample-demo',
        stockCode: 'AAPL',
        stockName: 'Apple Inc. (Sample)',
        reportType: 'detailed',
        reportLanguage: 'en',
        createdAt: '2026-11-20T08:00:00Z',
        currentPrice: 228.45,
        changePct: 1.42,
        assetType: 'stock',
      },
      summary: {
        analysisSummary:
          'Sample report preview (demo data): Trend remains constructive above short-term moving averages with balanced volume; wait for pullbacks near support rather than chasing breakouts.',
        operationAdvice: 'Watch / Scale in on pullback',
        action: 'watch',
        actionLabel: 'Watch (Sample)',
        trendPrediction: 'Constructive consolidation above key support',
        sentimentScore: 68,
        sentimentLabel: 'Neutral',
      },
      strategy: {
        idealBuy: '$221.50',
        secondaryBuy: '$216.00',
        stopLoss: '$210.00',
        takeProfit: '$242.00',
      },
      details: {
        belongBoards: [
          { name: 'Consumer Tech (Demo)', type: 'industry' },
          { name: 'On-Device AI (Demo)', type: 'concept' },
        ],
      },
    };
  }

  return {
    meta: {
      queryId: 'sample-demo',
      stockCode: '2330.TW',
      stockName: '台積電（範例報告）',
      reportType: 'detailed',
      reportLanguage: 'zh-tw',
      createdAt: '2026-11-20T08:00:00Z',
      currentPrice: 2280.0,
      changePct: 1.35,
      assetType: 'stock',
    },
    summary: {
      analysisSummary:
        '範例報告預覽（靜態展示資料）：均線系統呈震盪修復結構，量縮回測短期均線附近承接良好；延續嚴格進場紀律，不追高乖離，關注支撐區分批低接與停損邊界。',
      operationAdvice: '震盪觀望，回測支撐區再輕倉佈局',
      action: 'watch',
      actionLabel: '觀望（範例）',
      trendPrediction: '短期震盪築底，中期等待帶量突破確認',
      sentimentScore: 66,
      sentimentLabel: '樂觀',
    },
    strategy: {
      idealBuy: '2210.00 元',
      secondaryBuy: '2160.00 元',
      stopLoss: '2100.00 元',
      takeProfit: '2380.00 元',
    },
    details: {
      belongBoards: [
        { name: '半導體（範例）', type: '產業' },
        { name: 'AI 權值龍頭（範例）', type: '題材' },
      ],
    },
  };
}
