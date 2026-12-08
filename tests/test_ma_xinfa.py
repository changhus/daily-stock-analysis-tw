# -*- coding: utf-8 -*-
"""Deterministic offline tests for the Ma Xinfa (馬克羊心法) service."""

from __future__ import annotations

import unittest

from src.services.ma_xinfa_service import (
    BO_BO_CAO_WARNING,
    build_ma_tui_tui,
    build_ma_xinfa_payload,
    evaluate_bo_bo_cao,
    evaluate_margin_gate,
)

_PASSING_MARGIN = {
    "date": "2026-12-07",
    "maintenance_ratio": 125.5,
    "maintenance_ratio_date": "2026-12-07",
    "margin_amount_twd": 4_200_000_000_000.0,
    "margin_5d_change_pct": -6.2,
    "taiex_change_pct": -5.07,
    "taiex_date": "2026-12-07",
    "limit_down_day": False,
    "errors": [],
}
_LIMIT_DOWN_MARGIN = dict(_PASSING_MARGIN, taiex_change_pct=-9.7, limit_down_day=True)


def _passing_gate():
    return evaluate_margin_gate(_PASSING_MARGIN)


def _stock(**overrides):
    item = {
        "stock_code": "2330.TW",
        "base_code": "2330",
        "stock_name": "台積電",
        "radar_industry": "半導體業",
        "radar_pe": 14.0,
        "radar_rev_yoy": 25.0,
    }
    item.update(overrides)
    return item


class TestMarginGate(unittest.TestCase):
    def test_passing_gate(self) -> None:
        gate = _passing_gate()
        self.assertTrue(gate["passed"])
        self.assertEqual(gate["status"], "pass")
        self.assertAlmostEqual(gate["maintenance_ratio"], 125.5)
        self.assertAlmostEqual(gate["margin_5d_change_pct"], -6.2)

    def test_ratio_above_130_fails(self) -> None:
        gate = evaluate_margin_gate(dict(_PASSING_MARGIN, maintenance_ratio=159.44))
        self.assertFalse(gate["passed"])
        self.assertEqual(gate["status"], "not_triggered")

    def test_small_decline_fails(self) -> None:
        gate = evaluate_margin_gate(dict(_PASSING_MARGIN, margin_5d_change_pct=-2.1))
        self.assertFalse(gate["passed"])

    def test_missing_data_is_insufficient_not_pass(self) -> None:
        gate = evaluate_margin_gate({})
        self.assertFalse(gate["passed"])
        self.assertEqual(gate["status"], "insufficient_data")
        gate2 = evaluate_margin_gate(None)
        self.assertFalse(gate2["passed"])
        gate3 = evaluate_margin_gate({"maintenance_ratio": 120.0})
        self.assertFalse(gate3["passed"])
        self.assertEqual(gate3["status"], "insufficient_data")


