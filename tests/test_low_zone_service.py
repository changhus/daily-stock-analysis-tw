# -*- coding: utf-8 -*-
"""Deterministic offline tests for the low-zone (TAIFEX PCR + VIX) service.

The 22-day fixture below is the real TAIFEX official PCR table observed
2026-11-09..2026-12-08 (volume PCR % and OI PCR % as published). It is
kept as a regression fixture only — the thresholds it pins are the radar
709-day calibration (FinMind TXO, 2024-01-02..2026-12-07): panic zone =
5-day MA >= 1.10 (p90), capitulation day = single day >= 1.22 (p95)
with VIX >= 30, OI PCR display-only (no threshold, never a condition).
"""

from __future__ import annotations

import unittest

from src.services.low_zone_service import (
    VALIDATION_WARNING,
    evaluate_low_zone,
    load_low_zone_thresholds,
)

# (date, volume_pcr_pct, oi_pcr_pct) — TAIFEX 2026-11-09..2026-12-08.
_TAIFEX_22D = [
    ("2026-11-09", 79.81, 51.19),
    ("2026-11-10", 118.36, 66.54),
    ("2026-11-11", 107.08, 65.17),
    ("2026-11-12", 98.17, 66.69),
    ("2026-11-13", 98.66, 57.75),
    ("2026-11-16", 81.01, 53.79),
    ("2026-11-17", 78.95, 54.08),
    ("2026-11-18", 91.97, 39.80),
    ("2026-11-19", 73.38, 41.00),
    ("2026-11-20", 78.96, 30.05),
    ("2026-11-23", 54.21, 30.90),
    ("2026-11-24", 65.30, 45.96),
    ("2026-11-25", 84.13, 39.84),
    ("2026-11-26", 85.91, 52.53),
    ("2026-11-27", 82.07, 46.67),
    ("2026-11-30", 97.56, 60.44),
    ("2026-12-01", 115.84, 72.42),
    ("2026-12-02", 97.32, 57.11),
    ("2026-12-03", 120.91, 71.83),
    ("2026-12-04", 99.04, 57.90),
    ("2026-12-07", 79.43, 54.86),
    ("2026-12-08", 95.05, 50.57),
]


def _rows(data=_TAIFEX_22D):
    return [
        {"date": d, "volume_pcr_pct": v, "oi_pcr_pct": o, "put_volume": 0, "call_volume": 0, "put_oi": 0, "call_oi": 0}
        for d, v, o in data
    ]


class TestLowZoneService(unittest.TestCase):
    def test_latest_observed_day_is_elevated_not_panic(self) -> None:
        # 2026-12-08: 5-day MA = (115.84+97.32+120.91+99.04+79.43+95.05 last 5) / 5
        # = 98.35% -> 0.9835 < 1.10 panic line (radar 709-day calibration);
        # VIX 25.6 >= 20 -> elevated.
        result = evaluate_low_zone(_rows(), 25.6)
        self.assertEqual(result["status"], "elevated")
        self.assertEqual(result["status_label"], "情緒升溫")
        self.assertAlmostEqual(result["pcr_5d_ma"], 0.9835, places=4)
        self.assertAlmostEqual(result["pcr_day"], 0.9505, places=4)
        self.assertTrue(result["thresholds_provisional"])
        self.assertTrue(result["not_validated"])
        self.assertEqual(result["validation_warning"], VALIDATION_WARNING)
        self.assertEqual(result["calibration_days"], 709)

    def test_default_thresholds_match_radar_calibration(self) -> None:
        # Radar 709-day calibration (FinMind TXO): panic MA5 >= 1.10 (p90),
        # capitulation single day >= 1.22 (p95) with VIX >= 30.
        cfg = load_low_zone_thresholds()
        self.assertAlmostEqual(cfg["pcr_panic_ma5"], 1.10)
        self.assertAlmostEqual(cfg["pcr_capitulation_day"], 1.22)
        self.assertAlmostEqual(cfg["vix_capitulation"], 30.0)
        self.assertAlmostEqual(cfg["vix_elevated"], 20.0)
        self.assertNotIn("pcr_oi_confirm", cfg)

    def test_capitulation_day_needs_pcr_and_vix(self) -> None:
        rows = _rows()
        rows[-1] = dict(rows[-1], volume_pcr_pct=125.0, oi_pcr_pct=70.0)
        result = evaluate_low_zone(rows, 35.0)
        self.assertEqual(result["status"], "capitulation_day")
        self.assertEqual(result["status_label"], "投降日")

    def test_capitulation_day_without_vix_is_not_capitulation(self) -> None:
        rows = _rows()
        rows[-1] = dict(rows[-1], volume_pcr_pct=125.0, oi_pcr_pct=70.0)
        result = evaluate_low_zone(rows, 25.0)
        self.assertNotEqual(result["status"], "capitulation_day")

    def test_oi_pcr_never_gates_capitulation(self) -> None:
        # OI PCR is display-only: a low OI PCR must not block a
        # capitulation day, and a high OI PCR must not create one.
        rows = _rows()
        rows[-1] = dict(rows[-1], volume_pcr_pct=125.0, oi_pcr_pct=30.0)
        self.assertEqual(evaluate_low_zone(rows, 35.0)["status"], "capitulation_day")
        rows[-1] = dict(rows[-1], volume_pcr_pct=95.0, oi_pcr_pct=90.0)
        self.assertNotEqual(evaluate_low_zone(rows, 35.0)["status"], "capitulation_day")

    def test_panic_zone_on_5d_ma(self) -> None:
        rows = _rows()
        # Lift the last 5 days so the 5-day MA clears 1.10.
        for i in range(-5, 0):
            rows[i] = dict(rows[i], volume_pcr_pct=115.0)
        result = evaluate_low_zone(rows, 22.0)
        self.assertEqual(result["status"], "panic_zone")
        self.assertEqual(result["status_label"], "恐慌區")

    def test_insufficient_data(self) -> None:
        self.assertEqual(evaluate_low_zone([], 25.0)["status"], "insufficient_data")
        self.assertEqual(evaluate_low_zone(_rows()[:4], 25.0)["status"], "insufficient_data")
        self.assertEqual(evaluate_low_zone(_rows(), None)["status"], "normal")  # VIX missing, PCR legs below lines

    def test_env_override_thresholds(self) -> None:
        result = evaluate_low_zone(_rows(), 25.6, thresholds={
            "pcr_panic_ma5": 0.90,
            "pcr_capitulation_day": 1.15,
            "vix_capitulation": 30.0,
            "vix_elevated": 20.0,
        })
        self.assertEqual(result["status"], "panic_zone")


if __name__ == "__main__":
    unittest.main()
