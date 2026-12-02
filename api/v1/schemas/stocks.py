# -*- coding: utf-8 -*-
"""
===================================
股票数据相关模型
===================================

职责：
1. 定义股票实时行情模型
2. 定义历史 K 线数据模型
"""

from typing import Dict, Literal, Optional, List

from pydantic import BaseModel, ConfigDict, Field

from api.v1.schemas.history import HistoryItem
from api.v1.schemas.intelligence import IntelligenceItem
from api.v1.schemas.research_artifact import ResearchArtifact

StockProfileStatus = Literal["fresh", "partial", "unavailable"]


class StockQuote(BaseModel):
    """股票实时行情"""
    
    stock_code: str = Field(..., description="股票代號")
    stock_name: Optional[str] = Field(None, description="股票名稱")
    current_price: float = Field(..., description="當前價格")
    change: Optional[float] = Field(None, description="漲跌額")
    change_percent: Optional[float] = Field(None, description="漲跌幅 (%)")
    open: Optional[float] = Field(None, description="開盤價")
    high: Optional[float] = Field(None, description="最高價")
    low: Optional[float] = Field(None, description="最低價")
    prev_close: Optional[float] = Field(None, description="昨收價")
    volume: Optional[float] = Field(None, description="成交量（股）")
    amount: Optional[float] = Field(None, description="成交額（元）")
    update_time: Optional[str] = Field(None, description="更新時間")
    
    model_config = ConfigDict(json_schema_extra={
        "example": {
            "stock_code": "600519",
            "stock_name": "貴州茅臺",
            "current_price": 1800.00,
            "change": 15.00,
            "change_percent": 0.84,
            "open": 1785.00,
            "high": 1810.00,
            "low": 1780.00,
            "prev_close": 1785.00,
            "volume": 10000000,
            "amount": 18000000000,
            "update_time": "2024-01-01T15:00:00"
        }
    })


class KLineData(BaseModel):
    """K 线数据点"""
    
    date: str = Field(..., description="日期")
    open: float = Field(..., description="開盤價")
    high: float = Field(..., description="最高價")
    low: float = Field(..., description="最低價")
    close: float = Field(..., description="收盤價")
    volume: Optional[float] = Field(None, description="成交量")
    amount: Optional[float] = Field(None, description="成交額")
    change_percent: Optional[float] = Field(None, description="漲跌幅 (%)")
    
    model_config = ConfigDict(json_schema_extra={
        "example": {
            "date": "2024-01-01",
            "open": 1785.00,
            "high": 1810.00,
            "low": 1780.00,
            "close": 1800.00,
            "volume": 10000000,
            "amount": 18000000000,
            "change_percent": 0.84
        }
    })


class ExtractItem(BaseModel):
    """单条提取结果（代码、名称、置信度）"""

    code: Optional[str] = Field(None, description="股票代號，None 表示解析失敗")
    name: Optional[str] = Field(None, description="股票名稱（如有）")
    confidence: str = Field("medium", description="置信度：high/medium/low")


class ExtractFromImageResponse(BaseModel):
    """图片股票代码提取响应"""

    codes: List[str] = Field(..., description="提取的股票代號（已去重，向後相容）")
    items: List[ExtractItem] = Field(default_factory=list, description="提取結果明細（代號+名稱+置信度）")
    raw_text: Optional[str] = Field(None, description="原始 LLM 回應（調試用）")


class StockHistoryResponse(BaseModel):
    """股票历史行情响应"""
    
    stock_code: str = Field(..., description="股票代號")
    stock_name: Optional[str] = Field(None, description="股票名稱")
    period: str = Field(..., description="K 線週期")
    data: List[KLineData] = Field(default_factory=list, description="K 線資料清單")
    price_adjustment: Optional[Literal["forward", "backward", "unadjusted", "unknown"]] = Field(
        None,
        description="價格復權口徑（forward/backward/unadjusted/unknown）",
    )
    ohlc_synthesized: Optional[bool] = Field(
        None,
        description="開高低價是否由收盤價回填合成",
    )
    
    model_config = ConfigDict(json_schema_extra={
        "example": {
            "stock_code": "600519",
            "stock_name": "貴州茅臺",
            "period": "daily",
            "data": []
        }
    })


