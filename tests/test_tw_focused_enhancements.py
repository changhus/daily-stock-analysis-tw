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


def test_groq_pool_round_robin_cooldown_and_rate_limit_parser():
    import src.analyzer as analyzer_mod
    from src.agent.llm_adapter import get_thinking_extra_body

    assert get_thinking_extra_body("gpt-oss-120b") == {"reasoning_effort": "low"}
    assert get_thinking_extra_body("gpt-oss-20b") == {"reasoning_effort": "low"}

    assert analyzer_mod._parse_groq_rate_limit_wait_seconds(
        "RateLimitError: Rate limit reached for model `qwen/qwen3.8-27b` on TPM. Please try again in 14.32s."
    ) == 14.32
    assert analyzer_mod._parse_groq_rate_limit_wait_seconds(
        "429 Rate limit reached. Please try again in 1m5.5s."
    ) == 65.5
    assert analyzer_mod._parse_groq_rate_limit_wait_seconds(
        "Request too large for model `qwen/qwen3.8-27b` on ITPM: Limit 7000, Requested 8332"
    ) is None
    assert analyzer_mod._parse_groq_rate_limit_wait_seconds(
        "Rate limit reached on tokens per day (TPD): Limit 100000"
    ) is None
    assert analyzer_mod._parse_groq_rate_limit_wait_seconds(
        "Request too large for model `qwen/qwen3.8-27b` on output tokens per minute (OTPM): Limit 1000"
    ) == 15.0
    assert analyzer_mod._parse_groq_daily_limit_cooldown_seconds(
        "Rate limit reached on tokens per day (TPD): Limit 200000. Please try again in 5m5.5s."
    ) == 305.5

    models = [
        "groq/qwen/qwen3.8-27b",
        "groq/openai/gpt-oss-120b",
        "groq/openai/gpt-oss-20b",
        "ollama/qwen3.8:27b",
    ]
    with analyzer_mod._GROQ_POOL_LOCK:
        analyzer_mod._GROQ_MODEL_COOLDOWN_UNTIL.clear()
        analyzer_mod._GROQ_RR_COUNTER = 0

    first = analyzer_mod._order_models_with_groq_pool(models, now=100.0)
    second = analyzer_mod._order_models_with_groq_pool(models, now=100.0)
    third = analyzer_mod._order_models_with_groq_pool(models, now=100.0)
    assert [first[0], second[0], third[0]] == models[:3]
    assert first[-1] == second[-1] == third[-1] == "ollama/qwen3.8:27b"

    # Cooled-down Groq model moves behind ready Groq models, still ahead of Ollama
    analyzer_mod._record_groq_model_cooldown("groq/qwen/qwen3.8-27b", 20.0, now=100.0)
    ordered = analyzer_mod._order_models_with_groq_pool(models, now=105.0)
    assert ordered[-2:] == ["groq/qwen/qwen3.8-27b", "ollama/qwen3.8:27b"]
    assert analyzer_mod._get_min_groq_cooldown_remaining(models[:3], now=105.0) == 0.0

    analyzer_mod._record_groq_model_cooldown("groq/openai/gpt-oss-120b", 10.0, now=100.0)
    analyzer_mod._record_groq_model_cooldown("groq/openai/gpt-oss-20b", 15.0, now=100.0)
    assert analyzer_mod._get_min_groq_cooldown_remaining(models[:3], now=105.0) == 6.0

    with analyzer_mod._GROQ_POOL_LOCK:
        analyzer_mod._GROQ_MODEL_COOLDOWN_UNTIL.clear()


# ---------------------------------------------------------------------------
# 6. TWSE/TPEx/Yahoo Batch Fetcher & Strata Primary + Groq Hybrid Scheduler
# ---------------------------------------------------------------------------


