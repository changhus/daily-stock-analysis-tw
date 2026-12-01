# -*- coding: utf-8 -*-
"""
===================================
历史记录相关模型
===================================

职责：
1. 定义历史记录列表和详情模型
2. 定义分析报告完整模型
"""

from typing import Optional, List, Any, Dict, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from api.v1.schemas.market_phase import MarketPhaseSummary
from api.v1.schemas.research_artifact import ResearchArtifact
from src.schemas.decision_action import DecisionAction


class HistoryItem(BaseModel):
    """历史记录摘要（列表展示用）"""

    id: Optional[int] = Field(None, description="分析歷史紀錄主鍵 ID")
    query_id: str = Field(..., description="分析紀錄關聯 query_id（批量分析時重複）")
    stock_code: str = Field(..., description="股票代號")
    stock_name: Optional[str] = Field(None, description="股票名稱")
    report_type: Optional[str] = Field(None, description="報告類型")
    region: Optional[str] = Field(
        None,
        description="大盤復盤實際執行的 canonical 市場範圍",
    )
    trend_prediction: Optional[str] = Field(None, description="趨勢預測")
    analysis_summary: Optional[str] = Field(None, description="分析摘要")
    sentiment_score: Optional[int] = Field(
        None,
        description="情緒評分（歷史資料可能超出 0-100 範圍，讀取時不做約束）",
    )
    operation_advice: Optional[str] = Field(None, description="操作建議")
    action: Optional[DecisionAction] = Field(None, description="結構化建議動作 taxonomy")
    action_label: Optional[str] = Field(None, description="建議動作展示標籤")
    current_price: Optional[float] = Field(None, description="分析時股價")
    change_pct: Optional[float] = Field(None, description="分析時漲跌幅(%)")
    volume_ratio: Optional[float] = Field(None, description="分析時量比")
    turnover_rate: Optional[float] = Field(None, description="分析時換手率")
    model_used: Optional[str] = Field(
        None,
        description="分析歷史紀錄中的模型快照，僅用於展示歷史元資料；不參與模型配置或運行時路由決策",
    )
    market_phase_summary: Optional[MarketPhaseSummary] = Field(
        None,
        description="本次分析市場階段低敏摘要",
    )
    created_at: Optional[str] = Field(None, description="建立時間")
    asset_type: Optional[Literal["stock", "index"]] = Field(
        None,
        description="後端權威資產類型（stock/index）；由持久化代號經 parser 生成。舊客戶端與 market review 可缺省。",
    )

    model_config = ConfigDict(json_schema_extra={
        "example": {
            "id": 1234,
            "query_id": "abc123",
            "stock_code": "600519",
            "stock_name": "貴州茅臺",
            "report_type": "detailed",
            "sentiment_score": 75,
            "operation_advice": "持有",
            "created_at": "2024-01-01T12:00:00"
        }
    })


class HistoryListResponse(BaseModel):
    """历史记录列表响应"""

    total: int = Field(..., description="總紀錄數")
    page: int = Field(..., description="當前頁碼")
    limit: int = Field(..., description="每頁數量")
    items: List[HistoryItem] = Field(default_factory=list, description="紀錄清單")

    model_config = ConfigDict(json_schema_extra={
        "example": {
            "total": 100,
            "page": 1,
            "limit": 20,
            "items": []
        }
    })


class DeleteHistoryRequest(BaseModel):
    """删除历史记录请求"""

    record_ids: List[int] = Field(default_factory=list, description="要刪除的歷史紀錄主鍵 ID 清單")


class DeleteHistoryResponse(BaseModel):
    """删除历史记录响应"""

    deleted: int = Field(..., description="實際刪除的歷史紀錄數量")


class NewsIntelItem(BaseModel):
    """新闻情报条目"""

    title: str = Field(..., description="新聞標題")
    snippet: str = Field("", description="新聞摘要（最多200字）")
    url: str = Field(..., description="新聞連結")

    model_config = ConfigDict(json_schema_extra={
        "example": {
            "title": "公司發佈業績快報，營收同比增長 20%",
            "snippet": "公司公告顯示，季度營收同比增長 20%...",
            "url": "https://example.com/news/123"
        }
    })