class TestBoBoCao(unittest.TestCase):
    def test_all_three_gates_pass(self) -> None:
        flag = evaluate_bo_bo_cao(_stock(), _passing_gate(), "2026-12-08")
        self.assertTrue(flag["eligible"])
        self.assertEqual(flag["gates"], {"market": True, "season": True, "stock": True})
        self.assertIn("125.50%", flag["title"])
        self.assertIn("本益比 14.0", flag["title"])
        self.assertIn("代理 forward PE", flag["title"])
        self.assertEqual(flag["warning"], BO_BO_CAO_WARNING)

    def test_market_gate_blocks(self) -> None:
        gate = evaluate_margin_gate(dict(_PASSING_MARGIN, maintenance_ratio=159.44))
        flag = evaluate_bo_bo_cao(_stock(), gate, "2026-12-08")
        self.assertFalse(flag["eligible"])
        self.assertFalse(flag["gates"]["market"])

    def test_non_december_blocks(self) -> None:
        flag = evaluate_bo_bo_cao(_stock(), _passing_gate(), "2026-11-08")
        self.assertFalse(flag["eligible"])
        self.assertFalse(flag["gates"]["season"])
        self.assertTrue(flag["gates"]["market"])
        self.assertTrue(flag["gates"]["stock"])

    def test_high_pe_blocks(self) -> None:
        flag = evaluate_bo_bo_cao(_stock(radar_pe=28.0), _passing_gate(), "2026-12-08")
        self.assertFalse(flag["eligible"])
        self.assertFalse(flag["gates"]["stock"])

    def test_missing_pe_blocks_without_inventing(self) -> None:
        item = _stock()
        del item["radar_pe"]
        flag = evaluate_bo_bo_cao(item, _passing_gate(), "2026-12-08")
        self.assertFalse(flag["eligible"])

    def test_negative_rev_yoy_blocks(self) -> None:
        flag = evaluate_bo_bo_cao(_stock(radar_rev_yoy=-3.0), _passing_gate(), "2026-12-08")
        self.assertFalse(flag["eligible"])

    def test_optoelectronics_dream_stock_excluded(self) -> None:
        # 光通訊 names sit in 光電業: excluded even with a low PE.
        flag = evaluate_bo_bo_cao(
            _stock(radar_industry="光電業", radar_pe=12.0), _passing_gate(), "2026-12-08"
        )
        self.assertFalse(flag["eligible"])
        self.assertFalse(flag["gates"]["stock"])

    def test_passive_components_included(self) -> None:
        flag = evaluate_bo_bo_cao(
            _stock(radar_industry="電子零組件業", radar_pe=11.0, radar_rev_yoy=8.0),
            _passing_gate(),
            "2026-12-08",
        )
        self.assertTrue(flag["eligible"])

    def test_non_electronics_chain_excluded(self) -> None:
        flag = evaluate_bo_bo_cao(
            _stock(radar_industry="航運業", radar_pe=8.0), _passing_gate(), "2026-12-08"
        )
        self.assertFalse(flag["eligible"])

    def test_etf_excluded(self) -> None:
        flag = evaluate_bo_bo_cao(
            _stock(base_code="0050", stock_code="0050.TW"), _passing_gate(), "2026-12-08"
        )
        self.assertFalse(flag["eligible"])

    def test_missing_margin_gate_blocks(self) -> None:
        flag = evaluate_bo_bo_cao(_stock(), None, "2026-12-08")
        self.assertFalse(flag["eligible"])
        self.assertFalse(flag["gates"]["market"])


class TestMaTuiTui(unittest.TestCase):
    def test_no_realtime_feed_ever(self) -> None:
        card = build_ma_tui_tui(_PASSING_MARGIN)
        self.assertFalse(card["realtime_feed_available"])
        self.assertEqual(card["status"], "待即時報價")
        self.assertIn("尚未接入", card["feed_note"])
        self.assertIn("50～60 點", card["trigger_a"])
        self.assertIn("必歸零", card["trigger_b"])
        self.assertIn("10 點", card["trigger_b"])
        self.assertIn("不保證獲利", " ".join(card["risk_notes"]))
        self.assertFalse(card["limit_down_day"])
        self.assertIn("未出現跌停日", card["limit_down_line"])

    def test_limit_down_day_flagged_after_the_fact(self) -> None:
        card = build_ma_tui_tui(_LIMIT_DOWN_MARGIN)
        self.assertTrue(card["limit_down_day"])
        self.assertEqual(card["limit_down_date"], "2026-12-07")
        self.assertIn("出現過跌停日", card["limit_down_line"])
        self.assertIn("不代表當下可交易", card["limit_down_line"])

    def test_missing_data_degrades_honestly(self) -> None:
        card = build_ma_tui_tui({})
        self.assertFalse(card["realtime_feed_available"])
        self.assertIn("無法判定", card["limit_down_line"])
        payload = build_ma_xinfa_payload({}, None, 0, "2026-12-08")
        self.assertEqual(payload["bo_bo_cao_count"], 0)
        self.assertEqual(payload["margin"]["status"], "insufficient_data")


if __name__ == "__main__":
    unittest.main()