def test_tw_exchange_batch_fetcher_mis_valuation_mops_and_yahoo_rss():
    import data_provider.tw_exchange_batch_fetcher as tw_batch

    links = tw_batch.build_tw_external_links("6488.TWO")
    assert links["yahoo_url"] == "https://tw.stock.yahoo.com/quote/6488.TWO"
    assert links["twse_url"] == "https://mis.twse.com.tw/stock/fibest.jsp?stock=6488"
    assert "mops.twse.com.tw" in links["mops_url"]

    assert tw_batch._parse_roc_date("1151202") == "2026-12-02"
    assert tw_batch._parse_roc_date("20261202") == "2026-12-02"

    captured_params = {}

    def _fake_get_json(url, *, params=None, timeout=10.0):
        if "getStockInfo.jsp" in url:
            captured_params["ex_ch"] = (params or {}).get("ex_ch", "")
            return {
                "msgArray": [
                    {
                        "c": "2330",
                        "ex": "tse",
                        "n": "台積電",
                        "z": "2310.00",
                        "y": "2280.00",
                        "o": "2290.00",
                        "h": "2320.00",
                        "l": "2285.00",
                        "v": "32500",
                        "t": "13:30:00",
                        "d": "20261202",
                    },
                    {
                        "c": "6488",
                        "ex": "otc",
                        "n": "環球晶",
                        "z": "565.00",
                        "y": "618.00",
                        "o": "600.00",
                        "h": "605.00",
                        "l": "560.00",
                        "v": "8120",
                        "t": "13:30:00",
                        "d": "20261202",
                    },
                ]
            }
        if "BWIBBU_ALL" in url:
            return [{"Code": "2330", "PEratio": "23.21", "PBratio": "9.10", "DividendYield": "1.25", "Date": "1151202"}]
        if "tpex_mainboard_peratio_analysis" in url:
            return [{"SecuritiesCompanyCode": "6488", "PriceEarningRatio": "28.5", "PriceBookRatio": "3.2", "YieldRatio": "2.1", "Date": "1151202"}]
        if "t187ap04_L" in url:
            return [{"公司代號": "2330", "主旨 ": "公告本公司董事會決議現金股利", "發言日期": "1151202", "說明": "配發每股4.5元"}]
        if "mopsfin_t187ap04_O" in url:
            return [{"SecuritiesCompanyCode": "6488", "主旨": "公告本公司月營收", "發言日期": "1151202", "說明": "年增12%"}]
        return []

    rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>台積電先進製程產能滿載</title>
        <link>https://tw.stock.yahoo.com/news/tsmc-123</link>
        <description>台積電 2 奈米需求強勁</description>
        <pubDate>Wed, 02 Dec 2026 01:30:00 GMT</pubDate>
      </item>
    </channel></rss>"""

    class _FakeResp:
        text = rss_xml

        def raise_for_status(self):
            return None

    with patch.object(tw_batch, "_http_get_json", side_effect=_fake_get_json):
        quotes = tw_batch.fetch_tw_mis_realtime_batch(["2330.TW", "6488.TWO"], force_refresh=True)
        # Verify TWSE MIS always uses `.tw` suffix even for TPEx (`otc_6488.tw`)
        assert "tse_2330.tw" in captured_params["ex_ch"]
        assert "otc_6488.tw" in captured_params["ex_ch"]
        assert quotes["2330.TW"]["price"] == 2310.0
        assert quotes["2330.TW"]["change_pct"] == 1.32
        assert quotes["6488.TWO"]["price"] == 565.0
        assert quotes["6488.TWO"]["volume_lots"] == 8120

        val = tw_batch.get_tw_valuation_table(force_refresh=True)
        assert val["2330"]["pe_ratio"] == 23.21
        assert val["6488"]["dividend_yield"] == 2.1

        mops = tw_batch.get_tw_mops_announcements_table(force_refresh=True)
        assert mops["2330"][0]["title"] == "公告本公司董事會決議現金股利"
        assert mops["2330"][0]["published_date"] == "2026-12-02"
        assert mops["6488"][0]["source"] == "TPEx 重大訊息"

    with patch("data_provider.tw_exchange_batch_fetcher.requests.get", return_value=_FakeResp()):
        rss_items = tw_batch.fetch_yahoo_tw_rss_news("2330.TW", max_results=3)
        assert len(rss_items) == 1
        assert rss_items[0]["source"] == "Yahoo奇摩股市"
        assert rss_items[0]["published_date"] == "2026-12-02"


def test_strata_primary_concurrency_gate_unreachable_bypass_and_groq_overflow(monkeypatch):
    import src.analyzer as analyzer_mod

    monkeypatch.setenv("LLM_STRATA_BASE_URL", "http://127.0.0.1:8080/v1")
    monkeypatch.setenv("LLM_STRATA_MAX_CONCURRENCY", "1")
    monkeypatch.setenv("LLM_STRATA_GROQ_OVERFLOW_ENABLED", "true")

    cfg = Config(
        litellm_model="openai/qwen3.8-flash-Q3",
        litellm_fallback_models=["groq/qwen/qwen3.8-27b", "ollama/qwen3.8:27b"],
        llm_model_list=[
            {
                "model_name": "openai/qwen3.8-flash-Q3",
                "litellm_params": {
                    "model": "openai/qwen3.8-flash-Q3",
                    "api_base": "http://127.0.0.1:8080/v1",
                },
                "model_info": {"dsa_channel_protocol": "openai"},
            },
            {
                "model_name": "groq/qwen/qwen3.8-27b",
                "litellm_params": {
                    "model": "groq/qwen/qwen3.8-27b",
                    "api_key": "test-key",
                },
                "model_info": {"dsa_channel_protocol": "groq"},
            },
            {
                "model_name": "ollama/qwen3.8:27b",
                "litellm_params": {
                    "model": "ollama/qwen3.8:27b",
                    "api_base": "http://localhost:11434",
                },
                "model_info": {"dsa_channel_protocol": "ollama"},
            },
        ],
    )

    assert analyzer_mod._is_local_strata_route("openai/qwen3.8-flash-Q3", cfg) is True
    assert analyzer_mod._is_local_strata_route("groq/qwen/qwen3.8-27b", cfg) is False
    assert analyzer_mod._is_local_strata_route("ollama/qwen3.8:27b", cfg) is False

    # Reset state cleanly
    with analyzer_mod._STRATA_COND:
        analyzer_mod._STRATA_INFLIGHT = 0
        analyzer_mod._STRATA_UNREACHABLE_UNTIL = 0.0

    # Slot concurrency limit = 1
    assert analyzer_mod._try_acquire_strata_slot(now=100.0) is True
    assert analyzer_mod._try_acquire_strata_slot(now=100.0) is False
    analyzer_mod._release_strata_slot()
    assert analyzer_mod._try_acquire_strata_slot(now=100.0) is True
    analyzer_mod._release_strata_slot()

    # Unreachable bypass cooldown
    assert analyzer_mod._is_strata_connection_error(ConnectionRefusedError("WinError 10061"), "Connection refused") is True
    analyzer_mod._mark_strata_unreachable(30.0, now=200.0)
    assert analyzer_mod._is_strata_reachable(now=210.0) is False
    assert analyzer_mod._try_acquire_strata_slot(now=210.0) is False
    assert analyzer_mod._is_strata_reachable(now=231.0) is True
    analyzer_mod._mark_strata_reachable()

    # End-to-end _call_litellm_impl: when Strata slot is busy, overflow immediately to Groq in parallel!
    analyzer = GeminiAnalyzer(config=cfg)
    dispatched: list[str] = []

    class _FakeChoice:
        class message:
            content = '{"ok": true}'

    class _FakeResp:
        choices = [_FakeChoice()]
        model = "groq/qwen/qwen3.8-27b"
        usage = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}

    def _fake_dispatch(model, kwargs, **rest):
        dispatched.append(model)
        return _FakeResp()

    with analyzer_mod._GROQ_POOL_LOCK:
        analyzer_mod._GROQ_MODEL_COOLDOWN_UNTIL.clear()

    # Hold the 1 Strata slot artificially -> caller must overflow to Groq immediately
    assert analyzer_mod._try_acquire_strata_slot() is True
    try:
        with patch.object(analyzer, "_dispatch_litellm_completion", side_effect=_fake_dispatch):
            text, model_used, _ = analyzer._call_litellm_impl("test prompt", {}, stream=False)
        assert text == '{"ok": true}'
        assert dispatched == ["groq/qwen/qwen3.8-27b"]
    finally:
        analyzer_mod._release_strata_slot()

    # When Strata is free and raises ConnectionRefusedError -> marks Strata unreachable and falls back to Groq!
    dispatched.clear()

    def _fake_strata_down_then_groq(model, kwargs, **rest):
        dispatched.append(model)
        if model == "openai/qwen3.8-flash-Q3":
            raise ConnectionRefusedError("[WinError 10061] Connection refused")
        return _FakeResp()

    with patch.object(analyzer, "_dispatch_litellm_completion", side_effect=_fake_strata_down_then_groq):
        text, _, _ = analyzer._call_litellm_impl("test prompt", {}, stream=False)
    assert text == '{"ok": true}'
    assert dispatched == ["openai/qwen3.8-flash-Q3", "groq/qwen/qwen3.8-27b"]
    assert analyzer_mod._is_strata_reachable() is False

    # Next call skips Strata completely while in unreachable cooldown!
    dispatched.clear()
    with patch.object(analyzer, "_dispatch_litellm_completion", side_effect=_fake_strata_down_then_groq):
        text, _, _ = analyzer._call_litellm_impl("test prompt", {}, stream=False)
    assert text == '{"ok": true}'
    assert dispatched == ["groq/qwen/qwen3.8-27b"]

    # Clean up global state
    analyzer_mod._mark_strata_reachable()
    with analyzer_mod._STRATA_COND:
        analyzer_mod._STRATA_INFLIGHT = 0


def test_smart_import_messy_taiwan_text_slang_english_and_ai_grounding():
    from src.services.smart_import_service import smart_extract_tw_stocks

    messy = (
        "2026/12/02 LINE群強勢股：護國神山買在2310元、發哥、海公公、"
        "6488環球晶、00407A主動凱基、00631L正2、還有宜鼎跟群聯5289漲5.2%成交1200張，"
        "以及Phison跟Wistron"
    )
    res = smart_extract_tw_stocks(text=messy, use_ai=False, watchlist_codes=["2330.TW"])
    codes = {item["stock_code"] for item in res["items"]}

    assert "2330.TW" in codes   # 護國神山
    assert "2454.TW" in codes   # 發哥
    assert "2317.TW" in codes   # 海公公
    assert "6488.TWO" in codes  # 6488 + 環球晶
    assert "00407A.TW" in codes
    assert "00631L.TW" in codes
    assert "5289.TWO" in codes  # 宜鼎
    assert "8299.TWO" in codes  # 群聯 / Phison
    assert "3231.TW" in codes   # Wistron glued to Chinese '跟Wistron'
    # Noise numbers (year 2026, price 2310元, 1200張) must NOT be misclassified
    assert "2026.TW" not in codes
    assert "1200.TW" not in codes
    assert res["existing_count"] == 1
    assert res["new_count"] == len(codes) - 1

    # AI semantic boost must strictly ground-truth against official 2,797-security index (reject hallucinated 99999)
    fake_llm_reply = '[{"code": "3017", "name": "奇鋐", "source_text": "散熱雙雄"}, {"code": "99999", "name": "不存在公司", "source_text": "幻覺"}]'
    with patch("src.analyzer.GeminiAnalyzer.generate_text", return_value=fake_llm_reply):
        res_ai = smart_extract_tw_stocks(text="散熱雙雄看多", use_ai=True, watchlist_codes=[])
    ai_codes = {item["stock_code"] for item in res_ai["items"]}
    assert ai_codes == {"3017.TW"}
    assert res_ai["ai_used"] is True


# ---------------------------------------------------------------------------
# 7. Dual-Engine Cross-Comparison (tw_stock_radar x DSA) & T+N Accuracy Showdown
# ---------------------------------------------------------------------------


def _make_memory_db():
    """Create an isolated in-memory SQLite DatabaseManager-compatible harness."""
    from contextlib import contextmanager
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from src.storage import Base

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine)

    class _MemoryDb:
        def __init__(self):
            self._engine = engine

        @contextmanager
        def session_scope(self):
            session = session_factory()
            try:
                yield session
                session.commit()
            except Exception:
                session.rollback()
                raise
            finally:
                session.close()

    return _MemoryDb()


def test_dual_engine_normalization_and_scoring_rules():
    from src.services.radar_compare_service import (
        compute_dual_engine_metrics,
        normalize_radar_import_csv,
        normalize_radar_import_json,
    )

    # 1. Native radar_dsa_bridge.v1 JSON
    v1_raw = {
        "schema_version": "radar_dsa_bridge.v1",
        "trade_date": "2026-12-01",
        "universe_scanned": 1953,
        "passed_liquidity": 420,
        "disposal_codes": ["3450"],
        "notice_codes": ["2330"],
        "picks": [
            {"rank": 1, "code": "2330", "name": "台積電", "score": 82.5, "close": 1080.0, "industry": "半導體業"},
            {"rank": 2, "code": "3450", "name": "聯鈞", "score": 78.0, "close": 210.0, "industry": "通信網路業"},
        ],
    }
    norm_v1 = normalize_radar_import_json(v1_raw)
    assert norm_v1["trade_date"] == "2026-12-01"
    assert len(norm_v1["picks"]) == 2
    assert norm_v1["picks"][0]["stock_code"] == "2330.TW"
    assert norm_v1["picks"][0]["is_notice"] is True
    assert norm_v1["picks"][0]["is_disposal"] is False
    assert norm_v1["picks"][1]["is_disposal"] is True

    # 2. Legacy tw_stock_radar audit_*.json
    audit_raw = {
        "generated_at": "2026-11-29T18:00:00+08:00",
        "screener": {
            "generated_at": "2026-11-29T18:00:00+08:00",
            "universe_scanned": 1953,
            "passed_liquidity": 427,
            "add_picks": [{"code": "6488", "market": "TWO", "name": "環球晶", "score": 74.0, "close": 520.0}],
            "hold_picks": [{"code": "2454", "market": "TW", "name": "聯發科", "score": 68.0, "close": 1300.0}],
            "disposal_list": [{"code": "9999", "market": "TW", "is_active": True}],
        },
    }
    norm_audit = normalize_radar_import_json(audit_raw)
    # STK-04 DSA-08/X-18: trade_date is never fabricated from generated_at;
    # a legacy audit payload without an explicit trade_date stays unknown
    # (None) and is excluded from T+N evaluation instead of silently
    # adopting the generation/import day.
    assert norm_audit["trade_date"] is None
    assert [p["stock_code"] for p in norm_audit["picks"]] == ["6488.TWO", "2454.TW"]
    assert "9999.TW" in norm_audit["disposal_codes"]

    # 3. UTF-8 BOM Traditional Chinese CSV
    csv_text = (
        "\ufeff排名,股票代號,名稱,官方產業,初篩分級,雷達分數,收盤,初篩理由\n"
        "1,2330.TW,台積電,半導體業,進場名單,81.2,1080,外資連買；月營收成長\n"
    )
    norm_csv = normalize_radar_import_csv(csv_text)
    assert norm_csv["picks"][0]["stock_code"] == "2330.TW"
    assert norm_csv["picks"][0]["reasons"] == ["外資連買", "月營收成長"]

    # 4. Deterministic scoring rules (synergy bonus, weight slider, overheat penalty, disposal veto, zero fabrication)
    score_s, tier_s, _ = compute_dual_engine_metrics(
        radar_score=80.0, dsa_score=70, dsa_action="buy", bias_ma5=2.1, is_disposal=False, radar_weight=0.5
    )
    assert tier_s == "s_consensus"
    assert score_s == 80.0  # 0.5*80 + 0.5*70 + 5.0 synergy = 80.0

    score_w70, _, _ = compute_dual_engine_metrics(
        radar_score=80.0, dsa_score=60, dsa_action="buy", bias_ma5=1.0, is_disposal=False, radar_weight=0.7
    )
    assert score_w70 == 79.0  # 0.7*80 + 0.3*60 + 5.0 = 79.0

    score_hot, tier_hot, _ = compute_dual_engine_metrics(
        radar_score=80.0, dsa_score=70, dsa_action="buy", bias_ma5=7.5, is_disposal=False, radar_weight=0.5
    )
    assert tier_hot == "radar_strong_overheated"
    assert score_hot == 69.0  # 75.0 - 6.0 overheat penalty, no synergy

    score_disp, tier_disp, _ = compute_dual_engine_metrics(
        radar_score=95.0, dsa_score=90, dsa_action="buy", bias_ma5=1.0, is_disposal=True, radar_weight=0.5
    )
    assert tier_disp == "veto_disposal"
    assert score_disp <= 35.0

    score_pend, tier_pend, _ = compute_dual_engine_metrics(
        radar_score=78.0, dsa_score=None, dsa_action=None, bias_ma5=None, is_disposal=False, radar_weight=0.5
    )
    assert tier_pend == "pending_dsa"
    assert score_pend is None  # Zero fabrication when DSA score is absent


def test_dual_engine_comparison_three_way_accuracy_and_api_routes():
    from datetime import date, datetime, timedelta
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from api.v1.endpoints.stocks import router as stocks_router
    from api.deps import get_system_config_service
    from src.storage import AnalysisHistory, StockDaily
    import src.services.radar_compare_service as rcs

    mem_db = _make_memory_db()
    snap_date = date(2026, 11, 20)

    # Seed DSA AnalysisHistory + 6 real trading days after snap_date (enough for T+5, NOT for T+10/T+20!)
    with mem_db.session_scope() as session:
        session.add_all([
            AnalysisHistory(
                query_id="q1", code="2330.TW", name="台積電", sentiment_score=76,
                operation_advice="買進", analysis_summary="基本面強勁", created_at=datetime(2026, 11, 20, 18, 0),
            ),
            AnalysisHistory(
                query_id="q2", code="2317.TW", name="鴻海", sentiment_score=45,
                operation_advice="觀望", analysis_summary="短線偏弱", created_at=datetime(2026, 11, 20, 18, 0),
            ),
            AnalysisHistory(
                query_id="q3", code="2454.TW", name="聯發科", sentiment_score=80,
                operation_advice="買進", analysis_summary="自選強勢", created_at=datetime(2026, 11, 20, 18, 0),
            ),
        ])
        # Entry day + 6 trading days: 2330 (+10% at T+5), 2317 (-10% at T+5)
        for offset in range(0, 7):
            d = snap_date + timedelta(days=offset)
            session.add(StockDaily(code="2330.TW", date=d, close=100.0 + offset * 2.0, ma5=100.0))
            session.add(StockDaily(code="2317.TW", date=d, close=100.0 - offset * 2.0, ma5=100.0))

    bridge_payload = {
        "schema_version": "radar_dsa_bridge.v1",
        "trade_date": "2026-11-20",
        "universe_scanned": 1900,
        "passed_liquidity": 400,
        "disposal_codes": ["3450.TW"],
        "picks": [
            {"rank": 1, "stock_code": "2330.TW", "name": "台積電", "score": 84.0, "close": 100.0, "industry": "半導體業"},
            {"rank": 2, "stock_code": "2317.TW", "name": "鴻海", "score": 79.0, "close": 100.0, "industry": "其他電子業"},
            {"rank": 3, "stock_code": "3450.TW", "name": "聯鈞", "score": 88.0, "close": 200.0, "industry": "通信網路業"},
            {"rank": 4, "stock_code": "6488.TWO", "name": "環球晶", "score": 73.0, "close": 500.0, "industry": "半導體業"},
        ],
    }

    class _FakeCfgSvc:
        def get_watchlist_snapshot(self):
            return ["2330.TW", "2454.TW"], "v1"

    app = FastAPI()
    app.include_router(stocks_router, prefix="/api/v1/stocks")
    app.dependency_overrides[get_system_config_service] = lambda: _FakeCfgSvc()
    client = TestClient(app)

    with (
        patch("src.services.radar_compare_service.get_db", return_value=mem_db),
        patch("src.services.watchlist_board_service.get_db", return_value=mem_db),
        patch("src.services.radar_compare_service.fetch_tw_mis_realtime_batch", return_value={}),
        patch(
            "src.services.radar_compare_service.get_tw_institutional_streaks",
            return_value={
                "2330.TW": {"total_streak": 4, "streak_label": "連4", "foreign_5d_lots": 5000, "trust_5d_lots": 800},
                "2317.TW": {"total_streak": -3, "streak_label": "跑3", "foreign_5d_lots": -2000, "trust_5d_lots": -300},
            },
        ),
        patch("src.services.radar_compare_service.find_latest_local_radar_file", return_value=None),
    ):
        # Empty state before any import
        empty_res = client.get("/api/v1/stocks/radar-compare")
        assert empty_res.status_code == 200
        assert empty_res.json()["has_snapshot"] is False

        # Import v1 JSON via API
        imp_res = client.post("/api/v1/stocks/radar-compare/import", json=bridge_payload)
        assert imp_res.status_code == 200
        imp_body = imp_res.json()
        assert imp_body["pick_count"] == 4
        assert imp_body["disposal_count"] == 1

        # Re-importing same trade_date + scope + source upserts cleanly (still 1 snapshot)
        imp_res2 = client.post("/api/v1/stocks/radar-compare/import", json=bridge_payload)
        assert imp_res2.status_code == 200
        assert imp_res2.json()["snapshot_id"] == imp_body["snapshot_id"]

        # Compare endpoint verifies top35 excludes disposal & pending, surfaces DSA-only 2454.TW
        cmp_res = client.get("/api/v1/stocks/radar-compare?radar_weight=0.5")
        assert cmp_res.status_code == 200
        cmp_body = cmp_res.json()
        assert cmp_body["has_snapshot"] is True
        top35_codes = [item["stock_code"] for item in cmp_body["top35"]]
        assert "2330.TW" in top35_codes
        assert "2317.TW" in top35_codes
        assert "3450.TW" not in top35_codes  # Hard regulatory disposal veto
        assert "6488.TWO" not in top35_codes  # Pending DSA (not fabricated)
        assert cmp_body["pending_radar_top35_codes"] == ["3450.TW", "6488.TWO"]
        tiers_by_code = {item["stock_code"]: item["consensus_tier"] for item in cmp_body["all_items"]}
        assert tiers_by_code["2330.TW"] == "s_consensus"
        assert tiers_by_code["3450.TW"] == "veto_disposal"
        assert tiers_by_code["6488.TWO"] == "pending_dsa"
        assert tiers_by_code["2454.TW"] == "dsa_strong_only"

        # Three-way accuracy showdown: T+5 evaluated strictly from real StockDaily bars; T+10/T+20 stay pending!
        acc_res = client.get("/api/v1/stocks/radar-compare/accuracy?radar_weight=0.5")
        assert acc_res.status_code == 200
        acc_body = acc_res.json()
        assert acc_body["snapshots_total"] == 1
        cons_t5 = acc_body["engines"]["consensus_top35"]["by_horizon"]["5"]
        assert cons_t5["evaluated_count"] == 2
        assert cons_t5["win_rate_pct"] == 50.0
        assert cons_t5["avg_return_pct"] == 0.0
        assert cons_t5["best_return_pct"] == 10.0
        assert cons_t5["worst_return_pct"] == -10.0
        # T+10 & T+20 have only 6 bars -> MUST remain pending with None metrics (zero fabrication)
        cons_t10 = acc_body["engines"]["consensus_top35"]["by_horizon"]["10"]
        assert cons_t10["evaluated_count"] == 0
        assert cons_t10["pending_count"] == 2
        assert cons_t10["win_rate_pct"] is None
        assert cons_t10["avg_return_pct"] is None

        # Top 100 accuracy toggle returns top_n=100 and dynamic Top 100 labels
        acc_100 = client.get("/api/v1/stocks/radar-compare/accuracy?radar_weight=0.5&top_n=100")
        assert acc_100.status_code == 200
        acc_100_body = acc_100.json()
        assert acc_100_body["top_n"] == 100
        assert acc_100_body["engines"]["consensus_top35"]["label"] == "雙引擎比對超精選 Top 100"

        # Verify institutional streak labels propagate into compare response
        by_code = {item["stock_code"]: item for item in cmp_body["all_items"]}
        assert by_code["2330.TW"]["inst_streak_label"] == "連4"
        assert by_code["2317.TW"]["inst_streak_label"] == "跑3"
        assert cmp_body["summary"]["top100_count"] == 2


def test_inst_streaks_price_streaks_risk_reward_and_orange_breakthrough():
    from datetime import date, timedelta
    import data_provider.tw_exchange_batch_fetcher as tw_batch
    from src.services.radar_compare_service import (
        compute_price_up_streak,
        compute_risk_reward_and_distance,
        evaluate_orange_breakthrough,
    )
    from src.storage import StockDaily

    # 1. Exact Taiwan streak labels: 連2..連6, 連6+, 跑2..跑6, 跑6+
    assert tw_batch.format_inst_streak_label(None) is None
    assert tw_batch.format_inst_streak_label(0) is None
    assert tw_batch.format_inst_streak_label(1) is None
    assert tw_batch.format_inst_streak_label(-1) is None
    assert [tw_batch.format_inst_streak_label(n) for n in (2, 3, 4, 5, 6, 7)] == [
        "連2", "連3", "連4", "連5", "連6", "連6+"
    ]
    assert [tw_batch.format_inst_streak_label(n) for n in (-2, -3, -4, -5, -6, -8)] == [
        "跑2", "跑3", "跑4", "跑5", "跑6", "跑6+"
    ]

    # 2. Pure TWSE T86 & TPEx 24-col RWD parsers
    t86 = tw_batch._parse_twse_t86_day({
        "stat": "OK",
        "fields": ["證券代號", "外陸資買賣超股數(不含外資自營商)", "投信買賣超股數", "自營商買賣超股數", "三大法人買賣超股數"],
        "data": [["2330", "1,500,000", "300,000", "-100,000", "1,700,000"]],
    })
    assert t86["2330"] == [1500, 300, -100, 1700]

    tpex_fields = ["代號", "名稱"] + ["買進股數", "賣出股數", "買賣超股數"] * 7 + ["三大法人買賣超股數合計"]
    tpex_row = ["6488", "環球晶"] + ["0"] * 22
    tpex_row[10] = "500,000"   # foreign total
    tpex_row[13] = "200,000"   # trust
    tpex_row[22] = "-100,000"  # dealer total
    tpex_row[23] = "600,000"   # grand total (500+200-100 = 600)
    tpex = tw_batch._parse_tpex_rwd_day({"tables": [{"fields": tpex_fields, "data": [tpex_row]}]})
    assert tpex["6488"] == [500, 200, -100, 600]

    # 3. Price consecutive up days
    base_d = date(2026, 11, 25)
    bars = [
        StockDaily(code="2330.TW", date=base_d, close=100.0, pct_chg=-0.5),
        StockDaily(code="2330.TW", date=base_d + timedelta(days=1), close=102.0, pct_chg=2.0),
        StockDaily(code="2330.TW", date=base_d + timedelta(days=2), close=105.0, pct_chg=2.94),
    ]
    assert compute_price_up_streak(bars) == 2
    # Live next day gain makes it 3 consecutive up days!
    assert compute_price_up_streak(bars, live_change_pct=1.5, live_date=(base_d + timedelta(days=3)).isoformat()) == 3
    # Live down day breaks the streak back to 0
    assert compute_price_up_streak(bars, live_change_pct=-0.8, live_date=(base_d + timedelta(days=3)).isoformat()) == 0

    # 4. Risk/Reward ratio & distance to ideal buy
    rr, dist = compute_risk_reward_and_distance(price=100.0, ideal_buy=98.0, stop_loss=95.0, take_profit=112.0)
    assert rr == 2.4
    assert dist == 2.04
    rr_missing, _ = compute_risk_reward_and_distance(price=100.0, ideal_buy=98.0, stop_loss=95.0, take_profit=None)
    assert rr_missing is None

    # 5. Orange Breakthrough 5-criteria highlight
    full_hit = evaluate_orange_breakthrough(
        price_up_streak=3, radar_score=82.0, is_disposal=False,
        risk_reward_ratio=1.8, rev_yoy=35.2, rev_cum_yoy=24.0,
    )
    assert full_hit["orange_highlight"] is True
    assert full_hit["orange_score"] == 5

    near_hit = evaluate_orange_breakthrough(
        price_up_streak=3, radar_score=82.0, is_disposal=False,
        risk_reward_ratio=1.8, rev_yoy=35.2, rev_cum_yoy=15.0,
    )
    assert near_hit["orange_highlight"] is False
    assert near_hit["orange_score"] == 4
    assert near_hit["orange_checks"]["rev_cum_yoy_twenty"] is False

    disposal_veto = evaluate_orange_breakthrough(
        price_up_streak=4, radar_score=90.0, is_disposal=True,
        risk_reward_ratio=2.5, rev_yoy=50.0, rev_cum_yoy=40.0,
    )
    assert disposal_veto["orange_highlight"] is False
    assert disposal_veto["orange_checks"]["healthy_quality"] is False


# ---------------------------------------------------------------------------
# 8. Watchlist Multi-Category Groups, Taiwan Portfolio Defaults & TW Screener
# ---------------------------------------------------------------------------


def test_watchlist_groups_crud_and_api_routes():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from api.v1.endpoints.stocks import router as stocks_router

    mem_db = _make_memory_db()
    app = FastAPI()
    app.include_router(stocks_router, prefix="/api/v1/stocks")
    client = TestClient(app)

    with patch("src.services.watchlist_groups_service.get_db", return_value=mem_db):
        # 1. Auto-seeds 4 default Taiwan categories
        res = client.get("/api/v1/stocks/watchlist/groups")
        assert res.status_code == 200
        body = res.json()
        names = [g["name"] for g in body["groups"]]
        assert names == ["核心持股", "短線波段", "存股高息", "觀察雷達"]

        # 2. Create custom category
        c_res = client.post("/api/v1/stocks/watchlist/groups", json={"name": "AI半導體", "color": "orange"})
        assert c_res.status_code == 200
        created_id = c_res.json()["created_id"]
        assert any(g["name"] == "AI半導體" for g in c_res.json()["groups"])

        # 3. Assign bare Taiwan code '2330' -> canonicalized '2330.TW'
        a_res = client.post(
            "/api/v1/stocks/watchlist/groups/assign",
            json={"stock_code": "2330", "toggle_group_id": created_id},
        )
        assert a_res.status_code == 200
        assert created_id in a_res.json()["stock_group_map"]["2330.TW"]

        # 4. Toggle again removes membership cleanly
        a_res2 = client.post(
            "/api/v1/stocks/watchlist/groups/assign",
            json={"stock_code": "2330.TW", "toggle_group_id": created_id},
        )
        assert a_res2.status_code == 200
        assert "2330.TW" not in a_res2.json()["stock_group_map"]

        # 5. Delete custom group
        d_res = client.delete(f"/api/v1/stocks/watchlist/groups/{created_id}")
        assert d_res.status_code == 200
        assert all(g["id"] != created_id for g in d_res.json()["groups"])


def test_taiwan_portfolio_defaults_and_tw_screening_engine():
    from api.v1.schemas.portfolio import PortfolioAccountCreateRequest
    from api.v1.endpoints.screening import ScreeningScreenRequest
    from src.services.portfolio_import_service import PortfolioImportService
    from src.services.portfolio_service import PortfolioService
    from src.services.tw_screening_engine import localize_strategy_for_tw, run_tw_stock_screen

    # 1. Portfolio Taiwan defaults
    req = PortfolioAccountCreateRequest(name="台股主帳戶")
    assert req.market == "tw"
    assert req.base_currency == "TWD"
    assert PortfolioService._default_currency_for_market("tw") == "TWD"
    assert PortfolioService._normalize_symbol_for_storage("2330", market="tw") == "2330.TW"
    assert PortfolioService._normalize_symbol_for_storage("6488", market="tw") == "6488.TWO"

    import_svc = PortfolioImportService(portfolio_service=MagicMock(), repo=MagicMock())
    brokers = import_svc.list_supported_brokers()
    broker_codes = [b["broker"] for b in brokers]
    assert broker_codes[:3] == ["yuanta", "fubon", "cathay"]

    tw_csv = (
        "成交日期,股票代號,買賣別,成交股數,成交單價,手續費,交易稅,委託書號\n"
        "2026-12-01,2330,現股買進,1000,1080,1539,0,YU001\n"
        "2026-12-02,2330,現股賣出,1000,1100,1567,3300,YU002\n"
    ).encode("utf-8-sig")
    parsed_tw = import_svc.parse_trade_csv(broker="yuanta", content=tw_csv)
    assert parsed_tw["record_count"] == 2
    assert parsed_tw["records"][0]["side"] == "buy"
    assert parsed_tw["records"][1]["side"] == "sell"
    assert parsed_tw["records"][1]["tax"] == 3300.0

    # 2. Screening Taiwan defaults & Traditional Chinese localization
    s_req = ScreeningScreenRequest()
    assert s_req.market == "tw"

    loc = localize_strategy_for_tw({
        "id": "dual_low",
        "name": "双低选股",
        "market_scope": ["cn"],
        "style": {"ui_badge": "价值"},
    })
    assert loc["name"] == "雙低選股"
    assert loc["market_scope"][0] == "tw"
    assert loc["style"]["ui_badge"] == "價值"

    # 3. Native Taiwan screening engine ranking
    fake_snap = {
        "2501.TW": {"code": "2501.TW", "name": "國建", "price": 21.25, "change_pct": 1.2, "high": 21.5, "low": 21.0, "amount": 180_000_000.0},
        "2330.TW": {"code": "2330.TW", "name": "台積電", "price": 1080.0, "change_pct": 1.5, "high": 1090.0, "low": 1070.0, "amount": 35_000_000_000.0},
        "0050.TW": {"code": "0050.TW", "name": "元大台灣50", "price": 97.3, "change_pct": 0.5, "high": 98.0, "low": 97.0, "amount": 5_000_000_000.0},
    }
    fake_val = {
        "2501": {"pe_ratio": 5.7, "pb_ratio": 0.72, "dividend_yield": 5.6},
        "2330": {"pe_ratio": 22.0, "pb_ratio": 7.5, "dividend_yield": 1.4},
    }
    fake_inst = {
        "2501.TW": {"total_streak": 3, "streak_label": "連3", "foreign_5d_lots": 1852, "trust_5d_lots": 0, "total_5d_lots": 1852},
    }
    with (
        patch("src.services.tw_screening_engine.get_tw_daily_snapshot_table", return_value=fake_snap),
        patch("src.services.tw_screening_engine.get_tw_valuation_table", return_value=fake_val),
        patch("src.services.tw_screening_engine.get_tw_institutional_streaks", return_value=fake_inst),
    ):
        res = run_tw_stock_screen(strategy_id="dual_low", max_results=5)

    assert res["market"] == "tw"
    assert res["snapshot_source"] == "twse_tpex_openapi"
    assert len(res["candidates"]) >= 1
    top = res["candidates"][0]
    assert top["code"] == "2501.TW"
    assert top["rank"] == 1
    assert top["inst_streak_label"] == "連3"
    assert isinstance(top["raw"], dict) and top["raw"].get("action") and top["raw"].get("signal")
    assert top["reason"]
    assert top["why_selected"] and "text" in top["why_selected"][0]
    assert top["why_now"] and "text" in top["why_now"][0]
    # ETFs (0050.TW) are excluded from common stock screening universe
    assert all(c["code"] != "0050.TW" for c in res["candidates"])