class NewsIntelResponse(BaseModel):
    """新闻情报响应"""

    total: int = Field(..., description="新聞條數")
    items: List[NewsIntelItem] = Field(default_factory=list, description="新聞清單")

    model_config = ConfigDict(json_schema_extra={
        "example": {
            "total": 2,
            "items": []
        }
    })


class ReportMeta(BaseModel):
    """报告元信息"""

    model_config = ConfigDict(protected_namespaces=("model_validate", "model_dump"))

    id: Optional[int] = Field(None, description="分析歷史紀錄主鍵 ID（僅歷史報告有此欄位）")
    query_id: str = Field(..., description="分析紀錄關聯 query_id（批量分析時重複）")
    stock_code: str = Field(..., description="股票代號")
    stock_name: Optional[str] = Field(None, description="股票名稱")
    report_type: Optional[str] = Field(None, description="報告類型")
    report_language: Optional[str] = Field(None, description="報告輸出語言（zh/en/ko）")
    created_at: Optional[str] = Field(None, description="建立時間")
    current_price: Optional[float] = Field(None, description="分析時股價")
    change_pct: Optional[float] = Field(None, description="分析時漲跌幅(%)")
    model_used: Optional[str] = Field(
        None,
        description="歷史報告元資料中的模型快照，僅用於展示；不參與運行時模型呼叫路徑或配置路由",
    )
    market_phase_summary: Optional[MarketPhaseSummary] = Field(
        None,
        description="本次分析市場階段低敏摘要",
    )
    asset_type: Optional[Literal["stock", "index"]] = Field(
        None,
        description="後端權威資產類型（stock/index）；指數報告用於隱藏 stock-only 自選操作。market review 與舊客戶端可缺省。",
    )


class ReportSummary(BaseModel):
    """报告概览区"""

    analysis_summary: Optional[str] = Field(None, description="關鍵結論")
    operation_advice: Optional[str] = Field(None, description="操作建議")
    action: Optional[DecisionAction] = Field(None, description="結構化建議動作 taxonomy")
    action_label: Optional[str] = Field(None, description="建議動作展示標籤")
    trend_prediction: Optional[str] = Field(None, description="趨勢預測")
    sentiment_score: Optional[int] = Field(
        None,
        description="情緒評分（歷史資料可能超出 0-100 範圍，讀取時不做約束）",
    )
    sentiment_label: Optional[str] = Field(None, description="情緒標籤")


class ReportStrategy(BaseModel):
    """策略点位区"""

    ideal_buy: Optional[str] = Field(None, description="理想買進價")
    secondary_buy: Optional[str] = Field(None, description="第二買進價")
    stop_loss: Optional[str] = Field(None, description="停損價")
    take_profit: Optional[str] = Field(None, description="停利價")


class AnalysisContextPackOverviewSubject(BaseModel):
    """AnalysisContextPack 可见摘要标的信息"""

    code: str = Field(..., description="股票代號")
    stock_name: Optional[str] = Field(None, description="股票名稱")
    market: Optional[str] = Field(None, description="市場")


class AnalysisContextPackOverviewBlock(BaseModel):
    """AnalysisContextPack 可见摘要数据块"""

    key: str = Field(..., description="資料塊穩定 key")
    label: str = Field(..., description="資料塊展示名稱")
    status: Literal[
        "available",
        "missing",
        "not_supported",
        "fallback",
        "stale",
        "estimated",
        "partial",
        "fetch_failed",
    ] = Field(..., description="資料塊品質狀態")
    source: Optional[str] = Field(None, description="資料來源")
    timestamp: Optional[str] = Field(None, description="上下文原始時間，可能為抓取時間")
    provider_timestamp: Optional[str] = Field(None, description="來源紀錄的觀測時間")
    fetched_at: Optional[str] = Field(None, description="資料抓取時間，不代表觀測時間")
    warnings: List[str] = Field(default_factory=list, description="資料塊警示碼")
    missing_reasons: List[str] = Field(default_factory=list, description="缺失原因")


