# -*- coding: utf-8 -*-
"""Lightweight stdlib backfill service for 60-day TW institutional+dealer chips and 5m intraday bars.

Priority order (zero waste):
1. Reuse Radar bridge JSON / Radar STOCK_SERIES data whenever already present.
2. For any remaining stock in the DSA pool (e.g. non-watchlist Radar Top 100),
   backfill 60-day daily institutional buy/sell (foreign, trust, dealer, total)
   from FinMind + latest official TWSE T86 / TPEx RWD override, with local JSON
   caching and graceful fail-open on rate limits.
3. Backfill latest trading-day 5m intraday bars (09:00-13:30) from Yahoo v8
   chart API when missing from Radar STOCK_SERIES.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
import json
import logging
from pathlib import Path
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple
import urllib.error
import urllib.parse
import urllib.request

logger = logging.getLogger(__name__)

_TAIPEI_TZ = timezone(timedelta(hours=8))
_INST_RELEASE_HOUR_TPE = 17
_USER_AGENT = "Mozilla/5.0 (compatible; DSA-Cloud-Cockpit/2.0)"


def _taipei_now() -> datetime:
    return datetime.now(_TAIPEI_TZ)


def _expect_today_inst_release(now_tpe: Optional[datetime] = None) -> bool:
    """Return True on Taiwan trading weekdays at/after 17:00 Asia/Taipei."""
    now = now_tpe or _taipei_now()
    if now.tzinfo is None:
        now = now.replace(tzinfo=_TAIPEI_TZ)
    else:
        now = now.astimezone(_TAIPEI_TZ)
    if now.weekday() >= 5 or now.hour < _INST_RELEASE_HOUR_TPE:
        return False
    try:
        from src.core.trading_calendar import is_market_open

        return bool(is_market_open("tw", now.date()))
    except Exception:
        return True
TWSE_T86_URL = "https://www.twse.com.tw/rwd/zh/fund/T86"
TPEX_RWD_CHIPS_URL = "https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade"
FINMIND_DATA_URL = "https://api.finmindtrade.com/api/v4/data"
YAHOO_CHART_BASE = "https://query1.finance.yahoo.com/v8/finance/chart/"


def _http_get_json(url: str, *, params: Optional[Dict[str, str]] = None, timeout: float = 12.0) -> Any:
    full_url = url
    if params:
        full_url = f"{url}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(full_url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="ignore"))


def _parse_int(val: Any) -> int:
    if val is None:
        return 0
    txt = str(val).strip().replace(",", "")
    if txt in ("", "-", "--", "N/A", "nan", "None"):
        return 0
    try:
        return int(round(float(txt)))
    except ValueError:
        return 0


def _shares_to_lots(shares: int) -> int:
    return int(round(shares / 1000.0))


def _norm_date(raw: str, fallback: str) -> str:
    digits = "".join(ch for ch in str(raw or "").strip() if ch.isdigit())
    if len(digits) == 8:
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
    if len(digits) == 7:
        return f"{int(digits[:3]) + 1911:04d}-{digits[3:5]}-{digits[5:7]}"
    return fallback


def compute_chips_summary_from_daily(daily_rows: List[List[Any]]) -> Dict[str, Any]:
    """Compute canonical chips_daily_60d, chips_latest_date, chips_windows, and 5d sums."""
    by_date: Dict[str, List[Any]] = {}
    for row in daily_rows:
        if not isinstance(row, (list, tuple)) or len(row) < 5:
            continue
        dt_s = str(row[0] or "").strip()[:10]
        if not dt_s:
            continue
        f_v = _parse_int(row[1])
        t_v = _parse_int(row[2])
        d_v = _parse_int(row[3])
        tot_v = _parse_int(row[4]) if row[4] is not None else (f_v + t_v + d_v)
        by_date[dt_s] = [dt_s, f_v, t_v, d_v, tot_v]

    ordered = [by_date[d] for d in sorted(by_date.keys())][-60:]
    if not ordered:
        return {}

    windows: Dict[str, List[int]] = {}
    avail = len(ordered)
    for w in (1, 5, 10, 20, 40, 60):
        if avail >= w:
            sl = ordered[-w:]
            windows[str(w)] = [
                sum(r[1] for r in sl),
                sum(r[2] for r in sl),
                w,
                sum(r[3] for r in sl),
                sum(r[4] for r in sl),
            ]
    win5 = ordered[-5:]
    latest = ordered[-1]
    return {
        "chips_daily_60d": ordered,
        "chips_latest_date": str(latest[0]),
        "chips_days": avail,
        "chips_windows": windows,
        "chips_1d": {
            "foreign": latest[1],
            "trust": latest[2],
            "dealer": latest[3],
            "total": latest[4],
        },
        "radar_foreign_5d": sum(r[1] for r in win5),
        "radar_trust_5d": sum(r[2] for r in win5),
        "radar_dealer_5d": sum(r[3] for r in win5),
        "radar_total_5d": sum(r[4] for r in win5),
    }


def _parse_twse_t86(payload: Any, fallback_iso: str) -> Dict[str, List[Any]]:
    if not isinstance(payload, dict) or payload.get("stat") != "OK":
        return {}
    fields = [str(f).strip() for f in (payload.get("fields") or [])]
    rows = payload.get("data") or []
    if not fields or not isinstance(rows, list):
        return {}
    code_idx = next((i for i, f in enumerate(fields) if "證券代號" in f), None)
    if code_idx is None:
        return {}
    f_ex = next((i for i, f in enumerate(fields) if "外陸資買賣超股數" in f), None)
    f_dl = next((i for i, f in enumerate(fields) if "外資自營商買賣超股數" in f), None)
    t_idx = next((i for i, f in enumerate(fields) if "投信買賣超股數" in f), None)
    d_tot = next((i for i, f in enumerate(fields) if f == "自營商買賣超股數"), None)
    d_subs = [i for i, f in enumerate(fields) if f.startswith("自營商買賣超股數(")]
    tot_idx = next((i for i, f in enumerate(fields) if "三大法人買賣超股數" in f), None)
    resolved = _norm_date(str(payload.get("date") or ""), fallback_iso)
    out: Dict[str, List[Any]] = {}
    for row in rows:
        if not isinstance(row, list) or len(row) <= code_idx:
            continue
        code = str(row[code_idx]).strip().upper()
        if not code:
            continue
        f_sh = (_parse_int(row[f_ex]) if f_ex is not None and len(row) > f_ex else 0) + (
            _parse_int(row[f_dl]) if f_dl is not None and len(row) > f_dl else 0
        )
        t_sh = _parse_int(row[t_idx]) if t_idx is not None and len(row) > t_idx else 0
        if d_tot is not None and len(row) > d_tot:
            d_sh = _parse_int(row[d_tot])
        else:
            d_sh = sum(_parse_int(row[i]) for i in d_subs if len(row) > i)
        tot_sh = _parse_int(row[tot_idx]) if tot_idx is not None and len(row) > tot_idx else (f_sh + t_sh + d_sh)
        out[code] = [resolved, _shares_to_lots(f_sh), _shares_to_lots(t_sh), _shares_to_lots(d_sh), _shares_to_lots(tot_sh)]
    return out


def _parse_tpex_rwd(payload: Any, fallback_iso: str) -> Dict[str, List[Any]]:
    if not isinstance(payload, dict):
        return {}
    tables = payload.get("tables")
    if not isinstance(tables, list) or not tables:
        return {}
    tbl = tables[0]
    fields = [str(f).strip() for f in (tbl.get("fields") or [])]
    rows = tbl.get("data") or []
    resolved = _norm_date(str(tbl.get("date") or payload.get("date") or ""), fallback_iso)
    if not fields or not isinstance(rows, list):
        return {}
    code_idx = next((i for i, f in enumerate(fields) if "代號" in f), 0)
    if len(fields) == 24 and "代號" in fields[0] and "三大法人" in fields[23]:
        f_idx, t_idx, d_idx, tot_idx = 10, 13, 22, 23
    else:
        f_idx = next((i for i, f in enumerate(fields) if "外資" in f and "買賣超" in f), None)
        t_idx = next((i for i, f in enumerate(fields) if "投信" in f and "買賣超" in f), None)
        d_idx = next((i for i, f in enumerate(fields) if "自營商" in f and "買賣超" in f and "自行" not in f and "避險" not in f), None)
        tot_idx = next((i for i, f in enumerate(fields) if "三大法人" in f and "買賣超" in f), None)
    out: Dict[str, List[Any]] = {}
    for row in rows:
        if not isinstance(row, list) or len(row) <= code_idx:
            continue
        code = str(row[code_idx]).strip().upper()
        if not code:
            continue
        f_sh = _parse_int(row[f_idx]) if f_idx is not None and len(row) > f_idx else 0
        t_sh = _parse_int(row[t_idx]) if t_idx is not None and len(row) > t_idx else 0
        d_sh = _parse_int(row[d_idx]) if d_idx is not None and len(row) > d_idx else 0
        tot_sh = _parse_int(row[tot_idx]) if tot_idx is not None and len(row) > tot_idx else (f_sh + t_sh + d_sh)
        out[code] = [resolved, _shares_to_lots(f_sh), _shares_to_lots(t_sh), _shares_to_lots(d_sh), _shares_to_lots(tot_sh)]
    return out


def _fetch_official_recent_days(market: str, target_days: int = 3, timeout: float = 10.0) -> List[Dict[str, List[Any]]]:
    today = datetime.now(_TAIPEI_TZ).date()
    collected: List[Dict[str, List[Any]]] = []
    for offset in range(10):
        if len(collected) >= target_days:
            break
        day = today - timedelta(days=offset)
        if day.weekday() >= 5:
            continue
        iso = day.isoformat()
        try:
            if market == "TW":
                payload = _http_get_json(
                    TWSE_T86_URL,
                    params={"date": day.strftime("%Y%m%d"), "selectType": "ALLBUT0999", "response": "json"},
                    timeout=timeout,
                )
                parsed = _parse_twse_t86(payload, iso)
            else:
                payload = _http_get_json(
                    TPEX_RWD_CHIPS_URL,
                    params={"type": "Daily", "sect": "EW", "date": day.strftime("%Y/%m/%d"), "response": "json"},
                    timeout=timeout,
                )
                parsed = _parse_tpex_rwd(payload, iso)
            if parsed:
                collected.append(parsed)
                time.sleep(0.25)
        except Exception:
            continue
    return collected


def _fetch_finmind_chips_60d(base_code: str, *, lookback_days: int = 125, timeout: float = 10.0) -> Tuple[List[List[Any]], bool]:
    """Return (daily_rows, rate_limited)."""
    start = (datetime.now(_TAIPEI_TZ).date() - timedelta(days=lookback_days)).isoformat()
    try:
        payload = _http_get_json(
            FINMIND_DATA_URL,
            params={
                "dataset": "TaiwanStockInstitutionalInvestorsBuySell",
                "data_id": base_code,
                "start_date": start,
            },
            timeout=timeout,
        )
    except urllib.error.HTTPError as exc:
        if exc.code in (402, 429):
            return [], True
        return [], False
    except Exception:
        return [], False

    raw = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(raw, list) or not raw:
        return [], False
    by_date: Dict[str, Dict[str, int]] = {}
    for row in raw:
        if not isinstance(row, dict):
            continue
        dt_s = str(row.get("date") or "").strip()[:10]
        if not dt_s:
            continue
        name = str(row.get("name") or "").strip()
        net = _parse_int(row.get("buy")) - _parse_int(row.get("sell"))
        acc = by_date.setdefault(dt_s, {"f": 0, "t": 0, "d": 0})
        if name in ("Foreign_Investor", "Foreign_Dealer_Self"):
            acc["f"] += net
        elif name == "Investment_Trust":
            acc["t"] += net
        elif name in ("Dealer_self", "Dealer_Hedging", "Dealer"):
            acc["d"] += net
    rows: List[List[Any]] = []
    for d in sorted(by_date.keys()):
        acc = by_date[d]
        f_l = _shares_to_lots(acc["f"])
        t_l = _shares_to_lots(acc["t"])
        d_l = _shares_to_lots(acc["d"])
        rows.append([d, f_l, t_l, d_l, f_l + t_l + d_l])
    return rows, False


def backfill_chips_60d_for_items(
    items: Sequence[Dict[str, Any]],
    *,
    cache_path: Optional[Path] = None,
    max_workers: int = 4,
    timeout: float = 10.0,
) -> int:
    """Backfill 60-day institutional + dealer daily rows and overlay post-17:00 official chips."""
    now_tpe = _taipei_now()
    today_iso = now_tpe.date().isoformat()
    expect_today = _expect_today_inst_release(now_tpe)

    missing: Dict[str, Tuple[str, str]] = {}
    stale_today: Dict[str, Tuple[str, str, List[List[Any]], str]] = {}
    for it in items:
        sc = str(it.get("stock_code") or "").upper()
        if not sc:
            continue
        base = sc.rsplit(".", 1)[0]
        mkt = "TWO" if sc.endswith(".TWO") else "TW"
        existing = it.get("chips_daily_60d")
        if isinstance(existing, list) and len(existing) >= 20:
            latest_dt = str(it.get("chips_latest_date") or (existing[-1][0] if existing[-1] else "")).strip()[:10]
            if expect_today and latest_dt < today_iso and sc not in stale_today:
                stale_today[sc] = (base, mkt, list(existing), latest_dt)
            continue
        missing[sc] = (base, mkt)

    if not missing and not stale_today:
        return 0

    cache_data: Dict[str, Any] = {}
    if cache_path and cache_path.is_file():
        try:
            loaded = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and loaded.get("date") == today_iso:
                cache_data = dict(loaded.get("items") or {})
        except Exception:
            cache_data = {}

    need_tw = any(m == "TW" for _, m in missing.values()) or any(m == "TW" for _, m, _, _ in stale_today.values())
    need_two = any(m == "TWO" for _, m in missing.values()) or any(m == "TWO" for _, m, _, _ in stale_today.values())
    official_tw = _fetch_official_recent_days("TW", target_days=3, timeout=timeout) if need_tw else []
    official_two = _fetch_official_recent_days("TWO", target_days=3, timeout=timeout) if need_two else []

    results: Dict[str, Dict[str, Any]] = {}
    refreshed_codes: set[str] = set()
    for sc, (base, mkt, existing_rows, prev_latest) in stale_today.items():
        off_days = official_two if mkt == "TWO" else official_tw
        merged = list(existing_rows)
        added_any = False
        for dm in off_days:
            if base in dm:
                merged.append(dm[base])
                added_any = True
        if added_any:
            summary = compute_chips_summary_from_daily(merged)
            if summary and str(summary.get("chips_latest_date") or "") > prev_latest:
                results[sc] = summary
                refreshed_codes.add(sc)
                cache_data[sc] = summary["chips_daily_60d"]

    to_query: List[Tuple[str, str, str]] = []
    for sc, (base, mkt) in missing.items():
        if sc in cache_data and isinstance(cache_data[sc], list) and cache_data[sc]:
            rows = list(cache_data[sc])
            off_days = official_two if mkt == "TWO" else official_tw
            for dm in off_days:
                if base in dm:
                    rows.append(dm[base])
            summary = compute_chips_summary_from_daily(rows)
            if summary:
                results[sc] = summary
                cache_data[sc] = summary["chips_daily_60d"]
        else:
            to_query.append((sc, base, mkt))

    rate_limited = False
    if to_query:
        def _worker(triple: Tuple[str, str, str]) -> Tuple[str, List[List[Any]], bool]:
            sc_i, base_i, mkt_i = triple
            fm_rows, rl = _fetch_finmind_chips_60d(base_i, timeout=timeout)
            off_days = official_two if mkt_i == "TWO" else official_tw
            combined = list(fm_rows)
            for dm in off_days:
                if base_i in dm:
                    combined.append(dm[base_i])
            return sc_i, combined, rl

        with ThreadPoolExecutor(max_workers=max(1, min(6, max_workers))) as pool:
            futs = {pool.submit(_worker, t): t for t in to_query}
            for fut in as_completed(futs):
                try:
                    sc_i, rows_i, rl_i = fut.result()
                    if rl_i:
                        rate_limited = True
                    if rows_i:
                        summary = compute_chips_summary_from_daily(rows_i)
                        if summary:
                            results[sc_i] = summary
                            cache_data[sc_i] = summary["chips_daily_60d"]
                except Exception:
                    continue

    if cache_path and cache_data:
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(
                json.dumps({"date": today_iso, "items": cache_data}, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception:
            pass

    applied = 0
    for it in items:
        sc = str(it.get("stock_code") or "").upper()
        hit = results.get(sc)
        if not hit:
            continue
        it["chips_daily_60d"] = hit["chips_daily_60d"]
        it["chips_latest_date"] = hit["chips_latest_date"]
        it["chips_days"] = hit["chips_days"]
        it["chips_windows"] = hit["chips_windows"]
        it["chips_1d"] = hit["chips_1d"]
        if sc in refreshed_codes or it.get("radar_foreign_5d") is None:
            it["radar_foreign_5d"] = hit["radar_foreign_5d"]
        if sc in refreshed_codes or it.get("radar_trust_5d") is None:
            it["radar_trust_5d"] = hit["radar_trust_5d"]
        it["radar_dealer_5d"] = hit["radar_dealer_5d"]
        it["radar_total_5d"] = hit["radar_total_5d"]
        applied += 1

    logger.info(
        "[Chips60d] Backfilled %d/%d items (post_1700_overlay=%d, rate_limited=%s)",
        applied,
        len(missing) + len(stale_today),
        len(refreshed_codes),
        rate_limited,
    )
    return applied


def _fetch_one_intraday_5m(symbol: str, *, timeout: float = 10.0) -> Tuple[List[List[Any]], Optional[float]]:
    def _try(sym: str) -> Any:
        try:
            return _http_get_json(
                f"{YAHOO_CHART_BASE}{urllib.parse.quote(sym)}",
                params={"range": "5d", "interval": "5m"},
                timeout=timeout,
            )
        except Exception:
            return None

    payload = _try(symbol)
    if not payload and symbol.endswith(".TW"):
        payload = _try(symbol[:-3] + ".TWO")
    elif not payload and symbol.endswith(".TWO"):
        payload = _try(symbol[:-4] + ".TW")
    if not isinstance(payload, dict):
        return [], None
    res_list = ((payload.get("chart") or {}).get("result")) or []
    if not res_list:
        return [], None
    res = res_list[0]
    meta = res.get("meta") or {}
    prev_close = meta.get("chartPreviousClose") or meta.get("previousClose")
    ts_list = res.get("timestamp") or []
    quote = (((res.get("indicators") or {}).get("quote")) or [{}])[0]
    closes = quote.get("close") or []
    vols = quote.get("volume") or []
    if not ts_list or not closes:
        return [], float(prev_close) if prev_close else None

    by_day: Dict[str, List[List[Any]]] = {}
    for ts, c_v, v_v in zip(ts_list, closes, vols):
        if c_v is None:
            continue
        try:
            cf = round(float(c_v), 2)
            if cf <= 0:
                continue
            dt = datetime.fromtimestamp(int(ts), tz=_TAIPEI_TZ)
            day_k = dt.strftime("%Y-%m-%d")
            hhmm = dt.strftime("%H:%M")
            vl = int(round(max(float(v_v or 0.0), 0.0) / 1000.0))
            by_day.setdefault(day_k, []).append([hhmm, cf, vl])
        except Exception:
            continue
    if not by_day:
        return [], float(prev_close) if prev_close else None
    days_sorted = sorted(by_day.keys())
    latest_day = days_sorted[-1]
    # Use prior trading day's final close as exact reference line when available
    ref_prev = float(prev_close) if prev_close else None
    if len(days_sorted) >= 2:
        prev_bars = by_day[days_sorted[-2]]
        if prev_bars:
            ref_prev = float(prev_bars[-1][1])
    return by_day[latest_day], ref_prev


def backfill_intraday_5m_for_items(
    items: Sequence[Dict[str, Any]],
    *,
    max_workers: int = 6,
    timeout: float = 10.0,
) -> int:
    """Backfill latest trading-day 5m intraday bars for items missing intraday_5m."""
    missing_codes: List[str] = []
    seen: set[str] = set()
    for it in items:
        sc = str(it.get("stock_code") or "").upper()
        if not sc or sc in seen:
            continue
        if isinstance(it.get("intraday_5m"), list) and len(it["intraday_5m"]) >= 2:
            continue
        seen.add(sc)
        missing_codes.append(sc)
    if not missing_codes:
        return 0

    fetched: Dict[str, Tuple[List[List[Any]], Optional[float]]] = {}
    with ThreadPoolExecutor(max_workers=max(1, min(8, max_workers))) as pool:
        futs = {pool.submit(_fetch_one_intraday_5m, sc, timeout=timeout): sc for sc in missing_codes}
        for fut in as_completed(futs):
            sc = futs[fut]
            try:
                bars, prev_c = fut.result()
                if len(bars) >= 2:
                    fetched[sc] = (bars, prev_c)
            except Exception:
                continue

    applied = 0
    for it in items:
        sc = str(it.get("stock_code") or "").upper()
        hit = fetched.get(sc)
        if not hit:
            continue
        it["intraday_5m"] = hit[0]
        if it.get("prev_close") is None and hit[1] is not None:
            it["prev_close"] = round(float(hit[1]), 2)
        applied += 1

    logger.info("[Intraday5m] Backfilled %d/%d items", applied, len(missing_codes))
    return applied
