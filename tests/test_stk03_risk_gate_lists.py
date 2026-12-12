"""STK-03 regression tests: DSA-01 [P0] risk gate matrix, DSA-02 [P0] buy list price/RR validation, DSA-03/X-09/X-10 [P1] Top35/Top100 & legacy flag handling."""
from __future__ import annotations

import unittest

from scripts.run_cloud_cockpit import apply_daytrader_primary_layer
from src.services.buy_sell_list_service import build_buy_list
from src.services.day_trader_engine import evaluate_risk_gate
from src.services.radar_compare_service import compute_dual_engine_metrics, evaluate_orange_breakthrough


_CLEAN_DAILY = {"trend_regime": "uptrend", "down_streak": 0, "bias_ma5": 1.0, "ret_5d_pct": 2.0}
_CLEAN_ENTRY = {"status": "ready", "primary_setup": "breakout"}
_CLEAN_EXIT = {"valid": True, "target_r": 2.0, "risk_pct": 3.0}
_CLEAN_TM = {"avg_R": 0.3, "verdict_tier": "strong_target"}


class TestStk03RiskGateAndLists(unittest.TestCase):
    # ---- DSA-01 [P0] + X-10 [P1]: Risk Gate Verdict Matrix ----

    def test_dsa01_regulatory_notice_warn_must_not_block(self) -> None:
        """DSA-01 [P0]: Single notice (REGULATORY_NOTICE_WARN) MUST downgrade to WARN, never BLOCK."""
        gate = evaluate_risk_gate(
            daily=_CLEAN_DAILY,
            entry_info=_CLEAN_ENTRY,
            exit_plan=_CLEAN_EXIT,
            timemachine=_CLEAN_TM,
            is_disposal=False,
            is_notice=True,
            notice_count_5d=1,
            notice_count_10d=1,
            anti_trap={"severity": "warn", "risk_tags": ["REGULATORY_NOTICE_WARN"]},
        )
        self.assertEqual(gate["verdict"], "WARN")
        self.assertEqual(gate["block_reasons"], [])

    def test_dsa01_regulatory_alert_and_disposal_and_notice2_must_block(self) -> None:
        """DSA-01 [P0]: ONLY disposal / notice>=2 / REGULATORY_ALERT trigger regulatory BLOCK."""
        for label, kwargs in [
            ("disposal", {"is_disposal": True, "anti_trap": {"severity": "block", "risk_tags": ["REGULATORY_ALERT"]}}),
            ("notice_5d_2", {"notice_count_5d": 2, "anti_trap": {"severity": "block", "risk_tags": ["REGULATORY_ALERT"]}}),
            ("notice_10d_2", {"notice_count_10d": 2, "anti_trap": {"severity": "block", "risk_tags": ["REGULATORY_ALERT"]}}),
            ("tag_only", {"anti_trap": {"severity": "block", "risk_tags": ["REGULATORY_ALERT"]}}),
        ]:
            with self.subTest(case=label):
                gate = evaluate_risk_gate(
                    daily=_CLEAN_DAILY,
                    entry_info=_CLEAN_ENTRY,
                    exit_plan=_CLEAN_EXIT,
                    timemachine=_CLEAN_TM,
                    **kwargs,
                )
                self.assertEqual(gate["verdict"], "BLOCK")

    def test_dsa01_x10_severity_block_and_unknown_tags_never_pass(self) -> None:
        """DSA-01 [P0] / X-10 [P1]: severity=block without tags MUST BLOCK; unknown tag MUST WARN (never PASS)."""
        gate_blk = evaluate_risk_gate(
            daily=_CLEAN_DAILY,
            entry_info=_CLEAN_ENTRY,
            exit_plan=_CLEAN_EXIT,
            timemachine=_CLEAN_TM,
            anti_trap={"severity": "block", "risk_tags": []},
        )
        self.assertEqual(gate_blk["verdict"], "BLOCK")

        gate_unk = evaluate_risk_gate(
            daily=_CLEAN_DAILY,
            entry_info=_CLEAN_ENTRY,
            exit_plan=_CLEAN_EXIT,
            timemachine=_CLEAN_TM,
            anti_trap={"severity": "warn", "risk_tags": ["FUTURE_UNKNOWN_RULE"]},
        )
        self.assertEqual(gate_unk["verdict"], "WARN")
        self.assertTrue(any("FUTURE_UNKNOWN_RULE" in r for r in gate_unk["warn_reasons"]))

    def test_x10_explicit_empty_risk_tags_never_resurrects_legacy_flags(self) -> None:
        """X-10 [P1]: risk_tags=[] explicitly means clean; legacy flags must NOT be resurrected."""
        gate = evaluate_risk_gate(
            daily=_CLEAN_DAILY,
            entry_info=_CLEAN_ENTRY,
            exit_plan=_CLEAN_EXIT,
            timemachine=_CLEAN_TM,
            anti_trap={"severity": "none", "risk_tags": [], "flags": ["HIGH_MARGIN_RISK"]},
            anti_trap_status="ok",
        )
        self.assertEqual(gate["verdict"], "PASS")
        self.assertEqual(gate["anti_trap_flags"], [])

    # ---- DSA-02 [P0]: Buy List Price Position & Live RR Validation ----

    def _make_buy_candidate(
        self,
        *,
        code: str = "2330.TW",
        price: float = 100.0,
        stop: float = 95.0,
        target: float = 110.0,
        plan_target_r: float = 2.0,
        anti_trap_severity: str = "none",
        anti_trap_flags: list | None = None,
    ) -> dict:
        return {
            "stock_code": code,
            "base_code": code.split(".")[0],
            "stock_name": "測試股",
            "price": price,
            "dt_ma20": 40.0,
            "dt_ma60": 35.0,
            "dt_final_score": 82.0,
            "radar_turnover_m": 200.0,
            "dt_risk_verdict": "PASS",
            "is_disposal": False,
            "anti_trap_status": "ok",
            "anti_trap_severity": anti_trap_severity,
            "anti_trap_flags": [] if anti_trap_flags is None else anti_trap_flags,
            "dt_plan": {"stop": stop, "target": target, "target_r": plan_target_r},
        }

    def test_dsa02_buy_list_rejects_broken_stop_exceeded_target_and_low_live_rr(self) -> None:
        """DSA-02 [P0]: price<=stop, price>=target, and live RR < 1.5 MUST all be excluded from buy_list."""
        low_zone = {"status": "panic_zone", "status_label": "恐慌區"}
        san = {
            "1001.TW": {"formation": "bull"},
            "1002.TW": {"formation": "bull"},
            "1003.TW": {"formation": "bull"},
            "1004.TW": {"formation": "bull"},
            "1005.TW": {"formation": "bull"},
        }
        items = [
            # Case 1: price=50 <= stop=60 (already stopped out!) even though plan_target_r=2.0
            self._make_buy_candidate(code="1001.TW", price=50.0, stop=60.0, target=55.0, plan_target_r=2.0),
            # Case 2: price=120 >= target=110 (already past target!)
            self._make_buy_candidate(code="1002.TW", price=120.0, stop=95.0, target=110.0, plan_target_r=2.0),
            # Case 3: stop=90 < price=105 < target=115 -> live RR = 10/15 = 0.67 < 1.5 (even though plan_target_r=2.0)
            self._make_buy_candidate(code="1003.TW", price=105.0, stop=90.0, target=115.0, plan_target_r=2.0),
            # Case 4: X-09 severity=block with empty tags MUST be excluded
            self._make_buy_candidate(code="1004.TW", price=100.0, stop=95.0, target=110.0, anti_trap_severity="block", anti_trap_flags=[]),
            # Case 5: Valid stop=95 < price=100 < target=110 -> live RR = 10/5 = 2.0 >= 1.5 -> PASS
            self._make_buy_candidate(code="1005.TW", price=100.0, stop=95.0, target=110.0, plan_target_r=2.0),
        ]
        res = build_buy_list(items, san_dao_liu_by_code=san, low_zone=low_zone)
        self.assertEqual([x["stock_code"] for x in res], ["1005.TW"])
        self.assertAlmostEqual(res[0]["risk_reward"], 2.0, places=2)

    # ---- DSA-03 / X-09 [P1]: Top35/Top100 & Consensus/Orange Exclude BLOCK & No-Verdict ----

    def test_dsa03_top35_excludes_block_and_no_verdict_items(self) -> None:
        """DSA-03 [P1]: 30 PASS + 10 BLOCK + 5 no-verdict -> Top35 MUST contain ONLY the 30 PASS (0 BLOCK, 0 no-verdict)."""
        all_items = []
        dt_results = {}
        for i in range(30):
            sc = f"{2000 + i}.TW"
            all_items.append({"stock_code": sc, "base_code": f"{2000 + i}", "is_disposal": False, "radar_score": 80.0})
            dt_results[sc] = {
                "scoring": {"final_score": 80.0, "action": "buy", "action_label": "買進"},
                "risk_gate": {"verdict": "PASS", "label": "通過", "block_reasons": [], "warn_reasons": [], "anti_trap_flags": [], "anti_trap_severity": "none"},
                "entry": {"status": "ready", "primary_setup": "breakout"},
                "exit_plan": {"valid": True, "entry": 100.0, "stop": 95.0, "target": 110.0, "target_r": 2.0},
                "daily": {},
            }
        for i in range(10):
            sc = f"{3000 + i}.TW"
            all_items.append({"stock_code": sc, "base_code": f"{3000 + i}", "is_disposal": False, "radar_score": 95.0})
            dt_results[sc] = {
                "scoring": {"final_score": 95.0, "action": "avoid", "action_label": "避開"},
                "risk_gate": {"verdict": "BLOCK", "label": "擋下", "block_reasons": ["注意股警戒"], "warn_reasons": [], "anti_trap_flags": ["REGULATORY_ALERT"], "anti_trap_severity": "block"},
                "entry": {"status": "avoid"},
                "exit_plan": {"valid": False},
                "daily": {},
            }
        for i in range(5):
            sc = f"{4000 + i}.TW"
            all_items.append({"stock_code": sc, "base_code": f"{4000 + i}", "is_disposal": False, "radar_score": 90.0})

        comparison = {"all_items": all_items, "summary": {}}
        watchlist_board = {"items": [], "summary": {}}
        apply_daytrader_primary_layer(watchlist_board=watchlist_board, comparison=comparison, dt_results=dt_results)

        top35 = comparison["top35"]
        self.assertEqual(len(top35), 30)
        self.assertTrue(all(x.get("dt_risk_verdict") == "PASS" for x in top35))

    def test_x09_non_disposal_regulatory_block_vetoes_consensus_and_orange(self) -> None:
        """X-09 [P1]: Non-disposal notice>=2 BLOCK MUST receive veto_disposal tier & orange_highlight=False."""
        score, tier, _ = compute_dual_engine_metrics(
            radar_score=90.0,
            dsa_score=85,
            dsa_action="buy",
            bias_ma5=2.0,
            is_disposal=False,
            is_regulatory_block=True,
        )
        self.assertEqual(tier, "veto_disposal")
        self.assertLessEqual(score, 35.0)

        orange = evaluate_orange_breakthrough(
            price_up_streak=4,
            radar_score=90.0,
            is_disposal=False,
            is_blocked=True,
            risk_reward_ratio=2.5,
            rev_yoy=50.0,
            rev_cum_yoy=40.0,
        )
        self.assertFalse(orange["orange_highlight"])


if __name__ == "__main__":
    unittest.main()
