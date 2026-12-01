# -*- coding: utf-8 -*-
"""Regression and unit tests for Ollama local controls & Taiwan-focused enhancements."""

from __future__ import annotations

import os
from unittest.mock import MagicMock, patch

import pytest

from data_provider.tw_market_stats_fetcher import TwMarketStatsFetcher
from src.agent.llm_adapter import LLMToolAdapter
from src.analyzer import GeminiAnalyzer
from src.config import (
    Config,
    normalize_default_market,
    normalize_ollama_think_level,
    parse_optional_positive_float,
    parse_optional_positive_int,
)
from src.data.stock_index_loader import (
    get_index_stock_name,
    resolve_tw_stock_code,
    resolve_tw_stock_name,
)
from src.market_analyzer import MarketAnalyzer, MarketIndex, MarketOverview
from src.market_context import get_market_guidelines
from src.report_language import (
    SUPPORTED_REPORT_LANGUAGES,
    get_report_labels,
    get_sentiment_label,
    infer_decision_type_from_advice,
    localize_operation_advice,
    normalize_report_language,
)
from src.schemas.decision_action import localize_action_label
from src.search_service import SearchService, TwNewsRssSearchProvider
from src.services.empty_news import empty_news_disclosure
from src.services.stock_code_utils import (
    resolve_default_market_stock_code,
    resolve_index_stock_code_for_analysis,
)


# ---------------------------------------------------------------------------
# 1. Ollama timeout, max_tokens, and thinking controls
# ---------------------------------------------------------------------------


def test_ollama_config_parsers_and_channel_injection(monkeypatch):
    assert parse_optional_positive_float("", field_name="LLM_TIMEOUT_SECONDS") is None
    assert parse_optional_positive_float("600", field_name="LLM_TIMEOUT_SECONDS") == 600.0
    assert parse_optional_positive_float("1", field_name="LLM_TIMEOUT_SECONDS", minimum=5.0) == 5.0
    assert parse_optional_positive_int("8192", field_name="LLM_MAX_TOKENS") == 8192
    assert normalize_ollama_think_level("false") == "none"
    assert normalize_ollama_think_level("low") == "low"
    assert normalize_ollama_think_level("HIGH") == "high"
    assert normalize_ollama_think_level("true") == "medium"
    assert normalize_ollama_think_level("invalid_mode") is None
    assert normalize_default_market("TW") == "tw"
    assert normalize_default_market("invalid") == "cn"

    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "450")
    monkeypatch.setenv("LLM_OLLAMA_THINK", "low")
    monkeypatch.setenv("LLM_OLLAMA_NUM_CTX", "16384")
    channels = [
        {
            "name": "ollama",
            "protocol": "ollama",
            "base_url": "http://localhost:11434",
            "api_keys": [""],
            "models": ["ollama/qwen3.8:27b"],
            "extra_headers": {},
        }
    ]
    model_list = Config._channels_to_model_list(channels)
    assert len(model_list) == 1
    params = model_list[0]["litellm_params"]
    assert params["timeout"] == 450.0
    assert params["extra_body"]["reasoning_effort"] == "low"
    assert params["extra_body"]["num_ctx"] == 16384


