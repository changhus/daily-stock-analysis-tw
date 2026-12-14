# -*- coding: utf-8 -*-
"""TwMarketStatsFetcher — Taiwan TWSE daily market turnover, breadth, and 3-major institutional totals.

Data-layer only, ``tw``-only, strictly additive and fail-open.
Sources (Taiwan Government Open Data, OGDL v1, commercial-safe, no API key):
  - TWSE FMTQIK: daily market turnover & volume
    https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK?response=json
  - TWSE BFI82U: market-wide 三大法人買賣超金額 (TWD)
    https://www.twse.com.tw/rwd/zh/fund/BFI82U?response=json
  - TWSE MI_INDEX (type=MS): listed stock advancers/decliners/limit-up/limit-down
    https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?response=json&type=MS

Fail-open contract: any network error, timeout, rate-limit, empty payload, or schema
change returns ``None`` (or partial fields) and never raises into the caller.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
import re
import threading
import time
from typing import Any, Dict, Optional, Tuple

import requests

from data_provider.realtime_types import CircuitBreaker

logger = logging.getLogger(__name__)

_TAIPEI_TZ = timezone(timedelta(hours=8))
_INST_RELEASE_HOUR_TPE = 17


def _inst_release_cutoff_epoch(now_ts: Optional[float] = None) -> Optional[float]:
    """Return today's 17:00 Asia/Taipei epoch on Mon-Fri at/after 17:00, else None."""
    now_tpe = datetime.fromtimestamp(time.time() if now_ts is None else now_ts, tz=_TAIPEI_TZ)
    if now_tpe.weekday() < 5 and now_tpe.hour >= _INST_RELEASE_HOUR_TPE:
        return datetime(
            now_tpe.year, now_tpe.month, now_tpe.day, _INST_RELEASE_HOUR_TPE, 0, 0, tzinfo=_TAIPEI_TZ
        ).timestamp()
    return None

_FMTQIK_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK"
_BFI82U_URL = "https://www.twse.com.tw/rwd/zh/fund/BFI82U"
_MI_INDEX_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX"
_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
_COUNT_WITH_LIMIT_RE = re.compile(r"^\s*([\d,]+)\s*(?:\(\s*([\d,]+)\s*\))?\s*$")


def _to_float(value: Any) -> Optional[float]:
    try:
        text = str(value).replace(",", "").replace(" ", "").strip()
    except (TypeError, ValueError):
        return None
    if text in ("", "-", "--", "—"):
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _parse_count_and_limit(value: Any) -> Tuple[Optional[int], Optional[int]]:
    """Parse TWSE cells such as '788(84)' -> (788, 84) or '59' -> (59, None)."""
    text = str(value or "").strip()
    match = _COUNT_WITH_LIMIT_RE.match(text)
    if not match:
        return None, None
    main = int(match.group(1).replace(",", ""))
    limit = int(match.group(2).replace(",", "")) if match.group(2) else None
    return main, limit


def _format_ad_date(raw: Any) -> Optional[str]:
    text = str(raw or "").strip().replace("-", "").replace("/", "")
    if text.isdigit() and len(text) == 8:
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    return None


