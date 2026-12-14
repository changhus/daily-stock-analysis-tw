# -*- coding: utf-8 -*-
"""Batch Taiwan Exchange (TWSE / TPEx / MIS / MOPS) & Yahoo Taiwan Stock RSS fetcher.

Provides fast, cached, whole-market and batch Taiwan market data endpoints so
40+ stock watchlists and individual analyses avoid slow per-ticker scraping:
  1. TWSE MIS batch realtime quotes (1 HTTP call for up to 40 TWSE + TPEx codes)
  2. TWSE/TPEx/Emerging OpenAPI daily fallback quotes (1 HTTP call per exchange)
  3. TWSE BWIBBU_ALL & TPEx PE-ratio official valuation table (PE / PB / Yield)
  4. TWSE/TPEx MOPS material announcements OpenAPI (official corporate disclosures)
  5. Yahoo Taiwan Stock RSS news per ticker (`tw.stock.yahoo.com/rss?s=...`)
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import html
import json
import logging
from pathlib import Path
import re
import threading
import time
from typing import Any, Dict, List, Optional, Sequence
import unicodedata
import xml.etree.ElementTree as ET

import requests

logger = logging.getLogger(__name__)

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
_TAIPEI_TZ = timezone(timedelta(hours=8))

TWSE_MIS_URL = "https://mis.twse.com.tw/stock/api/getStockInfo.jsp"
TWSE_DAY_ALL_URL = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
TPEX_QUOTES_URL = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_quotes"
TPEX_ESB_URL = "https://www.tpex.org.tw/openapi/v1/tpex_esb_latest_statistics"
TWSE_BWIBBU_URL = "https://openapi.twse.com.tw/v1/exchangeReport/BWIBBU_ALL"
TPEX_PERATIO_URL = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_peratio_analysis"
TWSE_MOPS_URL = "https://openapi.twse.com.tw/v1/opendata/t187ap04_L"
TPEX_MOPS_URL = "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap04_O"
TWSE_T86_URL = "https://www.twse.com.tw/rwd/zh/fund/T86"
TPEX_RWD_CHIPS_URL = "https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade"
YAHOO_TW_RSS_URL = "https://tw.stock.yahoo.com/rss"

_CACHE_LOCK = threading.Lock()
_VALUATION_CACHE: tuple[float, Dict[str, Dict[str, Any]]] = (0.0, {})
_MOPS_CACHE: tuple[float, Dict[str, List[Dict[str, str]]]] = (0.0, {})
_DAILY_SNAPSHOT_CACHE: tuple[float, Dict[str, Dict[str, Any]]] = (0.0, {})
_MIS_BATCH_CACHE: Dict[str, tuple[float, Dict[str, Dict[str, Any]]]] = {}
_INST_STREAK_CACHE: tuple[float, float, Dict[str, Dict[str, Any]]] = (0.0, 0.0, {})

_VALUATION_TTL_SECONDS = 1800.0
_MOPS_TTL_SECONDS = 900.0
_DAILY_SNAPSHOT_TTL_SECONDS = 300.0
_MIS_CACHE_TTL_SECONDS = 15.0
_INST_STREAK_TTL_SECONDS = 1800.0
_INST_RELEASE_HOUR_TPE = 17
_INST_DISK_CACHE_DIR = Path(__file__).resolve().parents[1] / "data" / "cache" / "tw_inst_daily"
_INST_BG_REFRESH_RUNNING = False


def _taipei_now() -> datetime:
    return datetime.now(_TAIPEI_TZ)


def _is_tw_trading_day(day_obj: date) -> bool:
    if day_obj.weekday() >= 5:
        return False
    try:
        from src.core.trading_calendar import is_market_open

        return bool(is_market_open("tw", day_obj))
    except Exception:
        return True


def _inst_release_cutoff_epoch(now_tpe: Optional[datetime] = None) -> Optional[float]:
    """Return today's 17:00 Asia/Taipei epoch on trading days at/after 17:00, else None."""
    now = now_tpe or _taipei_now()
    if now.tzinfo is None:
        now = now.replace(tzinfo=_TAIPEI_TZ)
    else:
        now = now.astimezone(_TAIPEI_TZ)
    if _is_tw_trading_day(now.date()) and now.hour >= _INST_RELEASE_HOUR_TPE:
        return datetime(now.year, now.month, now.day, _INST_RELEASE_HOUR_TPE, 0, 0, tzinfo=_TAIPEI_TZ).timestamp()
    return None


def _clean_text(value: Any) -> str:
    text = html.unescape(str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"\s+", " ", text).strip()


def _safe_float(value: Any) -> Optional[float]:
    text = str(value or "").strip().replace(",", "").replace("%", "")
    if not text or text in {"-", "--", "N/A", "null", "None"}:
        return None
    try:
        num = float(text)
        return num if num == num else None  # exclude NaN
    except (TypeError, ValueError):
        return None


def _safe_int(value: Any) -> Optional[int]:
    num = _safe_float(value)
    return int(round(num)) if num is not None else None


def _parse_roc_date(raw: Any) -> Optional[str]:
    """Convert ROC date strings like '1151202' or '115/12/02' to 'YYYY-MM-DD'."""
    digits = re.sub(r"[^0-9]", "", str(raw or "").strip())
    if len(digits) == 8:
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
    if len(digits) == 7:
        try:
            year = int(digits[:3]) + 1911
            return f"{year:04d}-{digits[3:5]}-{digits[5:7]}"
        except ValueError:
            return None
    return None


def _split_tw_code(stock_code: str) -> tuple[str, str, str]:
    """Return (canonical_code, base_code, suffix) for a Taiwan ticker."""
    upper = unicodedata.normalize("NFKC", str(stock_code or "")).strip().upper()
    if upper.endswith(".TWO"):
        return upper, upper[:-4], "TWO"
    if upper.endswith(".TW"):
        return upper, upper[:-3], "TW"
    return f"{upper}.TW", upper, "TW"