def test_ollama_native_chat_adapter_with_num_ctx():
    from src.llm.native_types import DeploymentSpec
    from src.llm.openai_transport import (
        iter_openai_stream_chunks,
        parse_openai_response,
        prepare_openai_request,
    )

    spec = DeploymentSpec(
        deployment_id="dep-ollama-1",
        alias="ollama/qwen3.8:27b",
        wire_model="qwen3.8:27b",
        provider="ollama",
        protocol="openai_chat",
        api_base="http://localhost:11434/v1",
        api_key="",
        extra_body={"reasoning_effort": "none", "num_ctx": 16384},
    )
    url, _headers, payload, _timeout = prepare_openai_request(
        spec,
        messages=[{"role": "user", "content": "hi"}],
        stream=True,
        kwargs={"max_tokens": 4096, "temperature": 0.6},
    )
    assert url == "http://localhost:11434/api/chat"
    assert payload["model"] == "qwen3.8:27b"
    assert payload["stream"] is True
    assert payload["think"] is False
    assert payload["options"]["num_ctx"] == 16384
    assert payload["options"]["num_predict"] == 4096

    parsed = parse_openai_response(
        spec,
        {
            "model": "qwen3.8:27b",
            "message": {"role": "assistant", "content": '{"ok": true}'},
            "done": True,
            "done_reason": "stop",
            "prompt_eval_count": 100,
            "eval_count": 20,
        },
    )
    assert parsed.choices[0].message.content == '{"ok": true}'
    assert parsed.usage.prompt_tokens == 100
    assert parsed.usage.completion_tokens == 20

    ndjson_stream = [
        b'{"model":"qwen3.8:27b","message":{"role":"assistant","content":"{\\"ok\\":"},"done":false}\n',
        b'{"model":"qwen3.8:27b","message":{"role":"assistant","content":"true}"},"done":true,"done_reason":"stop","prompt_eval_count":50,"eval_count":10}\n',
    ]
    chunks = list(iter_openai_stream_chunks(spec, ndjson_stream))
    assert "".join(c.choices[0].delta.content or "" for c in chunks) == '{"ok":true}'
    assert chunks[-1].choices[0].finish_reason == "stop"
    assert chunks[-1].usage.total_tokens == 60


def test_analyzer_applies_configured_timeout_max_tokens_and_ollama_think():
    cfg = Config(
        litellm_model="ollama/qwen3.8:27b",
        llm_timeout_seconds=540.0,
        llm_max_tokens=8192,
        llm_ollama_think="low",
        llm_model_list=[
            {
                "model_name": "ollama/qwen3.8:27b",
                "litellm_params": {
                    "model": "ollama/qwen3.8:27b",
                    "api_base": "http://localhost:11434",
                },
            }
        ],
    )
    analyzer = GeminiAnalyzer(config=cfg)
    captured = {}

    def fake_dispatch(model, call_kwargs, **extra):
        captured["model"] = model
        captured["call_kwargs"] = dict(call_kwargs)
        resp = MagicMock()
        resp.model = "ollama/qwen3.8:27b"
        choice = MagicMock()
        choice.message.content = '{"status":"ok"}'
        resp.choices = [choice]
        resp.usage = MagicMock(prompt_tokens=10, completion_tokens=5, total_tokens=15)
        return resp

    with patch.object(analyzer, "_dispatch_litellm_completion", side_effect=fake_dispatch):
        text, used_model, _usage = analyzer._call_litellm_impl(
            "hello",
            generation_config={"max_tokens": 2048, "temperature": 0.6},
            stream=False,
        )

    assert text == '{"status":"ok"}'
    assert used_model == "ollama/qwen3.8:27b"
    assert captured["call_kwargs"]["timeout"] == 540.0
    # Market review's 2048 default is raised to configured LLM_MAX_TOKENS floor (8192)
    assert captured["call_kwargs"]["max_tokens"] == 8192
    assert captured["call_kwargs"]["extra_body"]["reasoning_effort"] == "low"


