# -*- coding: utf-8 -*-
"""STK-09 強勢警示（未回測）v1 tests: A/B triggers, Pusen confirmation
conditions, fail-closed data, unadjusted downgrade, anti_trap side-by-side."""
from __future__ import annotations

import datetime
import unittest

from src.services.mustbuy_alert_service import compute_mustbuy_alert

D0 = datetime.date(2025, 1, 1)


def bars(closes, vols=None, adjusted=True, overrides=None):
    out = []
    for i, c in enumerate(closes):
        b = {"date": (D0 + datetime.timedelta(days=i)).isoformat(),
             "o": c, "h": c * 1.005, "l": c * 0.995, "c": c,
             "v": (vols[i] if vols else 200000)}
        if adjusted:
            b["adj_c"] = c
        if overrides and i in overrides:
            b.update(overrides[i])
        out.append(b)
    return out


def a_series(extra=None, adjusted=True, last_override=None):
    closes = [130.0] * 222 + [115.0 - 0.517 * i for i in range(30)]
    closes[-1] = 100.0
    vols = [200000] * 252
    vols[-1] = 600000
    ov = {251: {"o": 99.5, "h": 100.4, "l": 99.4, "c": 100.0},
          250: {"h": 101.0}}
    if last_override:
        ov[251].update(last_override)
    bs = bars(closes, vols, adjusted=adjusted, overrides=ov)
    if extra:
        bs += extra
    return bs


def b_series(gap=False, adjusted=True):
    closes = [100.0 + (i % 2) * 0.2 for i in range(40)] + [101, 102.5, 104.5, 107, 110, 114]
    vols = [200000] * len(closes)
    vols[-1] = 700000
    ov = {}
    if gap:
        ov[len(closes) - 1] = {"o": 121.0, "h": 122.0, "l": 120.5, "c": 121.5}
        closes[-1] = 121.5
    return bars(closes, vols, adjusted=adjusted, overrides=ov)


def alert(res, typ):
    return next(a for a in res["alerts"] if a["type"] == typ)


class TestMustbuyAlert(unittest.TestCase):
    def test_a_trigger_observing_pending_next_day(self):
        r = compute_mustbuy_alert(a_series(), anti_trap_status="ok")
        a = alert(r, "A")
        self.assertTrue(a["triggered"])
        self.assertEqual(a["level"], "observing")
        self.assertEqual(a["confirmation"], "pending_next_day")
        self.assertEqual(r["label"], "強勢警示（未回測）")
        self.assertEqual(r["price_basis"], "adjusted")
        self.assertLessEqual(r["metrics"]["dist_low_pct"], 10)
        self.assertGreaterEqual(r["metrics"]["vol_ratio"], 2.0)
        self.assertTrue(r["display"])

    def test_a_confirmed_next_day_not_breaking_low(self):
        nxt = bars([100.8], [200000], overrides={0: {"o": 100.2, "h": 101.2, "l": 99.6}})
        nxt[0]["date"] = (D0 + datetime.timedelta(days=252)).isoformat()
        r = compute_mustbuy_alert(a_series(extra=nxt), anti_trap_status="ok")
        a = alert(r, "A")
        self.assertTrue(a["triggered"])
        self.assertEqual(a["level"], "confirmed")

    def test_a_cancelled_when_next_day_breaks_trigger_low(self):
        nxt = bars([98.0], [200000], overrides={0: {"o": 99.0, "h": 99.2, "l": 97.5}})
        nxt[0]["date"] = (D0 + datetime.timedelta(days=252)).isoformat()
        r = compute_mustbuy_alert(a_series(extra=nxt), anti_trap_status="ok")
        a = alert(r, "A")
        self.assertFalse(a["triggered"])
        self.assertEqual(a["level"], "cancelled")

    def test_a_shape_fail_stays_observing(self):
        r = compute_mustbuy_alert(
            a_series(last_override={"o": 100.6, "h": 100.7, "l": 99.4, "c": 100.0}),
            anti_trap_status="ok")
        a = alert(r, "A")
        self.assertTrue(a["triggered"])
        self.assertEqual(a["confirmation"], "shape_unconfirmed")
        self.assertEqual(a["level"], "observing")

    def test_a_data_insufficient_fail_closed(self):
        r = compute_mustbuy_alert(bars([100.0] * 100), anti_trap_status="ok")
        self.assertEqual(alert(r, "A")["level"], "data_insufficient")
        self.assertFalse(alert(r, "A")["triggered"])

    def test_a_liquidity_floor_param(self):
        r = compute_mustbuy_alert(a_series(), anti_trap_status="ok",
                                  params={"min_turnover_twd": 10**12})
        self.assertFalse(alert(r, "A")["triggered"])

    def test_b_trigger_gradual(self):
        r = compute_mustbuy_alert(b_series(), anti_trap_status="ok")
        b = alert(r, "B")
        self.assertTrue(b["triggered"], b)
        self.assertEqual(b["subtype"], "gradual")
        self.assertEqual(b["level"], "confirmed")

    def test_b_gap_up_subtype_separate(self):
        r = compute_mustbuy_alert(b_series(gap=True), anti_trap_status="ok")
        b = alert(r, "B")
        self.assertTrue(b["triggered"], b)
        self.assertEqual(b["subtype"], "gap_up")
        self.assertIn("跳空型", b["type_label"])

    def test_b_cancelled_below_mid(self):
        closes = [100.0 + (i % 2) * 0.2 for i in range(40)] + [99, 97.5, 95.5, 93, 90, 86]
        vols = [1000] * len(closes)
        vols[-1] = 3500
        r = compute_mustbuy_alert(bars(closes, vols), anti_trap_status="ok")
        b = alert(r, "B")
        self.assertFalse(b["triggered"])

    def test_unadjusted_capped_observing(self):
        r = compute_mustbuy_alert(b_series(adjusted=False), anti_trap_status="ok")
        b = alert(r, "B")
        self.assertEqual(r["price_basis"], "unadjusted")
        if b["triggered"]:
            self.assertEqual(b["level"], "observing")
            self.assertIn("未還原", r["display"][0]["text"])

    def test_anti_trap_block_greys_and_never_overrides(self):
        r = compute_mustbuy_alert(a_series(), anti_trap_status="ok",
                                  anti_trap_severity="block")
        self.assertTrue(r["greyed_out"])
        self.assertTrue(r["anti_trap_excluded"])
        self.assertFalse(r["overrides_anti_trap"])
        self.assertIn("BLOCK", r["display"][0]["text"])

    def test_anti_trap_unknown_fail_closed_side_by_side(self):
        r = compute_mustbuy_alert(a_series())  # status missing
        self.assertEqual(r["anti_trap_status"], "unknown")
        self.assertTrue(r["anti_trap_excluded"])
        self.assertIn("anti_trap=unknown", r["display"][0]["text"])

    def test_label_switchable(self):
        r = compute_mustbuy_alert(a_series(), anti_trap_status="ok",
                                  params={"display_label": "必買警示"})
        self.assertEqual(r["label"], "必買警示")


    def test_adj_c_missing_outside_window_no_crash(self):
        # >252 bars, adj_c only inside the window: older bars lacking
        # adj_c must not put None into the series (Bollinger history).
        bs = bars([100.0] * 300)
        for b in bs[:47]:
            del b["adj_c"]
        r = compute_mustbuy_alert(bs, anti_trap_status="ok")
        self.assertEqual(r["price_basis"], "adjusted")
        # adj_c missing at the window edge (idx-1 re-check bar) must
        # downgrade to unadjusted, not mix bases.
        bs2 = bars([100.0] * 300)
        del bs2[47]["adj_c"]
        r2 = compute_mustbuy_alert(bs2, anti_trap_status="ok")
        self.assertEqual(r2["price_basis"], "unadjusted")


