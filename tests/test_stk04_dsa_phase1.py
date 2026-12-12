# -*- coding: utf-8 -*-
"""STK-04 Phase 1 (DSA side) regression tests.

Covers the fail-open acceptance matrix (ChuShi 2026-12-12 ruling A,
reviews/stk-phase1-failopen-decision-2026-12-12.md) rows 1-4 -- each
asserting tags / severity / verdict / buy-list exclusion -- plus
DSA-05/08/13/14/15/21 and X-18. Radar-compare imports are guarded so
the stdlib-only cases still run without the full dependency tree;
in CI everything runs.
"""

from __future__ import annotations

import unittest

from src.services.buy_sell_list_service import build_buy_list
from src.services.day_trader_engine import (
    _safe_int,
    compute_atr,
    evaluate_entry_and_exit_plan,
    evaluate_risk_gate,
    is_tw_etf_code,
    scan_intraday_orb,
    wilder_rsi,
)

try:
    from src.services.radar_compare_service import (
        _merge_sparkline_price,
        normalize_radar_import_csv,
        normalize_radar_import_json,
    )

    _HAS_RADAR_COMPARE = True
except Exception:  # pragma: no cover - dependency-light local runs
    _HAS_RADAR_COMPARE = False

_DAILY = {"trend_regime": "uptrend", "down_streak": 0, "bias_ma5": 1.0, "ret_5d_pct": 2.0}
_ENTRY = {"status": "triggered", "primary_setup": "breakout_20d"}
_EXIT = {"valid": True, "target_r": 2.0, "risk_pct": 3.0}
_LOW_ZONE = {"status": "panic_zone", "status_label": "恐慌區"}
_SAN = {"2330.TW": {"formation": "bull", "formation_label": "多頭排列"}}


def _gate(**kwargs):
    return evaluate_risk_gate(
        daily=_DAILY, entry_info=_ENTRY, exit_plan=_EXIT, timemachine=None, **kwargs
    )


def _buy_candidate(**overrides):
    item = {
        "stock_code": "2330.TW",
        "base_code": "2330",
        "stock_name": "台積電",
        "price": 110.0,
        "dt_final_score": 75.0,
        "dt_ma20": 105.0,
        "dt_ma60": 100.0,
        "radar_turnover_m": 1200.0,
        "dt_risk_verdict": "WARN",
        "anti_trap_flags": [],
        "anti_trap_severity": "none",
        "dt_plan": {"entry": 108.0, "stop": 100.0, "target": 130.0, "target_r": 2.0},
    }
    item.update(overrides)
    return item


def _buy_codes(items):
    return [b["stock_code"] for b in build_buy_list(items, san_dao_liu_by_code=_SAN, low_zone=_LOW_ZONE)]