class StockProfileQuoteBlock(BaseModel):
    status: StockProfileStatus
    data: Optional[StockQuote] = None
    limitations: List[str] = Field(default_factory=list)


class StockProfileHistoryBlock(BaseModel):
    status: StockProfileStatus
    period: Literal["daily"] = "daily"
    data: List[KLineData] = Field(default_factory=list)
    limitations: List[str] = Field(default_factory=list)


class StockProfileResearchData(BaseModel):
    latest_report: Optional[HistoryItem] = None
    recent_reports: List[HistoryItem] = Field(default_factory=list)
    structured_report: Optional[ResearchArtifact] = None


class StockProfileResearchBlock(BaseModel):
    status: StockProfileStatus
    data: StockProfileResearchData = Field(default_factory=StockProfileResearchData)
    limitations: List[str] = Field(default_factory=list)


class StockProfileIntelligenceBlock(BaseModel):
    status: StockProfileStatus
    items: List[IntelligenceItem] = Field(default_factory=list)
    limitations: List[str] = Field(default_factory=list)


class StockProfilePortfolioRelation(BaseModel):
    held: bool = False
    matched_markets: List[str] = Field(default_factory=list)


class StockProfilePortfolioBlock(BaseModel):
    status: StockProfileStatus
    data: StockProfilePortfolioRelation = Field(default_factory=StockProfilePortfolioRelation)
    limitations: List[str] = Field(default_factory=list)


class StockProfileMonitorData(BaseModel):
    total_rule_count: int = 0
    enabled_rule_count: int = 0
    rule_ids: List[int] = Field(default_factory=list)


class StockProfileMonitorBlock(BaseModel):
    status: StockProfileStatus
    data: StockProfileMonitorData = Field(default_factory=StockProfileMonitorData)
    limitations: List[str] = Field(default_factory=list)


class StockProfileEvidenceQuality(BaseModel):
    status: StockProfileStatus
    blocks: Dict[str, StockProfileStatus] = Field(default_factory=dict)
    limitations: List[str] = Field(default_factory=list)


class StockProfileResponse(BaseModel):
    requested_code: str
    canonical_code: str
    market: Literal["cn", "hk", "us", "jp", "kr", "tw", "au"]
    as_of: str
    quote: StockProfileQuoteBlock
    history: StockProfileHistoryBlock
    research: StockProfileResearchBlock
    intelligence: StockProfileIntelligenceBlock
    portfolio: StockProfilePortfolioBlock
    monitors: StockProfileMonitorBlock
    evidence_quality: StockProfileEvidenceQuality


