# -*- coding: utf-8 -*-
"""Deterministic offline tests for shared watchlist / holdings helpers."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.services.radar_compare_service import (
    extract_shared_watchlist,
    is_local_holdings_enabled,
    load_shared_holdings,
)

_HOLDINGS_YAML = """holdings:
  - lot_id: L_abcdef01
    owner: 自選股1
    code: '2330'
    name: 台積電
    market: TW
    buy_date: '2026-11-03'
    buy_price: 1000.0
    shares: 1000
    buy_fee: 1425
    fee_discount: 0.6
  - lot_id: L_abcdef02
    code: '0050'
    name: 元大台灣50
    market: TW
    buy_date: '2026-10-01'
    buy_price: 50.0
    shares: 2000
realized_trades: []
dividends: []
"""


class TestExtractSharedWatchlist(unittest.TestCase):
    def test_canonicalizes_entries(self) -> None:
        payload = {
            "radar_watchlist": [
                {"stock_code": "2330.TW", "stock_name": "台積電", "market": "TW", "groups": ["自選股1"]},
                {"code": "0050", "name": "元大台灣50", "groups": ["自選股1", "ETF"]},
                {"stock_code": "2330.TW", "stock_name": "台積電", "groups": ["自選股1"]},
            ]
        }
        entries = extract_shared_watchlist(payload)
        self.assertEqual(len(entries), 2)  # deduped by code
        self.assertEqual(entries[0]["stock_code"], "2330.TW")
        self.assertEqual(entries[0]["base_code"], "2330")
        self.assertEqual(entries[0]["groups"], ["自選股1"])
        self.assertEqual(entries[1]["stock_code"], "0050.TW")

    def test_empty_payload_returns_empty(self) -> None:
        self.assertEqual(extract_shared_watchlist({}), [])
        self.assertEqual(extract_shared_watchlist({"radar_watchlist": None}), [])


class TestLoadSharedHoldings(unittest.TestCase):
    def test_parses_holdings_yaml(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "holdings.yaml"
            path.write_text(_HOLDINGS_YAML, encoding="utf-8")
            result = load_shared_holdings(path)
        self.assertTrue(result["available"])
        self.assertEqual(len(result["lots"]), 2)
        lot = result["lots"][0]
        self.assertEqual(lot["lot_id"], "L_abcdef01")
        self.assertEqual(lot["stock_code"], "2330.TW")
        self.assertEqual(lot["buy_price"], 1000.0)
        self.assertEqual(lot["shares"], 1000)
        self.assertEqual(lot["buy_date"], "2026-11-03")

    def test_missing_file_is_not_available(self) -> None:
        result = load_shared_holdings(Path("/nonexistent/holdings.yaml"))
        self.assertFalse(result["available"])
        self.assertEqual(result["lots"], [])

    def test_holdings_opt_in_defaults_off(self) -> None:
        import os
        from unittest.mock import patch

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DSA_ENABLE_LOCAL_HOLDINGS", None)
            self.assertFalse(is_local_holdings_enabled())
        with patch.dict(os.environ, {"DSA_ENABLE_LOCAL_HOLDINGS": "1"}):
            self.assertTrue(is_local_holdings_enabled())


if __name__ == "__main__":
    unittest.main()