def build_tw_external_links(stock_code: str) -> Dict[str, str]:
    """Build direct Yahoo Taiwan Stock, TWSE MIS, and MOPS disclosure URLs."""
    canonical, base, _ = _split_tw_code(stock_code)
    return {
        "yahoo_url": f"https://tw.stock.yahoo.com/quote/{canonical}",
        "twse_url": f"https://mis.twse.com.tw/stock/fibest.jsp?stock={base}",
        "mops_url": "https://mops.twse.com.tw/mops/web/t05sr01_1",
    }


def _http_get_json(url: str, *, params: Optional[Dict[str, Any]] = None, timeout: float = 10.0) -> Any:
    resp = requests.get(
        url,
        params=params,
        headers={"User-Agent": _USER_AGENT, "Accept": "application/json"},
        timeout=timeout,
    )
    resp.raise_for_status()
    return resp.json()


def get_tw_daily_snapshot_table(
    *,
    timeout: float = 12.0,
    force_refresh: bool = False,
) -> Dict[str, Dict[str, Any]]:
    """Fetch whole-market TWSE + TPEx + Emerging snapshot prices in 3 parallel HTTP calls."""
    global _DAILY_SNAPSHOT_CACHE
    now = time.monotonic()
    with _CACHE_LOCK:
        ts, cached = _DAILY_SNAPSHOT_CACHE
        if not force_refresh and cached and (now - ts) < _DAILY_SNAPSHOT_TTL_SECONDS:
            return cached

    def _fetch_twse() -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        try:
            rows = _http_get_json(TWSE_DAY_ALL_URL, timeout=timeout)
            if not isinstance(rows, list):
                return out
            for item in rows:
                if not isinstance(item, dict):
                    continue
                base = _clean_text(item.get("Code")).upper()
                if not base:
                    continue
                close = _safe_float(item.get("ClosingPrice"))
                chg = _safe_float(item.get("Change"))
                pre_close = (close - chg) if (close is not None and chg is not None) else None
                chg_pct = (
                    round((chg / pre_close) * 100.0, 2)
                    if (chg is not None and pre_close and pre_close > 0)
                    else None
                )
                vol_shares = _safe_int(item.get("TradeVolume"))
                out[f"{base}.TW"] = {
                    "code": f"{base}.TW",
                    "name": _clean_text(item.get("Name")),
                    "price": close,
                    "pre_close": round(pre_close, 4) if pre_close is not None else None,
                    "change_amount": chg,
                    "change_pct": chg_pct,
                    "open": _safe_float(item.get("OpeningPrice")),
                    "high": _safe_float(item.get("HighestPrice")),
                    "low": _safe_float(item.get("LowestPrice")),
                    "volume_lots": (vol_shares // 1000) if vol_shares is not None else None,
                    "amount": _safe_float(item.get("TradeValue")),
                    "quote_date": _parse_roc_date(item.get("Date")),
                    "source": "twse_openapi",
                }
        except Exception as exc:
            logger.debug("[TWBatch] TWSE STOCK_DAY_ALL fetch failed: %s", exc)
        return out

    def _fetch_tpex() -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        try:
            rows = _http_get_json(TPEX_QUOTES_URL, timeout=timeout)
            if not isinstance(rows, list):
                return out
            for item in rows:
                if not isinstance(item, dict):
                    continue
                base = _clean_text(item.get("SecuritiesCompanyCode")).upper()
                if not base:
                    continue
                close = _safe_float(item.get("Close"))
                chg = _safe_float(item.get("Change"))
                pre_close = (close - chg) if (close is not None and chg is not None) else None
                chg_pct = (
                    round((chg / pre_close) * 100.0, 2)
                    if (chg is not None and pre_close and pre_close > 0)
                    else None
                )
                vol_shares = _safe_int(item.get("TradingShares"))
                out[f"{base}.TWO"] = {
                    "code": f"{base}.TWO",
                    "name": _clean_text(item.get("CompanyName")),
                    "price": close,
                    "pre_close": round(pre_close, 4) if pre_close is not None else None,
                    "change_amount": chg,
                    "change_pct": chg_pct,
                    "open": _safe_float(item.get("Open")),
                    "high": _safe_float(item.get("High")),
                    "low": _safe_float(item.get("Low")),
                    "volume_lots": (vol_shares // 1000) if vol_shares is not None else None,
                    "amount": _safe_float(item.get("TransactionAmount")),
                    "quote_date": _parse_roc_date(item.get("Date")),
                    "source": "tpex_openapi",
                }
        except Exception as exc:
            logger.debug("[TWBatch] TPEx mainboard quotes fetch failed: %s", exc)
        return out

    def _fetch_esb() -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        try:
            rows = _http_get_json(TPEX_ESB_URL, timeout=timeout)
            if not isinstance(rows, list):
                return out
            for item in rows:
                if not isinstance(item, dict):
                    continue
                base = _clean_text(item.get("SecuritiesCompanyCode")).upper()
                if not base:
                    continue
                close = _safe_float(item.get("LatestPrice")) or _safe_float(item.get("Average"))
                pre_close = _safe_float(item.get("PreviousAveragePrice"))
                chg = (
                    round(close - pre_close, 4)
                    if (close is not None and pre_close is not None)
                    else None
                )
                chg_pct = (
                    round((chg / pre_close) * 100.0, 2)
                    if (chg is not None and pre_close and pre_close > 0)
                    else None
                )
                vol_shares = _safe_int(item.get("TransactionVolume"))
                out[f"{base}.TWO"] = {
                    "code": f"{base}.TWO",
                    "name": _clean_text(item.get("CompanyName")),
                    "price": close,
                    "pre_close": pre_close,
                    "change_amount": chg,
                    "change_pct": chg_pct,
                    "open": None,
                    "high": _safe_float(item.get("Highest")),
                    "low": _safe_float(item.get("Lowest")),
                    "volume_lots": (vol_shares // 1000) if vol_shares is not None else None,
                    "amount": None,
                    "quote_date": _parse_roc_date(item.get("Date")),
                    "source": "tpex_esb",
                }
        except Exception as exc:
            logger.debug("[TWBatch] TPEx Emerging quotes fetch failed: %s", exc)
        return out

    merged: Dict[str, Dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="tw_snap_") as pool:
        f_esb = pool.submit(_fetch_esb)
        f_tpex = pool.submit(_fetch_tpex)
        f_twse = pool.submit(_fetch_twse)
        for fut in (f_esb, f_tpex, f_twse):
            merged.update(fut.result())

    if merged:
        with _CACHE_LOCK:
            _DAILY_SNAPSHOT_CACHE = (time.monotonic(), merged)
    return merged


def fetch_tw_mis_realtime_batch(
    codes: Sequence[str],
    *,
    timeout: float = 8.0,
    force_refresh: bool = False,
) -> Dict[str, Dict[str, Any]]:
    """Fetch batch realtime quotes from TWSE MIS for TWSE (.TW) and TPEx (.TWO) tickers.

    Falls back to cached TWSE/TPEx/Emerging OpenAPI daily snapshots for symbols where
    MIS has no matched trade yet (premarket or Emerging stocks).
    """
    normalized_codes: List[str] = []
    seen = set()
    for raw in codes:
        canonical, base, suffix = _split_tw_code(raw)
        if not base or canonical in seen:
            continue
        seen.add(canonical)
        normalized_codes.append(canonical)
    if not normalized_codes:
        return {}

    cache_key = ",".join(sorted(normalized_codes))
    now = time.monotonic()
    if not force_refresh:
        with _CACHE_LOCK:
            entry = _MIS_BATCH_CACHE.get(cache_key)
            if entry and (now - entry[0]) < _MIS_CACHE_TTL_SECONDS:
                return entry[1]

    results: Dict[str, Dict[str, Any]] = {}
    chunk_size = 40

    def _fetch_chunk(chunk: List[str]) -> Dict[str, Dict[str, Any]]:
        chunk_out: Dict[str, Dict[str, Any]] = {}
        ex_parts = []
        base_to_canonical: Dict[str, str] = {}
        for canonical in chunk:
            _, base, suffix = _split_tw_code(canonical)
            prefix = "otc" if suffix == "TWO" else "tse"
            # Note: TWSE MIS always uses `.tw` suffix even for TPEx (`otc_6488.tw`).
            ex_parts.append(f"{prefix}_{base}.tw")
            base_to_canonical[base] = canonical
        try:
            payload = _http_get_json(
                TWSE_MIS_URL,
                params={"ex_ch": "|".join(ex_parts), "json": "1", "delay": "0"},
                timeout=timeout,
            )
            msg_array = payload.get("msgArray") if isinstance(payload, dict) else None
            if not isinstance(msg_array, list):
                return chunk_out
            for row in msg_array:
                if not isinstance(row, dict):
                    continue
                base = _clean_text(row.get("c")).upper()
                if not base:
                    continue
                canonical = base_to_canonical.get(base)
                if not canonical:
                    ex = _clean_text(row.get("ex")).lower()
                    canonical = f"{base}.TWO" if ex == "otc" else f"{base}.TW"

                price = _safe_float(row.get("z"))
                if price is None or price <= 0:
                    price = _safe_float(row.get("pz"))
                if price is None or price <= 0:
                    # Fallback to top bid/ask price during auctions or illiquid ticks.
                    bid = _safe_float(str(row.get("b") or "").split("_")[0])
                    ask = _safe_float(str(row.get("a") or "").split("_")[0])
                    if bid and bid > 0 and ask and ask > 0:
                        price = round((bid + ask) / 2.0, 4)
                    elif bid and bid > 0:
                        price = bid
                    elif ask and ask > 0:
                        price = ask
                pre_close = _safe_float(row.get("y"))
                if (price is None or price <= 0) and pre_close and pre_close > 0:
                    price = pre_close
                if price is None or price <= 0:
                    continue

                chg_amt = round(price - pre_close, 4) if (pre_close and pre_close > 0) else None
                chg_pct = (
                    round((chg_amt / pre_close) * 100.0, 2)
                    if (chg_amt is not None and pre_close and pre_close > 0)
                    else None
                )
                chunk_out[canonical] = {
                    "code": canonical,
                    "name": _clean_text(row.get("n")),
                    "price": round(price, 4),
                    "pre_close": pre_close,
                    "change_amount": chg_amt,
                    "change_pct": chg_pct,
                    "open": _safe_float(row.get("o")),
                    "high": _safe_float(row.get("h")),
                    "low": _safe_float(row.get("l")),
                    "volume_lots": _safe_int(row.get("v")),
                    "quote_time": _clean_text(row.get("t")) or None,
                    "quote_date": _parse_roc_date(row.get("d")),
                    "source": "twse_mis",
                }
        except Exception as exc:
            logger.debug("[TWBatch] TWSE MIS batch query failed for %d symbol(s): %s", len(chunk), exc)
        return chunk_out

    chunks = [normalized_codes[i:i + chunk_size] for i in range(0, len(normalized_codes), chunk_size)]
    if len(chunks) == 1:
        results.update(_fetch_chunk(chunks[0]))
    else:
        with ThreadPoolExecutor(max_workers=min(3, len(chunks)), thread_name_prefix="tw_mis_") as pool:
            for fut in [pool.submit(_fetch_chunk, c) for c in chunks]:
                results.update(fut.result())

    # Fill any missing symbols (e.g. Emerging stocks or pre-auction) from OpenAPI daily snapshots.
    missing = [c for c in normalized_codes if c not in results]
    if missing:
        snapshots = get_tw_daily_snapshot_table(timeout=timeout)
        for canonical in missing:
            snap = snapshots.get(canonical)
            if snap and snap.get("price") is not None:
                results[canonical] = dict(snap)

    for canonical, item in results.items():
        item.update(build_tw_external_links(canonical))

    if results:
        with _CACHE_LOCK:
            if len(_MIS_BATCH_CACHE) > 32:
                _MIS_BATCH_CACHE.clear()
            _MIS_BATCH_CACHE[cache_key] = (time.monotonic(), results)

    return results


def get_tw_valuation_table(
    *,
    timeout: float = 12.0,
    force_refresh: bool = False,
) -> Dict[str, Dict[str, Any]]:
    """Fetch official whole-market PE / PB / Dividend Yield for all TWSE & TPEx stocks."""
    global _VALUATION_CACHE
    now = time.monotonic()
    with _CACHE_LOCK:
        ts, cached = _VALUATION_CACHE
        if not force_refresh and cached and (now - ts) < _VALUATION_TTL_SECONDS:
            return cached

    def _fetch_twse_val() -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        try:
            rows = _http_get_json(TWSE_BWIBBU_URL, timeout=timeout)
            if not isinstance(rows, list):
                return out
            for item in rows:
                if not isinstance(item, dict):
                    continue
                base = _clean_text(item.get("Code")).upper()
                if not base:
                    continue
                out[base] = {
                    "pe_ratio": _safe_float(item.get("PEratio")),
                    "pb_ratio": _safe_float(item.get("PBratio")),
                    "dividend_yield": _safe_float(item.get("DividendYield")),
                    "dividend_per_share": None,
                    "date": _parse_roc_date(item.get("Date")),
                    "source": "twse_bwibbu",
                }
        except Exception as exc:
            logger.debug("[TWBatch] TWSE BWIBBU_ALL fetch failed: %s", exc)
        return out

    def _fetch_tpex_val() -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        try:
            rows = _http_get_json(TPEX_PERATIO_URL, timeout=timeout)
            if not isinstance(rows, list):
                return out
            for item in rows:
                if not isinstance(item, dict):
                    continue
                base = _clean_text(item.get("SecuritiesCompanyCode")).upper()
                if not base:
                    continue
                out[base] = {
                    "pe_ratio": _safe_float(item.get("PriceEarningRatio")),
                    "pb_ratio": _safe_float(item.get("PriceBookRatio")),
                    "dividend_yield": _safe_float(item.get("YieldRatio")),
                    "dividend_per_share": _safe_float(item.get("DividendPerShare")),
                    "date": _parse_roc_date(item.get("Date")),
                    "source": "tpex_peratio",
                }
        except Exception as exc:
            logger.debug("[TWBatch] TPEx PE-ratio fetch failed: %s", exc)
        return out

    merged: Dict[str, Dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="tw_val_") as pool:
        f_tpex = pool.submit(_fetch_tpex_val)
        f_twse = pool.submit(_fetch_twse_val)
        merged.update(f_tpex.result())
        merged.update(f_twse.result())

    if merged:
        with _CACHE_LOCK:
            _VALUATION_CACHE = (time.monotonic(), merged)
    return merged


def get_tw_mops_announcements_table(
    *,
    timeout: float = 12.0,
    force_refresh: bool = False,
) -> Dict[str, List[Dict[str, str]]]:
    """Fetch official TWSE & TPEx MOPS material announcements grouped by base stock code."""
    global _MOPS_CACHE
    now = time.monotonic()
    with _CACHE_LOCK:
        ts, cached = _MOPS_CACHE
        if not force_refresh and cached and (now - ts) < _MOPS_TTL_SECONDS:
            return cached

    def _fetch_twse_mops() -> Dict[str, List[Dict[str, str]]]:
        out: Dict[str, List[Dict[str, str]]] = {}
        try:
            rows = _http_get_json(TWSE_MOPS_URL, timeout=timeout)
            if not isinstance(rows, list):
                return out
            for item in rows:
                if not isinstance(item, dict):
                    continue
                base = _clean_text(item.get("公司代號")).upper()
                title = _clean_text(item.get("主旨 ") or item.get("主旨"))
                if not base or not title:
                    continue
                pub_date = _parse_roc_date(item.get("發言日期")) or _parse_roc_date(item.get("出表日期"))
                detail = _clean_text(item.get("說明"))[:180]
                out.setdefault(base, []).append({
                    "title": title,
                    "snippet": detail or f"TWSE 官方重大訊息（{base}）",
                    "published_date": pub_date or "",
                    "source": "TWSE 重大訊息",
                    "url": "https://mops.twse.com.tw/mops/web/t05sr01_1",
                })
        except Exception as exc:
            logger.debug("[TWBatch] TWSE MOPS material news fetch failed: %s", exc)
        return out

    def _fetch_tpex_mops() -> Dict[str, List[Dict[str, str]]]:
        out: Dict[str, List[Dict[str, str]]] = {}
        try:
            rows = _http_get_json(TPEX_MOPS_URL, timeout=timeout)
            if not isinstance(rows, list):
                return out
            for item in rows:
                if not isinstance(item, dict):
                    continue
                base = _clean_text(item.get("SecuritiesCompanyCode") or item.get("公司代號")).upper()
                title = _clean_text(item.get("主旨") or item.get("主旨 "))
                if not base or not title:
                    continue
                pub_date = _parse_roc_date(item.get("發言日期")) or _parse_roc_date(item.get("Date"))
                detail = _clean_text(item.get("說明"))[:180]
                out.setdefault(base, []).append({
                    "title": title,
                    "snippet": detail or f"TPEx 官方重大訊息（{base}）",
                    "published_date": pub_date or "",
                    "source": "TPEx 重大訊息",
                    "url": "https://mops.twse.com.tw/mops/web/t05sr01_1",
                })
        except Exception as exc:
            logger.debug("[TWBatch] TPEx MOPS material news fetch failed: %s", exc)
        return out

    merged: Dict[str, List[Dict[str, str]]] = {}
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="tw_mops_") as pool:
        f_twse = pool.submit(_fetch_twse_mops)
        f_tpex = pool.submit(_fetch_tpex_mops)
        for part in (f_twse.result(), f_tpex.result()):
            for base, items in part.items():
                merged.setdefault(base, []).extend(items)

    if merged:
        with _CACHE_LOCK:
            _MOPS_CACHE = (time.monotonic(), merged)
    return merged


def fetch_yahoo_tw_rss_news(
    stock_code: str,
    *,
    max_results: int = 6,
    timeout: float = 8.0,
) -> List[Dict[str, str]]:
    """Fetch official Yahoo Taiwan Stock RSS news for one Taiwan ticker."""
    canonical, _, _ = _split_tw_code(stock_code)
    try:
        resp = requests.get(
            YAHOO_TW_RSS_URL,
            params={"s": canonical},
            headers={
                "User-Agent": _USER_AGENT,
                "Accept": "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
            },
            timeout=timeout,
        )
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
    except Exception as exc:
        logger.debug("[TWBatch] Yahoo TW RSS fetch failed for %s: %s", canonical, exc)
        return []

    items: List[Dict[str, str]] = []
    for node in root.findall(".//item"):
        if len(items) >= max_results:
            break
        title = _clean_text(node.findtext("title"))
        url = (node.findtext("link") or "").strip()
        if not title or not url:
            continue
        snippet = _clean_text(node.findtext("description"))[:200] or title
        pub_raw = (node.findtext("pubDate") or "").strip()
        pub_date = ""
        if pub_raw:
            try:
                dt = parsedate_to_datetime(pub_raw)
                if dt.tzinfo is not None:
                    dt = dt.astimezone(_TAIPEI_TZ)
                pub_date = dt.strftime("%Y-%m-%d")
            except Exception:
                pub_date = ""
        items.append({
            "title": title,
            "snippet": snippet,
            "url": url,
            "source": "Yahoo奇摩股市",
            "published_date": pub_date,
        })
    return items


def get_tw_stock_realtime_quote(stock_code: str) -> Optional[Dict[str, Any]]:
    """Return fast TWSE MIS quote enriched with official TWSE/TPEx PE, PB, and yield."""
    canonical, base, _ = _split_tw_code(stock_code)
    batch = fetch_tw_mis_realtime_batch([canonical])
    quote = batch.get(canonical)
    if not quote:
        return None
    enriched = dict(quote)
    valuation = get_tw_valuation_table().get(base)
    if valuation:
        enriched["pe_ratio"] = valuation.get("pe_ratio")
        enriched["pb_ratio"] = valuation.get("pb_ratio")
        enriched["dividend_yield"] = valuation.get("dividend_yield")
    return enriched


def format_inst_streak_label(streak: Optional[int]) -> Optional[str]:
    """Format signed consecutive institutional net-buy/sell days into Taiwan labels.

    +2..+6 -> '連2'..'連6', >=+7 -> '連6+'
    -2..-6 -> '跑2'..'跑6', <=-7 -> '跑6+'
    -1, 0, +1, None -> None
    """
    if streak is None or abs(streak) < 2:
        return None
    if streak >= 7:
        return "連6+"
    if streak >= 2:
        return f"連{streak}"
    if streak <= -7:
        return "跑6+"
    return f"跑{abs(streak)}"


def _calc_signed_streak(values: Sequence[int]) -> int:
    """Calculate signed consecutive non-zero streak ending at the most recent day."""
    if not values or values[-1] == 0:
        return 0
    sign = 1 if values[-1] > 0 else -1
    count = 0
    for val in reversed(values):
        if (sign > 0 and val > 0) or (sign < 0 and val < 0):
            count += 1
        else:
            break
    return count * sign


def _shares_to_lots(shares: int) -> int:
    return int(round(shares / 1000.0))


def _parse_int_shares(value: Any) -> int:
    num = _safe_float(value)
    return int(round(num)) if num is not None else 0


def _parse_twse_t86_day(payload: Any) -> Dict[str, List[int]]:
    """Parse one day of TWSE T86 JSON into {code: [foreign_lots, trust_lots, dealer_lots, total_lots]}."""
    if not isinstance(payload, dict) or payload.get("stat") != "OK":
        return {}
    fields = [str(f).strip() for f in (payload.get("fields") or [])]
    rows = payload.get("data") or []
    if not fields or not isinstance(rows, list):
        return {}

    code_idx = next((i for i, f in enumerate(fields) if "證券代號" in f), None)
    if code_idx is None:
        return {}
    f_ex_idx = next((i for i, f in enumerate(fields) if "外陸資買賣超股數" in f), None)
    f_dl_idx = next((i for i, f in enumerate(fields) if "外資自營商買賣超股數" in f), None)
    t_idx = next((i for i, f in enumerate(fields) if "投信買賣超股數" in f), None)
    d_idx = next((i for i, f in enumerate(fields) if f == "自營商買賣超股數"), None)
    d_sub_indices = [i for i, f in enumerate(fields) if f.startswith("自營商買賣超股數(")]
    tot_idx = next((i for i, f in enumerate(fields) if "三大法人買賣超股數" in f), None)

    parsed: Dict[str, List[int]] = {}
    for row in rows:
        if not isinstance(row, list) or len(row) <= code_idx:
            continue
        code = str(row[code_idx]).strip().upper()
        if not code:
            continue
        f_sh = 0
        if f_ex_idx is not None and len(row) > f_ex_idx:
            f_sh += _parse_int_shares(row[f_ex_idx])
        if f_dl_idx is not None and len(row) > f_dl_idx:
            f_sh += _parse_int_shares(row[f_dl_idx])
        t_sh = _parse_int_shares(row[t_idx]) if (t_idx is not None and len(row) > t_idx) else 0
        if d_idx is not None and len(row) > d_idx:
            d_sh = _parse_int_shares(row[d_idx])
        else:
            d_sh = sum(_parse_int_shares(row[i]) for i in d_sub_indices if len(row) > i)
        tot_sh = (
            _parse_int_shares(row[tot_idx])
            if (tot_idx is not None and len(row) > tot_idx)
            else (f_sh + t_sh + d_sh)
        )
        parsed[code] = [
            _shares_to_lots(f_sh),
            _shares_to_lots(t_sh),
            _shares_to_lots(d_sh),
            _shares_to_lots(tot_sh),
        ]
    return parsed


def _parse_tpex_rwd_day(payload: Any) -> Dict[str, List[int]]:
    """Parse one day of TPEx RWD JSON into {code: [foreign_lots, trust_lots, dealer_lots, total_lots]}."""
    if not isinstance(payload, dict):
        return {}
    tables = payload.get("tables")
    if not isinstance(tables, list) or not tables:
        return {}
    tbl = tables[0]
    if not isinstance(tbl, dict):
        return {}
    fields = [str(f).strip() for f in (tbl.get("fields") or [])]
    rows = tbl.get("data") or []
    if not fields or not isinstance(rows, list):
        return {}

    code_idx = next((i for i, f in enumerate(fields) if "代號" in f), 0)

    # Detect standard 24-column repeating TPEx layout with math-sum invariant check
    is_24col = (
        len(fields) == 24
        and "代號" in fields[0]
        and "三大法人" in fields[23]
        and all(
            fields[2 + g * 3 : 5 + g * 3] == ["買進股數", "賣出股數", "買賣超股數"]
            for g in range(7)
        )
    )
    if is_24col:
        sample_checked = 0
        invariant_ok = 0
        for row in rows[:50]:
            if not isinstance(row, list) or len(row) < 24:
                continue
            f_sh = _parse_int_shares(row[10])
            t_sh = _parse_int_shares(row[13])
            d_sh = _parse_int_shares(row[22])
            g_sh = _parse_int_shares(row[23])
            if f_sh == 0 and t_sh == 0 and d_sh == 0 and g_sh == 0:
                continue
            sample_checked += 1
            if abs((f_sh + t_sh + d_sh) - g_sh) <= 5:
                invariant_ok += 1
        if sample_checked > 0 and invariant_ok == 0:
            logger.warning("[TWBatch] TPEx 24-col institutional sum invariant failed; skipping day")
            return {}
        f_idx, t_idx, d_idx, tot_idx = 10, 13, 22, 23
    else:
        f_idx = next(
            (i for i, f in enumerate(fields) if "外資及陸資" in f and "買賣超" in f and "不含" not in f),
            None,
        )
        if f_idx is None:
            f_idx = next((i for i, f in enumerate(fields) if "外資" in f and "買賣超" in f), None)
        t_idx = next((i for i, f in enumerate(fields) if "投信" in f and "買賣超" in f), None)
        d_idx = next(
            (i for i, f in enumerate(fields) if "自營商" in f and "買賣超" in f and "自行" not in f and "避險" not in f),
            None,
        )
        tot_idx = next((i for i, f in enumerate(fields) if "三大法人" in f and "買賣超" in f), None)

    parsed: Dict[str, List[int]] = {}
    for row in rows:
        if not isinstance(row, list) or len(row) <= code_idx:
            continue
        code = str(row[code_idx]).strip().upper()
        if not code:
            continue
        f_sh = _parse_int_shares(row[f_idx]) if (f_idx is not None and len(row) > f_idx) else 0
        t_sh = _parse_int_shares(row[t_idx]) if (t_idx is not None and len(row) > t_idx) else 0
        d_sh = _parse_int_shares(row[d_idx]) if (d_idx is not None and len(row) > d_idx) else 0
        tot_sh = (
            _parse_int_shares(row[tot_idx])
            if (tot_idx is not None and len(row) > tot_idx)
            else (f_sh + t_sh + d_sh)
        )
        parsed[code] = [
            _shares_to_lots(f_sh),
            _shares_to_lots(t_sh),
            _shares_to_lots(d_sh),
            _shares_to_lots(tot_sh),
        ]
    return parsed


def _read_daily_inst_disk_cache(
    market: str,
    day_obj: date,
    today_obj: date,
    *,
    now_tpe: Optional[datetime] = None,
) -> Optional[Dict[str, List[int]]]:
    cache_file = _INST_DISK_CACHE_DIR / f"{market}_{day_obj.strftime('%Y%m%d')}.json"
    if not cache_file.is_file():
        return None
    try:
        # Past trading days are immutable; today's cache expires after 60 minutes
        # and is immediately invalidated once Taiwan 17:00 institutional release passes.
        if day_obj >= today_obj:
            mtime = cache_file.stat().st_mtime
            cutoff_ts = _inst_release_cutoff_epoch(now_tpe)
            if cutoff_ts is not None and mtime < cutoff_ts:
                return None
            age_sec = time.time() - mtime
            if age_sec > 3600.0:
                return None
        data = json.loads(cache_file.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data:
            return data
    except Exception:
        return None
    return None


def _write_daily_inst_disk_cache(market: str, day_obj: date, parsed: Dict[str, List[int]]) -> None:
    if not parsed:
        return
    try:
        _INST_DISK_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cache_file = _INST_DISK_CACHE_DIR / f"{market}_{day_obj.strftime('%Y%m%d')}.json"
        tmp_file = cache_file.with_suffix(".tmp")
        tmp_file.write_text(json.dumps(parsed, separators=(",", ":")), encoding="utf-8")
        tmp_file.replace(cache_file)
    except Exception as exc:
        logger.debug("[TWBatch] Disk cache write skipped for %s %s: %s", market, day_obj, exc)


def _load_cached_days_from_disk(
    market: str,
    today_obj: date,
    *,
    target_days: int,
    max_lookback_days: int,
    now_tpe: Optional[datetime] = None,
) -> List[tuple[str, Dict[str, List[int]]]]:
    """Read already-cached institutional trading days from local disk in chronological order."""
    collected: List[tuple[str, Dict[str, List[int]]]] = []
    for offset in range(max_lookback_days):
        if len(collected) >= target_days:
            break
        day_obj = today_obj - timedelta(days=offset)
        if day_obj.weekday() >= 5:
            continue
        disk_hit = _read_daily_inst_disk_cache(market, day_obj, today_obj, now_tpe=now_tpe)
        if disk_hit is not None:
            collected.append((day_obj.isoformat(), disk_hit))
    collected.reverse()
    return collected


def _build_streak_map_from_days(
    twse_days: List[tuple[str, Dict[str, List[int]]]],
    tpex_days: List[tuple[str, Dict[str, List[int]]]],
) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for suffix, days_list in (("TW", twse_days), ("TWO", tpex_days)):
        if not days_list:
            continue
        latest_date = days_list[-1][0]
        all_codes: set[str] = set()
        for _, day_map in days_list:
            all_codes.update(day_map.keys())

        for base in all_codes:
            f_seq = [day_map.get(base, [0, 0, 0, 0])[0] for _, day_map in days_list]
            t_seq = [day_map.get(base, [0, 0, 0, 0])[1] for _, day_map in days_list]
            tot_seq = [day_map.get(base, [0, 0, 0, 0])[3] for _, day_map in days_list]

            total_streak = _calc_signed_streak(tot_seq)
            canon = f"{base}.{suffix}"
            out[canon] = {
                "total_streak": total_streak,
                "streak_label": format_inst_streak_label(total_streak),
                "foreign_streak": _calc_signed_streak(f_seq),
                "trust_streak": _calc_signed_streak(t_seq),
                "total_1d_lots": tot_seq[-1],
                "total_5d_lots": sum(tot_seq[-5:]),
                "foreign_5d_lots": sum(f_seq[-5:]),
                "trust_5d_lots": sum(t_seq[-5:]),
                "days_collected": len(days_list),
                "latest_date": latest_date,
            }
    return out


def _refresh_market_days_to_disk(
    market: str,
    today_obj: date,
    *,
    target_days: int,
    max_lookback_days: int,
    timeout: float,
    force_refresh_today: bool = False,
    budget_seconds: float = 20.0,
    now_tpe: Optional[datetime] = None,
) -> List[tuple[str, Dict[str, List[int]]]]:
    """Fetch missing TWSE T86 / TPEx RWD trading days onto local disk within a time budget."""
    started = time.monotonic()
    collected: List[tuple[str, Dict[str, List[int]]]] = []
    live_calls = 0
    for offset in range(max_lookback_days):
        if len(collected) >= target_days:
            break
        day_obj = today_obj - timedelta(days=offset)
        if day_obj.weekday() >= 5:
            continue
        ymd = day_obj.strftime("%Y%m%d")
        iso = day_obj.isoformat()

        if not (force_refresh_today and day_obj >= today_obj):
            disk_hit = _read_daily_inst_disk_cache(market, day_obj, today_obj, now_tpe=now_tpe)
            if disk_hit is not None:
                collected.append((iso, disk_hit))
                continue

        if (time.monotonic() - started) >= budget_seconds:
            break
        if live_calls > 0:
            time.sleep(0.35)
        live_calls += 1
        try:
            if market == "twse":
                payload = _http_get_json(
                    TWSE_T86_URL,
                    params={"response": "json", "date": ymd, "selectType": "ALLBUT0999"},
                    timeout=timeout,
                )
                day_map = _parse_twse_t86_day(payload)
            else:
                payload = _http_get_json(
                    TPEX_RWD_CHIPS_URL,
                    params={
                        "type": "Daily",
                        "sect": "EW",
                        "date": day_obj.strftime("%Y/%m/%d"),
                        "response": "json",
                    },
                    timeout=timeout,
                )
                day_map = _parse_tpex_rwd_day(payload)
            if day_map:
                _write_daily_inst_disk_cache(market, day_obj, day_map)
                collected.append((iso, day_map))
        except Exception as exc:
            logger.debug("[TWBatch] Institutional day fetch failed (%s %s): %s", market, iso, exc)
            continue

    collected.reverse()
    return collected


def _trigger_background_inst_topup(
    today_obj: date,
    *,
    target_days: int,
    max_lookback_days: int,
    timeout: float,
    force_refresh_today: bool = False,
) -> None:
    global _INST_BG_REFRESH_RUNNING
    with _CACHE_LOCK:
        if _INST_BG_REFRESH_RUNNING:
            return
        _INST_BG_REFRESH_RUNNING = True

    def _worker() -> None:
        global _INST_STREAK_CACHE, _INST_BG_REFRESH_RUNNING
        try:
            with ThreadPoolExecutor(max_workers=2, thread_name_prefix="tw_inst_bg_") as pool:
                f_tw = pool.submit(
                    _refresh_market_days_to_disk,
                    "twse",
                    today_obj,
                    target_days=target_days,
                    max_lookback_days=max_lookback_days,
                    timeout=timeout,
                    force_refresh_today=force_refresh_today,
                    budget_seconds=25.0,
                )
                f_otc = pool.submit(
                    _refresh_market_days_to_disk,
                    "tpex",
                    today_obj,
                    target_days=target_days,
                    max_lookback_days=max_lookback_days,
                    timeout=timeout,
                    force_refresh_today=force_refresh_today,
                    budget_seconds=25.0,
                )
                tw_days = f_tw.result()
                otc_days = f_otc.result()
            rebuilt = _build_streak_map_from_days(tw_days, otc_days)
            if rebuilt and tw_days and otc_days:
                with _CACHE_LOCK:
                    _INST_STREAK_CACHE = (time.monotonic(), time.time(), rebuilt)
                logger.info(
                    "[TWBatch] Background refreshed institutional streaks for %d stocks (TWSE=%dd, TPEx=%dd)",
                    len(rebuilt),
                    len(tw_days),
                    len(otc_days),
                )
        except Exception as exc:
            logger.debug("[TWBatch] Background institutional refresh skipped: %s", exc)
        finally:
            with _CACHE_LOCK:
                _INST_BG_REFRESH_RUNNING = False

    t = threading.Thread(target=_worker, name="tw_inst_topup", daemon=True)
    t.start()


def get_tw_institutional_streaks(
    *,
    target_days: int = 8,
    max_lookback_days: int = 18,
    timeout: float = 6.0,
    force_refresh: bool = False,
) -> Dict[str, Dict[str, Any]]:
    """Compute whole-market consecutive Taiwan Three-Institutional net buy/sell streaks.

    Disk-first + non-blocking background top-up:
      - If >= 2 trading days exist on disk for both TWSE and TPEx, returns immediately (<20ms)
        and tops up any missing days up to `target_days` asynchronously in the background.
      - On cold start (empty disk cache), runs a bounded 6s parallel fetch and tops up the rest
        in the background so API callers never block or time out.
    """
    global _INST_STREAK_CACHE
    now = time.monotonic()
    now_tpe = _taipei_now()
    release_cutoff = _inst_release_cutoff_epoch(now_tpe)
    if not force_refresh:
        with _CACHE_LOCK:
            ts, wall_ts, cached = _INST_STREAK_CACHE
            pre_release_stale = release_cutoff is not None and wall_ts < release_cutoff
            if cached and (now - ts) < _INST_STREAK_TTL_SECONDS and not pre_release_stale:
                return cached

    today_obj = now_tpe.date()
    today_iso = today_obj.isoformat()
    twse_days = _load_cached_days_from_disk(
        "twse", today_obj, target_days=target_days, max_lookback_days=max_lookback_days, now_tpe=now_tpe
    )
    tpex_days = _load_cached_days_from_disk(
        "tpex", today_obj, target_days=target_days, max_lookback_days=max_lookback_days, now_tpe=now_tpe
    )

    expect_today = release_cutoff is not None
    twse_missing_today = expect_today and (not twse_days or twse_days[-1][0] < today_iso)
    tpex_missing_today = expect_today and (not tpex_days or tpex_days[-1][0] < today_iso)
    need_sync_twse = len(twse_days) < 2 or twse_missing_today
    need_sync_tpex = len(tpex_days) < 2 or tpex_missing_today

    # Run a bounded synchronous parallel fetch on cold start OR after 17:00 Taipei when today's
    # official institutional release is not yet on disk (otherwise disk cache alone would serve T-1).
    if need_sync_twse or need_sync_tpex:
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="tw_inst_sync_") as pool:
            f_twse = (
                pool.submit(
                    _refresh_market_days_to_disk,
                    "twse",
                    today_obj,
                    target_days=target_days,
                    max_lookback_days=max_lookback_days,
                    timeout=min(timeout, 4.5),
                    force_refresh_today=force_refresh or twse_missing_today,
                    budget_seconds=6.5,
                    now_tpe=now_tpe,
                )
                if need_sync_twse
                else None
            )
            f_tpex = (
                pool.submit(
                    _refresh_market_days_to_disk,
                    "tpex",
                    today_obj,
                    target_days=target_days,
                    max_lookback_days=max_lookback_days,
                    timeout=min(timeout, 4.5),
                    force_refresh_today=force_refresh or tpex_missing_today,
                    budget_seconds=6.5,
                    now_tpe=now_tpe,
                )
                if need_sync_tpex
                else None
            )
            if f_twse is not None:
                try:
                    twse_days = f_twse.result(timeout=8.0) or twse_days
                except Exception:
                    pass
            if f_tpex is not None:
                try:
                    tpex_days = f_tpex.result(timeout=8.0) or tpex_days
                except Exception:
                    pass

    out = _build_streak_map_from_days(twse_days, tpex_days)

    # Top up remaining days (e.g. 5d -> 8d or fresh today data) asynchronously without blocking the UI.
    needs_topup = force_refresh or len(twse_days) < target_days or len(tpex_days) < target_days
    if needs_topup:
        _trigger_background_inst_topup(
            today_obj,
            target_days=target_days,
            max_lookback_days=max_lookback_days,
            timeout=timeout,
            force_refresh_today=force_refresh,
        )

    # Only persist to long-lived in-memory cache when BOTH TWSE and TPEx are populated!
    if out and twse_days and tpex_days:
        with _CACHE_LOCK:
            _INST_STREAK_CACHE = (time.monotonic(), time.time(), out)
        logger.info(
            "[TWBatch] Loaded institutional streaks for %d Taiwan stocks (TWSE=%dd, TPEx=%dd)",
            len(out),
            len(twse_days),
            len(tpex_days),
        )
    return out