class WatchlistBoardItem(BaseModel):
    """自選戰情室單檔個股聚合資料"""

    stock_code: str = Field(..., description="標準化股票代號")
    base_code: str = Field(..., description="不含後綴之證券代號")
    stock_name: str = Field(..., description="股票名稱")
    market_badge: str = Field("上市", description="市場別標籤（上市/上櫃/興櫃）")
    price: Optional[float] = Field(None, description="最新成交價")
    pre_close: Optional[float] = Field(None, description="昨收價")
    change_amount: Optional[float] = Field(None, description="漲跌額")
    change_pct: Optional[float] = Field(None, description="漲跌幅 (%)")
    open: Optional[float] = Field(None, description="開盤價")
    high: Optional[float] = Field(None, description="最高價")
    low: Optional[float] = Field(None, description="最低價")
    volume_lots: Optional[int] = Field(None, description="成交張數")
    quote_time: Optional[str] = Field(None, description="報價時間")
    quote_date: Optional[str] = Field(None, description="報價交易日")
    quote_source: Optional[str] = Field(None, description="報價來源")
    pe_ratio: Optional[float] = Field(None, description="官方本益比")
    pb_ratio: Optional[float] = Field(None, description="官方股價淨值比")
    dividend_yield: Optional[float] = Field(None, description="官方殖利率 (%)")
    foreign_net_lots: Optional[int] = Field(None, description="外資買賣超（張）")
    trust_net_lots: Optional[int] = Field(None, description="投信買賣超（張）")
    dealer_net_lots: Optional[int] = Field(None, description="自營商買賣超（張）")
    inst_total_lots: Optional[int] = Field(None, description="三大法人合計買賣超（張）")
    inst_date: Optional[str] = Field(None, description="三大法人資料日期")
    mops_count: int = Field(0, description="近期 MOPS 重大訊息數量")
    mops_latest_title: Optional[str] = Field(None, description="最新一則重大訊息主旨")
    mops_latest_date: Optional[str] = Field(None, description="最新重大訊息日期")
    sparkline: List[float] = Field(default_factory=list, description="近 7 日收盤價迷你走勢")
    ma5: Optional[float] = Field(None, description="5 日均價")
    bias_ma5: Optional[float] = Field(None, description="MA5 乖離率 (%)")
    record_id: Optional[int] = Field(None, description="最新 AI 分析紀錄 ID")
    query_id: Optional[str] = Field(None, description="最新 AI 分析 Query ID")
    sentiment_score: Optional[int] = Field(None, description="AI 綜合評分 (0-100)")
    operation_advice: Optional[str] = Field(None, description="AI 操作建議")
    action: Optional[str] = Field(None, description="標準化動作分類 (buy/hold/sell)")
    action_label: Optional[str] = Field(None, description="標準化動作標籤")
    trend_prediction: Optional[str] = Field(None, description="趨勢預測")
    confidence_level: Optional[str] = Field(None, description="信心等級")
    ideal_buy: Optional[float] = Field(None, description="理想買點")
    secondary_buy: Optional[float] = Field(None, description="次優買點")
    stop_loss: Optional[float] = Field(None, description="停損價位")
    take_profit: Optional[float] = Field(None, description="目標停利價")
    one_sentence: Optional[str] = Field(None, description="一句話核心結論")
    model_used: Optional[str] = Field(None, description="最新報告使用的 AI 模型")
    analyzed_at: Optional[str] = Field(None, description="最新分析時間")
    analyzed_today: bool = Field(False, description="今日是否已完成分析")
    task_status: Optional[str] = Field(None, description="目前任務狀態 (pending/processing)")
    task_progress: Optional[int] = Field(None, description="目前任務進度 (0-100)")
    task_message: Optional[str] = Field(None, description="目前任務訊息")
    yahoo_url: str = Field("", description="Yahoo 奇摩股市報價連結")
    twse_url: str = Field("", description="證交所即時五檔連結")
    mops_url: str = Field("", description="公開資訊觀測站重訊連結")


class WatchlistBoardSummary(BaseModel):
    """自選戰情室 KPI 匯總"""

    analyzed_today: int = 0
    pending_today: int = 0
    buy_count: int = 0
    hold_count: int = 0
    sell_count: int = 0
    rising_count: int = 0
    falling_count: int = 0
    running_tasks: int = 0


class WatchlistBoardLlmEngine(BaseModel):
    """混合 AI 推理引擎狀態"""

    primary_model: str = ""
    strata_enabled: bool = False
    strata_online: bool = False
    strata_reachable: bool = False
    strata_max_concurrency: int = 1
    groq_overflow_enabled: bool = False
    groq_model_count: int = 0
    max_workers: int = 1


class WatchlistBoardResponse(BaseModel):
    """自選戰情室完整回應"""

    updated_at: str
    total: int
    summary: WatchlistBoardSummary
    llm_engine: WatchlistBoardLlmEngine
    items: List[WatchlistBoardItem] = Field(default_factory=list)


class SmartImportItem(BaseModel):
    """AI 聰明匯入單筆辨識結果"""

    stock_code: str = Field(..., description="標準化台股代號 (.TW/.TWO)")
    base_code: str = Field(..., description="不含後綴代號")
    stock_name: str = Field(..., description="台股中文名稱")
    market_badge: str = Field("上市", description="市場別標籤")
    matched_text: str = Field("", description="原始比對片段")
    matched_by: Literal["exact_code", "name_match", "ai_semantic", "image_vision"] = Field(
        "exact_code",
        description="辨識方式",
    )
    confidence: str = Field("high", description="信心程度 (high/medium/low)")
    already_in_watchlist: bool = Field(False, description="是否已存在於自選清單")