class AnalysisContextPackOverviewCounts(BaseModel):
    """AnalysisContextPack 可见摘要状态计数"""

    available: int = 0
    missing: int = 0
    not_supported: int = 0
    fallback: int = 0
    stale: int = 0
    estimated: int = 0
    partial: int = 0
    fetch_failed: int = 0


class AnalysisContextPackOverviewMetadata(BaseModel):
    """AnalysisContextPack 可见摘要元数据"""

    trigger_source: Optional[str] = Field(None, description="觸發來源")
    news_result_count: Optional[int] = Field(None, description="新聞結果數量")


class AnalysisContextPackOverviewDataQuality(BaseModel):
    """AnalysisContextPack 可见摘要数据质量评分"""

    overall_score: Optional[int] = Field(None, ge=0, le=100, description="輸入資料品質總分")
    level: Optional[Literal["good", "usable", "limited", "poor"]] = Field(
        None,
        description="輸入資料品質等級",
    )
    block_scores: Dict[str, int] = Field(default_factory=dict, description="固定資料塊品質分")
    limitations: List[str] = Field(default_factory=list, description="低敏資料限制說明")


class AnalysisContextPackOverview(BaseModel):
    """历史/API 可见的低敏 AnalysisContextPack 摘要"""

    pack_version: str = Field(..., description="AnalysisContextPack 版本")
    created_at: Optional[str] = Field(None, description="建立時間")
    subject: AnalysisContextPackOverviewSubject
    blocks: List[AnalysisContextPackOverviewBlock] = Field(default_factory=list)
    counts: AnalysisContextPackOverviewCounts
    data_quality: Optional[AnalysisContextPackOverviewDataQuality] = Field(
        None,
        description="本次分析輸入資料品質低敏摘要",
    )
    warnings: List[str] = Field(default_factory=list, description="頂層資料品質提醒")
    metadata: AnalysisContextPackOverviewMetadata = Field(default_factory=AnalysisContextPackOverviewMetadata)


class ReportDetails(BaseModel):
    """报告详情区"""

    news_content: Optional[str] = Field(None, description="新聞摘要")
    empty_news_disclosure: Optional[str] = Field(
        None,
        description="新聞檢索未執行或零命中時的用戶可見披露",
    )
    raw_result: Optional[Any] = Field(None, description="原始分析結果（JSON）")
    context_snapshot: Optional[Any] = Field(None, description="分析時上下文快照（JSON）")
    analysis_context_pack_overview: Optional[AnalysisContextPackOverview] = Field(
        None,
        description="本次分析輸入上下文包低敏摘要",
    )
    financial_report: Optional[Any] = Field(None, description="結構化財報摘要（來自 fundamental_context）")
    dividend_metrics: Optional[Any] = Field(None, description="結構化配息指標（含 TTM 口徑）")
    belong_boards: Optional[Any] = Field(None, description="關聯族群清單")
    sector_rankings: Optional[Any] = Field(None, description="族群漲跌榜（結構 {top, bottom}）")
    concept_rankings: Optional[Any] = Field(None, description="概念族群漲跌榜（結構 {top, bottom}）")
    market_structure: Optional[Any] = Field(None, description="市場結構上下文（題材層 + 個股位置層）")

    @model_validator(mode="after")
    def populate_context_derived_details(self) -> "ReportDetails":
        if self.concept_rankings is None and self.context_snapshot is not None:
            try:
                from src.utils.data_processing import extract_board_detail_fields

                extracted = extract_board_detail_fields(self.context_snapshot)
                self.concept_rankings = extracted.get("concept_rankings")
            except Exception:
                self.concept_rankings = None
        if self.market_structure is None:
            try:
                from src.utils.data_processing import extract_market_structure_detail_field

                self.market_structure = extract_market_structure_detail_field(
                    self.context_snapshot,
                    self.raw_result,
                )
            except Exception:
                self.market_structure = None
        return self