def test_agent_llm_adapter_propagates_timeout_max_tokens_and_ollama_think():
    cfg = Config(
        litellm_model="ollama/qwen3.8:27b",
        agent_litellm_model="ollama/qwen3.8:27b",
        llm_timeout_seconds=480.0,
        llm_max_tokens=6144,
        llm_ollama_think="none",
        llm_model_list=[
            {
                "model_name": "ollama/qwen3.8:27b",
                "litellm_params": {
                    "model": "ollama/qwen3.8:27b",
                    "api_base": "http://localhost:11434",
                },
            }
        ],
    )
    adapter = LLMToolAdapter(config=cfg)
    captured = {}

    def fake_call(call_kwargs, *, model, uses_router, **extra_kw):
        captured.update(call_kwargs)
        resp = MagicMock()
        resp.model = "ollama/qwen3.8:27b"
        choice = MagicMock()
        choice.message.content = "ok"
        choice.message.tool_calls = None
        choice.message.reasoning_content = None
        choice.message.provider_blocks = None
        choice.message.thinking_blocks = None
        resp.choices = [choice]
        resp.usage = None
        return resp

    with patch("src.agent.llm_adapter.call_litellm_with_param_recovery") as mock_call:
        mock_call.side_effect = lambda fn, *, model, call_kwargs, **_: fake_call(
            call_kwargs, model=model, uses_router=False
        )
        adapter._call_litellm_model(
            messages=[{"role": "user", "content": "hi"}],
            tools=[],
            model="ollama/qwen3.8:27b",
        )

    assert captured["timeout"] == 480.0
    assert captured["max_tokens"] == 6144
    assert captured["extra_body"]["reasoning_effort"] == "none"


# ---------------------------------------------------------------------------
# 2. Official Taiwan stock index & DEFAULT_MARKET=tw bare-code resolution
# ---------------------------------------------------------------------------


def test_tw_stock_index_contains_twse_tpex_and_etf_names():
    import json
    from pathlib import Path

    index_path = Path(__file__).resolve().parents[1] / "apps" / "dsa-web" / "public" / "stocks.index.json"
    rows = json.loads(index_path.read_text(encoding="utf-8"))
    assert len(rows) >= 2000
    assert {r[6] for r in rows} == {"TW"}

    assert get_index_stock_name("2330.TW") == "台積電"
    assert get_index_stock_name("0050.TW") == "元大台灣50"
    assert get_index_stock_name("6488.TWO") == "環球晶"
    assert get_index_stock_name("00407A.TW") == "主動凱基台灣"
    assert get_index_stock_name("00631L.TW") == "元大台灣50正2"
    assert get_index_stock_name("00679B.TWO") == "元大美債20年"
    assert get_index_stock_name("2881A.TW") == "富邦特"
    assert get_index_stock_name("600519.SH") is None
    assert resolve_tw_stock_code("2330") == "2330.TW"
    assert resolve_tw_stock_code("6488") == "6488.TWO"
    assert resolve_tw_stock_code("00878") == "00878.TW"
    assert resolve_tw_stock_code("00407A") == "00407A.TW"
    assert resolve_tw_stock_code("00407a") == "00407A.TW"
    assert resolve_tw_stock_code("00631L") == "00631L.TW"
    assert resolve_tw_stock_code("00679B") == "00679B.TWO"
    assert resolve_tw_stock_code("2881A") == "2881A.TW"
    assert resolve_tw_stock_code("2887Z1") == "2887Z1.TW"
    assert resolve_tw_stock_code("1260") == "1260.TWO"
    assert resolve_tw_stock_code("TW2330") == "2330.TW"
    assert resolve_tw_stock_code("TW00407A") == "00407A.TW"
    assert resolve_tw_stock_name("台積電") == "2330.TW"
    assert resolve_tw_stock_name("台积电") == "2330.TW"
    assert resolve_tw_stock_name("TSMC") == "2330.TW"
    assert resolve_tw_stock_name("環球晶") == "6488.TWO"

    from src.services.name_to_code_resolver import resolve_name_to_code

    with patch("src.services.name_to_code_resolver._is_tw_default_market", return_value=True):
        with patch("src.services.stock_code_utils._get_configured_default_market", return_value="tw"):
            assert resolve_name_to_code("台積電") == "2330.TW"
            assert resolve_name_to_code("贵州茅台") is None
            assert resolve_name_to_code("平安银行") is None


