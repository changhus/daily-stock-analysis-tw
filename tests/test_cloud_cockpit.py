# -*- coding: utf-8 -*-
"""Deterministic offline tests for Taiwan DSA Cloud Cockpit & Radar HTML Bridge."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import urllib.error

from scripts.run_cloud_cockpit import (
    DEFAULT_GEMINI_PRIMARY_MODEL,
    DEFAULT_GROQ_PRIMARY_MODEL,
    _combined_pool_counts,
    _normalize_tw_code_simple,
    _publish_pages_llms_txt,
    _resolve_groq_keys,
    _run_compact_groq_aux_batch,
    apply_daytrader_primary_layer,
    configure_cloud_llm_env,
    format_cloud_notification_markdown,
    is_within_taipei_notify_window,
    resolve_run_label,
    resolve_watchlist_codes,
    select_cloud_analysis_targets,
)
from src.services.cloud_cockpit_renderer import (
    build_cloud_cockpit_bundle,
    render_cloud_cockpit_html,
    validate_published_pages,
    write_cloud_cockpit_pages,
)
from src.services.day_trader_engine import compute_multi_timeframe_metrics
from src.services.radar_html_bridge import (
    extract_js_json_var,
    parse_radar_html_to_bridge_raw,
)

_TAIPEI_TZ = timezone(timedelta(hours=8))


class TestRadarHtmlBridge(unittest.TestCase):
    def test_extracts_screener_industries_and_meta_from_pages_html(self) -> None:
        sample_html = """<!DOCTYPE html>
