import type { ReportLanguage } from '../types/analysis';

export interface QuantChartText {
  windowGroupLabel: string;
  window20D: string;
  window40D: string;
  window60D: string;
  windowAll: string;
  overlayGroupLabel: string;
  ma60: string;
  boll: string;
  bollUpper: string;
  bollLower: string;
  subPanelGroupLabel: string;
  subOff: string;
  subRsi: string;
  subMacd: string;
  subKdj: string;
  subPanelInsufficientData: string;
  subPanelMissingHighLow: string;
  unadjustedNotice: string;
  riskReward: string;
  ma20Bias: string;
  annualizedVol: string;
  maxDrawdown: string;
  bollBandwidth: string;
  squeeze: string;
  oversold: string;
  overbought: string;
  neutral: string;
  goldenCross: string;
  deathCross: string;
  bullish: string;
  bearish: string;
  atrPct: string;
  open: string;
}

const QUANT_CHART_TEXT: Record<ReportLanguage, QuantChartText> = {
  zh: {
    windowGroupLabel: 'K線窗口週期',
    window20D: '20D',
    window40D: '40D',
    window60D: '60D',
    windowAll: '全部',
    overlayGroupLabel: '主圖量化疊加層',
    ma60: 'MA60',
    boll: 'BOLL',
    bollUpper: 'BOLL上軌',
    bollLower: 'BOLL下軌',
    subPanelGroupLabel: '附圖量化指標面板',
    subOff: '關閉',
    subRsi: 'RSI(14)',
    subMacd: 'MACD',
    subKdj: 'KDJ',
    subPanelInsufficientData: '至少需要 {minBars} 個交易日以計算 {indicator}',
    subPanelMissingHighLow: '缺少有效最高/最低價資料，暫無法計算 {indicator}',
    unadjustedNotice: '當前資料來源返回未復權歷史行情，存在拆合股或除權除息時可能使漲跌、波動率與技術指標失真，已暫停相關跨日統計與指標曲線。',
    riskReward: '盈虧比',
    ma20Bias: 'MA20乖離',
    annualizedVol: '年化波動',
    maxDrawdown: '回撤',
    bollBandwidth: 'BOLL帶寬',
    squeeze: '收口蓄勢',
    oversold: '超賣',
    overbought: '超買',
    neutral: '中性',
    goldenCross: '金叉',
    deathCross: '死叉',
    bullish: '多頭',
    bearish: '空頭',
    atrPct: 'ATR%',
    open: '開盤',
  },
  'zh-tw': {
    windowGroupLabel: 'K線視窗週期',
    window20D: '20D',
    window40D: '40D',
    window60D: '60D',
    windowAll: '全部',
    overlayGroupLabel: '主圖量化疊加層',
    ma60: 'MA60',
    boll: 'BOLL',
    bollUpper: 'BOLL上軌',
    bollLower: 'BOLL下軌',
    subPanelGroupLabel: '附圖量化指標面板',
    subOff: '關閉',
    subRsi: 'RSI(14)',
    subMacd: 'MACD',
    subKdj: 'KD',
    subPanelInsufficientData: '至少需要 {minBars} 個交易日以計算 {indicator}',
    subPanelMissingHighLow: '缺少有效最高／最低價資料，暫無法計算 {indicator}',
    unadjustedNotice: '目前資料源回傳未還原歷史行情，遇到除權息時可能影響漲跌與指標，已暫停相關跨日統計曲線。',
    riskReward: '風險報酬比',
    ma20Bias: 'MA20乖離',
    annualizedVol: '年化波動',
    maxDrawdown: '最大回撤',
    bollBandwidth: 'BOLL帶寬',
    squeeze: '壓縮蓄勢',
    oversold: '超賣',
    overbought: '超買',
    neutral: '中性',
    goldenCross: '黃金交叉',
    deathCross: '死亡交叉',
    bullish: '多頭',
    bearish: '空頭',
    atrPct: 'ATR%',
    open: '開盤',
  },
  en: {
    windowGroupLabel: 'Chart lookback window',
    window20D: '20D',
    window40D: '40D',
    window60D: '60D',
    windowAll: 'All',
    overlayGroupLabel: 'Technical chart overlays',
    ma60: 'MA60',
    boll: 'BOLL',
    bollUpper: 'BOLL Upper',
    bollLower: 'BOLL Lower',
    subPanelGroupLabel: 'Quantitative sub-panel indicator',
    subOff: 'Off',
    subRsi: 'RSI(14)',
    subMacd: 'MACD',
    subKdj: 'KDJ',
    subPanelInsufficientData: 'Needs at least {minBars} sessions to compute {indicator}',
    subPanelMissingHighLow: 'Valid high/low range data is unavailable to compute {indicator}',
    unadjustedNotice: 'This history source returned unadjusted prices. Corporate actions such as splits may distort multi-session return, volatility, and technical indicators, so cross-session analytics are paused.',
    riskReward: 'R:R',
    ma20Bias: 'MA20 Bias',
    annualizedVol: 'Ann.Vol',
    maxDrawdown: 'MaxDD',
    bollBandwidth: 'BOLL BW',
    squeeze: 'Squeeze',
    oversold: 'Oversold',
    overbought: 'Overbought',
    neutral: 'Neutral',
    goldenCross: 'Golden Cross',
    deathCross: 'Death Cross',
    bullish: 'Bullish',
    bearish: 'Bearish',
    atrPct: 'ATR%',
    open: 'Open',
  },
  ko: {
    windowGroupLabel: '차트 조회 기간',
    window20D: '20D',
    window40D: '40D',
    window60D: '60D',
    windowAll: '전체',
    overlayGroupLabel: '보조 지표 오버레이',
    ma60: 'MA60',
    boll: 'BOLL',
    bollUpper: 'BOLL 상단',
    bollLower: 'BOLL 하단',
    subPanelGroupLabel: '정량 보조 지표 패널',
    subOff: '끄기',
    subRsi: 'RSI(14)',
    subMacd: 'MACD',
    subKdj: 'KDJ',
    subPanelInsufficientData: '{indicator} 계산에 최소 {minBars}거래일 필요',
    subPanelMissingHighLow: '유효한 고가/저가 데이터가 없어 {indicator}를 계산할 수 없습니다',
    unadjustedNotice: '현재 데이터 소스가 수정주가가 아닌 미조정 일봉을 반환했습니다. 액면분할 등 권리락 구간 왜곡을 막기 위해 기간 수익률·변동성 및 보조지표 계산을 일시 중지합니다.',
    riskReward: '손익비',
    ma20Bias: 'MA20 이격',
    annualizedVol: '연율 변동성',
    maxDrawdown: '최대낙폭',
    bollBandwidth: 'BOLL 밴드폭',
    squeeze: '수축',
    oversold: '과매도',
    overbought: '과매수',
    neutral: '중립',
    goldenCross: '골든크로스',
    deathCross: '데드크로스',
    bullish: '강세',
    bearish: '약세',
    atrPct: 'ATR%',
    open: '시가',
  },
};

export function getQuantChartText(language: ReportLanguage = 'zh'): QuantChartText {
  return QUANT_CHART_TEXT[language] ?? QUANT_CHART_TEXT.zh;
}
