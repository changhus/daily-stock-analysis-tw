# -*- coding: utf-8 -*-
"""STK-10: traditional-Chinese operation_advice/trend values must score.

The zh-tw report path localizes operation_advice to traditional forms
(report_language._OPERATION_ADVICE_TRANSLATIONS: 強烈買進/買進/續抱/觀望/
減碼/賣出/強烈賣出), so the screening DSA overlay score map must recognize
traditional equivalents at the same scores as the simplified keys.
"""

import unittest

from src.services.screening.dsa import _ADVICE_SCORE_MAP, _TREND_SCORE_MAP


class AdviceScoreMapTraditionalTest(unittest.TestCase):
    def test_traditional_equivalents_match_simplified_scores(self):
        pairs = [
            ("強烈買入", "强烈买入"),
            ("強烈買進", "强烈买入"),
            ("買入", "买入"),
            ("買進", "买入"),
            ("續抱", "持有"),
            ("觀望", "观望"),
            ("減持", "减持"),
            ("減碼", "减持"),
            ("賣出", "卖出"),
            ("強烈賣出", "卖出"),
        ]
        for traditional, simplified in pairs:
            with self.subTest(traditional=traditional):
                self.assertEqual(
                    _ADVICE_SCORE_MAP[traditional],
                    _ADVICE_SCORE_MAP[simplified],
                )

    def test_trend_traditional_sideways(self):
        self.assertEqual(_TREND_SCORE_MAP["震盪"], _TREND_SCORE_MAP["震荡"])
        self.assertEqual(_TREND_SCORE_MAP["震盪整理"], _TREND_SCORE_MAP["震荡"])


if __name__ == "__main__":
    unittest.main()