def test_default_market_tw_bare_code_resolution_preserves_other_markets():
    assert resolve_default_market_stock_code("2330", default_market="cn") is None
    assert resolve_default_market_stock_code("2330", default_market="tw") == "2330.TW"
    assert resolve_default_market_stock_code("6488", default_market="tw") == "6488.TWO"
    assert resolve_default_market_stock_code("0050", default_market="tw") == "0050.TW"
    assert resolve_default_market_stock_code("00878", default_market="tw") == "00878.TW"
    assert resolve_default_market_stock_code("TW2317", default_market="tw") == "2317.TW"
    assert resolve_default_market_stock_code("台積電", default_market="tw") == "2330.TW"
    # Unindexed bare 4-digit codes do not resolve when fallback is disabled; explicit A/HK symbols are not hijacked
    assert resolve_default_market_stock_code("7203", default_market="tw", allow_unlisted_four_digit_tw_fallback=False) is None
    assert resolve_default_market_stock_code("600519", default_market="tw") is None
    assert resolve_default_market_stock_code("600519.SH", default_market="tw") is None
    assert resolve_default_market_stock_code("HK00700", default_market="tw") is None

    with patch("src.services.stock_code_utils._get_configured_default_market", return_value="tw"):
        assert resolve_index_stock_code_for_analysis("2330") == "2330.TW"
        assert resolve_index_stock_code_for_analysis("6488") == "6488.TWO"
        assert resolve_index_stock_code_for_analysis("00878") == "00878.TW"
        assert resolve_index_stock_code_for_analysis("00407A") == "00407A.TW"
        assert resolve_index_stock_code_for_analysis("00679B") == "00679B.TWO"
        assert resolve_index_stock_code_for_analysis("2881A") == "2881A.TW"
        assert resolve_index_stock_code_for_analysis("1260") == "1260.TWO"

        from api.v1.endpoints.analysis import _resolve_analysis_input

        assert _resolve_analysis_input("00407A") == ("00407A.TW", None)
        assert _resolve_analysis_input("00679B") == ("00679B.TWO", None)
        assert _resolve_analysis_input("2881A") == ("2881A.TW", None)
        assert _resolve_analysis_input("1260") == ("1260.TWO", None)


# ---------------------------------------------------------------------------
# 3. Native zh-tw report language & Taiwan prompts
# ---------------------------------------------------------------------------


def test_zh_tw_report_language_parity_and_terminology():
    assert "zh-tw" in SUPPORTED_REPORT_LANGUAGES
    assert normalize_report_language("zh-TW") == "zh-tw"
    assert normalize_report_language("zh_Hant") == "zh-tw"
    assert normalize_report_language("tw") == "zh-tw"

    zh_labels = get_report_labels("zh")
    tw_labels = get_report_labels("zh-tw")
    assert set(tw_labels.keys()) == set(zh_labels.keys())
    assert tw_labels["dashboard_title"] == "決策儀表板"
    assert tw_labels["institutional_flow_heading"] == "三大法人動向"

    assert localize_operation_advice("buy", "zh-tw") == "買進"
    assert localize_operation_advice("reduce", "zh-tw") == "減碼"
    assert infer_decision_type_from_advice("建議買進") == "buy"
    assert infer_decision_type_from_advice("不建議買進") == "hold"
    assert infer_decision_type_from_advice("建議減碼") == "sell"
    assert get_sentiment_label(85, "zh-tw") == "極度樂觀"
    assert get_sentiment_label(15, "zh-tw") == "極度悲觀"
    assert localize_action_label("buy", "zh-tw") == "買進"
    assert "新聞" in (empty_news_disclosure({"news_result_count": None, "news_result_count_known": True, "news_evidence_present": False}, language="zh-tw") or "")

    guidelines = get_market_guidelines("2330.TW", "zh-tw")
    assert "臺灣證券交易所" in guidelines
    assert "新台幣" in guidelines

    analyzer = GeminiAnalyzer(config=Config(report_language="zh-tw"))
    sys_prompt = analyzer._get_analysis_system_prompt("zh-tw", "2330.TW")
    assert "臺灣標準繁體中文" in sys_prompt
    assert "嚴禁夾雜簡體字" in sys_prompt