<html><body><script>
(function() {
  var SCREENER_INDUSTRIES = {
    "all": [
      {"code": "2330", "name": "台積電", "market": "TW", "industry": "半導體業", "score": 88.5, "close": 1050.0, "rev_yoy_pct": 35.2, "rev_cum_yoy_pct": 28.4, "foreign_5d_lots": 12450, "trust_5d_lots": 2180},
      {"code": "3661", "name": "世芯-KY", "market": "TW", "industry": "半導體業", "score": 76.0, "close": 2410.0}
    ],
    "半導體業": [
      {"code": "2330", "name": "台積電", "market": "TW", "industry": "半導體業", "score": 88.5}
    ]
  };
  var SCREENER_BRIDGE_META = {
    "generated_at": "2026-12-05T16:45:00+08:00",
    "trade_date": "2026-12-05",
    "universe_scanned": 1820,
    "passed_liquidity": 612,
    "red_flag_excluded": 19,
    "disposal_codes": ["3661.TW"],
    "notice_codes": ["2382.TW"],
    "notes": ["cloud test"]
  };
  var TRADE_DATE = "2026-12-05";
  var DEFAULT_OWNERS = ["自選股1", "自選股2", "自選股3"];
  var INITIAL_WATCHLIST = [
    {"code": "2330", "name": "台積電", "market": "TW", "group": "自選股1", "groups": ["自選股1", "自選股3"]},
    {"code": "2379", "name": "瑞昱", "market": "TW", "group": "自選股2", "groups": ["自選股2"]}
  ];
  var STOCK_SERIES = {
    "2379": {
      "name": "瑞昱", "market": "TW", "close": 696.0, "pct": -1.83, "score": 50.3,
      "factors": {"momentum": 29.0, "composite": 50.3, "mdd_20d": -12.7},
      "ohlc": [[720,725,718,722],[722,724,715,716],[716,718,708,712],[712,714,705,709],[719,734,694,696]]
    }
  };
})();
</script></body></html>"""

        self.assertEqual(extract_js_json_var(sample_html, "TRADE_DATE"), "2026-12-05")
        bridge = parse_radar_html_to_bridge_raw(sample_html, source_name="test_pages")
        self.assertEqual(bridge["schema_version"], "radar_dsa_bridge.v1")
        self.assertEqual(bridge["trade_date"], "2026-12-05")
        self.assertEqual(bridge["universe_scanned"], 1820)
        self.assertEqual(len(bridge["picks"]), 2)
        self.assertIn("半導體業", bridge["industry_top_picks"])
        self.assertEqual(bridge["disposal_codes"], ["3661.TW"])
        self.assertEqual(bridge["notice_codes"], ["2382.TW"])
        self.assertEqual(bridge["watchlist_groups"], ["自選股1", "自選股2", "自選股3"])
        self.assertEqual(len(bridge["radar_watchlist"]), 2)
        self.assertEqual(bridge["radar_watchlist"][0]["groups"], ["自選股1", "自選股3"])
        ser_2379 = bridge["radar_series_by_code"]["2379.TW"]
        self.assertEqual(ser_2379["down_streak"], 4)
        self.assertAlmostEqual(ser_2379["momentum_score"], 29.0)
        self.assertAlmostEqual(ser_2379["radar_composite_score"], 50.3)
        self.assertLess(ser_2379["bias_ma5"], 0.0)

    def test_missing_screener_industries_raises(self) -> None:
        with self.assertRaises(ValueError):
            parse_radar_html_to_bridge_raw("<html><body>no data</body></html>")


class TestCloudRunnerConfig(unittest.TestCase):
    def test_configure_groq_primary_plus_gemini_fallback_disables_strata(self) -> None:
        env = {
            "GROQ_API_KEY": "gsk_test_123",
            "GEMINI_API_KEY": "AIza_test_456",
            "LLM_STRATA_ENABLED": "true",
            "LLM_STRATA_BASE_URL": "http://127.0.0.1:8080/v1",
        }
        meta = configure_cloud_llm_env(env, use_ai=True, max_workers=3)
        self.assertTrue(meta["ai_enabled"])
        self.assertEqual(meta["primary_model"], DEFAULT_GROQ_PRIMARY_MODEL)
        self.assertIn(DEFAULT_GEMINI_PRIMARY_MODEL, meta["fallback_models"])
        self.assertEqual(env["LLM_STRATA_ENABLED"], "false")
        self.assertNotIn("LLM_STRATA_BASE_URL", env)
        self.assertEqual(env["LITELLM_MODEL"], DEFAULT_GROQ_PRIMARY_MODEL)
        self.assertIn("Groq 主力 + Gemini 備援", meta["ai_mode_label"])

    def test_configure_gemini_only_fallback(self) -> None:
        env = {"GEMINI_API_KEY": "AIza_only"}
        meta = configure_cloud_llm_env(env, use_ai=True)
        self.assertTrue(meta["ai_enabled"])
        self.assertEqual(meta["primary_model"], DEFAULT_GEMINI_PRIMARY_MODEL)

    def test_configure_no_keys_degrades_gracefully_to_quant_only(self) -> None:
        env: dict[str, str] = {}
        meta = configure_cloud_llm_env(env, use_ai=True)
        self.assertFalse(meta["ai_enabled"])
        self.assertIn("純量化", meta["ai_mode_label"])

    def test_watchlist_and_target_universe_dedupe_and_skip_disposal(self) -> None:
        wl = resolve_watchlist_codes("2330, 2317.TW; 2330.TW\n0050")
        self.assertEqual(wl, ["2330.TW", "2317.TW", "0050.TW"])

        radar_picks = [
            {"stock_code": "2330.TW", "is_disposal": False},
            {"stock_code": "9999.TW", "is_disposal": True},
            {"stock_code": "2454.TW", "is_disposal": False},
            {"stock_code": "2382.TW", "is_disposal": False},
        ]
        targets = select_cloud_analysis_targets(wl, radar_picks, radar_top_n=2)
        self.assertEqual(targets, ["2330.TW", "2317.TW", "0050.TW", "2454.TW"])

    def test_session_label_and_quiet_hours(self) -> None:
        t_intraday = datetime(2026, 12, 5, 11, 30, tzinfo=_TAIPEI_TZ)
        t_post = datetime(2026, 12, 5, 17, 45, tzinfo=_TAIPEI_TZ)
        t_night = datetime(2026, 12, 5, 22, 15, tzinfo=_TAIPEI_TZ)
        self.assertEqual(resolve_run_label("auto", now_tpe=t_intraday), "盤中即時 11:30")
        self.assertEqual(resolve_run_label("auto", now_tpe=t_post), "盤後完整 17:45")
        self.assertTrue(is_within_taipei_notify_window(t_intraday))
        self.assertTrue(is_within_taipei_notify_window(t_post))
        self.assertFalse(is_within_taipei_notify_window(t_night))


class _FakeGroqResponse:
    """Minimal urlopen response stub: context manager with .read()."""

    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def read(self) -> bytes:
        return json.dumps(self._payload, ensure_ascii=False).encode("utf-8")

    def __enter__(self) -> "_FakeGroqResponse":
        return self

    def __exit__(self, *exc: object) -> bool:
        return False


class _FakeGroqSession:
    def __init__(self) -> None:
        self.added: list = []

    def add(self, obj: object) -> None:
        self.added.append(obj)

    def __enter__(self) -> "_FakeGroqSession":
        return self

    def __exit__(self, *exc: object) -> bool:
        return False


class _FakeGroqDB:
    def __init__(self) -> None:
        self.session = _FakeGroqSession()

    def session_scope(self) -> _FakeGroqSession:
        return self.session


class TestGroqKeyFailover(unittest.TestCase):
    def test_resolve_groq_keys_merge_order_and_dedupe(self) -> None:
        env = {
            "GROQ_API_KEY": "gsk_key1",
            "GROQ_API_KEYS": "gsk_key1,gsk_key_list",
            "GROQ_API_KEY_2": "gsk_key2",
        }
        # GROQ_API_KEY wins over GROQ_API_KEYS (pre-existing precedence);
        # GROQ_API_KEY_2 is appended as backup.
        self.assertEqual(_resolve_groq_keys(env), ["gsk_key1", "gsk_key2"])
        self.assertEqual(
            _resolve_groq_keys({"GROQ_API_KEYS": "gsk_a,gsk_b", "GROQ_API_KEY_2": "gsk_key2"}),
            ["gsk_a", "gsk_b", "gsk_key2"],
        )
        self.assertEqual(_resolve_groq_keys({}), [])
        self.assertEqual(_resolve_groq_keys({"GROQ_API_KEY_2": "gsk_key2"}), ["gsk_key2"])

    def test_configure_groq_api_key_2_joins_pool(self) -> None:
        env = {"GROQ_API_KEY": "gsk_key1", "GROQ_API_KEY_2": "gsk_key2", "GEMINI_API_KEY": "AIza_test"}
        meta = configure_cloud_llm_env(env, use_ai=True, max_workers=3)
        self.assertTrue(meta["ai_enabled"])
        self.assertEqual(meta["primary_model"], DEFAULT_GROQ_PRIMARY_MODEL)
        self.assertEqual(env["GROQ_API_KEY"], "gsk_key1")
        self.assertIn("groq=2", meta["ai_engine_detail"])

    def test_configure_groq_api_key_2_alone_enables_groq(self) -> None:
        env = {"GROQ_API_KEY_2": "gsk_key2"}
        meta = configure_cloud_llm_env(env, use_ai=True)
        self.assertTrue(meta["ai_enabled"])
        self.assertEqual(meta["primary_model"], DEFAULT_GROQ_PRIMARY_MODEL)
        self.assertEqual(env["GROQ_API_KEY"], "gsk_key2")

    def _ok_response(self) -> _FakeGroqResponse:
        content = json.dumps(
            [{"code": "2330.TW", "score": 72, "advice": "買進", "summary": "測試點評摘要"}],
            ensure_ascii=False,
        )
        return _FakeGroqResponse({"choices": [{"message": {"content": content}}]})

    def _run_batch(self, keys: list, side_effect: list):
        import src.storage  # noqa: F401  (make src.storage patchable)

        auth_headers: list = []

        def fake_urlopen(req, timeout=None):
            auth_headers.append(req.get_header("Authorization"))
            result = side_effect.pop(0)
            if isinstance(result, Exception):
                raise result
            return result

        fake_db = _FakeGroqDB()
        with (
            mock.patch("urllib.request.urlopen", side_effect=fake_urlopen),
            mock.patch("src.storage.get_db", return_value=fake_db),
            mock.patch("time.sleep"),
        ):
            count = _run_compact_groq_aux_batch(
                ["2330.TW"],
                dt_results={},
                radar_picks_by_code={},
                radar_series_by_code={},
                groq_api_keys=keys,
                batch_size=5,
                max_stocks=50,
            )
        return count, auth_headers, fake_db

    @staticmethod
    def _http_error(code: int) -> urllib.error.HTTPError:
        return urllib.error.HTTPError("https://api.groq.com/openai/v1/chat/completions", code, "error", {}, None)

    def test_batch_falls_back_to_key2_on_401(self) -> None:
        count, headers, fake_db = self._run_batch(
            ["gsk_key1", "gsk_key2"],
            [self._http_error(401), self._ok_response()],
        )
        self.assertEqual(count, 1)
        self.assertEqual(len(fake_db.session.added), 1)
        self.assertEqual(headers, ["Bearer gsk_key1", "Bearer gsk_key2"])

    def test_batch_falls_back_to_key2_on_429(self) -> None:
        count, headers, fake_db = self._run_batch(
            ["gsk_key1", "gsk_key2"],
            [self._http_error(429), self._ok_response()],
        )
        self.assertEqual(count, 1)
        self.assertEqual(len(fake_db.session.added), 1)
        self.assertEqual(headers, ["Bearer gsk_key1", "Bearer gsk_key2"])

    def test_batch_unchanged_without_key2(self) -> None:
        count, headers, fake_db = self._run_batch(["gsk_key1"], [self._ok_response()])
        self.assertEqual(count, 1)
        self.assertEqual(len(fake_db.session.added), 1)
        self.assertEqual(headers, ["Bearer gsk_key1"])

    def test_batch_both_keys_fail_returns_zero(self) -> None:
        # Key 1 401 -> switch to key 2, retry same model -> 401 -> remaining
        # models also fail on key 2. Batch yields 0 records, and the caller
        # falls through to the Gemini-capable pipeline fallback.
        count, headers, fake_db = self._run_batch(
            ["gsk_key1", "gsk_key2"],
            [self._http_error(401) for _ in range(4)],
        )
        self.assertEqual(count, 0)
        self.assertEqual(len(fake_db.session.added), 0)
        self.assertEqual(
            headers,
            ["Bearer gsk_key1", "Bearer gsk_key2", "Bearer gsk_key2", "Bearer gsk_key2"],
        )


class TestCloudCockpitRenderer(unittest.TestCase):
    def _sample_data(self):
        top_item = {
            "stock_code": "2330.TW",
            "base_code": "2330",
            "stock_name": "台積電",
            "market_badge": "上市",
            "in_personal_watchlist": True,
            "price": 1065.0,
            "change_pct": 2.40,
            "sparkline": [1010, 1020, 1030, 1045, 1065],
            "inst_streak_days": 4,
            "inst_streak_label": "連4",
            "price_up_streak": 3,
            "risk_reward_ratio": 2.35,
            "orange_highlight": True,
            "orange_score": 5,
            "consensus_score": 88.2,
            "consensus_tier": "s_consensus",
            "consensus_label": "雙引擎高度共識",
            "is_disposal": False,
            "is_notice": False,
            "in_radar": True,
            "radar_score": 89.0,
            "radar_industry": "半導體業",
            "radar_pe": 19.5,
            "radar_yield": 1.6,
            "radar_rev_yoy": 36.8,
            "radar_rev_cum_yoy": 29.4,
            "radar_foreign_5d": 18250,
            "radar_trust_5d": 3420,
            "dsa_covered": True,
            "dsa_score": 82,
            "dsa_action": "buy",
            "dsa_action_label": "買進",
            "dsa_bias_ma5": 2.1,
            "dsa_ideal_buy": 1045.0,
            "dsa_stop_loss": 995.0,
            "dsa_take_profit": 1185.0,
            "dsa_one_sentence": "先進製程需求強勁且三大法人連4買，拉回五日線可分批佈局。",
            "yahoo_url": "https://tw.stock.yahoo.com/quote/2330.TW",
            "twse_url": "https://mis.twse.com.tw/",
            "mops_url": "https://mops.twse.com.tw/",
        }
        comparison = {
            "active_snapshot": {"trade_date": "2026-12-05", "pick_count": 100},
            "available_industries": ["半導體業", "電腦及週邊設備業"],
            "summary": {
                "s_consensus_count": 1,
                "orange_highlight_count": 1,
                "near_orange_count": 0,
                "inst_buy_streak_count": 1,
                "inst_sell_streak_count": 0,
                "veto_count": 0,
            },
            "top35": [top_item],
            "top100": [top_item],
            "all_items": [top_item],
        }
        watchlist = {
            "watchlist_groups": ["自選股1", "自選股2", "自選股3"],
            "summary": {"analyzed_today": 1, "buy_count": 1, "hold_count": 0, "sell_count": 0, "rising_count": 1, "falling_count": 0},
            "items": [
                {
                    "stock_code": "2330.TW",
                    "base_code": "2330",
                    "stock_name": "台積電",
                    "radar_groups": ["自選股1", "自選股3"],
                    "market_badge": "上市",
                    "price": 1065.0,
                    "change_pct": 2.40,
                    "sparkline": [1010, 1020, 1030, 1045, 1065],
                    "pe_ratio": 19.5,
                    "dividend_yield": 1.6,
                    "foreign_net_lots": 4200,
                    "trust_net_lots": 680,
                    "inst_total_lots": 5100,
                    "bias_ma5": 2.1,
                    "sentiment_score": 82,
                    "action": "buy",
                    "action_label": "買進",
                    "trend_prediction": "偏多格局",
                    "confidence_level": "高",
                    "ideal_buy": 1045.0,
                    "stop_loss": 995.0,
                    "take_profit": 1185.0,
                    "one_sentence": "多頭排列延續，留意</script>安全跳脫測試。",
                    "mops_count": 1,
                    "mops_latest_title": "公告11月合併營收創新高",
                    "model_used": "groq/llama-3.3-70b-versatile",
                    "yahoo_url": "https://tw.stock.yahoo.com/quote/2330.TW",
                    "twse_url": "https://mis.twse.com.tw/",
                    "mops_url": "https://mops.twse.com.tw/",
                }
            ],
        }
        run_meta = {
            "trade_date": "2026-12-05",
            "run_label": "盤後完整 16:45",
            "ai_mode_label": "Groq 主力 + Gemini 備援",
            "pages_url": "https://changhus.github.io/daily-stock-analysis-tw/",
        }
        return comparison, watchlist, run_meta

    def test_render_html_escapes_script_and_writes_valid_pages(self) -> None:
        comparison, watchlist, run_meta = self._sample_data()
        html_text = render_cloud_cockpit_html(comparison=comparison, watchlist=watchlist, run_meta=run_meta)
        # Ensure embedded JSON safely escaped </script>
        self.assertNotIn("留意</script>安全", html_text)
        self.assertIn("留意<\\/script>安全", html_text)
        # Ensure 1366 / 1080P / 4K display switcher and CNYES live quote sync exist
        self.assertIn('data-pref="1366"', html_text)
        self.assertIn('data-pref="1080p"', html_text)
        self.assertIn('data-pref="4k"', html_text)
        self.assertIn("ws.api.cnyes.com", html_text)
        self.assertIn("dsa_cloud_wl_added_v1", html_text)
        self.assertIn("btn-wl-add", html_text)
        self.assertIn("btn-wl-copy", html_text)
        self.assertIn("data-toggle-wl", html_text)
        self.assertIn("/^[0-9A-Z]{4,6}$/", html_text)
        self.assertNotIn("/^[0-9A-Z](4, 6)$/", html_text)
        self.assertIn("data-quick-add-wl", html_text)
        self.assertIn("btn-wl-clear-filter", html_text)
        self.assertIn("data-wl-group", html_text)
        self.assertIn("自選股1", html_text)

        with tempfile.TemporaryDirectory() as tmp:
            meta = write_cloud_cockpit_pages(
                output_dir=tmp,
                comparison=comparison,
                watchlist=watchlist,
                run_meta=run_meta,
            )
            self.assertEqual(meta["top35_count"], 1)
            validate_published_pages(tmp)
            self.assertTrue((Path(tmp) / ".nojekyll").is_file())
            self.assertTrue((Path(tmp) / "archive" / "DSA_Cockpit_2026-12-05.html").is_file())

        bundle = build_cloud_cockpit_bundle(comparison=comparison, watchlist=watchlist, run_meta=run_meta)
        md = format_cloud_notification_markdown(bundle)
        self.assertIn("台積電", md)
        self.assertIn("🔥橘框", md)
        self.assertIn("https://changhus.github.io/daily-stock-analysis-tw/", md)

    def test_low_zone_and_action_lists_render(self) -> None:
        comparison, watchlist, run_meta = self._sample_data()
        low_zone = {
            "status": "panic_zone",
            "status_label": "恐慌區",
            "pcr_day": 0.98,
            "pcr_5d_ma": 1.02,
            "oi_pcr": 0.62,
            "vix": 28.5,
            "thresholds_provisional": True,
        }
        buy_list = [{
            "stock_code": "2330.TW", "base_code": "2330", "stock_name": "台積電",
            "price": 1065.0, "score": 82.0, "formation": "bull", "formation_label": "多頭排列",
            "stop_loss": 995.0, "target": 1185.0, "risk_reward": 2.35,
            "reasons": ["市場層：恐慌區已出現", "個股層：三刀流多頭排列"],
        }]
        sell_list = [{
            "stock_code": "2317.TW", "base_code": "2317", "stock_name": "鴻海",
            "price": 180.0, "score": 35.0,
            "triggers": ["60 分 K 跌破小綠（關羽 60MA）"], "holdings_note": None,
        }]
        comparison["top35"][0]["san_dao_liu"] = {
            "bars": 260, "price": 1065.0, "ma20": 1050.0, "ma60": 1020.0, "ma240": 980.0,
            "formation": "bull", "formation_label": "多頭排列",
            "above_ma60": True, "above_ma240": True,
            "reclaimed_ma240": True, "broke_below_ma60": False, "last_bar_date": "2026-12-05",
        }
        bundle = build_cloud_cockpit_bundle(
            comparison=comparison, watchlist=watchlist, run_meta=run_meta,
            low_zone=low_zone, buy_list=buy_list, sell_list=sell_list,
        )
        self.assertEqual(bundle["low_zone"]["status"], "panic_zone")
        self.assertEqual(len(bundle["buy_list"]), 1)
        self.assertEqual(len(bundle["sell_list"]), 1)

        html_text = render_cloud_cockpit_html(
            comparison=comparison, watchlist=watchlist, run_meta=run_meta,
            low_zone=low_zone, buy_list=buy_list, sell_list=sell_list,
        )
        self.assertIn("低位區", html_text)
        self.assertIn("恐慌區", html_text)
        self.assertIn("三刀流 60m", html_text)
        self.assertIn("多頭排列", html_text)
        self.assertIn("一鍵選", html_text)
        self.assertIn("一鍵賣", html_text)
        self.assertIn("60 分 K 跌破小綠", html_text)

        md = format_cloud_notification_markdown(bundle)
        self.assertIn("低位區", md)
        self.assertIn("一鍵選", md)

    def test_kpi_counts_use_shared_combined_helper(self) -> None:
        comparison, watchlist, run_meta = self._sample_data()
        html_text = render_cloud_cockpit_html(comparison=comparison, watchlist=watchlist, run_meta=run_meta)
        # renderKpis() and renderDivergenceBoard() must share one combined-universe
        # computation, so every KPI number equals its bucket-list length.
        self.assertEqual(html_text.count("var combined = combinedItems();"), 2)
        self.assertEqual(html_text.count("var bl = bucketLists(combined);"), 2)
        self.assertIn("時光機高勝率優勢", html_text)
        self.assertIn("全池 ", html_text)
        # Old mismatched wiring: main-tab KPIs read all_items-only cs counts.
        # The 時光機 subtitle now counts the FULL pool from combinedItems(),
        # so there is no remaining cs.dt_positive_ev_count use in the page.
        self.assertEqual(html_text.count("cs.dt_positive_ev_count"), 0)
        self.assertNotIn("cs.dt_block_count", html_text)
        self.assertNotIn("cs.dt_pass_count", html_text)
        self.assertNotIn("cs.dt_warn_count", html_text)
        self.assertNotIn("cs.dt_triggered_count", html_text)
        self.assertNotIn("全池已回測", html_text)

    def test_time_machine_history_accounts_for_close_and_untriggered(self) -> None:
        comparison, watchlist, run_meta = self._sample_data()
        comparison["top35"][0]["dt_tm"] = {
            "p_target": 0.4,
            "p_stop": 0.3,
            "avg_R": -0.02,
            "edge_pct": 6.0,
            "history": {
                "sessions": 30,
                "triggered": 22,
                "target": 4,
                "stop": 8,
                "close": 10,
                "green": 7,
                "avg_R": -0.015,
            },
        }
        html_text = render_cloud_cockpit_html(comparison=comparison, watchlist=watchlist, run_meta=run_meta)
        # 4 + 8 + 10 = 22 triggered; 22 + 8 untriggered = 30 sessions.
        self.assertIn('"close":10', html_text)
        self.assertIn("histClose", html_text)
        self.assertIn("histUntriggered", html_text)
        self.assertIn("平倉", html_text)
        self.assertIn("未觸發", html_text)

    def test_san_dao_liu_on_bucket_items_chips_and_detail_modal(self) -> None:
        comparison, watchlist, run_meta = self._sample_data()
        comparison["top35"][0]["dt_risk_verdict"] = "PASS"
        comparison["top35"][0]["san_dao_liu"] = {
            "bars": 260, "price": 1065.0, "ma20": 1050.0, "ma60": 1020.0, "ma240": 980.0,
            "formation": "bull", "formation_label": "多頭排列",
            "above_ma60": True, "above_ma240": True,
            "reclaimed_ma240": True, "broke_below_ma60": False, "last_bar_date": "2026-12-05",
        }
        sell_list = [{
            "stock_code": "2330.TW", "base_code": "2330", "stock_name": "台積電",
            "price": 1065.0, "score": 82.0,
            "triggers": ["日線跌破 MA20"], "holdings_note": None,
        }]
        html_text = render_cloud_cockpit_html(
            comparison=comparison, watchlist=watchlist, run_meta=run_meta, sell_list=sell_list,
        )
        self.assertIn("sanDaoLiuBadge(it)", html_text)  # four bucket columns
        self.assertIn("sanDaoLiuBadge(src)", html_text)  # one-click buy/sell chips
        self.assertIn("sanDaoLiuDetailHtml(it)", html_text)  # stock detail pane
        self.assertIn("三刀流：資料不足", html_text)  # fallback when no 60m data
        self.assertIn('data-action-list="buy"', html_text)  # one-line workbench entry
        self.assertIn('data-action-list="sell"', html_text)
        self.assertIn("左右分欄・專業工作台", html_text)
        self.assertNotIn("action-details", html_text)  # no more collapsible panel
        self.assertNotIn("點按展開", html_text)

    def test_split_pane_replaces_modal(self) -> None:
        comparison, watchlist, run_meta = self._sample_data()
        html_text = render_cloud_cockpit_html(comparison=comparison, watchlist=watchlist, run_meta=run_meta)
        # Split-pane layout: stock list on the left, live detail on the right.
        self.assertIn('id="detail-pane"', html_text)
        self.assertIn("split-wrap", html_text)
        self.assertIn("renderDetailPane", html_text)
        self.assertIn("selectStock", html_text)
        self.assertIn("data-clear-detail", html_text)
        self.assertIn("detail-placeholder", html_text)
        self.assertIn("action-chip row-clickable", html_text)  # buy/sell chips open the pane
        # No modal, no page jump, no close-to-return interaction left.
        self.assertNotIn("stock-detail-modal", html_text)
        self.assertNotIn("modal-backdrop", html_text)
        self.assertNotIn("openStockDetail", html_text)
        self.assertNotIn("closeStockDetail", html_text)
        self.assertNotIn("btn-close-detail", html_text)

    def test_kline_window_follows_timeframe_bar(self) -> None:
        comparison, watchlist, run_meta = self._sample_data()
        html_text = render_cloud_cockpit_html(comparison=comparison, watchlist=watchlist, run_meta=run_meta)
        # Detail + wall K-lines share the top timeframe state; page opens at 7d
        # regardless of any stale localStorage value.
        self.assertIn("function tfWindow(raw)", html_text)
        self.assertIn('var savedTf = "7d";', html_text)
        self.assertNotIn("dsa_cloud_tf_v1", html_text)
        self.assertNotIn("rawBars.slice(-60)", html_text)
        self.assertNotIn("dt_chart_bars.slice(-20)", html_text)
        self.assertIn("renderDetailPane(true);", html_text.split("function bindTimeframeBar()")[1][:400])
        self.assertIn("bars.slice(-275)", html_text)  # CNYES watchlist refill
        # Antigravity review fixes: month-end setMonth clamp + MA in hi/lo.
        self.assertIn("new Date(cut.getFullYear(), tm + 1, 0).getDate()", html_text)
        self.assertIn("[5, 20].forEach(function(period)", html_text)
        # Backend keeps 275 bars: 12 calendar months plus MA20 headroom.
        bars = [
            {"date": f"2026-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}", "o": 100 + i, "h": 101 + i, "l": 99 + i, "c": 100 + i, "v": 1000000}
            for i in range(300)
        ]
        _, chart_bars = compute_multi_timeframe_metrics(bars)
        self.assertEqual(len(chart_bars), 275)

    def test_room_mode_split_pane(self) -> None:
        comparison, watchlist, run_meta = self._sample_data()
        html_text = render_cloud_cockpit_html(comparison=comparison, watchlist=watchlist, run_meta=run_meta)
        # Radar-style room mode: view switcher (default room), compact list,
        # detail tabs, OHLC strip, and the room grid proportions.
        self.assertIn('data-view-mode="room"', html_text)
        self.assertIn('data-view-mode="table"', html_text)
        self.assertIn("renderRoomList", html_text)
        self.assertIn("room-list-head", html_text)
        self.assertIn("room-row", html_text)
        self.assertIn("detail-tabs", html_text)
        self.assertIn('data-detail-tab="overview"', html_text)
        self.assertIn('data-detail-tab="timemachine"', html_text)
        self.assertIn('data-detail-tab="tfmatrix"', html_text)
        self.assertIn("ohlcStripHtml", html_text)
        self.assertIn(".split-wrap.room", html_text)
        self.assertIn("isRoomMode", html_text)
        # Table mode stays available: the full 14-column table is untouched.
        self.assertIn("renderHorizontalTable", html_text)
        self.assertIn("renderDualTable", html_text)
        self.assertIn("renderWatchlistTable", html_text)

    def test_fix2_switcher_slot_wall_mode_and_detail_order(self) -> None:
        comparison, watchlist, run_meta = self._sample_data()
        html_text = render_cloud_cockpit_html(comparison=comparison, watchlist=watchlist, run_meta=run_meta)
        # Item 5: third switcher option (wall) exists alongside table/room.
        self.assertIn('data-view-mode="wall"', html_text)
        self.assertIn("🧩 一鍵多圖走勢牆", html_text)
        self.assertIn("renderWallGrid", html_text)
        self.assertIn("renderWallMiniKlineSvg", html_text)
        self.assertIn("wall-grid", html_text)
        self.assertIn("isWallMode", html_text)
        self.assertIn(".split-wrap.wall", html_text)
        # Item 4: the switcher lives in its own slot directly above the
        # split-wrap, not in the distant tabs-bar.
        self.assertIn('id="view-switcher-slot"', html_text)
        tabs_bar = html_text[html_text.index('class="tabs-bar"'):html_text.index('id="kpi-strip"')]
        self.assertNotIn("data-view-mode", tabs_bar)
        self.assertLess(html_text.index('id="toolbar-area"'), html_text.index('id="view-switcher-slot"'))
        self.assertLess(html_text.index('id="view-switcher-slot"'), html_text.index('class="split-wrap"'))
        # Gap 3: the view-mode preference key was bumped v1 -> v2 so the
        # stale "table" stored during the round-1 rollout is discarded
        # and first load defaults to room again; the choice still persists.
        self.assertIn("dsa_cloud_view_mode_v2", html_text)
        self.assertNotIn("dsa_cloud_view_mode_v1", html_text)
        self.assertIn('"wall"', html_text)  # v2 accepts all three modes
        # Gap 2: in stockDetailHtml the detail tabs come immediately after
        # the OHLC strip, and 三刀流 defaults to the bottom of the customizable
        # overview stack (after kline_plan).
        idx_ohlc = html_text.index("ohlcStripHtml(it) +")
        idx_tabs = html_text.index("'<div class=\"detail-tabs\"")
        self.assertLess(idx_ohlc, idx_tabs)
        self.assertIn("sandaoliu: sanDaoLiuDetailHtml(it)", html_text)
        self.assertIn('"kline_plan", "groq_fund", "chips_bars", "intraday_chips", "sandaoliu"', html_text)

    def test_name_column_badges_and_verdict_only_on_right(self) -> None:
        comparison, watchlist, run_meta = self._sample_data()
        item = comparison["top35"][0]
        item["dt_risk_verdict"] = "WARN"
        item["dt_entry_status"] = "triggered"
        item["dt_entry_label"] = "已觸發進場"
        item["inst_streak_days"] = 6
        item["inst_streak_label"] = "連6+"
        item["dt_setup_labels"] = ["20日新高突破"]
        item["dt_trend_regime"] = "bull"
        item["dt_down_streak"] = 0
        item["san_dao_liu"] = {
            "bars": 301, "price": 1065.0, "ma20": 1050.0, "ma60": 1020.0, "ma240": 980.0,
            "formation": "tangled", "formation_label": "糾結觀望",
            "above_ma60": True, "above_ma240": True,
            "reclaimed_ma240": False, "broke_below_ma60": False, "last_bar_date": "2026-12-05",
        }
        html_text = render_cloud_cockpit_html(comparison=comparison, watchlist=watchlist, run_meta=run_meta)
        # Name-column helper is wired into table rows, cards and bucket items.
        self.assertIn("nameBadgesHtml(it)", html_text)
        self.assertIn("nameBadgesInner(it)", html_text)
        # The four moved badges no longer go into the right-side signal column.
        self.assertNotIn("sigs.push(sdlBadge)", html_text)
        self.assertNotIn("sigs.push(eb)", html_text)
        self.assertNotIn("sigs.push(renderStreakBadge(it))", html_text)
        self.assertNotIn("badges.push(eb)", html_text)
        # The old metrics-grid 三刀流 cell is gone (moved into the name line).
        self.assertNotIn("sanDaoLiuCellHtml", html_text)

    def test_action_workbench_entry_buttons(self) -> None:
        comparison, watchlist, run_meta = self._sample_data()
        buy_list = [{
            "stock_code": "2330.TW", "base_code": "2330", "stock_name": "台積電",
            "price": 1065.0, "score": 88.0, "reasons": ["三層全過"],
            "stop_loss": 995.0, "target": 1185.0, "risk_reward": 2.5,
        }]
        sell_list = [{
            "stock_code": "2379.TW", "base_code": "2379", "stock_name": "瑞昱",
            "price": 696.0, "triggers": ["日線跌破 MA20"], "holdings_note": None,
        }]
        html_text = render_cloud_cockpit_html(
            comparison=comparison, watchlist=watchlist, run_meta=run_meta,
            buy_list=buy_list, sell_list=sell_list,
        )
        self.assertIn('data-action-list="buy"', html_text)
        self.assertIn('data-action-list="sell"', html_text)
        self.assertIn("一鍵買（全池）", html_text)
        self.assertIn("一鍵賣（全池）", html_text)
        self.assertIn("openActionWorkbench", html_text)
        self.assertIn("renderActionWorkbenchHtml", html_text)
        self.assertIn("左右分欄・專業工作台", html_text)
        self.assertIn("action-chip row-clickable", html_text)  # chips open the pane
        self.assertNotIn("action-details", html_text)

    def test_san_dao_liu_badge_uses_tw_bull_bear_colors(self) -> None:
        comparison, watchlist, run_meta = self._sample_data()
        comparison["top35"][0]["san_dao_liu"] = {
            "bars": 301, "price": 1065.0, "ma20": 1050.0, "ma60": 1020.0, "ma240": 980.0,
            "formation": "bull", "formation_label": "多頭排列",
            "above_ma60": True, "above_ma240": True,
            "reclaimed_ma240": True, "broke_below_ma60": False, "last_bar_date": "2026-12-05",
        }
        html_text = render_cloud_cockpit_html(comparison=comparison, watchlist=watchlist, run_meta=run_meta)
        # TW convention: bull (up) is red, bear (down) is green — the opposite of
        # generic pass-green / block-red. Only the formation badge mapping changes.
        self.assertIn(
            'var badgeCls = s.formation === "bull" ? "b-up" : '
            '(s.formation === "bear" ? "b-down" : "b-muted");',
            html_text,
        )
        self.assertNotIn('s.formation === "bull" ? "b-pass"', html_text)
        self.assertNotIn('s.formation === "bear" ? "b-block"', html_text)
        # The b-up / b-down classes resolve to TW red / green via theme variables.
        self.assertIn("--tw-up-text: #f87171", html_text)
        self.assertIn("--tw-down-text: #4ade80", html_text)
        # The three MA dots inside the badge keep the framework colors:
        # 20MA blue, 60MA green, 240MA orange.
        self.assertIn("background:#3b82f6", html_text)
        self.assertIn("background:#22c55e", html_text)
        self.assertIn("background:#f59e0b", html_text)
        # PASS / BLOCK verdict badges elsewhere keep their generic colors.
        self.assertIn('b-pass">✅ PASS', html_text)
        self.assertIn('b-block">⛔ BLOCK', html_text)

    def test_time_machine_kpi_subtitle_notes_positive_ev(self) -> None:
        comparison, watchlist, run_meta = self._sample_data()
        html_text = render_cloud_cockpit_html(comparison=comparison, watchlist=watchlist, run_meta=run_meta)
        self.assertIn("時光機高勝率優勢", html_text)
        self.assertIn("全池正期望 ", html_text)
        # The 正期望 annotation counts the FULL pool from combinedItems(),
        # not the all_items-only server count.
        self.assertEqual(html_text.count("cs.dt_positive_ev_count"), 0)

    def test_low_zone_vix_missing_labelled(self) -> None:
        comparison, watchlist, run_meta = self._sample_data()
        low_zone = {
            "status": "normal",
            "status_label": "正常",
            "pcr_day": 0.95,
            "pcr_5d_ma": 0.98,
            "oi_pcr": 0.51,
            "vix": None,
            "thresholds_provisional": True,
            "not_validated": True,
        }
        html_text = render_cloud_cockpit_html(
            comparison=comparison, watchlist=watchlist, run_meta=run_meta, low_zone=low_zone,
        )
        self.assertIn(': "缺資料"', html_text)
        bundle = build_cloud_cockpit_bundle(
            comparison=comparison, watchlist=watchlist, run_meta=run_meta, low_zone=low_zone,
        )
        md = format_cloud_notification_markdown(bundle)
        self.assertIn("VIX `缺資料`", md)

    def _ma_xinfa_payload(self):
        return {
            "ma_tui_tui": {
                "status": "待即時報價",
                "realtime_feed_available": False,
                "feed_note": "待即時報價：期貨各規格買賣價、TXO 各履約價報價尚未接入，本卡不顯示即時觸發訊號。",
                "trigger_a": "招式 A｜價差套利：大台／小台／微台同標的，正常價差極小；某規格貴出 50～60 點等不合理價差時，等量反向、沖銷釋放保證金、可重複循環。",
                "trigger_b": "招式 B｜跌停 Put：台指期跌停／接近跌停時，履約價低於次日跌停價的 Put 規則上必歸零；造市商定價失靈時報價可達 10 點／500 元至 800 元以上，賣出賺權利金。",
                "limit_down_day": False,
                "limit_down_date": None,
                "limit_down_line": "最近交易日 2026-12-07：加權指數 -5.07%。未出現跌停日。",
                "taiex_change_pct": -5.07,
                "taiex_date": "2026-12-07",
                "risk_notes": [
                    "招式 A 風險：交易所可能認定錯誤交易而取消；兩腿不一定同時成交。",
                    "招式 B 風險：「必歸零」只對快到期 Put 成立；長到期 Put 之後幾天連續跌停仍可進價內。大量賣出有尾部風險。",
                    "招式 A 在官方修復後短期難再出現。",
                    "「穩賺不賠」只是暱稱，不保證獲利。",
                ],
            },
            "margin": {
                "status": "not_triggered",
                "status_label": "市場閘門未通過",
                "passed": False,
                "maintenance_ratio": 159.44,
                "maintenance_ratio_date": "2026-12-07",
                "margin_5d_change_pct": -2.1,
                "margin_date": "2026-12-07",
                "reasons": ["大盤融資維持率 159.44% 未低於 130%"],
                "errors": [],
            },
            "bo_bo_cao_count": 1,
            "trade_date": "2026-12-08",
            "warning": "季節性與籌碼訊號是歷史傾向，不是保證。",
        }

    def test_ma_xinfa_monitor_card_renders(self) -> None:
        comparison, watchlist, run_meta = self._sample_data()
        ma_xinfa = self._ma_xinfa_payload()
        bundle = build_cloud_cockpit_bundle(
            comparison=comparison, watchlist=watchlist, run_meta=run_meta, ma_xinfa=ma_xinfa,
        )
        self.assertEqual(bundle["ma_xinfa"]["ma_tui_tui"]["status"], "待即時報價")
        self.assertFalse(bundle["ma_xinfa"]["ma_tui_tui"]["realtime_feed_available"])
        self.assertEqual(bundle["ma_xinfa"]["bo_bo_cao_count"], 1)

        html_text = render_cloud_cockpit_html(
            comparison=comparison, watchlist=watchlist, run_meta=run_meta, ma_xinfa=ma_xinfa,
        )
        # Market strip section + renderer, wired into renderAll().
        self.assertIn('id="ma-xinfa-strip"', html_text)
        self.assertIn("renderMaXinfa()", html_text)
        # MaTuiTui KPI card joins the low-zone KPI row.
        self.assertIn("🐑 馬推推", html_text)
        # Trigger conditions, honest feed status, after-the-fact limit-down note.
        self.assertIn("50～60 點", html_text)
        self.assertIn("必歸零", html_text)
        self.assertIn("待即時報價", html_text)
        self.assertIn("尚未接入", html_text)
        self.assertIn("未出現跌停日", html_text)
        # Risk notes: no guaranteed-profit wording anywhere on the card.
        self.assertIn("交易所可能認定錯誤交易而取消", html_text)
        self.assertIn("只對快到期 Put 成立", html_text)
        self.assertIn("不保證獲利", html_text)
        self.assertIn("波波操市場閘門", html_text)
        self.assertIn("季節性與籌碼訊號是歷史傾向，不是保證", html_text)
        self.assertNotIn("穩賺不賠」保證", html_text)
        # Missing payload degrades to 資料不足 instead of failing.
        html_empty = render_cloud_cockpit_html(
            comparison=comparison, watchlist=watchlist, run_meta=run_meta,
        )
        self.assertIn("ma-xinfa-strip", html_empty)
        self.assertIn("待即時報價", html_empty)

    def test_bo_bo_cao_badge_in_name_column(self) -> None:
        comparison, watchlist, run_meta = self._sample_data()
        item = comparison["top35"][0]
        item["bo_bo_cao"] = {
            "eligible": True,
            "label": "波波操",
            "gates": {"market": True, "season": True, "stock": True},
            "pe": 14.0,
            "pe_proxy": True,
            "industry": "半導體業",
            "rev_yoy": 25.0,
            "title": "波波操：大盤融資維持率 125.50%（＜130%） · 融資餘額 5 日 -6.2%（減少 ≥ 5%） · 12 月 · 半導體業 · 本益比 14.0（以本益比＋營收成長代理 forward PE 與強剛需電子鏈） · 營收年增 +25.0%。季節性與籌碼訊號是歷史傾向，不是保證。",
            "reasons": [],
            "warning": "季節性與籌碼訊號是歷史傾向，不是保證。",
        }
        html_text = render_cloud_cockpit_html(
            comparison=comparison, watchlist=watchlist, run_meta=run_meta,
            ma_xinfa=self._ma_xinfa_payload(),
        )
        # Badge helper is wired into the name-column badges (list rows,
        # bucket items and the detail pane all share nameBadgesInner).
        self.assertIn("boBoCaoBadge(it)", html_text)
        self.assertIn("🌊 波波操", html_text)
        self.assertIn("代理 forward PE", html_text)
        self.assertIn("季節性與籌碼訊號是歷史傾向，不是保證", html_text)
        # Ineligible flags never render a badge at runtime (the helper guards
        # on eligible); the embedded payload carries eligible=false.
        # (The badge literal itself lives in the JS source, so assert on DATA.)
        item["bo_bo_cao"]["eligible"] = False
        html_text2 = render_cloud_cockpit_html(
            comparison=comparison, watchlist=watchlist, run_meta=run_meta,
        )
        self.assertIn('"eligible":false', html_text2)

    def test_ma_xinfa_notification_line(self) -> None:
        comparison, watchlist, run_meta = self._sample_data()
        bundle = build_cloud_cockpit_bundle(
            comparison=comparison, watchlist=watchlist, run_meta=run_meta,
            ma_xinfa=self._ma_xinfa_payload(),
        )
        md = format_cloud_notification_markdown(bundle)
        self.assertIn("馬推推：待即時報價", md)
        self.assertIn("波波操：1 檔符合", md)
        self.assertIn("159.44%", md)

    def _pool_item(self, code, name, verdict, edge, triggered=False, setup="orb"):
        return {
            "stock_code": code,
            "base_code": code.split(".")[0],
            "stock_name": name,
            "price": 100.0,
            "change_pct": 1.0,
            "dt_risk_verdict": verdict,
            "dt_entry_status": "triggered" if triggered else "watch",
            "dt_primary_setup": setup,
            "dt_orb": {"triggered": bool(triggered and setup == "orb")},
            "dt_tm": {"edge_pct": edge, "avg_R": 0.1 if edge >= 5 else -0.1, "p_target": 0.4, "p_stop": 0.3},
            "is_disposal": False,
            "dt_final_score": 80.0,
            "consensus_score": 80.0,
            "action": "sell" if verdict == "BLOCK" else "hold",
            "sentiment_score": 70,
        }

    def test_notification_pool_counts_match_page_buckets(self) -> None:
        a = self._pool_item("2330.TW", "台積電", "PASS", 6.0, triggered=True)
        b = self._pool_item("2317.TW", "鴻海", "WARN", 2.0)
        c = self._pool_item("2454.TW", "聯發科", "BLOCK", 8.0)
        d = self._pool_item("9999.TW", "測試股D", "BLOCK", 1.0)
        e = self._pool_item("8888.TW", "測試股E", "WARN", 7.0)
        comparison = {
            "available_industries": [],
            "active_snapshot": {"trade_date": "2026-12-05", "pick_count": 3},
            # Deliberately stale all_items-only counts: the notification must
            # ignore them and use the combined pool instead.
            "summary": {
                "dt_pass_count": 91, "dt_block_count": 92,
                "dt_positive_ev_count": 93, "dt_triggered_count": 94,
                "dt_covered_count": 3, "orange_highlight_count": 0,
            },
            "top35": [a],
            "top100": [a, b, c],
            "all_items": [a, b, c],
        }
        watchlist = {
            "watchlist_groups": [],
            "summary": {"pass_count": 0, "warn_count": 1, "block_count": 1, "buy_count": 0, "hold_count": 1, "sell_count": 2},
            "items": [a, d, e],
        }
        run_meta = {
            "trade_date": "2026-12-05",
            "run_label": "盤後完整 16:45",
            "ai_mode_label": "Groq 主力 + Gemini 備援",
            "pages_url": "https://changhus.github.io/daily-stock-analysis-tw/",
        }
        low_zone = {
            "status": "normal", "status_label": "正常",
            "pcr_day": 0.95, "pcr_5d_ma": 0.98, "oi_pcr": 0.51, "vix": None,
            "thresholds_provisional": True,
        }
        sell_list = [{
            "stock_code": "2454.TW", "base_code": "2454", "stock_name": "聯發科",
            "price": 100.0, "score": 30.0, "triggers": ["日線跌破 MA60"], "holdings_note": None,
        }]
        bundle = build_cloud_cockpit_bundle(
            comparison=comparison, watchlist=watchlist, run_meta=run_meta,
            low_zone=low_zone, buy_list=[], sell_list=sell_list,
        )
        md = format_cloud_notification_markdown(bundle)
        # Combined pool: A, B, C, D, E = 5; PASS 1, WARN 2, BLOCK 2, no_data 0, edge>=5: 3, triggered 1.
        self.assertIn("- 全池 5 檔（✅PASS 1 · ⚠️WARN 2 · ⛔攔截 2 · 📭缺資料 0 · ⚡已觸發 1 · ⏳高勝率優勢 3）", md)
        self.assertIn("- 一鍵選（全池）：0 檔 / 一鍵賣（全池）：1 檔", md)
        self.assertIn("VIX `缺資料`", md)
        self.assertNotIn("91", md)
        self.assertNotIn("92", md)
        self.assertNotIn("93", md)
        self.assertNotIn("94", md)


class TestPublishPagesLlmsTxt(unittest.TestCase):
    def test_copies_repo_root_llms_files_into_pages_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "pages"
            out_dir.mkdir()
            _publish_pages_llms_txt(out_dir)
            for name in ("llms.txt", "llms-full.txt"):
                copied = out_dir / name
                self.assertTrue(copied.is_file())
                self.assertEqual(
                    copied.read_text(encoding="utf-8"),
                    (Path(__file__).resolve().parent.parent / name).read_text(encoding="utf-8"),
                )
            self.assertIn("daily-stock-analysis-tw", (out_dir / "llms.txt").read_text(encoding="utf-8"))

    def test_missing_source_does_not_raise(self) -> None:
        # Best-effort publishing: missing repo-root files only log a warning.
        import scripts.run_cloud_cockpit as runner

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "pages"
            out_dir.mkdir()
            empty_root = Path(tmp) / "empty-root"
            empty_root.mkdir()
            original_root = runner.REPO_ROOT
            try:
                runner.REPO_ROOT = empty_root
                _publish_pages_llms_txt(out_dir)  # must not raise
            finally:
                runner.REPO_ROOT = original_root
            self.assertEqual(list(out_dir.iterdir()), [])


class TestKpiPoolReconciliation(unittest.TestCase):
    """Pool reconciliation (KPI 7-item fix) + new options + follow-system theme.

    Fixtures mirror the 2026-12-09 live run: four TWSE-listed PQC stocks
    (3529/5274/6245/6590) arriving as .TWO from the radar bridge, and
    3529.TWO carrying both a WARN verdict and a disposal flag.
    """

    def _radar_compare(self):
        # Method-local import: radar_compare_service pulls the full
        # storage/quote stack, which is heavy for thin environments.
        from src.services.radar_compare_service import (
            _canonical_tw_code,
            normalize_radar_import_json,
        )

        return _canonical_tw_code, normalize_radar_import_json

    def test_canonical_tw_code_twse_override_beats_stale_two(self) -> None:
        _canonical_tw_code, _ = self._radar_compare()
        # Verified TPEx 上櫃 (.TWO) stocks: 3529 力旺, 5274 信驊, 6245 立端, 6590 普鴻.
        # Stale .TW inputs must normalize to canonical .TWO so zero twins appear.
        for code in ("3529", "5274", "6245", "6590"):
            self.assertEqual(_canonical_tw_code(code), f"{code}.TWO")
            self.assertEqual(_canonical_tw_code(f"{code}.TWO"), f"{code}.TWO")
            self.assertEqual(_canonical_tw_code(f"{code}.TW"), f"{code}.TWO")
        # Controls keep their real market: 8415/6199 are TPEx-listed.
        self.assertEqual(_canonical_tw_code("8415"), "8415.TWO")
        self.assertEqual(_canonical_tw_code("6199"), "6199.TWO")
        self.assertEqual(_canonical_tw_code("2330"), "2330.TW")
        # Fail-open: unknown bare code falls back to the market hint.
        self.assertEqual(_canonical_tw_code("9999", "TWO"), "9999.TWO")
        self.assertEqual(_canonical_tw_code("9999"), "9999.TW")

    def test_normalize_radar_import_fixes_stale_suffixes(self) -> None:
        _, normalize_radar_import_json = self._radar_compare()
        bridge = {
            "schema_version": "radar_dsa_bridge.v1",
            "generated_at": "2026-12-09T08:22:10+08:00",
            "trade_date": "2026-12-08",
            "picks": [
                {"stock_code": "6245.TW", "name": "立端", "market": "TW", "score": 80.0},
                {"stock_code": "2330.TW", "name": "台積電", "market": "TW", "score": 88.0},
            ],
            "industry_top_picks": {
                "其他業": [{"stock_code": "6245.TW", "name": "立端", "market": "TW", "score": 80.0}],
            },
            "disposal_codes": ["3529.TW"],
            "notice_codes": [],
            "radar_watchlist": [
                {"code": "3529", "name": "力旺", "market": "TW", "groups": ["自選股4"]},
            ],
        }
        norm = normalize_radar_import_json(bridge)
        self.assertEqual([p["stock_code"] for p in norm["picks"]], ["6245.TWO", "2330.TW"])
        self.assertEqual(norm["disposal_codes"], ["3529.TWO"])
        self.assertEqual(
            [p["stock_code"] for p in norm["industry_top_picks"]["其他業"]], ["6245.TWO"]
        )

    def test_normalize_tw_code_simple_override(self) -> None:
        self.assertEqual(_normalize_tw_code_simple("3529"), "3529.TWO")
        self.assertEqual(_normalize_tw_code_simple("3529.TW"), "3529.TWO")
        self.assertEqual(_normalize_tw_code_simple("6245"), "6245.TWO")
        self.assertEqual(_normalize_tw_code_simple("8415"), "8415.TWO")
        self.assertEqual(_normalize_tw_code_simple("2330"), "2330.TW")

    def test_build_watchlist_board_dedups_suffix_twins(self) -> None:
        from src.services import watchlist_board_service as wbs

        with (
            mock.patch.object(wbs, "fetch_tw_mis_realtime_batch", return_value={}),
            mock.patch.object(wbs, "get_tw_valuation_table", return_value={}),
            mock.patch.object(wbs, "get_tw_mops_announcements_table", return_value={}),
            mock.patch.object(wbs, "_fetch_institutional_batch", return_value={}),
            mock.patch.object(wbs, "_query_local_db_snapshot", return_value=({}, {})),
            mock.patch.object(wbs, "get_task_queue") as mock_queue,
        ):
            mock_queue.return_value.list_pending_tasks.return_value = []
            board = wbs.build_watchlist_board(["3529.TWO", "3529.TW", "2330.TW"])
        codes = [it["stock_code"] for it in board["items"]]
        self.assertEqual(codes, ["3529.TWO", "2330.TW"])

    def _pool_fixture(self):
        # 3529.TWO is both WARN and disposal: the naive PASS+WARN+BLOCK
        # sum double-counts it; the disjoint partition must not.
        return {
            "all_items": [
                {"stock_code": "2330.TW", "dt_risk_verdict": "PASS"},
                {"stock_code": "3529.TWO", "dt_risk_verdict": "WARN", "is_disposal": True},
                {"stock_code": "2317.TW", "dt_risk_verdict": "BLOCK"},
                {"stock_code": "2454.TW", "is_disposal": False},
            ],
            "watchlist_items": [
                {"stock_code": "2330.TW", "dt_risk_verdict": "PASS"},
                {"stock_code": "2379.TW", "dt_risk_verdict": "WARN"},
            ],
        }

    def test_combined_pool_counts_disjoint_partition(self) -> None:
        pool = _combined_pool_counts(self._pool_fixture())
        self.assertEqual(pool["total"], 5)
        self.assertEqual(pool["pass"], 1)
        self.assertEqual(pool["warn"], 1)
        self.assertEqual(pool["block"], 2)
        self.assertEqual(pool["no_data"], 1)
        self.assertEqual(
            pool["pass"] + pool["warn"] + pool["block"] + pool["no_data"], pool["total"]
        )

    def test_notification_includes_no_data(self) -> None:
        bundle = dict(self._pool_fixture())
        bundle.update({"trade_date": "2026-12-08", "run_label": "test"})
        md = format_cloud_notification_markdown(bundle)
        self.assertIn("全池 5 檔", md)
        self.assertIn("📭缺資料 1", md)

    def test_bundle_pool_fields_and_industry_picks(self) -> None:
        comparison = {
            "summary": {"dt_covered_count": 3},
            "top35": [{"stock_code": "2330.TW"}],
            "top100": [{"stock_code": "2330.TW"}],
            "all_items": self._pool_fixture()["all_items"],
            "available_industries": ["半導體業"],
            "industry_top_picks": {
                "半導體業": [{"stock_code": "2330.TW", "code": "2330"}],
            },
        }
        watchlist = {"items": self._pool_fixture()["watchlist_items"], "summary": {}}
        bundle = build_cloud_cockpit_bundle(comparison=comparison, watchlist=watchlist)
        self.assertEqual(bundle["pool_total"], 5)
        self.assertEqual(bundle["pool_no_data"], 1)
        self.assertIn("半導體業", bundle["industry_top_picks"])

    def test_apply_daytrader_primary_layer_counts_match_arrays(self) -> None:
        all_items = [
            {"stock_code": f"100{i}.TW", "base_code": f"100{i}", "in_radar": True, "dsa_covered": True}
            for i in range(5)
        ]
        comparison = {
            "summary": {"top35_count": 5, "top100_count": 45},
            "top35": list(all_items),
            "top100": list(all_items),
            "all_items": list(all_items),
        }
        watchlist_board = {"items": [], "summary": {}}
        dt_results = {it["stock_code"]: {} for it in all_items}
        apply_daytrader_primary_layer(
            watchlist_board=watchlist_board, comparison=comparison, dt_results=dt_results
        )
        summary = comparison["summary"]
        self.assertEqual(summary["top35_count"], len(comparison["top35"]))
        self.assertEqual(summary["top100_count"], len(comparison["top100"]))
        # The pre-overwrite dual-covered count (45) is preserved, not lost.
        self.assertEqual(summary["dual_covered_count"], 45)

    def test_renderer_pool_labels_options_and_theme(self) -> None:
        comparison, watchlist, run_meta = TestCloudCockpitRenderer._sample_data(self)
        comparison["industry_top_picks"] = {
            "半導體業": [{"stock_code": "2330.TW", "code": "2330", "name": "台積電"}],
        }
        html_text = render_cloud_cockpit_html(
            comparison=comparison, watchlist=watchlist, run_meta=run_meta
        )
        # Part 1: pool labels, 缺資料 cell, footnote, clickable KPIs.
        self.assertIn("📭 缺資料", html_text)
        self.assertIn('id="pool-footnote"', html_text)
        self.assertIn("賣出任一觸發即入選，非 verdict 加總", html_text)
        # kpiCard renders data-kpi at runtime from its kpiKey argument.
        self.assertIn('data-kpi="', html_text)
        self.assertIn(', "nodata")', html_text)
        self.assertIn(', "top35")', html_text)
        self.assertIn("var c = String(it.stock_code || \"\").toUpperCase();", html_text)
        self.assertIn("nodata: items.filter", html_text)
        # Part 2: scope selector, chips, industry tag row, wall badge.
        # (chip/tag attributes are composed at runtime by chipBtn(), so
        # assert the call sites; runtime behaviour is covered by jsdom.)
        self.assertIn('data-scope="radar100"', html_text)
        self.assertIn("精選100檔", html_text)
        self.assertIn("Top 100（DSA）", html_text)
        self.assertIn('chipBtn("dualFilter", "warn"', html_text)
        self.assertIn('chipBtn("dualFilter", "sdl_bull"', html_text)
        self.assertIn('chipBtn("dualFilter", "sdl_insufficient"', html_text)
        self.assertIn('chipBtn("dualFilter", "bobo"', html_text)
        self.assertIn('class="industry-tag-row"', html_text)
        self.assertIn('data-ind-tag="', html_text)
        self.assertIn("sanDaoLiuBadge(it)", html_text)
        # Theme: light is the :root default; dark follows the system.
        self.assertIn("@media (prefers-color-scheme: dark)", html_text)
        self.assertIn("--bg: #f1f5f9;", html_text)
        self.assertIn('html[data-theme="dark"]', html_text)
        self.assertNotIn('<html lang="zh-Hant" data-theme="dark"', html_text)
        self.assertIn("function effectiveTheme()", html_text)
        self.assertIn("function svgThemeColors()", html_text)
        # Table mode: full-width table, hidden detail pane, compaction.
        # (isTableMode() / row-click behaviour is runtime JS, covered by
        # jsdom; assert the CSS + wiring strings here.)
        self.assertIn(".split-wrap.table {", html_text)
        self.assertIn(".split-wrap.table #detail-pane { display: none; }", html_text)
        self.assertIn(".table-wrap table.quant-table {", html_text)
        self.assertIn("function isTableMode()", html_text)
        self.assertIn('wrap.classList.toggle("table", isTableMode());', html_text)
        self.assertIn('var inTableRow = isTableMode()', html_text)
        # dview/wview toggles must re-apply the view mode (the table class
        # depends on dualView/wlView, not just viewMode).
        self.assertIn('state.dualView = b.getAttribute("data-dview"); applyViewMode();', html_text)
        self.assertIn('state.wlView = b.getAttribute("data-wview"); applyViewMode();', html_text)

    def test_quant_table_single_source_five_tier_design_system(self) -> None:
        html_text = render_cloud_cockpit_html(
            comparison={"all_items": [], "top35": [], "top100": [], "summary": {}},
            watchlist={"items": [], "summary": {}},
            run_meta={"trade_date": "2026-12-15"},
        )
        style_block = html_text.split("<style>", 1)[1].split("</style>", 1)[0]
        for token in ("--fs-name:", "--fs-kpi:", "--fs-num:", "--fs-th:", "--fs-badge:"):
            self.assertIn(token, style_block)
        # Legacy STK-12 !important override stack must not return.
        self.assertNotIn("/* STK-12", style_block)
        for ln in style_block.splitlines():
            if any(k in ln for k in (".table-wrap", ".quant-table", ".industry-tag-row")):
                self.assertNotIn("!important", ln, f"Forbidden !important in quant/industry CSS: {ln}")
        # Single-source structural contract: colgroup, grouped header row, sticky col, mobile rule.
        self.assertIn("<colgroup>", html_text)
        self.assertIn('class="th-grp-row"', html_text)
        self.assertIn("position: sticky; left: 0;", style_block)
        self.assertIn("@media (max-width: 768px)", style_block)
        self.assertIn("industry-tag-copy", html_text)
        # Zero inline font-size hacks inside renderHorizontalTable cells.
        tbl_fn = html_text.split("function renderHorizontalTable", 1)[1].split("function renderDualTable", 1)[0]
        self.assertNotIn("font-size:", tbl_fn)


if __name__ == "__main__":
    unittest.main()