class AnalysisReport(BaseModel):
    """完整分析报告"""

    meta: ReportMeta = Field(..., description="元資訊")
    summary: ReportSummary = Field(..., description="總覽區")
    strategy: Optional[ReportStrategy] = Field(None, description="策略點位區")
    details: Optional[ReportDetails] = Field(None, description="詳情區")
    structured_report: Optional[ResearchArtifact] = Field(
        None,
        description="結構化研究產物，供看板、個股研究頁、監控和 Copilot 複用",
    )

    model_config = ConfigDict(json_schema_extra={
        "example": {
            "meta": {
                "query_id": "abc123",
                "stock_code": "600519",
                "stock_name": "貴州茅臺",
                "report_type": "detailed",
                "report_language": "zh",
                "created_at": "2024-01-01T12:00:00"
            },
            "summary": {
                "analysis_summary": "技術面向好，建議持有",
                "operation_advice": "持有",
                "trend_prediction": "看多",
                "sentiment_score": 75,
                "sentiment_label": "樂觀"
            },
            "strategy": {
                "ideal_buy": "1800.00",
                "secondary_buy": "1750.00",
                "stop_loss": "1700.00",
                "take_profit": "2000.00"
            },
            "details": None
        }
    })


class MarkdownReportResponse(BaseModel):
    """Markdown 格式报告响应"""

    content: str = Field(..., description="Markdown 格式的完整報告內容")

    model_config = ConfigDict(json_schema_extra={
        "example": {
            "content": "# 📊 貴州茅臺 (600519) 分析報告\n\n> 分析日期：**2024-01-01**\n\n..."
        }
    })


class StockBarItem(BaseModel):
    """个股栏条目（去重后的股票维度摘要）"""

    id: int = Field(..., description="該股最新一次分析的歷史紀錄主鍵 ID")
    stock_code: str = Field(..., description="股票代號")
    stock_name: Optional[str] = Field(None, description="股票名稱")
    report_type: Optional[str] = Field(None, description="報告類型")
    sentiment_score: Optional[int] = Field(
        None,
        description="最新情緒評分",
    )
    operation_advice: Optional[str] = Field(None, description="最新操作建議")
    action: Optional[DecisionAction] = Field(None, description="結構化建議動作 taxonomy")
    action_label: Optional[str] = Field(None, description="建議動作展示標籤")
    analysis_count: int = Field(..., description="該股票的歷史分析總次數")
    last_analysis_time: Optional[str] = Field(None, description="最近一次分析時間")
    model_used: Optional[str] = Field(
        None,
        description="最新分析使用的模型快照，僅用於清單展示；不改動運行時呼叫與配置路徑",
    )
    market_phase_summary: Optional[MarketPhaseSummary] = Field(
        None,
        description="最新分析市場階段低敏摘要",
    )
    asset_type: Optional[Literal["stock", "index"]] = Field(
        None,
        description="後端權威資產類型（stock/index）；由持久化代號經 parser 生成。舊客戶端可缺省。",
    )
    model_config = ConfigDict(json_schema_extra={
        "example": {
            "id": 1234,
            "stock_code": "600519",
            "stock_name": "貴州茅臺",
            "report_type": "detailed",
            "sentiment_score": 75,
            "operation_advice": "持有",
            "analysis_count": 18,
            "last_analysis_time": "2024-01-01T12:00:00",
            "model_used": "Gemini 2.5 Pro",
        }
    })


class StockBarResponse(BaseModel):
    """个股栏列表响应"""

    total: int = Field(..., description="不重複個股數")
    items: List[StockBarItem] = Field(default_factory=list, description="個股清單")


