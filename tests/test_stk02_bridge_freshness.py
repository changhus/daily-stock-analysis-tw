"""STK-02 P0 regression tests (DSA side): X-01 watchlist anti_trap bridge, X-02 fail-visible unavailable status, X-03/DSA-12 stale trade_date gate."""
from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone, timedelta

from src.services.cloud_cockpit_renderer import render_cloud_cockpit_html
from src.services.day_trader_engine import evaluate_risk_gate
from src.services.radar_compare_service import (
    evaluate_radar_snapshot_freshness,
    extract_shared_watchlist,
    normalize_radar_import_json,
)
from src.services.radar_html_bridge import parse_radar_html_to_bridge_raw

_TPE = timezone(timedelta(hours=8))


class TestStk02DsaBridgeAndFreshness(unittest.TestCase):
    def test_x01_html_bridge_preserves_watchlist_only_anti_trap_and_status(self) -> None:
        """X-01: Watchlist-only stock BLOCK anti_trap inside STOCK_SERIES must NOT be dropped by HTML bridge."""
        screener_ind = {
            "all": [
                {
                    "code": "2330",
                    "name": "台積電",
                    "market": "TW",
                    "score": 85.0,
                    "anti_trap": {"code": "2330", "severity": "none", "risk_tags": []},
                }
            ]
        }
        bridge_meta = {
            "trade_date": "2026-12-11",
            "generated_at": "2026-12-11 16:30:00",
            "anti_trap_status": "partial",
            "anti_trap_source_status": {"pledge": {"status": "partial"}},
        }
        stock_series = {
            "6199.TWO": {
                "name": "天品",
                "ohlc": [[100.0, 102.0, 99.0, 101.0]],
                "anti_trap": {
                    "code": "6199",
                    "severity": "block",
                    "is_disposal": True,
                    "risk_tags": ["REGULATORY_ALERT"],
                    "risk_data_date": "2026-12-11",
                },
            }
        }
        html = (
            "<script>\n"
            f"var SCREENER_INDUSTRIES = {json.dumps(screener_ind, ensure_ascii=False)};\n"
            f"var SCREENER_BRIDGE_META = {json.dumps(bridge_meta, ensure_ascii=False)};\n"
            f"var STOCK_SERIES = {json.dumps(stock_series, ensure_ascii=False)};\n"
            'var TRADE_DATE = "2026-12-11";\n'
            "</script>"
        )
        raw = parse_radar_html_to_bridge_raw(html)
        self.assertIn("6199.TWO", raw["anti_trap_by_code"])
        self.assertEqual(raw["anti_trap_by_code"]["6199.TWO"]["severity"], "block")
        self.assertEqual(raw["radar_series_by_code"]["6199.TWO"]["anti_trap"]["severity"], "block")
        self.assertEqual(raw["anti_trap_status"], "partial")

    def test_x01_json_bridge_maps_watchlist_and_reconstructs_groups(self) -> None:
        """X-01: Radar typed JSON `watchlist` key must be preserved as `radar_watchlist` + `watchlist_groups`."""
        raw_json = {
            "schema_version": "radar_dsa_bridge.v1",
            "trade_date": "2026-12-11",
            "generated_at": "2026-12-11T16:30:00+08:00",
            "picks": [{"code": "2330", "name": "台積電", "market": "TW", "score": 88.0}],
            "watchlist": [
                {"code": "6199", "name": "天品", "market": "TWO", "groups": ["自選股1", "觀察"]},
                {"code": "2330", "name": "台積電", "market": "TW", "group": "自選股1"},
            ],
            "anti_trap_by_code": {
                "6199.TWO": {"severity": "block", "is_disposal": True, "risk_tags": ["REGULATORY_ALERT"]}
            },
            "anti_trap_status": "ok",
        }
        norm = normalize_radar_import_json(raw_json)
        wl = extract_shared_watchlist(norm)
        self.assertEqual(len(wl), 2)
        self.assertEqual(wl[0]["stock_code"], "6199.TWO")
        self.assertEqual(norm["watchlist_groups"], ["自選股1", "觀察"])
        self.assertEqual(norm["anti_trap_by_code"]["6199.TWO"]["severity"], "block")

    def test_x02_risk_gate_unavailable_status_never_silently_passes(self) -> None:
        """X-02: When Radar anti_trap_status=='unavailable', DSA risk gate MUST NOT return PASS."""
        gate = evaluate_risk_gate(
            daily={"trend_regime": "uptrend", "down_streak": 0, "bias_ma5": 1.0, "ret_5d_pct": 2.0},
            entry_info={"status": "ready", "primary_setup": "breakout"},
            exit_plan={"valid": True, "target_r": 2.0, "risk_pct": 3.0},
            timemachine={"avg_R": 0.3, "verdict_tier": "strong_target"},
            anti_trap=None,
            anti_trap_status="unavailable",
        )
        self.assertEqual(gate["verdict"], "WARN")
        self.assertTrue(any("風控資料缺失" in r for r in gate["warn_reasons"]))

    def test_x03_dsa12_stale_trade_date_gate_and_renderer_banner(self) -> None:
        """X-03 / DSA-12: Afternoon session consuming previous day's snapshot must flag stale + render banner."""
        now_afternoon = datetime(2026, 12, 11, 16, 45, tzinfo=_TPE)  # Friday 16:45 Taipei
        res_stale = evaluate_radar_snapshot_freshness(
            "2026-12-10",
            now_tpe=now_afternoon,
            run_label="盤後完整 16:45",
            sync_failed=True,
        )
        self.assertTrue(res_stale["is_stale"])
        self.assertEqual(res_stale["expected_trade_date"], "2026-12-11")
        self.assertEqual(res_stale["weekday_lag"], 1)

        # Morning session consuming previous weekday (T-1) is expected & NOT stale
        now_morning = datetime(2026, 12, 11, 11, 30, tzinfo=_TPE)
        res_morning = evaluate_radar_snapshot_freshness(
            "2026-12-10",
            now_tpe=now_morning,
            run_label="盤中即時 11:30",
            sync_failed=False,
        )
        self.assertFalse(res_morning["is_stale"])

        html = render_cloud_cockpit_html(
            comparison={"all_items": [], "top35": [], "top100": [], "summary": {}},
            watchlist={"items": [], "summary": {}},
            run_meta={
                "trade_date": "2026-12-10",
                "radar_stale": True,
                "radar_stale_reason": res_stale["reason"],
                "anti_trap_status": "unavailable",
            },
        )
        self.assertIn('data-radar-stale="true"', html)
        self.assertIn('data-anti-trap-status="unavailable"', html)


if __name__ == "__main__":
    unittest.main()