# ---------------------------------------------------------------------------
# 4. TwMarketStatsFetcher & MarketAnalyzer Taiwan stats integration
# ---------------------------------------------------------------------------


def test_tw_market_stats_fetcher_parses_official_twse_payloads():
    fmtqik_payload = {
        "stat": "OK",
        "date": "20261130",
        "fields": ["日期", "成交股數", "成交金額", "成交筆數", "發行量加權股價指數", "漲跌點數"],
        "data": [["115/11/30", "12,258,192,143", "1,044,432,522,234", "3,809,206", "41,119.55", "1,811.47"]],
    }
    bfi82u_payload = {
        "stat": "OK",
        "date": "20261130",
        "fields": ["單位名稱", "買進金額", "賣出金額", "買賣差額"],
        "data": [
            ["自營商(自行買賣)", "10,000,000,000", "8,000,000,000", "2,000,000,000"],
            ["自營商(避險)", "5,000,000,000", "6,000,000,000", "-1,000,000,000"],
            ["投信", "20,000,000,000", "15,000,000,000", "5,000,000,000"],
            ["外資及陸資(不含外資自營商)", "500,000,000,000", "452,315,267,371", "47,684,732,629"],
            ["合計", "648,799,637,203", "595,114,904,574", "53,684,732,629"],
        ],
    }
    mi_index_payload = {
        "stat": "OK",
        "date": "20261130",
        "tables": [
            {
                "title": "漲跌證券數合計",
                "fields": ["類型", "整體市場", "股票"],
                "data": [
                    ["上漲(漲停)", "8,523(246)", "788(84)"],
                    ["下跌(跌停)", "1,413(140)", "235(1)"],
                    ["持平", "370", "59"],
                ],
            }
        ],
    }

    fetcher = TwMarketStatsFetcher(min_request_interval=0.0)
    with patch.object(
        fetcher,
        "_get_json",
        side_effect=[fmtqik_payload, bfi82u_payload, mi_index_payload],
    ):
        stats = fetcher.get_market_stats()

    assert stats is not None
    assert stats["date"] == "2026-11-30"
    assert stats["turnover_twd_100m"] == pytest.approx(10444.33, abs=0.01)
    assert stats["foreign_net_twd_100m"] == pytest.approx(476.85, abs=0.01)
    assert stats["trust_net_twd_100m"] == pytest.approx(50.0, abs=0.01)
    assert stats["dealer_net_twd_100m"] == pytest.approx(10.0, abs=0.01)
    assert stats["total_inst_net_twd_100m"] == pytest.approx(536.85, abs=0.01)
    assert stats["up_count"] == 788
    assert stats["limit_up_count"] == 84
    assert stats["down_count"] == 235
    assert stats["limit_down_count"] == 1
    assert stats["flat_count"] == 59

    # Render inside MarketAnalyzer (zh-tw) without changing has_market_stats contract
    with patch("src.market_analyzer.DataFetcherManager"):
        ma = MarketAnalyzer(region="tw", config=Config(report_language="zh-tw", default_market="tw"))
    overview = MarketOverview(
        date="2026-11-30",
        indices=[MarketIndex(code="TWII", name="台灣加權指數", current=41119.55, change=1811.47, change_pct=4.61)],
        tw_market_stats=stats,
    )
    prompt = ma._build_review_prompt(overview, [])
    assert "台股大盤復盤" in prompt
    assert "10,444.33 億元" in prompt
    assert "+536.85 億元" in prompt
    stats_block = ma._build_stats_block(overview)
    assert "集中市場成交金額" in stats_block
    assert "三大法人買賣超" in stats_block


def test_tw_market_stats_fetcher_fail_open():
    fetcher = TwMarketStatsFetcher(min_request_interval=0.0)
    with patch.object(fetcher, "_get_json", side_effect=RuntimeError("network down")):
        assert fetcher.get_market_stats() is None