class TestLiquidityGate(unittest.TestCase):
    def test_default_threshold_is_pusen_value(self):
        from src.services.mustbuy_alert_service import DEFAULT_PARAMS
        self.assertEqual(DEFAULT_PARAMS["liquidity_min_turnover_20d"], 10_000_000.0)
        self.assertEqual(DEFAULT_PARAMS["liquidity_window"], 20)

    def test_illiquid_a_blocked_by_default(self):
        bs = a_series()
        for b in bs:
            b["v"] = b["v"] // 200  # ~100k TWD/day turnover
        r = compute_mustbuy_alert(bs, anti_trap_status="ok")
        self.assertFalse(alert(r, "A")["triggered"])
        self.assertFalse(r["metrics"]["liquidity_ok"])
        self.assertLess(r["metrics"]["turnover_avg_20d"], 10_000_000)

    def test_liquid_a_passes_and_reports_avg(self):
        r = compute_mustbuy_alert(a_series(), anti_trap_status="ok")
        self.assertTrue(alert(r, "A")["triggered"])
        self.assertTrue(r["metrics"]["liquidity_ok"])
        self.assertGreaterEqual(r["metrics"]["turnover_avg_20d"], 10_000_000)

    def test_illiquid_b_blocked(self):
        bs = b_series()
        for b in bs:
            b["v"] = b["v"] // 200
        r = compute_mustbuy_alert(bs, anti_trap_status="ok")
        self.assertFalse(alert(r, "B")["triggered"])

    def test_gate_disabled_with_zero(self):
        bs = a_series()
        for b in bs:
            b["v"] = b["v"] // 200
        r = compute_mustbuy_alert(bs, anti_trap_status="ok",
                                  params={"liquidity_min_turnover_20d": 0})
        self.assertTrue(alert(r, "A")["triggered"])

    def test_insufficient_bars_fail_closed(self):
        from src.services.mustbuy_alert_service import _avg_turnover, _liquidity_ok, DEFAULT_PARAMS
        bs = [{"c": 100.0, "v": 10**9, "turnover_twd": None}] * 19
        self.assertIsNone(_avg_turnover(bs, 18, 20, 1.0))
        self.assertFalse(_liquidity_ok(bs, 18, dict(DEFAULT_PARAMS)))


if __name__ == "__main__":
    unittest.main()