class SmartImportResponse(BaseModel):
    """AI 聰明匯入解析回應"""

    items: List[SmartImportItem] = Field(default_factory=list)
    total: int = 0
    new_count: int = 0
    existing_count: int = 0
    ai_used: bool = False
    message: str = ""


class BatchWatchlistAddRequest(BaseModel):
    """批次加入自選請求"""

    stock_codes: List[str] = Field(..., min_length=1, max_length=200, description="欲批次加入的股票代號清單")


class BatchWatchlistAddResponse(BaseModel):
    """批次加入自選回應"""

    stock_codes: List[str] = Field(default_factory=list, description="更新後的完整自選清單")
    added_codes: List[str] = Field(default_factory=list, description="本次新增成功的代號")
    skipped_codes: List[str] = Field(default_factory=list, description="已存在或略過的代號")
    message: str = ""


class RadarSnapshotMeta(BaseModel):
    """匯入的 tw_stock_radar 快照摘要"""

    snapshot_id: str
    trade_date: str
    source_name: str
    scope: str = "all"
    pick_count: int = 0
    universe_scanned: int = 0
    passed_liquidity: int = 0
    red_flag_excluded: int = 0
    disposal_count: int = 0
    notice_count: int = 0
    created_at: Optional[str] = None


class RadarImportAckResponse(BaseModel):
    """匯入或同步 Radar 快照回應"""

    snapshot_id: str
    trade_date: str
    source_name: str
    scope: str
    pick_count: int
    universe_scanned: int = 0
    disposal_count: int = 0
    notice_count: int = 0
    file_path: Optional[str] = None
    message: str = ""


class RadarCompareItem(BaseModel):
    """雙引擎比對單檔個股完整資料"""

    stock_code: str
    base_code: str
    stock_name: str
    market_badge: str = "上市"
    in_personal_watchlist: bool = False
    price: Optional[float] = None
    change_pct: Optional[float] = None
    sparkline: List[float] = Field(default_factory=list)
    inst_streak_days: Optional[int] = None
    inst_streak_label: Optional[str] = None
    price_up_streak: Optional[int] = None
    risk_reward_ratio: Optional[float] = None
    distance_to_ideal_buy_pct: Optional[float] = None
    orange_highlight: bool = False
    orange_score: int = 0
    orange_checks: Dict[str, bool] = Field(default_factory=dict)
    consensus_score: Optional[float] = None
    consensus_tier: str
    consensus_label: str
    is_disposal: bool = False
    is_notice: bool = False
    in_radar: bool = False
    radar_rank: Optional[int] = None
    radar_score: Optional[float] = None
    radar_recommendation: Optional[str] = None
    radar_industry: Optional[str] = None
    radar_pe: Optional[float] = None
    radar_pb: Optional[float] = None
    radar_yield: Optional[float] = None
    radar_rev_yoy: Optional[float] = None
    radar_rev_cum_yoy: Optional[float] = None
    radar_foreign_5d: Optional[int] = None
    radar_trust_5d: Optional[int] = None
    radar_turnover_m: Optional[float] = None
    radar_risk_level: Optional[str] = None
    radar_reasons: List[str] = Field(default_factory=list)
    radar_theme_tags: List[str] = Field(default_factory=list)
    dsa_covered: bool = False
    dsa_record_id: Optional[int] = None
    dsa_score: Optional[int] = None
    dsa_action: Optional[str] = None
    dsa_action_label: Optional[str] = None
    dsa_bias_ma5: Optional[float] = None
    dsa_ideal_buy: Optional[float] = None
    dsa_stop_loss: Optional[float] = None
    dsa_take_profit: Optional[float] = None
    dsa_one_sentence: Optional[str] = None
    dsa_model_used: Optional[str] = None
    dsa_analyzed_at: Optional[str] = None
    dsa_analyzed_today: bool = False
    task_status: Optional[str] = None
    task_progress: Optional[int] = None
    yahoo_url: str = ""
    twse_url: str = ""
    mops_url: str = ""


