# -*- coding: utf-8 -*-
"""Deterministic offline tests for the TWSE margin fetcher (parsers + ratio)."""

from __future__ import annotations

import unittest

from data_provider.twse_margin_fetcher import (
    compute_maintenance_ratio,
    fetch_twse_margin_snapshot,
    margin_5d_change_pct,
    parse_closes,
    parse_margin_balances,
    parse_ms_margin_amount,
    parse_taiex_change,
    roc_to_iso,
)

# Hand-computed fixture: two stocks.
# 2330: close 1000, margin 100 lots -> 1000 * 100 * 1000 = 100,000,000
# 2317: close 200, margin 50 lots  -> 200 * 50 * 1000 = 10,000,000
# Numerator = 110,000,000. MS amount 70,000 仟元 = 70,000,000.
# Ratio = 110,000,000 / 70,000,000 * 100 = 157.142857...
_MARGIN_ROWS = [
    {"股票代號": "2330", "股票名稱": "台積電", "融資今日餘額": "100"},
    {"股票代號": "2317", "股票名稱": "鴻海", "融資今日餘額": "50"},
    {"股票代號": "9999", "股票名稱": "無收盤價", "融資今日餘額": "10"},
    {"股票代號": "8888", "股票名稱": "無餘額", "融資今日餘額": ""},
]
_CLOSE_ROWS = [
    {"Date": "1151207", "Code": "2330", "Name": "台積電", "ClosingPrice": "1,000"},
    {"Date": "1151207", "Code": "2317", "Name": "鴻海", "ClosingPrice": "200"},
]
_MI_INDEX_ROWS = [
    {"日期": "1151207", "指數": "寶島股價指數", "收盤指數": "42799.60", "漲跌": "-", "漲跌點數": "2,301.57", "漲跌百分比": "-5.10"},
    {"日期": "1151207", "指數": "發行量加權股價指數", "收盤指數": "38886.28", "漲跌": "-", "漲跌點數": "2,077.18", "漲跌百分比": "-5.07"},
]
_MS_PAYLOAD = {
    "stat": "OK",
    "creditTitle": "115年12月07日 信用交易統計",
    "creditFields": ["項目", "買進", "賣出", "現金(券)償還", "前日餘額", "今日餘額"],
    "creditList": [
        ["融資(交易單位)", "100", "90", "5", "140", "150"],
        ["融券(交易單位)", "10", "8", "1", "20", "21"],
        ["融資金額(仟元)", "1,000", "900", "50", "69,000", "70,000"],
    ],
}


class TestRocDate(unittest.TestCase):
    def test_roc_formats(self) -> None:
        self.assertEqual(roc_to_iso("1151207"), "2026-12-07")
        self.assertEqual(roc_to_iso("115/12/07"), "2026-12-07")
        self.assertEqual(roc_to_iso("115年12月07日 信用交易統計"), "2026-12-07")
        self.assertIsNone(roc_to_iso("2026-12-07"))
        self.assertIsNone(roc_to_iso(""))
        self.assertIsNone(roc_to_iso(None))
        self.assertIsNone(roc_to_iso("1151301"))


