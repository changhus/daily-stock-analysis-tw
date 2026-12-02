# -*- coding: utf-8 -*-
"""Smart Taiwan stock bulk import service (deterministic index + AI semantic + Vision).

Extracts valid Taiwan stock / ETF / preferred / emerging codes from arbitrarily
messy pasted text (LINE messages, PTT posts, spreadsheets, news snippets,
colloquial nicknames), uploaded CSV/Excel/TXT files, or brokerage screenshots.

Every candidate is strictly ground-truthed against the official 2,797-security
Taiwan index (TWSE + TPEx + Emerging) so random numbers (dates, prices,
percentages) or LLM hallucinations are never imported.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Tuple

from json_repair import repair_json

from src.data.stock_index_loader import (
    _load_tw_lookup_caches,
    get_index_stock_name,
    resolve_tw_stock_code,
    resolve_tw_stock_name,
)
from src.services.watchlist_service import watchlist_match_key

logger = logging.getLogger(__name__)

# Common Taiwan retail investor nicknames / colloquial aliases -> canonical TW code.
_TW_SLANG_ALIASES: Dict[str, str] = {
    "護國神山": "2330.TW",
    "护国神山": "2330.TW",
    "神山": "2330.TW",
    "台積": "2330.TW",
    "台积": "2330.TW",
    "tsmc": "2330.TW",
    "公公": "2317.TW",
    "海公公": "2317.TW",
    "鴻海": "2317.TW",
    "鸿海": "2317.TW",
    "foxconn": "2317.TW",
    "發哥": "2454.TW",
    "发哥": "2454.TW",
    "聯發科": "2454.TW",
    "联发科": "2454.TW",
    "mediatek": "2454.TW",
    "二哥": "2303.TW",
    "聯電": "2303.TW",
    "联电": "2303.TW",
    "滷肉": "3034.TW",
    "聯詠": "3034.TW",
    "台灣50": "0050.TW",
    "台灣50正2": "00631L.TW",
    "0050正2": "00631L.TW",
    "0050正二": "00631L.TW",
    "元大台灣50正二": "00631L.TW",
    "小台積": "0052.TW",
    "國泰永續高股息": "00878.TW",
    "元大高股息": "0056.TW",
    "復華台灣科技優息": "00929.TW",
    "群益台灣精選高息": "00919.TW",
    "元大台灣價值高息": "00940.TW",
    "元大美債20年": "00679B.TWO",
    "國泰20年美債": "00687B.TWO",
    "主動凱基台灣": "00407A.TW",
    "主動統一台股": "00981A.TW",
    "台達": "2308.TW",
    "delta": "2308.TW",
    "廣達": "2382.TW",
    "quanta": "2382.TW",
    "緯創": "3231.TW",
    "wistron": "3231.TW",
    "緯穎": "6669.TW",
    "wiwynn": "6669.TW",
    "群聯": "8299.TWO",
    "phison": "8299.TWO",
    "宜鼎": "5289.TWO",
    "innodisk": "5289.TWO",
    "世芯": "3661.TW",
    "世芯ky": "3661.TW",
    "世芯-ky": "3661.TW",
    "創意": "3443.TW",
    "智邦": "2345.TW",
    "奇鋐": "3017.TW",
    "雙鴻": "3324.TWO",
    "台光電": "2383.TW",
    "金像電": "2368.TW",
    "欣興": "3037.TW",
    "日月光": "3711.TW",
    "ase": "3711.TW",
    "華城": "1519.TW",
    "中興電": "1513.TW",
    "士電": "1503.TW",
    "長榮": "2603.TW",
    "陽明": "2609.TW",
    "萬海": "2615.TW",
    "長榮航": "2618.TW",
    "華航": "2610.TW",
    "大立光": "3008.TW",
    "玉晶光": "3406.TW",
    "環球晶": "6488.TWO",
    "中美晶": "5483.TWO",
    "瑞昱": "2379.TW",
    "聯強": "2347.TW",
    "文曄": "3036.TW",
    "大聯大": "3702.TW",
    "中鋼": "2002.TW",
    "中華電": "2412.TW",
    "台灣大": "3045.TW",
    "遠傳": "4904.TW",
    "富邦金": "2881.TW",
    "國泰金": "2882.TW",
    "中信金": "2891.TW",
    "玉山金": "2884.TW",
    "元大金": "2885.TW",
    "兆豐金": "2886.TW",
    "第一金": "2892.TW",
    "合庫金": "5880.TW",
    "永豐金": "2890.TW",
    "開發金": "2883.TW",
    "凱基金": "2883.TW",
    "台新金": "2887.TW",
    "新光金": "2888.TW",
}

# Precompiled scanner cache for fast longest-first Chinese/alias substring matching.
_SCANNER_LOCK = threading.Lock()
_NAME_SCANNER_CACHE: Optional[Tuple[List[Tuple[str, str]], Dict[str, str]]] = None

_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_DATE_RE = re.compile(r"\b(?:19|20)\d{2}[-/.]\d{1,2}[-/.]\d{1,2}\b|\b1[01]\d[-/.]\d{1,2}[-/.]\d{1,2}\b")
_TIME_RE = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")
_EXPLICIT_TW_RE = re.compile(r"(?<![A-Za-z0-9])(\d{4,6}|\d{4,5}[A-Z]\d?)\.(TW|TWO)(?![A-Za-z0-9])", re.IGNORECASE)
_BARE_TW_CODE_RE = re.compile(
    r"(?<![A-Za-z0-9.$¥￥])(\d{4,6}|\d{4,5}[A-Z]\d?)(?![A-Za-z0-9.%張股萬億元點年月日時分])",
    re.IGNORECASE,
)
# Exclude obvious calendar years (e.g., 2020-2035) when standing alone next to year words or isolated.
_YEAR_CONTEXT_RE = re.compile(r"(?:^|[^0-9])(20[123]\d)\s*(?:年|Q[1-4]|H[12]|上半年|下半年)", re.IGNORECASE)


def _get_name_scanner() -> Tuple[List[Tuple[str, str]], Dict[str, str]]:
    """Build (sorted_zh_names, ascii_alias_map) cached once for fast scanning."""
    global _NAME_SCANNER_CACHE
    with _SCANNER_LOCK:
        if _NAME_SCANNER_CACHE is not None:
            return _NAME_SCANNER_CACHE

        _, name_map = _load_tw_lookup_caches()
        combined: Dict[str, str] = {}
        for k, v in name_map.items():
            if k and v:
                combined[k] = v
        for k, v in _TW_SLANG_ALIASES.items():
            norm = "".join(unicodedata.normalize("NFKC", k).split()).casefold()
            if norm:
                combined[norm] = v

        zh_entries: List[Tuple[str, str]] = []
        ascii_entries: Dict[str, str] = {}
        for key, canonical in combined.items():
            has_cjk = any("\u3400" <= ch <= "\u9fff" for ch in key)
            if has_cjk:
                # Require >= 2 chars to avoid single-char false positives.
                if len(key) >= 2:
                    zh_entries.append((key, canonical))
            else:
                # ASCII aliases require >= 3 chars (e.g., TSMC, ASE, Delta) to avoid English stopwords.
                if len(key) >= 3 and not key.isdigit():
                    ascii_entries[key] = canonical

        # Sort longest first so e.g. '元大台灣50正2' matches before '元大台灣50'.
        zh_entries.sort(key=lambda pair: len(pair[0]), reverse=True)
        _NAME_SCANNER_CACHE = (zh_entries, ascii_entries)
        return _NAME_SCANNER_CACHE


def _market_badge_for_code(canonical_code: str) -> str:
    upper = canonical_code.upper()
    if upper.endswith(".TWO"):
        return "上櫃"
    if upper.endswith(".TW"):
        return "上市"
    return "台股"


def _deterministic_extract_tw(text: str) -> List[Dict[str, Any]]:
    """Fast deterministic extraction against official 2,797-security Taiwan index."""
    raw = unicodedata.normalize("NFKC", str(text or ""))
    if not raw.strip():
        return []

    code_map, _ = _load_tw_lookup_caches()
    zh_entries, ascii_entries = _get_name_scanner()

    cleaned = _URL_RE.sub(" ", raw)
    cleaned = _DATE_RE.sub(" ", cleaned)
    cleaned = _TIME_RE.sub(" ", cleaned)
    cleaned = _YEAR_CONTEXT_RE.sub(" ", cleaned)

    found: Dict[str, Dict[str, Any]] = {}

    def _record(canonical: str, matched_text: str, matched_by: str, confidence: str = "high") -> None:
        canon_upper = canonical.upper()
        if canon_upper not in found:
            base = canon_upper.rsplit(".", 1)[0]
            found[canon_upper] = {
                "stock_code": canon_upper,
                "base_code": base,
                "stock_name": get_index_stock_name(canon_upper) or base,
                "market_badge": _market_badge_for_code(canon_upper),
                "matched_text": matched_text,
                "matched_by": matched_by,
                "confidence": confidence,
            }

    # 1. Explicit .TW / .TWO tickers
    for match in _EXPLICIT_TW_RE.finditer(cleaned):
        base = match.group(1).upper()
        suffix = match.group(2).upper()
        explicit = f"{base}.{suffix}"
        resolved = code_map.get(explicit) or code_map.get(base) or explicit
        _record(resolved, match.group(0), "exact_code", "high")

    # 2. Bare Taiwan codes validated strictly against official 2,797-security code_map
    for match in _BARE_TW_CODE_RE.finditer(cleaned):
        token = match.group(1).upper()
        # Avoid false-matching plain calendar years like 2024/2025/2026 unless explicitly .TW
        if token.isdigit() and 2020 <= int(token) <= 2035:
            continue
        resolved = code_map.get(token)
        if resolved:
            _record(resolved, match.group(0), "exact_code", "high")

    # 3. Longest-first Chinese company/ETF name & slang substring matching
    compact_text = "".join(cleaned.split()).casefold()
    masked = compact_text
    for key, canonical in zh_entries:
        if key in masked:
            _record(canonical, key, "name_match", "high")
            # Mask matched span with spaces so substrings like '台灣50' inside '元大台灣50正2' don't double-fire.
            masked = masked.replace(key, " " * len(key))

    # 4. ASCII-bounded aliases (handles English glued to Chinese like '以及Phison跟Wistron')
    lowered_words = set(re.findall(r"(?<![a-z0-9])[a-z][a-z0-9-]{2,24}(?![a-z0-9])", cleaned.casefold()))
    for word in lowered_words:
        canonical = ascii_entries.get(word)
        if canonical:
            _record(canonical, word, "name_match", "high")

    return list(found.values())


def _ai_semantic_extract_tw(text: str, existing_codes: Sequence[str]) -> Tuple[List[Dict[str, Any]], bool]:
    """Use configured Strata/Groq LLM to resolve nicknames, OCR typos, or fuzzy company names."""
    snippet = str(text or "").strip()
    if len(snippet) < 2:
        return [], False
    snippet = snippet[:3500]

    prompt = (
        "你是台股證券代號辨識助手。請從以下散亂文字中，找出所有提到的台灣上市、上櫃、興櫃股票或 ETF。\n"
        "請修正可能的錯字、市場暱稱（如護國神山=2330、發哥=2454、海公公=2317、二哥=2303）或英文名稱。\n"
        "只輸出合法 JSON 陣列，格式為：[{\"code\": \"2330\", \"name\": \"台積電\", \"source_text\": \"原文片段\"}]\n"
        "規則：\n"
        "1. 嚴禁捏造未提及的股票；若沒有任何台股請輸出 []。\n"
        "2. 忽略日期、股價、張數、百分比等非股票代號數字。\n"
        "3. 只輸出 JSON，不要任何說明文字。\n\n"
        f"待解析文字：\n{snippet}"
    )

    try:
        from src.analyzer import GeminiAnalyzer

        analyzer = GeminiAnalyzer()
        raw_reply = analyzer.generate_text(prompt, max_tokens=768, temperature=0.1)
        if not raw_reply:
            return [], False
    except Exception as exc:
        logger.warning("[SmartImport] AI semantic extraction skipped due to LLM error: %s", exc)
        return [], False

    try:
        text_out = str(raw_reply).strip()
        fence = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text_out)
        if fence:
            text_out = fence.group(1).strip()
        parsed = json.loads(repair_json(text_out))
        if isinstance(parsed, dict):
            parsed = parsed.get("items") or parsed.get("stocks") or []
        if not isinstance(parsed, list):
            return [], True
    except Exception as exc:
        logger.debug("[SmartImport] Failed to parse AI semantic JSON: %s", exc)
        return [], True

    existing_set = {c.upper() for c in existing_codes}
    ai_items: List[Dict[str, Any]] = []
    seen_here = set()
    for entry in parsed:
        if not isinstance(entry, dict):
            continue
        raw_code = str(entry.get("code") or "").strip()
        raw_name = str(entry.get("name") or "").strip()
        src_text = str(entry.get("source_text") or raw_name or raw_code).strip()

        # Ground-truth strictly against the official 2,797-security Taiwan index!
        canonical = (
            (resolve_tw_stock_code(raw_code) if raw_code else None)
            or (resolve_tw_stock_name(raw_name) if raw_name else None)
            or _TW_SLANG_ALIASES.get("".join(unicodedata.normalize("NFKC", raw_name).split()).casefold())
        )
        if not canonical:
            continue
        canon_upper = canonical.upper()
        if canon_upper in existing_set or canon_upper in seen_here:
            continue
        seen_here.add(canon_upper)
        base = canon_upper.rsplit(".", 1)[0]
        ai_items.append({
            "stock_code": canon_upper,
            "base_code": base,
            "stock_name": get_index_stock_name(canon_upper) or raw_name or base,
            "market_badge": _market_badge_for_code(canon_upper),
            "matched_text": src_text,
            "matched_by": "ai_semantic",
            "confidence": "medium",
        })

    return ai_items, True


def smart_extract_tw_stocks(
    *,
    text: Optional[str] = None,
    use_ai: bool = True,
    watchlist_codes: Sequence[str] = (),
) -> Dict[str, Any]:
    """Run hybrid deterministic + AI semantic Taiwan stock extraction on messy text."""
    raw_text = str(text or "").strip()
    if not raw_text:
        return {
            "items": [],
            "total": 0,
            "new_count": 0,
            "existing_count": 0,
            "ai_used": False,
            "message": "請輸入或貼上包含股票代號或名稱的文字",
        }

    items = _deterministic_extract_tw(raw_text)
    ai_used = False

    # Run AI semantic boost when requested to catch slang, English names, OCR typos, or fuzzy snippets.
    if use_ai:
        ai_extra, ai_used = _ai_semantic_extract_tw(
            raw_text,
            existing_codes=[i["stock_code"] for i in items],
        )
        items.extend(ai_extra)

    wl_keys = {watchlist_match_key(c) for c in watchlist_codes}
    new_count = 0
    existing_count = 0
    for item in items:
        in_wl = watchlist_match_key(item["stock_code"]) in wl_keys
        item["already_in_watchlist"] = in_wl
        if in_wl:
            existing_count += 1
        else:
            new_count += 1

    logger.info(
        "[SmartImport] Extracted %d TW stock(s) (new=%d, existing=%d, ai_used=%s)",
        len(items),
        new_count,
        existing_count,
        ai_used,
    )
    return {
        "items": items,
        "total": len(items),
        "new_count": new_count,
        "existing_count": existing_count,
        "ai_used": ai_used,
        "message": (
            f"成功辨識 {len(items)} 檔台股（{new_count} 檔可新增，{existing_count} 檔已在自選）"
            if items
            else "未辨識到符合的台灣上市櫃或興櫃股票"
        ),
    }


def resolve_vision_items_to_tw(
    vision_items: Sequence[Tuple[str, Optional[str], str]],
    raw_text: str,
    *,
    watchlist_codes: Sequence[str] = (),
) -> Dict[str, Any]:
    """Normalize Vision LLM extracted screenshot items against official 2,797-security TW index."""
    wl_keys = {watchlist_match_key(c) for c in watchlist_codes}
    merged: Dict[str, Dict[str, Any]] = {}

    for raw_code, raw_name, conf in vision_items:
        canonical = (
            (resolve_tw_stock_code(raw_code) if raw_code else None)
            or (resolve_tw_stock_name(raw_name) if raw_name else None)
        )
        if not canonical:
            continue
        canon_upper = canonical.upper()
        if canon_upper not in merged:
            base = canon_upper.rsplit(".", 1)[0]
            merged[canon_upper] = {
                "stock_code": canon_upper,
                "base_code": base,
                "stock_name": get_index_stock_name(canon_upper) or raw_name or base,
                "market_badge": _market_badge_for_code(canon_upper),
                "matched_text": raw_name or raw_code,
                "matched_by": "image_vision",
                "confidence": conf or "medium",
            }

    # Also scan raw vision text deterministically to pick up any alphanumeric ETFs/names missed by regex.
    for det in _deterministic_extract_tw(raw_text):
        canon_upper = det["stock_code"]
        if canon_upper not in merged:
            det["matched_by"] = "image_vision"
            merged[canon_upper] = det

    items = list(merged.values())
    new_count = 0
    existing_count = 0
    for item in items:
        in_wl = watchlist_match_key(item["stock_code"]) in wl_keys
        item["already_in_watchlist"] = in_wl
        if in_wl:
            existing_count += 1
        else:
            new_count += 1

    return {
        "items": items,
        "total": len(items),
        "new_count": new_count,
        "existing_count": existing_count,
        "ai_used": True,
        "message": (
            f"從截圖成功辨識 {len(items)} 檔台股（{new_count} 檔可新增，{existing_count} 檔已在自選）"
            if items
            else "截圖中未辨識到符合的台股代號或名稱"
        ),
    }