# ---------------------------------------------------------------------------
# 5. Free Taiwan Google News RSS Search Provider
# ---------------------------------------------------------------------------


def test_tw_news_rss_provider_parses_feed_and_fails_open():
    sample_rss = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>台積電先進封裝產能滿載 - 經濟日報</title>
        <link>https://example.com/news/1</link>
        <pubDate>Mon, 30 Nov 2026 08:47:38 GMT</pubDate>
        <description>&lt;a href="https://example.com"&gt;台積電先進封裝產能滿載&lt;/a&gt;</description>
        <source url="https://money.udn.com">經濟日報</source>
      </item>
    </channel></rss>
    """
    provider = TwNewsRssSearchProvider(enabled=True)
    mock_resp = MagicMock(text=sample_rss)
    mock_resp.raise_for_status.return_value = None

    with patch("src.search_service.requests.get", return_value=mock_resp):
        res = provider.search("台積電 2330", max_results=5, days=3)

    assert res.success is True
    assert res.provider == "TwNewsRss"
    assert len(res.results) == 1
    assert res.results[0].title == "台積電先進封裝產能滿載"
    assert res.results[0].source == "經濟日報"
    assert res.results[0].snippet == "來源：經濟日報"
    assert res.results[0].published_date == "2026-11-30"

    # Fail-open on network failure
    with patch("src.search_service.requests.get", side_effect=RuntimeError("timeout")):
        fail_res = provider.search("台積電 2330", max_results=5, days=3)
    assert fail_res.success is False
    assert fail_res.results == []

    # Config auto-enable semantics
    assert Config(default_market="cn").has_tw_rss_news_enabled() is False
    assert Config(default_market="tw").has_tw_rss_news_enabled() is True
    assert Config(default_market="tw", tw_rss_news_enabled=False).has_tw_rss_news_enabled() is False
    svc = SearchService(tw_rss_news_enabled=True)
    assert svc.is_available is True

    # A-share verbose multi-keyword queries normalize to concise Taiwan RSS queries
    assert TwNewsRssSearchProvider._normalize_rss_query("台積電 2330.TW 最新 新闻 重大 事件") == "台積電 2330 新聞"
    assert (
        TwNewsRssSearchProvider._normalize_rss_query("台積電 2330.TW 公司公告 重要公告 上交所 深交所 cninfo")
        == "台積電 2330 (重大訊息 OR 公告)"
    )
    assert TwNewsRssSearchProvider._normalize_rss_query("台積電 研报 目标价 评级 深度分析") == "台積電 (目標價 OR 法人)"


def test_compact_prompt_pair_for_groq_fits_itpm_budget():
    from src.analyzer import _compact_prompt_pair_for_groq

    sys_prompt = "    Line 1\n\n    ---\n    Line 2\n" * 150
    news_items = "\n".join(
        f"  {i}. 聯發科法說會展望樂觀第{i}條重點新聞標題內容 [2026-12-01 · 今日]\n"
        f"     聯發科法說會展望樂觀第{i}條重點新聞標題內容 經濟日報...\n"
        f"     关联度: direct_company_news; score=45; 依据: 标题命中公司名 聯發科"
        for i in range(1, 35)
    )
    user_prompt = (
        "# 决策仪表盘分析请求\n\n---\n\n"
        "## 📈 技术面数据\nMA5: 1320.0\nMA10: 1305.0\n\n"
        f"## 📰 舆情情报\n```\n{news_items}\n```\n\n"
        "## ✅ 分析任务\n### 輸出語言要求（最高優先級）\n請全程使用繁體中文輸出 JSON。"
    )

    comp_sys, comp_user = _compact_prompt_pair_for_groq(sys_prompt, user_prompt, max_total_chars=6000)
    assert len(comp_sys) + len(comp_user) <= 6000
    assert "MA5: 1320.0" in comp_user
    assert "輸出語言要求" in comp_user
    assert "关联度:" not in comp_user
    assert "經濟日報..." not in comp_user
