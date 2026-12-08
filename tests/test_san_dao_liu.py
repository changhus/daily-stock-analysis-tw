# -*- coding: utf-8 -*-
"""Deterministic offline tests for 60-min K + 三刀流 formation judgement."""

from __future__ import annotations

import unittest

from src.services.sixty_min_trend_service import compute_san_dao_liu


def _rising_closes(n=300, start=100.0, step=0.2):
    return [start + i * step for i in range(n)]


def _falling_closes(n=300, start=160.0, step=0.2):
    return [start - i * step for i in range(n)]


class TestSanDaoLiu(unittest.TestCase):
    def test_bull_alignment_on_rising_closes(self) -> None:
        closes = _rising_closes()
        result = compute_san_dao_liu(closes)
        self.assertEqual(result["bars"], 300)
        self.assertEqual(result["formation"], "bull")
        self.assertEqual(result["formation_label"], "多頭排列")
        self.assertTrue(result["above_ma60"])  # 關羽
        self.assertTrue(result["above_ma240"])  # 劉備
        self.assertTrue(result["reclaimed_ma240"])
        self.assertFalse(result["broke_below_ma60"])
        self.assertLess(result["ma240"], result["ma60"])
        self.assertLess(result["ma60"], result["ma20"])
        self.assertLess(result["ma20"], result["price"])

    def test_bear_alignment_on_falling_closes(self) -> None:
        result = compute_san_dao_liu(_falling_closes())
        self.assertEqual(result["formation"], "bear")
        self.assertEqual(result["formation_label"], "空頭排列")
        self.assertFalse(result["above_ma60"])
        self.assertFalse(result["above_ma240"])
        self.assertTrue(result["broke_below_ma60"])

    def test_tangled_on_flat_closes(self) -> None:
        closes = [100.0 + (1.0 if i % 2 else -1.0) for i in range(300)]
        result = compute_san_dao_liu(closes)
        self.assertEqual(result["formation"], "tangled")
        self.assertEqual(result["formation_label"], "糾結觀望")

    def test_insufficient_when_fewer_than_240_bars(self) -> None:
        # Yahoo 60m lookback (~60 days, ~270 bars max) may still fall short
        # of 240 bars for a newly listed stock; MA240 must be None, never
        # fabricated.
        result = compute_san_dao_liu(_rising_closes(n=100))
        self.assertEqual(result["bars"], 100)
        self.assertIsNone(result["ma240"])
        self.assertEqual(result["formation"], "insufficient")
        self.assertEqual(result["formation_label"], "資料不足")
        self.assertIsNotNone(result["ma20"])
        self.assertIsNotNone(result["ma60"])

    def test_empty_closes(self) -> None:
        result = compute_san_dao_liu([])
        self.assertEqual(result["formation"], "insufficient")
        self.assertIsNone(result["price"])


if __name__ == "__main__":
    unittest.main()