class DailyHistoryItem(BaseModel):
    """当日每股最新分析轻量条目（首页历史区日期回看，issue #1661）。

    列表轻量化（维护者 spec 1）：价位字段（ideal_buy 等）一律放在按 ID
    的报告详情里，有值再展示。
    """

    id: int = Field(..., description="該股當日最新一條分析紀錄的主鍵 ID（點行下鑽用）")
    code: str = Field(..., description="展示用股票代號（經 parser 規範化）")
    name: str = Field("", description="股票名稱")
    report_type: str = Field("", description="報告類型")
    sentiment_score: Optional[int] = Field(None, description="情緒評分（歷史資料可能超出 0-100，讀取時不約束）")
    sentiment_label: Optional[str] = Field(
        None,
        description="本地化情緒標籤（由 sentiment_score 閾值得出；score 缺失時為 null）",
    )
    operation_advice: Optional[str] = Field(None, description="操作建議")
    action: Optional[DecisionAction] = Field(None, description="結構化建議動作 taxonomy")
    action_label: Optional[str] = Field(None, description="建議動作展示標籤")
    trend_prediction: Optional[str] = Field(None, description="趨勢預測")
    is_latest: bool = Field(
        ...,
        description="是否為該股票（含全部代號變體）全局最新一條分析；False 表示已被更新分析取代（前端展示「已有更新」）",
    )
    analysis_count: int = Field(
        1,
        ge=1,
        description="該股當日（北京時間分析生成日）分析份數；>1 表示同股同日多份報告",
    )
    created_at: str = Field("", description="建立時間（含時區偏移的 ISO 字串）")


class DailyHistoryListResponse(BaseModel):
    """按日历史分析列表响应（issue #1661）。

    日期口径：北京时间（Asia/Shanghai）的分析生成日期；同股同日多份分析
    时每只股票只出最新一行（analysis_count 标注份数）。
    """

    total: int = Field(..., description="規範化合併後的股票總數")
    page: int = Field(..., description="當前頁碼")
    limit: int = Field(..., description="每頁數量")
    items: List[DailyHistoryItem] = Field(default_factory=list, description="當日每股最新分析清單")


class WatchlistRequest(BaseModel):
    """自选队列操作请求"""

    stock_code: str = Field(..., description="股票代號", min_length=1)


class WatchlistResponse(BaseModel):
    """自选队列响应"""

    stock_codes: List[str] = Field(default_factory=list, description="當前自選佇列股票代號清單")
    message: str = Field(..., description="操作結果描述")


class RunDiagnosticComponent(BaseModel):
    """单个运行诊断组件摘要。"""

    key: str = Field(..., description="元件鍵")
    label: str = Field(..., description="元件顯示名稱")
    status: str = Field(..., description="元件狀態：ok/degraded/failed/unknown/not_configured/skipped")
    message: str = Field(..., description="用戶可讀摘要")
    details: Optional[Dict[str, Any]] = Field(None, description="摺疊展示的診斷細節")


class RunDiagnosticSummaryResponse(BaseModel):
    """历史报告运行诊断摘要。"""

    trace_id: Optional[str] = Field(None, description="診斷 trace ID")
    task_id: Optional[str] = Field(None, description="任務 ID")
    query_id: Optional[str] = Field(None, description="分析 query ID")
    stock_code: Optional[str] = Field(None, description="股票代號")
    trigger_source: Optional[str] = Field(None, description="觸發來源")
    status: str = Field(..., description="總體狀態：normal/degraded/failed/unknown")
    status_label: str = Field(..., description="總體狀態中文標籤")
    reason: str = Field(..., description="最主要的診斷原因")
    components: Dict[str, RunDiagnosticComponent] = Field(default_factory=dict, description="關鍵鏈路診斷元件")
    copy_text: str = Field(..., description="可複製的脫敏排障文字")

    model_config = ConfigDict(json_schema_extra={
        "example": {
            "trace_id": "task_abc123",
            "query_id": "task_abc123",
            "stock_code": "600519",
            "status": "degraded",
            "status_label": "部分降級",
            "reason": "即時行情失敗：timeout",
            "components": {},
            "copy_text": "trace_id: task_abc123\nstock_code: 600519\n...",
        }
    })