class RadarCompareSummary(BaseModel):
    radar_total: int = 0
    dsa_covered: int = 0
    pending_dsa: int = 0
    s_consensus_count: int = 0
    overheated_count: int = 0
    dsa_only_count: int = 0
    veto_count: int = 0
    top35_count: int = 0
    top100_count: int = 0
    orange_highlight_count: int = 0
    near_orange_count: int = 0
    inst_buy_streak_count: int = 0
    inst_sell_streak_count: int = 0
    running_tasks: int = 0


class RadarCompareResponse(BaseModel):
    has_snapshot: bool = False
    local_radar_detected: bool = False
    local_radar_path: Optional[str] = None
    snapshots: List[RadarSnapshotMeta] = Field(default_factory=list)
    active_snapshot: Optional[RadarSnapshotMeta] = None
    radar_weight: float = 0.5
    available_industries: List[str] = Field(default_factory=list)
    summary: RadarCompareSummary
    pending_radar_top35_codes: List[str] = Field(default_factory=list)
    pending_radar_top100_codes: List[str] = Field(default_factory=list)
    pending_radar_all_codes: List[str] = Field(default_factory=list)
    top35: List[RadarCompareItem] = Field(default_factory=list)
    top100: List[RadarCompareItem] = Field(default_factory=list)
    all_items: List[RadarCompareItem] = Field(default_factory=list)


class AccuracyHorizonMetrics(BaseModel):
    evaluated_count: int = 0
    pending_count: int = 0
    win_rate_pct: Optional[float] = None
    avg_return_pct: Optional[float] = None
    median_return_pct: Optional[float] = None
    best_return_pct: Optional[float] = None
    worst_return_pct: Optional[float] = None


class AccuracyEngineSummary(BaseModel):
    label: str
    by_horizon: Dict[str, AccuracyHorizonMetrics] = Field(default_factory=dict)


class AccuracyTradeRow(BaseModel):
    engine: str
    horizon: int
    trade_date: str
    stock_code: str
    stock_name: str
    radar_score: Optional[float] = None
    dsa_score: Optional[int] = None
    entry_price: Optional[float] = None
    exit_price: Optional[float] = None
    exit_date: Optional[str] = None
    return_pct: float


class RadarAccuracyShowdownResponse(BaseModel):
    snapshots_total: int = 0
    top_n: int = 35
    horizons: List[int] = Field(default_factory=lambda: [5, 10, 20])
    engines: Dict[str, AccuracyEngineSummary] = Field(default_factory=dict)
    recent_trades: List[AccuracyTradeRow] = Field(default_factory=list)
    note: str = ""


class WatchlistGroupItem(BaseModel):
    """自選股分類項目"""

    id: int
    name: str
    color: str = "sky"
    sort_order: int = 0
    stock_codes: List[str] = Field(default_factory=list)
    stock_count: int = 0


class WatchlistGroupsResponse(BaseModel):
    """自選股全部分類與個股歸屬映射"""

    groups: List[WatchlistGroupItem] = Field(default_factory=list)
    stock_group_map: Dict[str, List[int]] = Field(default_factory=dict)
    created_id: Optional[int] = None


class WatchlistGroupCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=24, description="分類名稱")
    color: str = Field("sky", max_length=24, description="分類色系")


class WatchlistGroupUpdateRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=24, description="新分類名稱")
    color: Optional[str] = Field(None, max_length=24, description="新分類色系")


class WatchlistGroupAssignRequest(BaseModel):
    stock_code: str = Field(..., min_length=1, max_length=32, description="股票代號")
    group_ids: Optional[List[int]] = Field(None, description="設定該股歸屬的完整分類 ID 清單")
    toggle_group_id: Optional[int] = Field(None, description="切換單一分類歸屬的分類 ID")
