# -*- coding: utf-8 -*-
"""Deterministic offline unit tests for Taiwan Day-Trader-Skill primary engine."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import unittest

from scripts.run_cloud_cockpit import apply_daytrader_primary_layer
from src.services.cloud_cockpit_renderer import render_cloud_cockpit_html
from src.services.day_trader_engine import (
    TW_OPEN_MIN,
    TW_SESSION_BARS,
    analyze_stock_from_bars,
    calculate_tw_position_size,
    round_tw_price,
    scan_daily_setups,
    tw_tick_size,
)

_TAIPEI_TZ = timezone(timedelta(hours=8))


def _make_daily_bars(closes: list[float], *, start: date = date(2026, 7, 1)) -> list[dict]:
    bars = []
    cur = start
    for c in closes:
        while cur.weekday() >= 5:
            cur += timedelta(days=1)
        bars.append({
            "t": int(datetime(cur.year, cur.month, cur.day, 9, 0, tzinfo=_TAIPEI_TZ).timestamp()),
            "date": cur.isoformat(),
            "time": "09:00",
            "minutes": 540,
            "second": 0,
            "o": round(c * 0.995, 2),
            "h": round(c * 1.012, 2),
            "l": round(c * 0.988, 2),
            "c": round(c, 2),
            "v": 2500000,
        })
        cur += timedelta(days=1)
    return bars


def _make_intraday_sessions(num_sessions: int = 22, *, base_price: float = 100.0, trigger_orb_last: bool = True, start: date = date(2026, 10, 1)) -> list[dict]:
    bars = []
    cur = start
    made = 0
    while made < num_sessions:
        while cur.weekday() >= 5:
            cur += timedelta(days=1)
        is_last = made == num_sessions - 1
        p = base_price + (made % 5) * 0.5
        for slot in range(TW_SESSION_BARS):
            mins = TW_OPEN_MIN + slot * 5
            hh, mm = divmod(mins, 60)
            dt = datetime(cur.year, cur.month, cur.day, hh, mm, tzinfo=_TAIPEI_TZ)
            # Mild upward drift across intraday bars so Time Machine has positive edge in test
            if is_last and trigger_orb_last and slot == 3:
                o = p
                c = round(p * 1.015, 2)
                h = round(c * 1.003, 2)
                lo = round(o * 0.999, 2)
            else:
                step = 1.0008 if (slot % 3 != 0) else 0.9993
                o = p
                c = round(p * step, 2)
                h = round(max(o, c) * 1.002, 2)
                lo = round(min(o, c) * 0.9985, 2)
            bars.append({
                "t": int(dt.timestamp()),
                "date": cur.isoformat(),
                "time": f"{hh:02d}:{mm:02d}",
                "minutes": mins,
                "second": 0,
                "o": round(o, 2),
                "h": h,
                "l": lo,
                "c": c,
                "v": 150000,
            })
            p = c
        made += 1
        cur += timedelta(days=1)
    return bars


class TestDayTraderEngineTW(unittest.TestCase):
    def test_tw_tick_size_and_rounding(self) -> None:
        self.assertEqual(tw_tick_size(8.5), 0.01)
        self.assertEqual(tw_tick_size(35.0), 0.05)
        self.assertEqual(tw_tick_size(88.0), 0.10)
        self.assertEqual(tw_tick_size(240.0), 0.50)
        self.assertEqual(tw_tick_size(696.0), 1.00)
        self.assertEqual(tw_tick_size(1065.0), 5.00)
        self.assertEqual(round_tw_price(696.4, direction="down"), 696.0)
        self.assertEqual(round_tw_price(1063.0, direction="up"), 1065.0)

    def test_falling_stock_is_blocked_even_with_high_radar_score(self) -> None:
        # Simulate a stock like 2379: steady uptrend earlier then sharp 5-day breakdown below MA5 & MA20
        closes = [680.0 + i * 1.2 for i in range(55)] + [755.0, 736.0, 730.0, 720.0, 709.0, 696.0]
        daily_bars = _make_daily_bars(closes)
        res = analyze_stock_from_bars(
            "2379.TW",
            daily_bars=daily_bars,
            dsa_score=87.0,
            radar_score=90.0,
            replays=2000,
            seed=19,
        )
        self.assertEqual(res["risk_gate"]["verdict"], "BLOCK")
        self.assertEqual(res["entry"]["status"], "avoid")
        self.assertEqual(res["scoring"]["action"], "sell")
        self.assertLessEqual(res["scoring"]["final_score"], 46.0)
        self.assertGreaterEqual(res["daily"]["down_streak"], 4)
        self.assertTrue(len(res["risk_gate"]["block_reasons"]) >= 1)

    def test_breakout_and_orb_timemachine_passes_and_produces_fan_chart(self) -> None:
        # Healthy staircase uptrend with realistic pullbacks (RSI ~62) and 20d breakout on final bar
        closes = [100.0 + i * 0.25 + (1.2 if i % 3 != 0 else -1.0) for i in range(45)] + [110.2, 109.8, 110.5, 111.0, 113.2]
        daily_bars = _make_daily_bars(closes)
        # DSA-05: latest 5m session must equal daily last_date (2026-09-08);
        # 22 sessions from 2026-08-10 end exactly on that date.
        intra_bars = _make_intraday_sessions(22, base_price=111.0, trigger_orb_last=True, start=date(2026, 8, 10))

        daily = scan_daily_setups(daily_bars)
        self.assertIn("breakout_20d", daily["setups"])

        res = analyze_stock_from_bars(
            "2330.TW",
            daily_bars=daily_bars,
            intraday_bars=intra_bars,
            dsa_score=78.0,
            radar_score=84.0,
            replays=2000,
            seed=19,
            anti_trap_status="ok",
        )
        self.assertTrue(res["orb"]["triggered"])
        self.assertEqual(res["entry"]["status"], "triggered")
        self.assertTrue(res["exit_plan"]["valid"])
        self.assertIsNotNone(res["timemachine"])
        self.assertIsNotNone(res["timemachine_intraday"])
        self.assertIsNotNone(res["timemachine_swing"])
        self.assertTrue(len(res["timemachine"]["bands"]) >= 2)
        self.assertEqual(res["risk_gate"]["verdict"], "PASS")
        self.assertGreaterEqual(res["scoring"]["final_score"], 66.0)

    def test_tw_position_sizer_respects_max_loss_and_lots(self) -> None:
        sz = calculate_tw_position_size(entry=100.0, stop=95.0, budget_twd=500000.0, max_loss_twd=5000.0)
        # 5000 / 5 = 1000 shares = 1 lot, notional 100,000 <= 35% of 500k (175k)
        self.assertEqual(sz["shares"], 1000)
        self.assertEqual(sz["lots"], 1)
        self.assertEqual(sz["odd_shares"], 0)
        self.assertEqual(sz["max_loss_at_stop_twd"], 5000)

    def test_primary_layer_integration_and_html_rendering(self) -> None:
        closes_bull = [100.0 + i * 0.25 + (1.2 if i % 3 != 0 else -1.0) for i in range(45)] + [110.2, 109.8, 110.5, 111.0, 113.2]
        closes_bear = [680.0 + i * 1.2 for i in range(55)] + [755.0, 736.0, 730.0, 720.0, 709.0, 696.0]
        dt_results = {
            "2330.TW": analyze_stock_from_bars("2330.TW", daily_bars=_make_daily_bars(closes_bull), replays=1000, seed=19),
            "2379.TW": analyze_stock_from_bars("2379.TW", daily_bars=_make_daily_bars(closes_bear), replays=1000, seed=19),
        }
        watchlist_board = {
            "watchlist_groups": ["自選股1", "自選股3"],
            "summary": {},
            "items": [
                {"stock_code": "2379.TW", "base_code": "2379", "stock_name": "瑞昱", "radar_groups": ["自選股3"], "sentiment_score": 87, "action": "buy", "action_label": "買進", "one_sentence": "舊版高評"},
                {"stock_code": "2330.TW", "base_code": "2330", "stock_name": "台積電", "radar_groups": ["自選股1"], "sentiment_score": 72, "action": "buy", "action_label": "買進", "one_sentence": "多頭延續"},
            ],
        }
        comparison = {
            "summary": {},
            "available_industries": ["半導體業"],
            "all_items": [
                {"stock_code": "2379.TW", "base_code": "2379", "stock_name": "瑞昱", "radar_industry": "半導體業", "in_radar": True, "radar_score": 90, "dsa_score": 87, "dsa_action": "buy", "is_disposal": False},
                {"stock_code": "2330.TW", "base_code": "2330", "stock_name": "台積電", "radar_industry": "半導體業", "in_radar": True, "radar_score": 85, "dsa_score": 78, "dsa_action": "buy", "is_disposal": False},
            ],
            "top35": [],
            "top100": [],
        }

        apply_daytrader_primary_layer(
            watchlist_board=watchlist_board,
            comparison=comparison,
            dt_results=dt_results,
        )
        # 2330 (PASS) MUST outrank 2379 (BLOCK), and 2379 MUST be downgraded to BLOCK/sell
        self.assertEqual(watchlist_board["items"][0]["base_code"], "2330")
        self.assertEqual(watchlist_board["items"][1]["base_code"], "2379")
        self.assertEqual(watchlist_board["items"][1]["dt_risk_verdict"], "BLOCK")
        self.assertEqual(watchlist_board["items"][1]["action"], "sell")
        self.assertEqual(comparison["top35"][0]["base_code"], "2330")

        html = render_cloud_cockpit_html(comparison=comparison, watchlist=watchlist_board)
        self.assertIn("DayTrader 主引擎戰情室", html)
        self.assertIn("inp-dt-budget", html)
        self.assertIn("tm-prob-bar", html)
        self.assertIn("renderFanChartSvg", html)
        self.assertIn('dualView: "table"', html)
        self.assertIn('wlView: "table"', html)
        self.assertIn("dsa_cloud_pinned_v1", html)
        self.assertIn("data-pin-code", html)
        self.assertIn("data-sort-col", html)
        self.assertIn('id="detail-pane"', html)
        self.assertIn("split-wrap", html)
        self.assertNotIn("stock-detail-modal", html)
        self.assertIn("renderDetailKlineSvg", html)
        self.assertIn("renderMiniCandleSvg", html)
        self.assertIn("renderMiniMacdSvg", html)
        self.assertIn('"6m"', html)
        self.assertIn('12,"1年"', html)
        self.assertIn('"1.5m"', html)
        self.assertIn('"2.5m"', html)
        self.assertIn('_d <= 30', html)
        self.assertIn("dsa_cloud_wl_groups_v1", html)
        self.assertIn("hydrateLocalStocksFromCnyes", html)

        # Verify 1d ~ 12m/1y (business-day horizons 1..30d + 1..12m) multi-timeframe telemetry attached on items
        tfs = watchlist_board["items"][0]["dt_timeframes"]
        for k in ("1d", "6d", "8d", "9d", "11d", "14d", "18d", "20d", "24d", "30d", "1m", "1.5m", "2m", "2.5m", "3m", "6m", "7m", "11m", "12m"):
            self.assertIn(k, tfs)
            self.assertIn("ret", tfs[k])
            self.assertIn("trapped", tfs[k])
        self.assertGreaterEqual(len(watchlist_board["items"][0]["dt_chart_bars"]), 20)


if __name__ == "__main__":
    unittest.main()
