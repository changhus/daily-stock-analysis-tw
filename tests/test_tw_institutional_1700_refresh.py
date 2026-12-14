# -*- coding: utf-8 -*-
"""Offline tests for Taiwan 17:00 institutional (三大法人) release schedule and cache refresh."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import data_provider.tw_exchange_batch_fetcher as batch_mod
from data_provider.tw_institutional_fetcher import TwInstitutionalFetcher
from data_provider.tw_market_stats_fetcher import TwMarketStatsFetcher
from scripts.run_cloud_cockpit import resolve_run_label
import src.services.tw_chips_60d_service as chips60_mod

_TPE = timezone(timedelta(hours=8))


class TestTwInstitutional1700Refresh(unittest.TestCase):
    def test_cloud_cockpit_workflow_post_market_cron_after_1700(self) -> None:
        wf_path = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "tw-cloud-cockpit.yml"
        wf_txt = wf_path.read_text(encoding="utf-8")
        self.assertIn("cron: '45 9 * * 1-5'", wf_txt)
        self.assertNotIn("cron: '45 8 * * 1-5'", wf_txt)
        self.assertIn("盤後完整 17:45", wf_txt)
        t_post = datetime(2026, 12, 14, 17, 45, tzinfo=_TPE)
        self.assertEqual(resolve_run_label("auto", now_tpe=t_post), "盤後完整 17:45")

    def test_batch_streaks_synchronously_fetches_today_after_1700_even_with_cached_past_days(self) -> None:
        today = date(2026, 12, 14)  # Monday
        t_1710 = datetime(2026, 12, 14, 17, 10, tzinfo=_TPE)
        past_days = [date(2026, 12, 11), date(2026, 12, 10), date(2026, 12, 9)]

        with tempfile.TemporaryDirectory() as tmpdir:
            cache_dir = Path(tmpdir)
            for d in past_days:
                ymd = d.strftime("%Y%m%d")
                (cache_dir / f"twse_{ymd}.json").write_text(
                    json.dumps({"2330": [100, 10, 5, 115]}), encoding="utf-8"
                )
                (cache_dir / f"tpex_{ymd}.json").write_text(
                    json.dumps({"3105": [50, 5, 2, 57]}), encoding="utf-8"
                )

            def _fake_http(url: str, *, params=None, timeout: float = 10.0):
                if "T86" in url:
                    return {
                        "stat": "OK",
                        "date": "20261214",
                        "fields": [
                            "證券代號",
                            "外陸資買賣超股數(不含外資自營商)",
                            "投信買賣超股數",
                            "自營商買賣超股數",
                            "三大法人買賣超股數",
                        ],
                        "data": [["2330", "200,000", "20,000", "10,000", "230,000"]],
                    }
                return {
                    "date": "20261214",
                    "tables": [
                        {
                            "date": "20261214",
                            "fields": [
                                "代號",
                                "外資及陸資買賣超股數",
                                "投信買賣超股數",
                                "自營商買賣超股數",
                                "三大法人買賣超股數合計",
                            ],
                            "data": [["3105", "80,000", "10,000", "0", "90,000"]],
                        }
                    ],
                }

            with (
                patch.object(batch_mod, "_INST_DISK_CACHE_DIR", cache_dir),
                patch.object(batch_mod, "_INST_STREAK_CACHE", (0.0, 0.0, {})),
                patch.object(batch_mod, "_taipei_now", return_value=t_1710),
                patch.object(batch_mod, "_is_tw_trading_day", return_value=True),
                patch.object(batch_mod, "_http_get_json", side_effect=_fake_http),
                patch.object(batch_mod, "_trigger_background_inst_topup"),
            ):
                streaks = batch_mod.get_tw_institutional_streaks(target_days=4, force_refresh=False)

            self.assertIn("2330.TW", streaks)
            self.assertEqual(streaks["2330.TW"]["latest_date"], today.isoformat())
            self.assertEqual(streaks["2330.TW"]["total_1d_lots"], 230)
            self.assertEqual(streaks["2330.TW"]["total_streak"], 4)
            self.assertIn("3105.TWO", streaks)
            self.assertEqual(streaks["3105.TWO"]["latest_date"], today.isoformat())
            self.assertEqual(streaks["3105.TWO"]["total_1d_lots"], 90)

    def test_disk_cache_invalidates_pre_1700_today_file_and_keeps_post_1700_file(self) -> None:
        today = date(2026, 12, 14)
        t_1630 = datetime(2026, 12, 14, 16, 30, tzinfo=_TPE)
        t_1705 = datetime(2026, 12, 14, 17, 5, tzinfo=_TPE)
        t_1720 = datetime(2026, 12, 14, 17, 20, tzinfo=_TPE)

        with tempfile.TemporaryDirectory() as tmpdir:
            cache_dir = Path(tmpdir)
            f = cache_dir / "twse_20261214.json"
            f.write_text(json.dumps({"2330": [1, 2, 3, 6]}), encoding="utf-8")
            os.utime(f, (t_1630.timestamp(), t_1630.timestamp()))

            with (
                patch.object(batch_mod, "_INST_DISK_CACHE_DIR", cache_dir),
                patch.object(batch_mod, "_is_tw_trading_day", return_value=True),
                patch.object(batch_mod.time, "time", return_value=t_1720.timestamp()),
            ):
                self.assertIsNone(batch_mod._read_daily_inst_disk_cache("twse", today, today, now_tpe=t_1720))

            os.utime(f, (t_1705.timestamp(), t_1705.timestamp()))
            with (
                patch.object(batch_mod, "_INST_DISK_CACHE_DIR", cache_dir),
                patch.object(batch_mod, "_is_tw_trading_day", return_value=True),
                patch.object(batch_mod.time, "time", return_value=t_1720.timestamp()),
            ):
                hit = batch_mod._read_daily_inst_disk_cache("twse", today, today, now_tpe=t_1720)
                self.assertEqual(hit, {"2330": [1, 2, 3, 6]})

    def test_backfill_chips_60d_overlays_today_official_without_finmind_after_1700(self) -> None:
        t_1720 = datetime(2026, 12, 14, 17, 20, tzinfo=_TPE)
        hist_rows = [[f"2026-11-{d:02d}", 10, 5, 1, 16] for d in range(1, 21)]
        items = [
            {
                "stock_code": "2330.TW",
                "chips_daily_60d": list(hist_rows),
                "chips_latest_date": "2026-11-20",
                "radar_foreign_5d": 50,
                "radar_trust_5d": 25,
                "radar_dealer_5d": 5,
                "radar_total_5d": 80,
            }
        ]

        with (
            patch.object(chips60_mod, "_taipei_now", return_value=t_1720),
            patch.object(chips60_mod, "_expect_today_inst_release", return_value=True),
            patch.object(
                chips60_mod,
                "_fetch_official_recent_days",
                return_value=[{"2330": ["2026-12-14", 500, 100, 20, 620]}],
            ),
            patch.object(chips60_mod, "_fetch_finmind_chips_60d") as mock_fm,
        ):
            applied = chips60_mod.backfill_chips_60d_for_items(items)

        self.assertEqual(applied, 1)
        mock_fm.assert_not_called()
        self.assertEqual(items[0]["chips_latest_date"], "2026-12-14")
        self.assertEqual(items[0]["chips_1d"]["total"], 620)
        self.assertEqual(items[0]["radar_foreign_5d"], 540)
        self.assertEqual(items[0]["radar_trust_5d"], 120)

    def test_institutional_and_market_stats_in_memory_cache_invalidate_at_1700(self) -> None:
        t_1655 = datetime(2026, 12, 14, 16, 55, tzinfo=_TPE).timestamp()
        t_1705 = datetime(2026, 12, 14, 17, 5, tzinfo=_TPE).timestamp()

        t86_old = {
            "stat": "OK",
            "date": "20261211",
            "fields": [
                "證券代號",
                "外陸資買賣超股數(不含外資自營商)",
                "投信買賣超股數",
                "自營商買賣超股數",
                "三大法人買賣超股數",
            ],
            "data": [["2330", "1,000", "0", "0", "1,000"]],
        }
        t86_new = {
            "stat": "OK",
            "date": "20261214",
            "fields": t86_old["fields"],
            "data": [["2330", "9,000", "1,000", "0", "10,000"]],
        }

        def _resp(payload):
            r = MagicMock()
            r.status_code = 200
            r.json.return_value = payload
            r.raise_for_status.return_value = None
            return r

        fetcher = TwInstitutionalFetcher(cache_ttl_seconds=900, min_request_interval=0)
        with (
            patch("data_provider.tw_institutional_fetcher.time.time", return_value=t_1655),
            patch("data_provider.tw_institutional_fetcher.requests.get", return_value=_resp(t86_old)),
        ):
            r1 = fetcher.get_institutional_net("2330.TW")
        self.assertEqual(r1["date"], "20261211")

        # 10 min later (still within 15-min TTL) but crossed 17:00 -> MUST refetch!
        with (
            patch("data_provider.tw_institutional_fetcher.time.time", return_value=t_1705),
            patch("data_provider.tw_institutional_fetcher.requests.get", return_value=_resp(t86_new)),
        ):
            r2 = fetcher.get_institutional_net("2330.TW")
        self.assertEqual(r2["date"], "20261214")
        self.assertEqual(r2["total_net"], 10000)

        # Same 17:00 invalidation for TwMarketStatsFetcher
        ms = TwMarketStatsFetcher(cache_ttl_seconds=900, min_request_interval=0)
        ms._cache = {"inst_date": "2026-12-11", "total_inst_net_twd_100m": -50.0, "source": "TWSE"}
        ms._cache_at = t_1655
        with (
            patch("data_provider.tw_market_stats_fetcher.time.time", return_value=t_1705),
            patch.object(ms, "_fetch_fmtqik", return_value={}),
            patch.object(
                ms,
                "_fetch_bfi82u",
                return_value={"inst_date": "2026-12-14", "total_inst_net_twd_100m": 120.5},
            ),
            patch.object(ms, "_fetch_mi_index", return_value={}),
        ):
            stats = ms.get_market_stats()
        self.assertEqual(stats["inst_date"], "2026-12-14")
        self.assertEqual(stats["total_inst_net_twd_100m"], 120.5)


if __name__ == "__main__":
    unittest.main()