class TwMarketStatsFetcher:
    """Fetch TWSE daily market turnover, stock breadth, and 3-major institutional totals."""

    name = "TwMarketStatsFetcher"

    def __init__(
        self,
        *,
        cache_ttl_seconds: int = 900,
        min_request_interval: float = 1.2,
        timeout: int = 12,
    ) -> None:
        self._cache: Optional[Dict[str, Any]] = None
        self._cache_at: float = 0.0
        self._cache_ttl = cache_ttl_seconds
        self._min_interval = min_request_interval
        self._timeout = timeout
        self._last_request_at = 0.0
        self._lock = threading.Lock()
        self._throttle_lock = threading.Lock()
        self._breaker = CircuitBreaker(failure_threshold=3, cooldown_seconds=300.0)

    def get_market_stats(self) -> Optional[Dict[str, Any]]:
        """Return latest TWSE market stats dict, or None on total failure (fail-open)."""
        now_ts = time.time()
        cutoff_ts = _inst_release_cutoff_epoch(now_ts)
        with self._lock:
            pre_release_stale = cutoff_ts is not None and self._cache_at < cutoff_ts
            if self._cache is not None and (now_ts - self._cache_at) < self._cache_ttl and not pre_release_stale:
                return dict(self._cache)

        if not self._breaker.is_available("twse_market_stats"):
            logger.info("[tw-market-stats] circuit open; skipping fetch")
            return None

        result: Dict[str, Any] = {}
        any_network_ok = False
        last_err: Optional[str] = None

        for section_name, loader in (
            ("fmtqik", self._fetch_fmtqik),
            ("bfi82u", self._fetch_bfi82u),
            ("mi_index", self._fetch_mi_index),
        ):
            try:
                part = loader()
                any_network_ok = True
                if part:
                    result.update(part)
            except Exception as exc:  # noqa: BLE001 - fail-open by contract
                last_err = str(exc)
                logger.info("[tw-market-stats] %s fetch failed: %s", section_name, exc)

        if any_network_ok:
            self._breaker.record_success("twse_market_stats")
        elif last_err is not None:
            self._breaker.record_failure("twse_market_stats", last_err)

        if not result:
            return None

        result["source"] = "TWSE"
        with self._lock:
            self._cache = dict(result)
            self._cache_at = time.time()
        return result

    def _throttle(self) -> None:
        with self._throttle_lock:
            wait = self._min_interval - (time.time() - self._last_request_at)
            if wait > 0:
                time.sleep(wait)
            self._last_request_at = time.time()

    def _get_json(self, url: str, params: Dict[str, str]) -> Any:
        self._throttle()
        resp = requests.get(
            url,
            params=params,
            headers={"User-Agent": _UA, "Accept": "application/json"},
            timeout=self._timeout,
        )
        resp.raise_for_status()
        return resp.json()

    def _fetch_fmtqik(self) -> Dict[str, Any]:
        payload = self._get_json(_FMTQIK_URL, {"response": "json"})
        if not isinstance(payload, dict) or payload.get("stat") != "OK":
            return {}
        fields = payload.get("fields") or []
        rows = payload.get("data") or []
        if not isinstance(fields, list) or not isinstance(rows, list) or not rows:
            return {}
        idx = {str(col).strip(): i for i, col in enumerate(fields)}
        amount_i = idx.get("成交金額")
        if amount_i is None:
            return {}
        last_row = rows[-1]
        if not isinstance(last_row, list) or amount_i >= len(last_row):
            return {}
        turnover_twd = _to_float(last_row[amount_i])
        if turnover_twd is None or turnover_twd <= 0:
            return {}
        out: Dict[str, Any] = {
            "turnover_twd": turnover_twd,
            "turnover_twd_100m": round(turnover_twd / 1e8, 2),
        }
        date_str = _format_ad_date(payload.get("date"))
        if date_str:
            out["date"] = date_str
        return out

    def _fetch_bfi82u(self) -> Dict[str, Any]:
        payload = self._get_json(_BFI82U_URL, {"response": "json"})
        if not isinstance(payload, dict) or payload.get("stat") != "OK":
            return {}
        fields = payload.get("fields") or []
        rows = payload.get("data") or []
        if not isinstance(fields, list) or not isinstance(rows, list) or not rows:
            return {}
        idx = {str(col).strip(): i for i, col in enumerate(fields)}
        name_i = idx.get("單位名稱")
        diff_i = idx.get("買賣差額")
        if name_i is None or diff_i is None:
            return {}

        foreign_twd: Optional[float] = None
        trust_twd: Optional[float] = None
        dealer_twd = 0.0
        has_dealer = False
        total_twd: Optional[float] = None

        for row in rows:
            if not isinstance(row, list) or max(name_i, diff_i) >= len(row):
                continue
            label = str(row[name_i]).strip()
            diff = _to_float(row[diff_i])
            if diff is None:
                continue
            if "外資及陸資(不含外資自營商)" in label:
                foreign_twd = diff
            elif label == "投信":
                trust_twd = diff
            elif label.startswith("自營商"):
                dealer_twd += diff
                has_dealer = True
            elif label == "合計":
                total_twd = diff

        out: Dict[str, Any] = {}
        if foreign_twd is not None:
            out["foreign_net_twd_100m"] = round(foreign_twd / 1e8, 2)
        if trust_twd is not None:
            out["trust_net_twd_100m"] = round(trust_twd / 1e8, 2)
        if has_dealer:
            out["dealer_net_twd_100m"] = round(dealer_twd / 1e8, 2)
        if total_twd is not None:
            out["total_inst_net_twd_100m"] = round(total_twd / 1e8, 2)
        date_str = _format_ad_date(payload.get("date"))
        if out and date_str:
            out["inst_date"] = date_str
        return out

    def _fetch_mi_index(self) -> Dict[str, Any]:
        payload = self._get_json(_MI_INDEX_URL, {"response": "json", "type": "MS"})
        if not isinstance(payload, dict) or payload.get("stat") != "OK":
            return {}
        tables = payload.get("tables") or []
        if not isinstance(tables, list):
            return {}

        target_table = None
        for table in tables:
            if isinstance(table, dict) and "漲跌證券數合計" in str(table.get("title") or ""):
                target_table = table
                break
        if not target_table:
            return {}

        fields = target_table.get("fields") or []
        rows = target_table.get("data") or []
        if not isinstance(fields, list) or not isinstance(rows, list):
            return {}
        idx = {str(col).strip(): i for i, col in enumerate(fields)}
        type_i = idx.get("類型")
        stock_i = idx.get("股票")
        if type_i is None or stock_i is None:
            return {}

        out: Dict[str, Any] = {}
        for row in rows:
            if not isinstance(row, list) or max(type_i, stock_i) >= len(row):
                continue
            label = str(row[type_i]).strip()
            cell = row[stock_i]
            if label.startswith("上漲"):
                up_count, limit_up = _parse_count_and_limit(cell)
                if up_count is not None:
                    out["up_count"] = up_count
                if limit_up is not None:
                    out["limit_up_count"] = limit_up
            elif label.startswith("下跌"):
                down_count, limit_down = _parse_count_and_limit(cell)
                if down_count is not None:
                    out["down_count"] = down_count
                if limit_down is not None:
                    out["limit_down_count"] = limit_down
            elif label == "持平":
                flat_count, _ = _parse_count_and_limit(cell)
                if flat_count is not None:
                    out["flat_count"] = flat_count
        return out
