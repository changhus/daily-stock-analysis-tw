# -*- coding: utf-8 -*-
"""Deterministic offline tests for one-click buy / sell list builders."""

from __future__ import annotations

import unittest

from src.services.buy_sell_list_service import build_buy_list, build_sell_list

_PANIC_ZONE = {"status": "panic_zone", "status_label": "恐慌區", "vix": 28.0}
_NORMAL_ZONE = {"status": "normal", "status_label": "正常", "vix": 18.0}
_BULL_TREND = {
    "bars": 260, "price": 110.0, "ma20": 105.0, "ma60": 102.0, "ma240": 98.0,
    "formation": "bull", "formation_label": "多頭排列",
    "above_ma60": True, "above_ma240": True, "reclaimed_ma240": True, "broke_below_ma60": False,
}
_BEAR_TREND = {
    "bars": 260, "price": 90.0, "ma20": 95.0, "ma60": 98.0, "ma240": 102.0,
    "formation": "bear", "formation_label": "空頭排列",
    "above_ma60": False, "above_ma240": False, "reclaimed_ma240": False, "broke_below_ma60": True,
}


def _buy_candidate(**overrides):
    item = {
        "stock_code": "2330.TW", "base_code": "2330", "stock_name": "台積電",
        "price": 110.0, "dt_final_score": 75.0, "dt_ma20": 105.0, "dt_ma60": 100.0,
        "radar_turnover_m": 1200.0,
        # STK-04: target 130 makes live RR=(130-110)/(110-100)=2.0, matching
        # target_r/assertion (122 gave live RR 1.2 < 1.5 and failed at HEAD).
        "dt_plan": {"entry": 108.0, "stop": 100.0, "target": 130.0, "target_r": 2.0},
        "risk_reward_ratio": 2.0,
        # STK-04 matrix row 1: only explicit ok may enter the buy list.
        "anti_trap_status": "ok",
    }
    item.update(overrides)
    return item


class TestBuyList(unittest.TestCase):
    def test_all_three_layers_pass(self) -> None:
        result = build_buy_list(
            [_buy_candidate()],
            san_dao_liu_by_code={"2330.TW": _BULL_TREND},
            low_zone=_PANIC_ZONE,
        )
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["stock_code"], "2330.TW")
        self.assertAlmostEqual(result[0]["risk_reward"], 2.0)
        self.assertTrue(any("三層" in r or "市場層" in r for r in result[0]["reasons"]))

    def test_market_layer_gate_blocks_without_low_zone(self) -> None:
        result = build_buy_list(
            [_buy_candidate()],
            san_dao_liu_by_code={"2330.TW": _BULL_TREND},
            low_zone=_NORMAL_ZONE,
        )
        self.assertEqual(result, [])

    def test_missing_stop_or_low_rr_blocks(self) -> None:
        no_plan = _buy_candidate(dt_plan={"entry": 108.0, "stop": None, "target": None, "target_r": None})
        no_plan.pop("risk_reward_ratio", None)
        result = build_buy_list(
            [no_plan],
            san_dao_liu_by_code={"2330.TW": _BULL_TREND},
            low_zone=_PANIC_ZONE,
        )
        self.assertEqual(result, [])
        low_rr = _buy_candidate(dt_plan={"entry": 108.0, "stop": 100.0, "target": 112.0, "target_r": 1.2})
        low_rr["risk_reward_ratio"] = 1.2
        result = build_buy_list(
            [low_rr],
            san_dao_liu_by_code={"2330.TW": _BULL_TREND},
            low_zone=_PANIC_ZONE,
        )
        self.assertEqual(result, [])

    def test_bear_formation_blocks(self) -> None:
        result = build_buy_list(
            [_buy_candidate(price=90.0, dt_ma20=95.0, dt_ma60=98.0)],
            san_dao_liu_by_code={"2330.TW": _BEAR_TREND},
            low_zone=_PANIC_ZONE,
        )
        self.assertEqual(result, [])


class TestSellList(unittest.TestCase):
    def test_broke_below_ma60_triggers(self) -> None:
        result = build_sell_list(
            [_buy_candidate(price=90.0)],
            san_dao_liu_by_code={"2330.TW": _BEAR_TREND},
            low_zone=_NORMAL_ZONE,
        )
        self.assertEqual(len(result), 1)
        self.assertTrue(any("跌破小綠" in t for t in result[0]["triggers"]))

    def test_stop_loss_trigger(self) -> None:
        result = build_sell_list(
            [_buy_candidate(price=99.0)],
            san_dao_liu_by_code={"2330.TW": _BULL_TREND},
            low_zone=_NORMAL_ZONE,
        )
        self.assertEqual(len(result), 1)
        self.assertTrue(any("停損觸發" in t for t in result[0]["triggers"]))

    def test_vix_extreme_plus_losing_holdings_triggers(self) -> None:
        holdings = [{"code": "2330.TW", "buy_price": 120.0, "shares": 1000}]
        result = build_sell_list(
            [_buy_candidate(price=110.0, dt_ma20=105.0, dt_ma60=100.0)],
            san_dao_liu_by_code={"2330.TW": _BULL_TREND},
            low_zone={"status": "normal", "status_label": "正常", "vix": 32.0},
            holdings_lots=holdings,
        )
        self.assertEqual(len(result), 1)
        self.assertTrue(any("VIX" in t for t in result[0]["triggers"]))

    def test_no_trigger_returns_empty(self) -> None:
        result = build_sell_list(
            [_buy_candidate()],
            san_dao_liu_by_code={"2330.TW": _BULL_TREND},
            low_zone=_NORMAL_ZONE,
        )
        self.assertEqual(result, [])


if __name__ == "__main__":
    unittest.main()
