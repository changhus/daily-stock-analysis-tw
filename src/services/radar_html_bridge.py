# -*- coding: utf-8 -*-
"""Zero-dependency HTML bridge extractor for tw_stock_radar GitHub Pages reports.

Parses embedded `SCREENER_INDUSTRIES`, `SCREENER_BRIDGE_META`, and `TRADE_DATE`
JavaScript JSON literals from `tw_stock_radar` HTML reports using Python's
`json.JSONDecoder.raw_decode` (no brittle regex truncation, no third-party deps).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import logging
import re
from typing import Any, Dict, List

logger = logging.getLogger(__name__)

_TAIPEI_TZ = timezone(timedelta(hours=8))


def _safe_int(value: Any, default: int = 0) -> int:
    if value is None or isinstance(value, bool):
        return default
    try:
        return int(round(float(str(value).replace(",", "").strip())))
    except (TypeError, ValueError):
        return default


def extract_js_json_var(html_text: str, var_name: str) -> Any:
    """Extract a JSON literal assigned to `var|let|const <var_name> = ...;` in HTML."""
    if not html_text:
        return None
    pattern = re.compile(rf"\b(?:var|let|const)\s+{re.escape(var_name)}\s*=\s*")
    match = pattern.search(html_text)
    if match is None:
        return None
    decoder = json.JSONDecoder()
    idx = match.end()
    length = len(html_text)
    while idx < length and html_text[idx] in " \t\r\n":
        idx += 1
    if idx >= length:
        return None
    try:
        obj, _ = decoder.raw_decode(html_text, idx)
        return obj
    except json.JSONDecodeError as exc:
        logger.warning("[RadarHtmlBridge] Failed to decode JS variable %s: %s", var_name, exc)
        return None


def _safe_float_opt(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(str(value).replace(",", "").replace("%", "").strip())
        return num if num == num else None
    except (TypeError, ValueError):
        return None


def _canonical_tw_code_bridge(raw_code: Any, market_hint: Any = None) -> str:
    code = str(raw_code or "").strip().upper()
    if not code:
        return ""
    if code.endswith((".TW", ".TWO")):
        return code
    mkt = str(market_hint or "").strip().upper()
    suffix = "TWO" if mkt == "TWO" else "TW"
    return f"{code}.{suffix}"


def _extract_ohlc_closes(entry: Dict[str, Any]) -> List[float]:
    """Extract ordered close prices from a Radar STOCK_SERIES entry."""
    ohlc = entry.get("ohlc")
    closes: List[float] = []
    if isinstance(ohlc, list):
        for bar in ohlc:
            val = None
            if isinstance(bar, dict):
                val = _safe_float_opt(bar.get("c") if "c" in bar else bar.get("close"))
            elif isinstance(bar, (list, tuple)):
                # Common formats: [o, h, l, c] or [date, o, h, l, c]
                if len(bar) >= 5 and _safe_float_opt(bar[4]) is not None:
                    val = _safe_float_opt(bar[4])
                elif len(bar) >= 4 and _safe_float_opt(bar[3]) is not None:
                    val = _safe_float_opt(bar[3])
            if val is not None and val > 0:
                closes.append(val)
    return closes


def extract_radar_watchlist_groups(html_text: str) -> Dict[str, Any]:
    """Extract INITIAL_WATCHLIST, INITIAL_HOLDINGS, and DEFAULT_OWNERS from Radar HTML."""
    owners_raw = extract_js_json_var(html_text, "DEFAULT_OWNERS")
    groups_order: List[str] = []
    if isinstance(owners_raw, list):
        for g in owners_raw:
            gs = str(g or "").strip()
            if gs and gs not in groups_order:
                groups_order.append(gs)

    wl_raw = extract_js_json_var(html_text, "INITIAL_WATCHLIST")
    holdings_raw = extract_js_json_var(html_text, "INITIAL_HOLDINGS")

    by_code: Dict[str, Dict[str, Any]] = {}

    def _merge_entry(raw: Any, fallback_group: str = "") -> None:
        if not isinstance(raw, dict):
            return
        full_code = _canonical_tw_code_bridge(raw.get("code") or raw.get("stock_code"), raw.get("market"))
        if not full_code:
            return
        base_code = full_code.rsplit(".", 1)[0]
        name = str(raw.get("name") or "").strip() or base_code
        market = "TWO" if full_code.endswith(".TWO") else "TW"

        item_groups: List[str] = []
        raw_groups = raw.get("groups")
        if isinstance(raw_groups, list):
            for g in raw_groups:
                gs = str(g or "").strip()
                if gs and gs not in item_groups:
                    item_groups.append(gs)
        for single_key in ("group", "owner"):
            gs = str(raw.get(single_key) or "").strip()
            if gs and gs not in item_groups:
                item_groups.append(gs)
        if not item_groups and fallback_group:
            item_groups.append(fallback_group)

        for gs in item_groups:
            if gs not in groups_order:
                groups_order.append(gs)

        existing = by_code.get(full_code)
        if existing is None:
            by_code[full_code] = {
                "stock_code": full_code,
                "base_code": base_code,
                "name": name,
                "market": market,
                "groups": item_groups,
            }
        else:
            if existing["name"] == base_code and name != base_code:
                existing["name"] = name
            for gs in item_groups:
                if gs not in existing["groups"]:
                    existing["groups"].append(gs)

    if isinstance(wl_raw, list):
        for row in wl_raw:
            _merge_entry(row)
    if isinstance(holdings_raw, list):
        for row in holdings_raw:
            _merge_entry(row, fallback_group="持股部位")

    return {
        "watchlist_groups": groups_order,
        "radar_watchlist": list(by_code.values()),
    }


def extract_radar_series_summary(html_text: str) -> Dict[str, Dict[str, Any]]:
    """Extract compact technical/factor telemetry per stock from Radar STOCK_SERIES."""
    raw_series = extract_js_json_var(html_text, "STOCK_SERIES")
    if not isinstance(raw_series, dict):
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    for raw_key, entry in raw_series.items():
        if not isinstance(entry, dict):
            continue
        full_code = _canonical_tw_code_bridge(raw_key, entry.get("market"))
        if not full_code:
            continue
        closes = _extract_ohlc_closes(entry)
        close_val = _safe_float_opt(entry.get("close")) or (closes[-1] if closes else None)
        pct_val = _safe_float_opt(entry.get("pct"))
        if pct_val is None and len(closes) >= 2 and closes[-2] > 0:
            pct_val = round(((closes[-1] - closes[-2]) / closes[-2]) * 100.0, 2)

        ma5 = round(sum(closes[-5:]) / 5.0, 2) if len(closes) >= 5 else None
        bias_ma5 = (
            round(((close_val - ma5) / ma5) * 100.0, 2)
            if (close_val is not None and ma5 is not None and ma5 > 0)
            else None
        )
        ret_5d_pct = (
            round(((closes[-1] - closes[-6]) / closes[-6]) * 100.0, 2)
            if len(closes) >= 6 and closes[-6] > 0
            else None
        )
        down_streak = 0
        up_streak = 0
        if len(closes) >= 2:
            for i in range(len(closes) - 1, 0, -1):
                if closes[i] < closes[i - 1]:
                    if up_streak > 0:
                        break
                    down_streak += 1
                elif closes[i] > closes[i - 1]:
                    if down_streak > 0:
                        break
                    up_streak += 1
                else:
                    break

        raw_chips_daily = entry.get("chips_daily")
        chips_daily_60d: List[List[Any]] = []
        chips_latest_date = ""
        chips_windows: Dict[str, List[int]] = {}
        if isinstance(raw_chips_daily, list) and raw_chips_daily:
            for row in raw_chips_daily[-60:]:
                if isinstance(row, (list, tuple)) and len(row) >= 5:
                    dt_s = str(row[0] or "").strip()[:10]
                    if not dt_s:
                        continue
                    try:
                        f_v = int(round(float(row[1] or 0)))
                        t_v = int(round(float(row[2] or 0)))
                        d_v = int(round(float(row[3] or 0)))
                        tot_v = int(round(float(row[4] or (f_v + t_v + d_v))))
                    except (TypeError, ValueError):
                        continue
                    chips_daily_60d.append([dt_s, f_v, t_v, d_v, tot_v])
            if chips_daily_60d:
                chips_latest_date = str(chips_daily_60d[-1][0])
                avail_n = len(chips_daily_60d)
                for w in (1, 5, 10, 20, 40, 60):
                    if avail_n >= w:
                        sl = chips_daily_60d[-w:]
                        chips_windows[str(w)] = [
                            sum(r[1] for r in sl),
                            sum(r[2] for r in sl),
                            w,
                            sum(r[3] for r in sl),
                            sum(r[4] for r in sl),
                        ]

        factors = entry.get("factors") if isinstance(entry.get("factors"), dict) else {}
        out[full_code] = {
            "stock_code": full_code,
            "base_code": full_code.rsplit(".", 1)[0],
            "name": str(entry.get("name") or "").strip(),
            "close": close_val,
            "pct_change": pct_val,
            "ma5": ma5,
            "bias_ma5": bias_ma5,
            "ret_5d_pct": ret_5d_pct,
            "down_streak": down_streak,
            "up_streak": up_streak,
            "sparkline": [round(c, 2) for c in closes[-10:]] if closes else [],
            "radar_composite_score": _safe_float_opt(entry.get("score")) or _safe_float_opt(factors.get("composite")),
            "momentum_score": _safe_float_opt(factors.get("momentum")),
            "stability_score": _safe_float_opt(factors.get("stability")),
            "chips_score": _safe_float_opt(factors.get("chips")),
            "mdd_20d": _safe_float_opt(factors.get("mdd_20d")),
            "radar_action": str(entry.get("action") or "").strip(),
            "risk_level": str(entry.get("risk_level") or "").strip().lower(),
            "pe_ratio": _safe_float_opt(entry.get("pe")),
            "dividend_yield": _safe_float_opt(entry.get("dy")),
            "chips_daily_60d": chips_daily_60d,
            "chips_latest_date": chips_latest_date,
            "chips_windows": chips_windows,
            "chips_days": len(chips_daily_60d),
            "intraday_5m": list(entry.get("intraday") or []) if isinstance(entry.get("intraday"), list) else [],
            "prev_close": _safe_float_opt(entry.get("prev_close")),
            "anti_trap": dict(entry["anti_trap"]) if isinstance(entry.get("anti_trap"), dict) else None,
        }
    return out


def parse_radar_html_to_bridge_raw(
    html_text: str,
    *,
    source_name: str = "tw_stock_radar_pages",
) -> Dict[str, Any]:
    """Extract raw `radar_dsa_bridge.v1` dictionary from a tw_stock_radar HTML report."""
    industries = extract_js_json_var(html_text, "SCREENER_INDUSTRIES")
    if not isinstance(industries, dict) or not industries:
        raise ValueError("SCREENER_INDUSTRIES payload not found in Radar HTML report")

    bridge_meta = extract_js_json_var(html_text, "SCREENER_BRIDGE_META")
    if not isinstance(bridge_meta, dict):
        bridge_meta = {}
    trade_date_var = extract_js_json_var(html_text, "TRADE_DATE")

    raw_all = industries.get("all")
    if not isinstance(raw_all, list) or not raw_all:
        raw_all = []
        seen_codes: set[str] = set()
        for key, arr in industries.items():
            if key == "all" or not isinstance(arr, list):
                continue
            for item in arr:
                if not isinstance(item, dict):
                    continue
                code_key = str(item.get("code") or item.get("stock_code") or "").strip().upper()
                if code_key and code_key not in seen_codes:
                    seen_codes.add(code_key)
                    raw_all.append(item)

    industry_top_picks: Dict[str, List[Dict[str, Any]]] = {}
    for key, arr in industries.items():
        if key == "all" or not isinstance(arr, list) or not arr:
            continue
        industry_top_picks[str(key)] = [row for row in arr if isinstance(row, dict)]

    trade_date = str(
        bridge_meta.get("trade_date")
        or (trade_date_var if isinstance(trade_date_var, str) else "")
        or datetime.now(_TAIPEI_TZ).strftime("%Y-%m-%d")
    )[:10]
    generated_at = str(
        bridge_meta.get("generated_at")
        or datetime.now(_TAIPEI_TZ).isoformat(timespec="seconds")
    )

    wl_meta = extract_radar_watchlist_groups(html_text)
    series_summary = extract_radar_series_summary(html_text)

    # STK-02 X-01: preserve watchlist & screener anti_trap in HTML bridge path
    anti_trap_by_code: Dict[str, Any] = {}
    for row in raw_all:
        if not isinstance(row, dict):
            continue
        at_row = row.get("anti_trap")
        if isinstance(at_row, dict):
            sc = _canonical_tw_code_bridge(row.get("stock_code") or row.get("code"), row.get("market"))
            if sc:
                anti_trap_by_code[sc] = dict(at_row)
    for sc, s_entry in series_summary.items():
        if isinstance(s_entry, dict) and isinstance(s_entry.get("anti_trap"), dict):
            anti_trap_by_code.setdefault(sc, dict(s_entry["anti_trap"]))

    at_status_raw = str(bridge_meta.get("anti_trap_status") or "ok").strip().lower()
    if at_status_raw not in {"ok", "partial", "unavailable"}:
        at_status_raw = "unavailable"
    at_src_status = (
        dict(bridge_meta.get("anti_trap_source_status") or {})
        if isinstance(bridge_meta.get("anti_trap_source_status"), dict)
        else {}
    )

    return {
        "schema_version": "radar_dsa_bridge.v1",
        "source": source_name,
        "generated_at": generated_at,
        "trade_date": trade_date,
        "scope": "all",
        "universe_scanned": _safe_int(bridge_meta.get("universe_scanned")),
        "passed_liquidity": _safe_int(bridge_meta.get("passed_liquidity")),
        "red_flag_excluded": _safe_int(bridge_meta.get("red_flag_excluded")),
        "picks": [row for row in raw_all if isinstance(row, dict)],
        "industry_top_picks": industry_top_picks,
        "disposal_codes": list(bridge_meta.get("disposal_codes") or []),
        "notice_codes": list(bridge_meta.get("notice_codes") or []),
        "notes": list(bridge_meta.get("notes") or []),
        "watchlist_groups": wl_meta["watchlist_groups"],
        "radar_watchlist": wl_meta["radar_watchlist"],
        "radar_series_by_code": series_summary,
        "anti_trap_by_code": anti_trap_by_code,
        "anti_trap_status": at_status_raw,
        "anti_trap_source_status": at_src_status,
    }