class TestFailOpenMatrix(unittest.TestCase):
    """Matrix rows 1-4: WARN floor + buy-list exclusion, only ok passes."""

    def test_row1_missing_or_unknown_status_warn_and_excluded(self) -> None:
        for label, kwargs in [
            ("missing", {}),
            ("none", {"anti_trap_status": None}),
            ("unknown", {"anti_trap_status": "unknown"}),
            ("bogus", {"anti_trap_status": "bogus-value"}),
        ]:
            with self.subTest(case=label):
                gate = _gate(anti_trap={"severity": "none", "risk_tags": []}, **kwargs)
                self.assertEqual(gate["verdict"], "WARN")
                self.assertEqual(gate["anti_trap_flags"], [])
                self.assertEqual(gate["anti_trap_severity"], "none")
                self.assertEqual(gate["anti_trap_status"], "unknown")
        # Buy list: no status field at all -> excluded; explicit ok -> kept.
        self.assertEqual(_buy_codes([_buy_candidate()]), [])
        self.assertEqual(_buy_codes([_buy_candidate(anti_trap_status="unknown")]), [])
        self.assertEqual(_buy_codes([_buy_candidate(anti_trap_status="ok")]), ["2330.TW"])
        # Control: explicit ok + clean tags may PASS.
        gate_ok = _gate(anti_trap={"severity": "none", "risk_tags": []}, anti_trap_status="ok")
        self.assertEqual(gate_ok["verdict"], "PASS")
        self.assertEqual(gate_ok["anti_trap_status"], "ok")

    def test_row2_partial_warn_and_excluded(self) -> None:
        gate = _gate(
            anti_trap={"severity": "warn", "risk_tags": ["HIGH_MARGIN_RISK"]},
            anti_trap_status="partial",
        )
        self.assertEqual(gate["verdict"], "WARN")
        self.assertEqual(gate["anti_trap_flags"], ["HIGH_MARGIN_RISK"])
        self.assertEqual(gate["anti_trap_severity"], "warn")
        self.assertEqual(gate["anti_trap_status"], "partial")
        self.assertTrue(any("partial" in r for r in gate["warn_reasons"]))
        self.assertEqual(_buy_codes([_buy_candidate(anti_trap_status="partial")]), [])

    def test_row3_disabled_visible_warn_and_excluded(self) -> None:
        gate = _gate(anti_trap={"severity": "none", "risk_tags": []}, anti_trap_status="disabled")
        self.assertEqual(gate["verdict"], "WARN")
        self.assertEqual(gate["anti_trap_flags"], [])
        self.assertEqual(gate["anti_trap_severity"], "none")
        self.assertEqual(gate["anti_trap_status"], "disabled")
        self.assertTrue(any("風控未啟用" in r for r in gate["warn_reasons"]))
        self.assertEqual(_buy_codes([_buy_candidate(anti_trap_status="disabled")]), [])
        self.assertEqual(_buy_codes([_buy_candidate(anti_trap_status="unavailable")]), [])

    def test_row4_unknown_severity_fail_closed(self) -> None:
        gate = _gate(
            anti_trap={"severity": "critical", "risk_tags": []},
            anti_trap_status="ok",
        )
        self.assertEqual(gate["verdict"], "WARN")
        self.assertEqual(gate["anti_trap_flags"], [])
        self.assertEqual(gate["anti_trap_severity"], "critical")
        self.assertTrue(any("unknown severity" in r for r in gate["warn_reasons"]))
        # Buy list excludes unknown severity even when status is ok.
        self.assertEqual(
            _buy_codes([_buy_candidate(anti_trap_status="ok", anti_trap_severity="critical")]),
            [],
        )

    @unittest.skipUnless(_HAS_RADAR_COMPARE, "radar_compare deps unavailable")
    def test_row4_source_failure_aggregates_to_overall(self) -> None:
        base = {
            "schema_version": "radar_dsa_bridge.v1",
            "trade_date": "2026-12-11",
            "picks": [{"code": "2330", "name": "台積電", "market": "TW", "score": 88.0}],
            "anti_trap_status": "ok",
        }
        for label, source_status in [
            ("manual_brokers_failed", {"manual_brokers": {"status": "failed"}}),
            ("d2_csv_missing", {"broker_csv": "missing"}),
            ("regulatory_partial", {"regulatory": {"status": "partial"}}),
        ]:
            with self.subTest(case=label):
                norm = normalize_radar_import_json({**base, "anti_trap_source_status": source_status})
                self.assertEqual(norm["anti_trap_status"], "partial")
        # All sources ok -> overall stays ok.
        norm_ok = normalize_radar_import_json(
            {**base, "anti_trap_source_status": {"manual_brokers": {"status": "ok"}}}
        )
        self.assertEqual(norm_ok["anti_trap_status"], "ok")


class TestDsa05Orb(unittest.TestCase):
    def _days(self, closes_after_or):
        # OR bars (slots 0-2): high 101, low 99. Then given closes.
        slots = {
            0: {"h": 101.0, "l": 99.0, "c": 100.0},
            1: {"h": 100.5, "l": 99.5, "c": 100.2},
            2: {"h": 100.8, "l": 99.8, "c": 100.4},
        }
        for i, c in enumerate(closes_after_or, start=3):
            slots[i] = {"h": c + 0.2, "l": c - 0.2, "c": c}
        return {"2026-12-11": slots}

    def test_stale_session_never_triggered(self) -> None:
        orb = scan_intraday_orb(self._days([102.0, 103.0]), reference_date="2026-12-14")
        self.assertFalse(orb["triggered"])
        self.assertTrue(orb["stale"])
        self.assertFalse(orb["available"])

    def test_breakout_fall_back_invalidated(self) -> None:
        orb = scan_intraday_orb(self._days([102.0, 100.5]), reference_date="2026-12-11")
        self.assertFalse(orb["triggered"])
        self.assertTrue(orb["invalidated"])
        self.assertEqual(orb["trigger_price"], 102.0)
        self.assertEqual(orb["last_price"], 100.5)

    def test_breakout_holding_triggered_with_last_price(self) -> None:
        orb = scan_intraday_orb(self._days([102.0, 103.0]), reference_date="2026-12-11")
        self.assertTrue(orb["triggered"])
        self.assertFalse(orb["invalidated"])
        self.assertEqual(orb["last_price"], 103.0)


class TestDsa14EtfTick(unittest.TestCase):
    def test_etf_code_and_plan_ticks(self) -> None:
        self.assertTrue(is_tw_etf_code("0050.TW"))
        self.assertTrue(is_tw_etf_code("00878"))
        self.assertFalse(is_tw_etf_code("2330.TW"))
        daily = {
            "close": 60.03,
            "setups": ["breakout_20d"],
            "trend_regime": "bull",
            "down_streak": 0,
            "bias_ma5": 1.0,
            "rsi14": 55.0,
            "atr14": 0.83,
            "swing_low_5d": 58.11,
            "high_20d": 59.0,
        }
        _, plan_etf = evaluate_entry_and_exit_plan(daily, {}, is_etf=True)
        # ETF tick at >= NT$50 is 0.05 (stock tick would be 0.10).
        for px in (plan_etf["entry"], plan_etf["stop"], plan_etf["target"]):
            self.assertAlmostEqual(px * 20, round(px * 20), places=6)