class TestTwseMarginParsers(unittest.TestCase):
    def test_parse_margin_balances(self) -> None:
        balances = parse_margin_balances(_MARGIN_ROWS)
        self.assertEqual(balances, {"2330": 100.0, "2317": 50.0, "9999": 10.0})
        self.assertEqual(parse_margin_balances([]), {})
        self.assertEqual(parse_margin_balances(None), {})
        self.assertEqual(parse_margin_balances([{"股票代號": "2330"}]), {})

    def test_parse_closes(self) -> None:
        snapshot_date, closes = parse_closes(_CLOSE_ROWS)
        self.assertEqual(snapshot_date, "2026-12-07")
        self.assertEqual(closes, {"2330": 1000.0, "2317": 200.0})
        self.assertEqual(parse_closes([]), (None, {}))

    def test_parse_taiex_change(self) -> None:
        taiex_date, pct = parse_taiex_change(_MI_INDEX_ROWS)
        self.assertEqual(taiex_date, "2026-12-07")
        self.assertAlmostEqual(pct, -5.07)
        self.assertEqual(parse_taiex_change([]), (None, None))
        # "--" means ~unchanged: no numeric change.
        rows = [{"日期": "1151207", "指數": "發行量加權股價指數", "漲跌百分比": "--"}]
        self.assertEqual(parse_taiex_change(rows), ("2026-12-07", None))

    def test_parse_ms_margin_amount(self) -> None:
        ms_date, amount_twd, total_lots = parse_ms_margin_amount(_MS_PAYLOAD)
        self.assertEqual(ms_date, "2026-12-07")
        self.assertEqual(amount_twd, 70_000_000.0)
        self.assertEqual(total_lots, 150.0)
        self.assertEqual(parse_ms_margin_amount({"stat": "FAIL"}), (None, None, None))
        self.assertEqual(parse_ms_margin_amount(None), (None, None, None))

    def test_compute_maintenance_ratio(self) -> None:
        balances = parse_margin_balances(_MARGIN_ROWS)
        _, closes = parse_closes(_CLOSE_ROWS)
        ratio = compute_maintenance_ratio(balances, closes, 70_000_000.0)
        self.assertAlmostEqual(ratio, 157.142857, places=4)
        # 9999 has a balance but no close: excluded from the numerator.
        # Missing / zero denominator -> None, never a fabricated ratio.
        self.assertIsNone(compute_maintenance_ratio(balances, closes, None))
        self.assertIsNone(compute_maintenance_ratio(balances, closes, 0))
        self.assertIsNone(compute_maintenance_ratio({}, closes, 70_000_000.0))
        self.assertIsNone(compute_maintenance_ratio(balances, {}, 70_000_000.0))

    def test_margin_5d_change_pct(self) -> None:
        series = [
            {"date": f"2026-12-0{i}", "margin_amount_twd": amount}
            for i, amount in enumerate([100.0, 101.0, 99.0, 98.0, 97.0, 94.0], start=1)
        ]
        # (94 - 100) / 100 * 100 = -6.0
        self.assertAlmostEqual(margin_5d_change_pct(series), -6.0)
        self.assertIsNone(margin_5d_change_pct(series[:5]))
        self.assertIsNone(margin_5d_change_pct([]))

    def test_fetch_fail_open_on_unreachable_urls(self) -> None:
        # Unreachable hosts must not raise: the snapshot degrades to Nones.
        import data_provider.twse_margin_fetcher as fetcher

        original = fetcher._fetch_json

        def _boom(url: str, *, timeout: float):  # noqa: ARG001
            raise ConnectionError("unreachable in test")

        fetcher._fetch_json = _boom
        try:
            snap = fetch_twse_margin_snapshot(timeout=2.0)
        finally:
            fetcher._fetch_json = original
        self.assertIsNone(snap["maintenance_ratio"])
        self.assertIsNone(snap["taiex_change_pct"])
        self.assertEqual(snap["margin_series"], [])
        self.assertFalse(snap["limit_down_day"])
        self.assertTrue(snap["errors"])

    def test_parse_ms_margin_amount_rwd_tables_schema(self) -> None:
        rwd_payload = {
            "stat": "OK",
            "date": "20261208",
            "tables": [
                {
                    "title": "115年12月08日 信用交易統計",
                    "fields": ["項目", "買進", "賣出", "現金(券)償還", "前日餘額", "今日餘額"],
                    "data": [
                        ["融資(交易單位)", "211,778", "183,520", "13,942", "8,470,763", "8,485,079"],
                        ["融券(交易單位)", "20,882", "17,812", "10,769", "201,177", "187,338"],
                        ["融資金額(仟元)", "11,768,676", "9,641,866", "672,550", "427,640,553", "429,094,813"],
                    ],
                }
            ],
        }
        iso_date, amt_twd, lots = parse_ms_margin_amount(rwd_payload)
        self.assertEqual(iso_date, "2026-12-08")
        self.assertAlmostEqual(amt_twd, 429_094_813_000.0)
        self.assertAlmostEqual(lots, 8_485_079.0)


if __name__ == "__main__":
    unittest.main()
