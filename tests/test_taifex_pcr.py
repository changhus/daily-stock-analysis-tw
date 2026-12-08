# -*- coding: utf-8 -*-
"""Deterministic offline tests for the TAIFEX PCR fetcher (parser + 5-day MA)."""

from __future__ import annotations

import unittest

from data_provider.taifex_pcr_fetcher import (
    fetch_taifex_pcr_history,
    parse_taifex_pcr_html,
    pcr_5d_ma,
)

_SAMPLE_HTML = """<html><body>
<table class="table_f">
<tr><th>日期</th><th>賣權成交量</th><th>買權成交量</th><th>買賣權成交量比率%</th>
<th>賣權未平倉量</th><th>買權未平倉量</th><th>買賣權未平倉量比率%</th></tr>
<tr><td>2026/12/2</td><td>100,000</td><td>100,000</td><td>100.00</td><td>50,000</td><td>100,000</td><td>50.00</td></tr>
<tr><td>2026/12/3</td><td>120,910</td><td>100,000</td><td>120.91</td><td>71,830</td><td>100,000</td><td>71.83</td></tr>
<tr><td>2026/12/4</td><td>99,040</td><td>100,000</td><td>99.04</td><td>57,900</td><td>100,000</td><td>57.90</td></tr>
<tr><td>2026/12/7</td><td>79,430</td><td>100,000</td><td>79.43</td><td>54,860</td><td>100,000</td><td>54.86</td></tr>
<tr><td>2026/12/8</td><td>95,050</td><td>100,000</td><td>95.05</td><td>50,570</td><td>100,000</td><td>50.57</td></tr>
</table>
</body></html>"""


class TestTaifexPcrParser(unittest.TestCase):
    def test_parses_rows_sorted_ascending(self) -> None:
        rows = parse_taifex_pcr_html(_SAMPLE_HTML)
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[0]["date"], "2026-12-02")
        self.assertEqual(rows[-1]["date"], "2026-12-08")
        latest = rows[-1]
        self.assertEqual(latest["put_volume"], 95050)
        self.assertEqual(latest["call_volume"], 100000)
        self.assertAlmostEqual(latest["volume_pcr_pct"], 95.05)
        self.assertEqual(latest["put_oi"], 50570)
        self.assertEqual(latest["call_oi"], 100000)
        self.assertAlmostEqual(latest["oi_pcr_pct"], 50.57)

    def test_empty_or_unrelated_html_returns_empty(self) -> None:
        self.assertEqual(parse_taifex_pcr_html(""), [])
        self.assertEqual(parse_taifex_pcr_html("<html><body>no table</body></html>"), [])

    def test_5d_ma_needs_five_rows(self) -> None:
        rows = parse_taifex_pcr_html(_SAMPLE_HTML)
        # (100.00 + 120.91 + 99.04 + 79.43 + 95.05) / 5 / 100 = 0.98886
        self.assertAlmostEqual(pcr_5d_ma(rows), 0.98886, places=5)
        self.assertIsNone(pcr_5d_ma(rows[:4]))

    def test_fetch_fail_open_on_unreachable_url(self) -> None:
        rows = fetch_taifex_pcr_history(url="http://127.0.0.1:9/nope", timeout=2.0)
        self.assertEqual(rows, [])


if __name__ == "__main__":
    unittest.main()