class TestDsa15Indicators(unittest.TestCase):
    def test_flat_rsi_is_50_rising_is_100(self) -> None:
        self.assertEqual(wilder_rsi([100.0] * 30, 14), 50.0)
        self.assertEqual(wilder_rsi([100.0 + i for i in range(30)], 14), 100.0)

    def test_atr_insufficient_samples_none(self) -> None:
        bars = [{"h": 101.0, "l": 99.0, "c": 100.0} for _ in range(10)]
        self.assertIsNone(compute_atr(bars, 14))
        bars30 = [{"h": 101.0, "l": 99.0, "c": 100.0} for _ in range(30)]
        self.assertIsNotNone(compute_atr(bars30, 14))


class TestDsa21SafeInt(unittest.TestCase):
    def test_safe_int_variants(self) -> None:
        self.assertEqual(_safe_int("2次"), 2)
        self.assertEqual(_safe_int("1.0"), 1)
        self.assertEqual(_safe_int(float("inf")), 0)
        self.assertEqual(_safe_int(None), 0)
        self.assertEqual(_safe_int("abc", 7), 7)

    def test_notice_count_unit_suffix_still_blocks(self) -> None:
        gate = _gate(
            anti_trap={"severity": "block", "risk_tags": ["REGULATORY_ALERT"], "notice_count_5d": "2次"},
            anti_trap_status="ok",
        )
        self.assertEqual(gate["verdict"], "BLOCK")


@unittest.skipUnless(_HAS_RADAR_COMPARE, "radar_compare deps unavailable")
class TestDsa08X18Import(unittest.TestCase):
    _CSV = (
        "排名,股票代號,名稱,收盤,漲跌幅(%),日成交額(億),雷達分數\n"
        "1,2330,台積電,1100,1.5,5,88\n"
    )

    def test_csv_turnover_yi_to_millions_and_unknown_status(self) -> None:
        norm = normalize_radar_import_csv(self._CSV, source_name="radar_2026-12-11.csv")
        self.assertEqual(norm["picks"][0]["turnover_m"], 500.0)  # 5億 = 500百萬
        self.assertEqual(norm["trade_date"], "2026-12-11")
        self.assertEqual(norm["anti_trap_status"], "unknown")

    def test_csv_no_date_not_fabricated(self) -> None:
        norm = normalize_radar_import_csv(self._CSV, source_name="radar_export.csv")
        self.assertIsNone(norm["trade_date"])
        self.assertEqual(norm["anti_trap_status"], "unknown")

    def test_unknown_schema_version_degraded(self) -> None:
        norm = normalize_radar_import_json(
            {
                "schema_version": "radar_dsa_bridge.v99",
                "trade_date": "2026-12-11",
                "picks": [{"code": "2330", "score": 88.0}],
                "anti_trap_status": "ok",
            }
        )
        self.assertEqual(norm["anti_trap_status"], "unknown")

    def test_missing_status_and_disabled_preserved(self) -> None:
        base = {
            "schema_version": "radar_dsa_bridge.v1",
            "trade_date": "2026-12-11",
            "picks": [{"code": "2330", "score": 88.0}],
        }
        self.assertEqual(normalize_radar_import_json(base)["anti_trap_status"], "unknown")
        self.assertEqual(
            normalize_radar_import_json({**base, "anti_trap_status": "disabled"})["anti_trap_status"],
            "disabled",
        )
        # Missing trade_date is not fabricated from generated_at.
        no_date = {k: v for k, v in base.items() if k != "trade_date"}
        no_date["generated_at"] = "2026-12-11T16:30:00+08:00"
        self.assertIsNone(normalize_radar_import_json(no_date)["trade_date"])


@unittest.skipUnless(_HAS_RADAR_COMPARE, "radar_compare deps unavailable")
class TestDsa13Sparkline(unittest.TestCase):
    def test_same_session_replaces_tail_newer_appends(self) -> None:
        spark = [100.0, 101.0, 102.0]
        same = _merge_sparkline_price(spark, 102.5, quote_date="2026-12-11", last_bar_date="2026-12-11")
        self.assertEqual(same, [100.0, 101.0, 102.5])
        newer = _merge_sparkline_price(spark, 103.0, quote_date="2026-12-12", last_bar_date="2026-12-11")
        self.assertEqual(newer, [100.0, 101.0, 102.0, 103.0])
        unknown_date = _merge_sparkline_price(spark, 102.5)
        self.assertEqual(unknown_date, [100.0, 101.0, 102.5])


if __name__ == "__main__":
    unittest.main()
