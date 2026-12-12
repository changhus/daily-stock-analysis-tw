from __future__ import annotations

import unittest
from src.services.buy_sell_list_service import build_buy_list, build_sell_list
from src.services.cloud_cockpit_renderer import build_cloud_cockpit_bundle, render_cloud_cockpit_html
from src.services.day_trader_engine import evaluate_risk_gate


def _healthy_daily() -> dict:
    return {
        "trend_regime": "uptrend",
        "down_streak": 0,
        "bias_ma5": 1.2,
        "ret_5d_pct": 2.5,
    }


def _healthy_entry() -> dict:
    return {"status": "triggered", "primary_setup": "breakout"}


def _healthy_exit() -> dict:
    return {"valid": True, "target_r": 2.1, "risk_pct": 3.5}


class TestAntiTrapV2RiskGateAndContract(unittest.TestCase):
    """End-to-end v2.0 contract tests for DSA Risk Gate, Buy/Sell Lists & Cockpit Renderer."""

    def test_6199_v2_decimal_10d_notice_vetoes_to_block_and_formats_pct(self) -> None:
        """6199 real 2026-12-09 fixture: n10=2 -> BLOCK, decimal 0.2090 prints 20.90% (NOT 0.21%), risk_tags without flags."""
        at_6199 = {
            "code": "6199",
            "risk_tags": ["REGULATORY_ALERT", "HIGH_MARGIN_RISK", "HIGH_PLEDGE_RISK", "SUSPECTED_FAKE_FOREIGN"],
            # Intentionally omit legacy `flags` to verify v2.0 `risk_tags` primary contract!
            "severity": "block",
            "risk_data_date": "2026-12-09",
            "data_freshness": {
                "margin_date": "2026-12-09",
                "notice_date": "2026-12-08",
                "pledge_month": "2026-10",
                "broker_csv_loaded": False,
            },
            "is_disposal": False,
            "notice_count_5d": 1,
            "notice_count_10d": 2,
            "notice_reasons": ["第十款"],
            "margin_utilization_rate": 0.2090,
            "margin_5d_change": 0.1432,
            "margin_balance_lots": 3338,
            "director_pledge_ratio": 0.2532,
            "related_pledge_ratio": None,
            "foreign_5d_buy_share": 0.1205,
        }
        gate = evaluate_risk_gate(
            daily=_healthy_daily(),
            entry_info=_healthy_entry(),
            exit_plan=_healthy_exit(),
            timemachine=None,
            notice_count_5d=1,
            notice_count_10d=2,
            anti_trap=at_6199,
        )
        self.assertEqual(gate["verdict"], "BLOCK")
        self.assertTrue(any("近 10 日列入 2 次" in r for r in gate["block_reasons"]))
        # Verify decimal 0.2090 -> 20.90% (never 0.21%) and pledge month 2026-10 present
        self.assertTrue(any("20.90%" in r for r in gate["warn_reasons"]))
        self.assertTrue(any("2026-10" in r for r in gate["warn_reasons"]))
        self.assertTrue(any("疑似假外資拉抬" in r for r in gate["warn_reasons"]))

    def test_6782_v2_chairman_related_pledge_stays_warn_and_kept_in_buy_list(self) -> None:
        """6782 real 2026-12-09 fixture: chairman_related=0.4308 -> WARN, NO HIGH_MARGIN_RISK, retained in buy_list with pledge_month."""
        at_6782 = {
            "code": "6782",
            "risk_tags": ["RELATED_PLEDGE_RISK"],
            "severity": "warn",
            "risk_data_date": "2026-12-09",
            "data_freshness": {
                "margin_date": "2026-12-09",
                "notice_date": "2026-12-09",
                "pledge_month": "2026-10",
                "broker_csv_loaded": False,
            },
            "margin_utilization_rate": 0.0197,
            "margin_5d_change": 0.1604,
            "margin_balance_lots": 311,
            "director_pledge_ratio": 0.0,
            "related_pledge_ratio": 0.2513,
            "chairman_related_pledge_ratio": 0.4308,
            "badges": [{"key": "trap_pledge_w", "label": "⚠️關係人質押43%(2026-10)", "tone": "warn", "tip": "董事長關係人 43.1%"}],
        }
        gate = evaluate_risk_gate(
            daily=_healthy_daily(),
            entry_info=_healthy_entry(),
            exit_plan=_healthy_exit(),
            timemachine=None,
            anti_trap=at_6782,
        )
        self.assertEqual(gate["verdict"], "WARN")
        self.assertEqual(gate["block_reasons"], [])
        self.assertTrue(any("43.1%" in r and "2026-10" in r for r in gate["warn_reasons"]))

        # Buy list: 6199 BLOCK excluded, 6782 WARN retained WITH risk_tags, badges & pledge_month!
        items = [
            {
                "stock_code": "6199.TWO",
                "base_code": "6199",
                "stock_name": "天品",
                "price": 181.5,
                "dt_ma20": 160.0,
                "dt_ma60": 130.0,
                "dt_final_score": 82.0,
                "radar_turnover_m": 1116.0,
                "stop_loss": 168.0,
                "take_profit": 215.0,
                "risk_reward_ratio": 2.4,
                "dt_risk_verdict": "BLOCK",
                "anti_trap": {"risk_tags": ["REGULATORY_ALERT"], "severity": "block"},
            },
            {
                "stock_code": "6782.TW",
                "base_code": "6782",
                "stock_name": "視陽",
                "price": 337.5,
                "dt_ma20": 310.0,
                "dt_ma60": 290.0,
                "dt_final_score": 80.0,
                "radar_turnover_m": 305.0,
                "stop_loss": 315.0,
                "take_profit": 390.0,
                "risk_reward_ratio": 2.3,
                "dt_risk_verdict": "WARN",
                "anti_trap_status": "ok",
                "anti_trap": at_6782,
            },
        ]
        sdl = {
            "6199.TWO": {"formation": "bull", "formation_label": "多頭排列"},
            "6782.TW": {"formation": "bull", "formation_label": "多頭排列"},
        }
        buys = build_buy_list(items, san_dao_liu_by_code=sdl, low_zone={"status": "panic_zone", "status_label": "恐慌區"})
        self.assertEqual([b["stock_code"] for b in buys], ["6782.TW"])
        self.assertEqual(buys[0]["risk_tags"], ["RELATED_PLEDGE_RISK"])
        self.assertEqual(buys[0]["pledge_month"], "2026-10")
        self.assertEqual(len(buys[0]["anti_trap_badges"]), 1)

    def test_daytrade_pump_trace_and_all_six_warn_tags_stay_warn(self) -> None:
        """All 6 non-regulatory v2.0 tags downgrade PASS -> WARN (never BLOCK), including DAYTRADE_PUMP_TRACE."""
        at_all_warn = {
            "risk_tags": [
                "HIGH_PLEDGE_RISK",
                "RELATED_PLEDGE_RISK",
                "HIGH_MARGIN_RISK",
                "SUSPECTED_FAKE_FOREIGN",
                "BLACKLIST_BROKER_DUMP",
                "DAYTRADE_PUMP_TRACE",
            ],
            "severity": "warn",
            "risk_data_date": "2026-12-09",
            "data_freshness": {"pledge_month": "2026-10", "broker_csv_loaded": True},
            "margin_utilization_rate": 0.2008,
            "margin_5d_change": 0.25,
            "director_pledge_ratio": 0.25,
            "related_pledge_ratio": 0.45,
            "daytrade_ratio": 0.7929,
            "upper_shadow_ratio": 0.6296,
            "amplitude": 0.1195,
            "blacklist_brokers_hit": ["凱基-台北"],
        }
        gate = evaluate_risk_gate(
            daily=_healthy_daily(),
            entry_info=_healthy_entry(),
            exit_plan=_healthy_exit(),
            timemachine=None,
            anti_trap=at_all_warn,
        )
        self.assertEqual(gate["verdict"], "WARN")
        self.assertEqual(gate["block_reasons"], [])
        self.assertTrue(any("當沖拉抬痕跡" in r and "79.3%" in r for r in gate["warn_reasons"]))
        self.assertTrue(any("20.08%" in r for r in gate["warn_reasons"]))
        self.assertTrue(any("凱基-台北" in r for r in gate["warn_reasons"]))

        # Standalone DAYTRADE_PUMP_TRACE MUST downgrade PASS -> WARN (never leak PASS)
        gate_d3 = evaluate_risk_gate(
            daily=_healthy_daily(),
            entry_info=_healthy_entry(),
            exit_plan=_healthy_exit(),
            timemachine=None,
            anti_trap={"risk_tags": ["DAYTRADE_PUMP_TRACE"], "daytrade_ratio": 0.62},
        )
        self.assertEqual(gate_d3["verdict"], "WARN")
        self.assertTrue(any("當沖拉抬痕跡" in r for r in gate_d3["warn_reasons"]))

    def test_cockpit_html_contains_v2_static_risk_store_and_direct_pledge_month(self) -> None:
        """§5 + §5.1: Cockpit HTML includes STATIC_RISK_BY_CODE, initStaticRiskStore, risk-badge-container & pledge_month."""
        item = {
            "stock_code": "6245.TWO",
            "base_code": "6245",
            "stock_name": "立端",
            "price": 115.0,
            "change_pct": 1.77,
            "dt_score": 45.0,
            "dt_risk_verdict": "BLOCK",
            "anti_trap_severity": "block",
            "anti_trap_flags": ["REGULATORY_ALERT", "HIGH_MARGIN_RISK", "DAYTRADE_PUMP_TRACE"],
            "anti_trap_badges": [
                {"key": "trap_reg", "label": "⛔注意×3", "tone": "block", "tip": "近5日3次"},
                {"key": "trap_daytrade", "label": "⚠️當沖拉抬痕跡", "tone": "warn", "tip": "當沖79.3%"},
            ],
            "anti_trap": {
                "risk_tags": ["REGULATORY_ALERT", "HIGH_MARGIN_RISK", "DAYTRADE_PUMP_TRACE"],
                "severity": "block",
                "risk_data_date": "2026-12-09",
                "data_freshness": {"margin_date": "2026-12-09", "notice_date": "2026-12-09", "pledge_month": "2026-10", "broker_csv_loaded": False},
                "margin_utilization_rate": 0.2299,
                "margin_5d_change": 2.5029,
                "daytrade_ratio": 0.7929,
            },
        }
        comparison = {"trade_date": "2026-12-09", "all_items": [item], "top35": [item], "divergence": []}
        watchlist = {"items": [item], "groups": []}
        bundle = build_cloud_cockpit_bundle(comparison=comparison, watchlist=watchlist, run_meta={"trade_date": "2026-12-09"})
        self.assertEqual(bundle["trade_date"], "2026-12-09")
        html = render_cloud_cockpit_html(comparison=comparison, watchlist=watchlist, run_meta={"trade_date": "2026-12-09"})
        self.assertIn("STATIC_RISK_BY_CODE", html)
        self.assertIn("initStaticRiskStore();", html)
        self.assertIn("risk-badge-container", html)
        self.assertIn("margin_utilization_rate", html)
        self.assertIn("daytrade_ratio", html)

    def test_sell_list_triggers_on_anti_trap_block(self) -> None:
        items = [
            {
                "stock_code": "6199.TWO",
                "base_code": "6199",
                "stock_name": "天品",
                "price": 181.5,
                "dt_risk_verdict": "BLOCK",
                "anti_trap_severity": "block",
                "anti_trap_flags": ["REGULATORY_ALERT"],
            }
        ]
        sells = build_sell_list(items, holdings_lots=[{"code": "6199", "shares": 1000, "cost_price": 150.0}])
        self.assertEqual(len(sells), 1)
        self.assertEqual(sells[0]["stock_code"], "6199.TWO")


if __name__ == "__main__":
    unittest.main()
