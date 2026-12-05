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
    }
