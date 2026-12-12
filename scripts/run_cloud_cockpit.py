#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Cloud runner for Taiwan DSA Watchlist Cockpit & Dual-Engine Consensus Top 35.

Designed for GitHub Actions (Mon-Fri 11:30 intraday & 16:45 post-market) and local runs:
1. Configures cloud LLM routing: Groq primary (multi-model pool) + Gemini fallback
   (explicitly disables local Strata loopback 127.0.0.1:8080; degrades cleanly to
   deterministic quantitative scoring if no API keys are provided).
2. Fetches the latest Top 100 + Industry Top 35 + disposal/notice lists from
   tw_stock_radar Public GitHub Pages (zero changes to tw_stock_radar required),
   including the shared radar watchlist when the bridge export carries it.
3. Builds deduplicated target universe = Radar Watchlist + Watchlist (STOCK_LIST)
   + Radar Top N (default 45), runs DSA analysis with bounded concurrency,
   and persists results into SQLite.
4. Builds Watchlist Cockpit + Dual-Engine Comparison Top 35/100 and renders
   self-contained static HTML (with 1366/1080P/4K auto-adaptive display & live CNYES quotes)
   into `outputs/pages/` ready for GitHub Pages deployment. The render also
   attaches 60-min 三刀流 status per stock, a low-zone (TAIFEX PCR + VIX)
   block, and one-click buy/sell lists. The runner also copies the repo-root
   `llms.txt` / `llms-full.txt` agent indexes into `outputs/pages/` so the
   published site serves them alongside `index.html`.
5. Sends an optional concise summary notification (Discord / Telegram / configured channels)
   within Taipei quiet-hours guardrail (08:00-21:00).
   Local-only holdings (holdings.yaml) are read only when the local run
   explicitly opts in via DSA_ENABLE_LOCAL_HOLDINGS=1; the cloud workflow
   never reads holdings and never writes them into the output HTML/JSON.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import logging
import os
from pathlib import Path
import sys
from typing import Any, Dict, List, MutableMapping, Optional, Sequence
import uuid

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.services.cloud_cockpit_renderer import (
    build_cloud_cockpit_bundle,
    write_cloud_cockpit_pages,
)

logger = logging.getLogger("dsa.cloud_cockpit")

_TAIPEI_TZ = timezone(timedelta(hours=8))

DEFAULT_TW_CLOUD_WATCHLIST: tuple[str, ...] = (
    "2330.TW",
    "2317.TW",
    "2454.TW",
    "2308.TW",
    "2382.TW",
    "3231.TW",
    "2881.TW",
    "2882.TW",
    "0050.TW",
    "0056.TW",
)

DEFAULT_GROQ_PRIMARY_MODEL = "groq/qwen/qwen3.8-27b"
DEFAULT_GROQ_FALLBACK_MODELS: tuple[str, ...] = (
    "groq/openai/gpt-oss-120b",
    "groq/openai/gpt-oss-20b",
)
DEFAULT_GEMINI_PRIMARY_MODEL = "gemini/gemini-2.5-flash"
DEFAULT_GEMINI_FALLBACK_MODELS: tuple[str, ...] = ("gemini/gemini-2.0-flash",)
DEFAULT_RADAR_PAGES_URL = "https://changhus.github.io/tw-stock-radar/"


def _safe_int(value: Any, default: int = 0) -> int:
    """STK-04 DSA-21: parse ints without crashing on '2次'/'1.0'/inf/None."""
    if value is None or isinstance(value, bool):
        return default
    try:
        num = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        text = str(value).strip().replace(",", "")
        sign = -1 if text.startswith("-") else 1
        digits = ""
        for ch in text.lstrip("+-"):
            if ch.isdigit() or (ch == "." and "." not in digits):
                digits += ch
            else:
                break
        try:
            num = sign * float(digits) if digits not in ("", ".") else float("nan")
        except ValueError:
            return default
    return int(round(num)) if num == num and abs(num) != float("inf") else default


def _normalize_at_status(value: Any, source_status: Any = None) -> str:
    """STK-04 fail-open matrix: only explicit ok passes; missing/unknown/
    partial/disabled/unavailable floor at WARN + buy-list exclusion.
    manual_brokers/D2 source failure aggregates into overall (row 4)."""
    status = str(value or "").strip().lower()
    if status not in {"ok", "partial", "unavailable", "disabled", "unknown"}:
        status = "unknown"
    if status == "ok" and isinstance(source_status, dict):
        bad = [
            str(name)
            for name, val in source_status.items()
            if str((val.get("status") if isinstance(val, dict) else val) or "").strip().lower()
            in {"partial", "unavailable", "disabled", "unknown", "failed", "failure", "error", "missing", "stale"}
        ]
        if bad:
            logger.warning(
                "[CloudCockpit] anti_trap overall ok but sources degraded %s; downgrading to partial",
                ",".join(sorted(bad)),
            )
            status = "partial"
    return status


def _first_non_empty(*values: Optional[str]) -> str:
    for v in values:
        text = str(v or "").strip()
        if text:
            return text
    return ""


def _split_keys(raw: str) -> List[str]:
    return [part.strip() for part in str(raw or "").replace("\n", ",").split(",") if part.strip()]


# HTTP statuses that mean "this Groq key cannot serve requests": revoked/invalid
# (401/403) or rate-limited (429). On these, the compact batch switches to the
# next key in the pool once instead of retrying the same dead key.
_GROQ_KEY_FAILOVER_STATUSES = frozenset({401, 403, 429})


def _resolve_groq_keys(target: MutableMapping[str, str]) -> List[str]:
    """Merge Groq API keys from all supported sources, deduped, order preserved.

    Default order: GROQ_API_KEY (key 1) then GROQ_API_KEY_2 (key 2).
    When ``DSA_GROQ_KEY_PRIMARY=2`` is set (used in cloud cockpit to split
    load from tw_stock_radar's Key 1), GROQ_API_KEY_2 is tried FIRST and
    GROQ_API_KEY becomes the failover backup. Only key labels ("key 1" /
    "key 2") are ever logged; key values never leave this module.
    """
    keys = _split_keys(_first_non_empty(target.get("GROQ_API_KEY"), target.get("GROQ_API_KEYS")))
    backup = str(target.get("GROQ_API_KEY_2") or "").strip()
    if backup and backup not in keys:
        keys.append(backup)
    if str(target.get("DSA_GROQ_KEY_PRIMARY") or "").strip() == "2" and backup and len(keys) >= 2:
        keys = [backup] + [k for k in keys if k != backup]
    return keys


def configure_cloud_llm_env(
    env: Optional[MutableMapping[str, str]] = None,
    *,
    use_ai: bool = True,
    max_workers: int = 5,
) -> Dict[str, Any]:
    """Configure Groq-primary + Gemini/OpenAI-fallback cloud LLM routing and disable local Strata."""
    target = os.environ if env is None else env

    # Never call loopback local Strata or Hermes from GitHub-hosted cloud runners.
    target["LLM_STRATA_ENABLED"] = "false"
    target["LLM_STRATA_GROQ_OVERFLOW_ENABLED"] = "false"
    target.pop("LLM_STRATA_BASE_URL", None)
    target["LLM_HERMES_ENABLED"] = "false"
    target["REPORT_LANGUAGE"] = _first_non_empty(target.get("REPORT_LANGUAGE"), "zh")
    target["GENERATION_BACKEND"] = "litellm"
    target["MAX_WORKERS"] = str(max(1, min(int(max_workers or 5), 8)))

    groq_keys = _resolve_groq_keys(target)
    gemini_keys = _split_keys(
        _first_non_empty(
            target.get("GEMINI_API_KEY"),
            target.get("GEMINI_API_KEYS"),
            target.get("GOOGLE_API_KEY"),
        )
    )
    openai_keys = _split_keys(_first_non_empty(target.get("OPENAI_API_KEY"), target.get("OPENAI_API_KEYS")))

    if not use_ai or (not groq_keys and not gemini_keys and not openai_keys):
        reason = "disabled by --no-ai flag" if not use_ai else "no GROQ_API_KEY, GEMINI_API_KEY, or OPENAI_API_KEY configured"
        return {
            "ai_enabled": False,
            "primary_model": "",
            "fallback_models": [],
            "ai_mode_label": "純量化極速模式（未啟用雲端 AI）",
            "ai_engine_detail": reason,
        }

    if groq_keys and not target.get("GROQ_API_KEY"):
        target["GROQ_API_KEY"] = groq_keys[0]
    if gemini_keys and not target.get("GEMINI_API_KEY"):
        target["GEMINI_API_KEY"] = gemini_keys[0]
    if openai_keys and not target.get("OPENAI_API_KEY"):
        target["OPENAI_API_KEY"] = openai_keys[0]

    custom_primary = str(target.get("CLOUD_PRIMARY_MODEL") or "").strip()
    fallbacks: List[str] = []

    if groq_keys:
        primary = custom_primary or DEFAULT_GROQ_PRIMARY_MODEL
        for m in DEFAULT_GROQ_FALLBACK_MODELS:
            if m != primary and m not in fallbacks:
                fallbacks.append(m)
        if gemini_keys:
            for gm in (DEFAULT_GEMINI_PRIMARY_MODEL, *DEFAULT_GEMINI_FALLBACK_MODELS):
                if gm != primary and gm not in fallbacks:
                    fallbacks.append(gm)
            mode_label = f"Groq 主力 + Gemini 備援 ({target['MAX_WORKERS']}線程)"
            detail = f"primary={primary}, fallbacks={len(fallbacks)} (groq={len(groq_keys)}, gemini={len(gemini_keys)})"
        else:
            mode_label = f"Groq 雲端主力池 ({target['MAX_WORKERS']}線程)"
            detail = f"primary={primary}, fallbacks={len(fallbacks)} (groq={len(groq_keys)})"
    elif gemini_keys:
        primary = custom_primary or DEFAULT_GEMINI_PRIMARY_MODEL
        for gm in DEFAULT_GEMINI_FALLBACK_MODELS:
            if gm != primary and gm not in fallbacks:
                fallbacks.append(gm)
        mode_label = f"Gemini 雲端引擎 ({target['MAX_WORKERS']}線程)"
        detail = f"primary={primary}, fallbacks={len(fallbacks)} (gemini={len(gemini_keys)})"
    else:
        primary = custom_primary or str(target.get("OPENAI_MODEL") or "").strip() or "openai/gpt-4o-mini"
        mode_label = f"OpenAI 相容雲端引擎 ({target['MAX_WORKERS']}線程)"
        detail = f"primary={primary} (openai={len(openai_keys)})"

    target["LITELLM_MODEL"] = primary
    target["LITELLM_FALLBACK_MODELS"] = ",".join(fallbacks)

    return {
        "ai_enabled": True,
        "primary_model": primary,
        "fallback_models": fallbacks,
        "ai_mode_label": mode_label,
        "ai_engine_detail": detail,
    }


def _normalize_tw_code_simple(raw: str) -> Optional[str]:
    text = str(raw or "").strip().upper()
    if not text:
        return None
    if text.endswith((".TW", ".TWO")):
        # Curated TWSE-listing override wins over a stale .TWO suffix;
        # the resolver is NOT consulted for these codes.
        try:
            from src.data.stock_index_loader import TWSE_LISTED_SUFFIX_OVERRIDES

            return TWSE_LISTED_SUFFIX_OVERRIDES.get(text.rsplit(".", 1)[0]) or text
        except Exception:
            return text
    try:
        from src.data.stock_index_loader import TWSE_LISTED_SUFFIX_OVERRIDES, resolve_tw_stock_code

        override = TWSE_LISTED_SUFFIX_OVERRIDES.get(text)
        if override:
            return override.upper()
        resolved = resolve_tw_stock_code(text)
        if resolved:
            return resolved.upper()
    except Exception:
        pass
    if text.isalnum() and 4 <= len(text) <= 6 and text[0].isdigit():
        return f"{text}.TW"
    return text


def resolve_watchlist_codes(env_stock_list: Optional[str] = None) -> List[str]:
    """Parse STOCK_LIST into deduplicated canonical Taiwan stock codes."""
    raw = env_stock_list if env_stock_list is not None else os.getenv("STOCK_LIST", "")
    tokens = [
        tok.strip()
        for tok in str(raw or "").replace(";", ",").replace("\n", ",").split(",")
        if tok.strip()
    ]
    codes: List[str] = []
    seen: set[str] = set()
    for tok in tokens:
        code = _normalize_tw_code_simple(tok)
        if code and code not in seen:
            seen.add(code)
            codes.append(code)
    if codes:
        return codes
    return list(DEFAULT_TW_CLOUD_WATCHLIST)


def select_cloud_analysis_targets(
    watchlist_codes: Sequence[str],
    radar_picks: Sequence[Dict[str, Any]],
    *,
    radar_top_n: int = 45,
) -> List[str]:
    """Build deduplicated target universe: Watchlist first, then Top N non-disposal Radar picks."""
    targets: List[str] = []
    seen: set[str] = set()

    for code in watchlist_codes:
        norm = _normalize_tw_code_simple(code)
        if norm and norm not in seen:
            seen.add(norm)
            targets.append(norm)

    limit = max(0, int(radar_top_n))
    added_radar = 0
    for pick in radar_picks:
        if added_radar >= limit:
            break
        if not isinstance(pick, dict) or pick.get("is_disposal"):
            continue
        code = _normalize_tw_code_simple(str(pick.get("stock_code") or pick.get("code") or ""))
        if not code:
            continue
        added_radar += 1
        if code not in seen:
            seen.add(code)
            targets.append(code)

    return targets


def resolve_run_label(explicit_label: str = "auto", now_tpe: Optional[datetime] = None) -> str:
    """Resolve human-readable Taipei session label for the report header."""
    cleaned = str(explicit_label or "").strip()
    if cleaned and cleaned.lower() != "auto":
        return cleaned
    now = now_tpe or datetime.now(_TAIPEI_TZ)
    mins = now.hour * 60 + now.minute
    if 10 * 60 + 30 <= mins <= 13 * 60 + 45:
        return "盤中即時 11:30"
    if mins >= 15 * 60:
        return "盤後完整 16:45"
    return "雲端排程更新"


def is_within_taipei_notify_window(now_tpe: Optional[datetime] = None) -> bool:
    """Enforce Taipei 08:00-21:00 notification quiet-hours guardrail."""
    now = now_tpe or datetime.now(_TAIPEI_TZ)
    return 8 <= now.hour < 21


def _persist_quant_fallback_records(
    codes: Sequence[str],
    radar_picks_by_code: Dict[str, Dict[str, Any]],
    radar_series_by_code: Optional[Dict[str, Dict[str, Any]]] = None,
) -> int:
    """Populate deterministic trend-aware quantitative DSA records for codes lacking recent analysis."""
    from src.storage import AnalysisHistory, get_db

    series_map = radar_series_by_code or {}
    db = get_db()
    cutoff = datetime.now() - timedelta(hours=18)
    existing_recent: set[str] = set()
    with db.session_scope() as session:
        rows = (
            session.query(AnalysisHistory.code)
            .filter(AnalysisHistory.code.in_(list(codes)), AnalysisHistory.created_at >= cutoff)
            .all()
        )
        existing_recent = {str(r[0]).upper() for r in rows if r and r[0]}

    saved = 0
    with db.session_scope() as session:
        for code in codes:
            if code in existing_recent:
                continue
            r_pick = radar_picks_by_code.get(code) or {}
            r_ser = series_map.get(code) or {}

            screener_score = float(r_pick.get("score") or 56.0)
            series_comp = r_ser.get("radar_composite_score")
            if series_comp is not None:
                base_score = min(screener_score, float(series_comp)) if r_pick else float(series_comp)
            else:
                base_score = screener_score

            close = r_ser.get("close") or r_pick.get("close")
            rev_yoy = r_pick.get("rev_yoy_pct")
            f5 = int(r_pick.get("foreign_5d_lots") or 0)
            t5 = int(r_pick.get("trust_5d_lots") or 0)
            inst_bonus = 5 if (f5 > 0 and t5 > 0) else (2 if (f5 + t5) > 0 else (-4 if (f5 + t5) < 0 else 0))
            if f5 > 0 and t5 < -500:
                inst_bonus -= 5  # Institutional divergence (foreign buying vs trust heavy selling)
            rev_bonus = 4 if (rev_yoy is not None and float(rev_yoy) >= 20.0) else 0

            # Technical trend & drawdown guardrails from Radar STOCK_SERIES
            trend_penalty = 0.0
            trend_notes: List[str] = []
            down_streak = int(r_ser.get("down_streak") or 0)
            if down_streak >= 3:
                trend_penalty += 18.0
                trend_notes.append(f"連跌{down_streak}日轉弱")
            elif down_streak == 2:
                trend_penalty += 10.0
                trend_notes.append("連跌2日")

            mom = r_ser.get("momentum_score")
            if mom is not None:
                if float(mom) < 35.0:
                    trend_penalty += 14.0
                    trend_notes.append(f"動能偏弱({float(mom):.0f}分)")
                elif float(mom) < 45.0:
                    trend_penalty += 7.0
                elif float(mom) >= 75.0 and down_streak == 0:
                    trend_penalty -= 4.0

            bias_ma5 = r_ser.get("bias_ma5")
            if bias_ma5 is not None and float(bias_ma5) < -1.5:
                trend_penalty += 8.0
                trend_notes.append(f"跌破MA5({float(bias_ma5):+.1f}%)")

            ret_5d = r_ser.get("ret_5d_pct")
            if ret_5d is not None and float(ret_5d) <= -3.0:
                trend_penalty += 8.0
                trend_notes.append(f"近5日{float(ret_5d):+.1f}%")

            mdd_20d = r_ser.get("mdd_20d")
            if mdd_20d is not None and float(mdd_20d) <= -10.0:
                trend_penalty += 6.0

            q_score = int(round(max(20.0, min(90.0, base_score * 0.90 + inst_bonus + rev_bonus - trend_penalty))))
            if q_score >= 68 and down_streak < 2:
                advice = "買進"
                trend = "偏多格局"
            elif q_score >= 52:
                advice = "觀望"
                trend = "區間整理" if down_streak < 2 else "短線回檔觀望"
            else:
                advice = "賣出"
                trend = "轉弱警戒"

            ideal_buy = round(float(close) * 0.985, 2) if close else None
            stop_loss = round(float(close) * 0.93, 2) if close else None
            take_profit = round(float(close) * 1.12, 2) if close else None
            base_reasons = list(r_pick.get("reasons") or [])[:2]
            all_notes = trend_notes + base_reasons
            summary = "；".join(all_notes[:3]) or "量化動能與籌碼評分覆核完成"
            raw_obj = {
                "code": code,
                "name": r_ser.get("name") or r_pick.get("name") or code,
                "sentiment_score": q_score,
                "operation_advice": advice,
                "trend_prediction": trend,
                "confidence_level": "中",
                "analysis_summary": summary,
                "model_used": "quant-fallback",
                "dashboard": {
                    "core_conclusion": {"one_sentence": summary},
                    "battle_plan": {
                        "sniper_points": {
                            "ideal_buy": ideal_buy,
                            "stop_loss": stop_loss,
                            "take_profit": take_profit,
                        }
                    },
                },
            }
            session.add(
                AnalysisHistory(
                    query_id=f"cloud_quant_{uuid.uuid4().hex[:10]}",
                    code=code,
                    name=str(r_ser.get("name") or r_pick.get("name") or code),
                    report_type="simple",
                    sentiment_score=q_score,
                    operation_advice=advice,
                    trend_prediction=trend,
                    analysis_summary=summary,
                    raw_result=json.dumps(raw_obj, ensure_ascii=False),
                    ideal_buy=ideal_buy,
                    stop_loss=stop_loss,
                    take_profit=take_profit,
                    created_at=datetime.now(),
                )
            )
            saved += 1

    logger.info("[CloudCockpit] Persisted %d deterministic quant fallback records", saved)
    return saved


def _filter_stale_targets(
    codes: Sequence[str],
    *,
    freshness_hours: float = 2.0,
    require_ai: bool = False,
) -> List[str]:
    """Return targets that have not been analyzed within the last `freshness_hours`."""
    if freshness_hours <= 0:
        return list(codes)
    from src.storage import AnalysisHistory, get_db

    cutoff = datetime.now() - timedelta(hours=freshness_hours)
    db = get_db()
    with db.session_scope() as session:
        query = session.query(AnalysisHistory.code, AnalysisHistory.query_id).filter(
            AnalysisHistory.code.in_(list(codes)),
            AnalysisHistory.created_at >= cutoff,
        )
        rows = query.all()
        fresh: set[str] = set()
        for r in rows:
            if not r or not r[0]:
                continue
            qid = str(r[1] or "")
            if require_ai and qid.startswith("cloud_quant_"):
                continue
            fresh.add(str(r[0]).upper())
    return [c for c in codes if c.upper() not in fresh]


def apply_daytrader_primary_layer(
    *,
    watchlist_board: Dict[str, Any],
    comparison: Dict[str, Any],
    dt_results: Dict[str, Dict[str, Any]],
) -> None:
    """Promote Day-Trader-Skill (Scanner/Entry/Exit/TimeMachine/RiskGate) to primary ranking & action.

    DSA AI commentary and tw_stock_radar fundamentals/chips remain preserved as auxiliary confirmation.

    Cockpit top35/top100 contract: the arrays are the risk-sorted
    non-disposal slices of all_items, and summary top35_count /
    top100_count always equal their lengths. The pre-overwrite
    dual-engine-covered count (in_radar + dsa_covered, non-disposal) is
    preserved separately as dual_covered_count. dsa_covered is the
    "DSA 輔助評論覆蓋" count; dt_covered_count is the separate
    "DayTrader 回測覆蓋" count.
    """
    from src.services.day_trader_engine import compute_primary_daytrader_score

    def _compact_tm_intraday(tm_intra: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if not isinstance(tm_intra, dict):
            return None
        return {
            "p_target": tm_intra.get("p_target"),
            "p_stop": tm_intra.get("p_stop"),
            "p_neither": tm_intra.get("p_neither"),
            "avg_R": tm_intra.get("avg_R"),
            "verdict_tier": tm_intra.get("verdict_tier"),
            "verdict_label": tm_intra.get("verdict_label"),
            "history": tm_intra.get("history"),
        }

    def _attach_to_item(item: Dict[str, Any], *, is_watchlist: bool) -> None:
        code = str(item.get("stock_code") or "").upper()
        dt = dt_results.get(code)
        if not isinstance(dt, dict):
            return

        daily = dt.get("daily") or {}
        orb = dt.get("orb") or {}
        entry = dt.get("entry") or {}
        plan = dt.get("exit_plan") or {}
        tm = dt.get("timemachine")
        tm_intra = dt.get("timemachine_intraday")
        risk = dt.get("risk_gate") or {}
        # STK-09: carry 強勢警示 payload to item for cockpit rendering (anti_trap side-by-side)
        if isinstance(dt.get("mustbuy_alert"), dict):
            item["mustbuy_alert"] = dt["mustbuy_alert"]
        sizing = dt.get("position_size") or {}

        # Preserve DSA AI & Radar scores as auxiliary signals before recomputing primary score
        dsa_aux_score = item.get("sentiment_score") if is_watchlist else item.get("dsa_score")
        radar_aux_score = item.get("radar_score")
        inst_streak = item.get("inst_streak_days")

        scoring = compute_primary_daytrader_score(
            daily=daily,
            entry_info=entry,
            exit_plan=plan,
            timemachine=tm,
            risk_gate=risk,
            dsa_score=dsa_aux_score,
            radar_score=radar_aux_score,
            inst_streak_days=inst_streak,
        )

        # Backfill fresher Yahoo daily price/change/MA5/sparkline if missing
        if daily.get("close") is not None and item.get("price") is None:
            item["price"] = daily["close"]
        # DSA-13: 0.0 is a legitimate flat day; only fill when missing.
        if daily.get("change_pct") is not None and item.get("change_pct") is None:
            item["change_pct"] = daily["change_pct"]
        if daily.get("sparkline") and len(daily["sparkline"]) >= 2:
            item["sparkline"] = list(daily["sparkline"])
        if daily.get("bias_ma5") is not None:
            if is_watchlist:
                item["bias_ma5"] = daily["bias_ma5"]
            else:
                item["dsa_bias_ma5"] = daily["bias_ma5"]

        # Preserve DSA AI original opinion as auxiliary fields
        if is_watchlist:
            item["dsa_aux_score"] = item.get("sentiment_score")
            item["dsa_aux_action"] = item.get("action")
            item["dsa_aux_action_label"] = item.get("action_label")
            item["dsa_aux_summary"] = item.get("one_sentence")
            item["sentiment_score"] = scoring["final_score"]
            item["action"] = scoring["action"]
            item["action_label"] = scoring["action_label"]
            item["trend_prediction"] = entry.get("status_label") or item.get("trend_prediction")
            if plan.get("valid"):
                item["ideal_buy"] = plan.get("entry")
                item["stop_loss"] = plan.get("stop")
                item["take_profit"] = plan.get("target")
        else:
            item["dsa_aux_score"] = item.get("dsa_score")
            item["dsa_aux_action"] = item.get("dsa_action")
            item["dsa_aux_action_label"] = item.get("dsa_action_label")
            item["dsa_aux_summary"] = item.get("dsa_one_sentence")
            item["consensus_score"] = scoring["final_score"]
            item["dsa_action"] = scoring["action"]
            item["dsa_action_label"] = scoring["action_label"]
            if plan.get("valid"):
                item["dsa_ideal_buy"] = plan.get("entry")
                item["dsa_stop_loss"] = plan.get("stop")
                item["dsa_take_profit"] = plan.get("target")
                item["risk_reward_ratio"] = plan.get("target_r")

        # Attach full structured Day-Trader-Skill telemetry
        item["dt_primary_score"] = scoring["daytrader_score"]
        item["dt_final_score"] = scoring["final_score"]
        item["dt_aux_adjustment"] = scoring["aux_adjustment"]
        item["dt_action"] = scoring["action"]
        item["dt_action_label"] = scoring["action_label"]
        item["dt_risk_verdict"] = risk.get("verdict") or "WARN"
        item["dt_risk_label"] = risk.get("label") or "⚠️ 警示觀察"
        item["dt_block_reasons"] = list(risk.get("block_reasons") or [])
        item["dt_warn_reasons"] = list(risk.get("warn_reasons") or [])
        item["dt_entry_status"] = entry.get("status") or "waiting"
        item["dt_entry_label"] = entry.get("status_label") or "等待確認"
        item["dt_entry_reason"] = entry.get("reason") or ""
        item["dt_primary_setup"] = entry.get("primary_setup") or "trend_watch"
        item["dt_primary_setup_label"] = entry.get("primary_setup_label") or "趨勢追蹤"
        item["dt_setups"] = list(entry.get("all_setups") or [])
        item["dt_setup_labels"] = list(entry.get("all_setup_labels") or [])
        item["dt_trend_regime"] = daily.get("trend_regime") or "range"
        item["dt_rsi14"] = daily.get("rsi14")
        item["dt_atr14"] = daily.get("atr14")
        item["dt_atr_pct"] = daily.get("atr_pct")
        item["dt_vol_ratio"] = daily.get("vol_ratio")
        item["dt_down_streak"] = int(daily.get("down_streak") or 0)
        item["dt_up_streak"] = int(daily.get("up_streak") or 0)
        item["dt_ret_5d_pct"] = daily.get("ret_5d_pct")
        item["dt_ma5"] = daily.get("ma5")
        item["dt_ma20"] = daily.get("ma20")
        item["dt_ma60"] = daily.get("ma60")
        item["dt_timeframes"] = dt.get("timeframes") or {}
        item["dt_chart_bars"] = dt.get("chart_bars") or []
        item["dt_orb"] = orb
        item["dt_plan"] = plan
        item["dt_tm"] = tm
        item["dt_tm_intraday"] = _compact_tm_intraday(tm_intra)
        item["dt_position_size"] = sizing

    all_items = list(comparison.get("all_items") or [])
    cmp_by_code = {str(x.get("stock_code") or "").upper(): x for x in all_items if x.get("stock_code")}

    wl_items = list(watchlist_board.get("items") or [])
    for it in wl_items:
        sc = str(it.get("stock_code") or "").upper()
        c_ref = cmp_by_code.get(sc) or {}
        if c_ref:
            for k in (
                "radar_industry",
                "radar_score",
                "radar_rev_yoy",
                "radar_rev_cum_yoy",
                "radar_foreign_5d",
                "radar_trust_5d",
                "radar_dealer_5d",
                "radar_total_5d",
                "chips_latest_date",
                "chips_1d",
                "chips_windows",
                "chips_days",
                "chips_daily_60d",
                "intraday_5m",
                "prev_close",
                "radar_reasons",
                "radar_theme_tags",
                "inst_streak_days",
                "inst_streak_label",
                "orange_highlight",
                "orange_score",
                "is_disposal",
                "is_notice",
                "notice_count_5d",
                "notice_count_10d",
                "anti_trap",
                "anti_trap_status",
                "anti_trap_flags",
                "anti_trap_severity",
                "anti_trap_summary",
                "anti_trap_reasons",
                "anti_trap_badges",
                "anti_pump_dump",
            ):
                if it.get(k) is None and c_ref.get(k) is not None:
                    it[k] = c_ref[k]
        _attach_to_item(it, is_watchlist=True)

    for it in all_items:
        _attach_to_item(it, is_watchlist=False)

    verdict_rank = {"PASS": 3, "WARN": 2, "BLOCK": 1}
    entry_rank = {"triggered": 4, "waiting": 3, "expired": 2, "avoid": 1, "no_data": 0}

    def _primary_sort_key(x: Dict[str, Any]) -> tuple:
        tm_ev = ((x.get("dt_tm") or {}).get("avg_R")) if isinstance(x.get("dt_tm"), dict) else None
        return (
            verdict_rank.get(str(x.get("dt_risk_verdict") or ""), 0),
            entry_rank.get(str(x.get("dt_entry_status") or ""), 0),
            float(x.get("dt_final_score") if x.get("dt_final_score") is not None else -1.0),
            float(tm_ev if tm_ev is not None else -9.0),
        )

    wl_items.sort(key=_primary_sort_key, reverse=True)
    watchlist_board["items"] = wl_items
    watchlist_board["summary"] = {
        "analyzed_today": sum(1 for x in wl_items if x.get("dt_final_score") is not None or x.get("sentiment_score") is not None),
        "buy_count": sum(1 for x in wl_items if x.get("action") == "buy"),
        "hold_count": sum(1 for x in wl_items if x.get("action") == "hold"),
        "sell_count": sum(1 for x in wl_items if x.get("action") == "sell"),
        "pass_count": sum(1 for x in wl_items if x.get("dt_risk_verdict") == "PASS"),
        "warn_count": sum(1 for x in wl_items if x.get("dt_risk_verdict") == "WARN"),
        "block_count": sum(1 for x in wl_items if x.get("dt_risk_verdict") == "BLOCK"),
        "triggered_count": sum(1 for x in wl_items if x.get("dt_entry_status") == "triggered"),
        "positive_ev_count": sum(1 for x in wl_items if isinstance(x.get("dt_tm"), dict) and (x["dt_tm"].get("avg_R") or 0) > 0),
        "rising_count": sum(1 for x in wl_items if (x.get("change_pct") or 0) > 0),
        "falling_count": sum(1 for x in wl_items if (x.get("change_pct") or 0) < 0),
    }

    all_items.sort(key=_primary_sort_key, reverse=True)
    comparison["all_items"] = all_items
    # STK-03 DSA-03 / X-09: exclude disposal, BLOCK verdict, anti-trap block, and no-verdict items from Top35/Top100
    eligible_top = [
        x for x in all_items
        if not x.get("is_disposal")
        and str(x.get("dt_risk_verdict") or "").upper() in {"PASS", "WARN"}
        and str(x.get("anti_trap_severity") or "none").lower() != "block"
        and "REGULATORY_ALERT" not in (x.get("anti_trap_flags") or [])
    ]
    comparison["top35"] = eligible_top[:35]
    comparison["top100"] = eligible_top[:100]

    pool_counts = _combined_pool_counts({"all_items": all_items, "watchlist_items": wl_items})
    pool_map: Dict[str, Dict[str, Any]] = {}
    for _it in all_items + wl_items:
        _sc = str(_it.get("stock_code") or "").upper()
        if _sc and _sc not in pool_map:
            pool_map[_sc] = _it
    pool_vals = list(pool_map.values())

    cmp_sum = dict(comparison.get("summary") or {})
    cmp_sum.update({
        # Cockpit top35/top100 are the risk-sorted non-disposal slices
        # just overwritten above, so their counts equal the array
        # lengths. The old top100_count was the dual-engine-covered
        # count (len(dual_covered), 45 in the 2026-12-09 run) and is
        # preserved separately instead of being silently redefined.
        "top35_count": len(comparison["top35"]),
        "top100_count": len(comparison["top100"]),
        "dual_covered_count": cmp_sum.get("dual_covered_count") or cmp_sum.get("top100_count") or 0,
        # Unified full-pool DayTrader KPI counts (all_items + watchlist_items,
        # deduped by stock code, disposal-precedence disjoint partition):
        # matches page KPI cards and push summary exactly.
        "dt_pool_total": pool_counts["total"],
        "dt_no_data_count": pool_counts["no_data"],
        "dt_covered_count": sum(1 for x in pool_vals if x.get("dt_final_score") is not None),
        "dt_pass_count": pool_counts["pass"],
        "dt_warn_count": pool_counts["warn"],
        "dt_block_count": pool_counts["block"],
        "dt_triggered_count": pool_counts["triggered"],
        "dt_tm_edge_count": pool_counts["tm_edge"],
        "dt_positive_ev_count": sum(1 for x in pool_vals if isinstance(x.get("dt_tm"), dict) and (x["dt_tm"].get("avg_R") or 0) > 0),
        "dt_orb_count": sum(1 for x in pool_vals if isinstance(x.get("dt_orb"), dict) and x["dt_orb"].get("triggered")),
    })
    comparison["summary"] = cmp_sum


def _combined_pool_counts(bundle: Dict[str, Any]) -> Dict[str, int]:
    """Combined-universe counts (all_items + watchlist_items, deduped by stock code).

    Mirrors the cockpit page's combinedItems()/bucketLists() so the push
    summary counts always equal the page's bucket-list lengths.

    Buckets are a DISJOINT PARTITION with disposal taking precedence: a
    disposal stock counts in BLOCK even when its verdict is PASS/WARN,
    so pass + warn + block + no_data == total exactly.
    """
    pool: Dict[str, Dict[str, Any]] = {}
    for item in list(bundle.get("all_items") or []) + list(bundle.get("watchlist_items") or []):
        code = str(item.get("stock_code") or "").upper()
        if code and code not in pool:
            pool[code] = item
    items = list(pool.values())
    return {
        "total": len(items),
        "pass": sum(1 for x in items if x.get("dt_risk_verdict") == "PASS" and not x.get("is_disposal")),
        "warn": sum(1 for x in items if x.get("dt_risk_verdict") == "WARN" and not x.get("is_disposal")),
        "block": sum(1 for x in items if x.get("dt_risk_verdict") == "BLOCK" or x.get("is_disposal")),
        "no_data": sum(1 for x in items if not x.get("dt_risk_verdict") and not x.get("is_disposal")),
        "tm_edge": sum(
            1
            for x in items
            if isinstance(x.get("dt_tm"), dict)
            and x["dt_tm"].get("edge_pct") is not None
            and x["dt_tm"]["edge_pct"] >= 5
        ),
        "triggered": sum(1 for x in items if x.get("dt_entry_status") == "triggered"),
    }


def format_cloud_notification_markdown(bundle: Dict[str, Any]) -> str:
    """Build a crisp Traditional Chinese push summary for Discord / Telegram."""
    trade_date = bundle.get("trade_date") or ""
    run_label = bundle.get("run_label") or "雲端更新"
    ai_mode = bundle.get("ai_mode_label") or ""
    ws = bundle.get("watchlist_summary") or {}
    top35 = list(bundle.get("top35") or [])
    pages_url = str(bundle.get("pages_url") or "").strip()

    pool = _combined_pool_counts(bundle)
    lines = [
        f"## 🎯 台股 DayTrader 主引擎戰情室 × 時光機回測（{trade_date} · {run_label}）",
        f"- 主/輔引擎：`{ai_mode}`",
        f"- 自選群組：{len(bundle.get('watchlist_items') or [])} 檔（✅PASS {ws.get('pass_count', ws.get('buy_count', 0))} / ⚠️WARN {ws.get('warn_count', ws.get('hold_count', 0))} / ⛔BLOCK {ws.get('block_count', ws.get('sell_count', 0))}）",
        f"- 全池 {pool['total']} 檔（✅PASS {pool['pass']} · ⚠️WARN {pool['warn']} · ⛔攔截 {pool['block']} · 📭缺資料 {pool['no_data']} · ⚡已觸發 {pool['triggered']} · ⏳高勝率優勢 {pool['tm_edge']}）",
    ]

    low_zone = bundle.get("low_zone") or {}
    if low_zone:
        pcr_ma5 = low_zone.get("pcr_5d_ma")
        pcr_day = low_zone.get("pcr_day")
        vix_val = low_zone.get("vix")
        pcr_ma5_str = f"{pcr_ma5:.2f}" if isinstance(pcr_ma5, (int, float)) else "--"
        pcr_day_str = f"{pcr_day:.2f}" if isinstance(pcr_day, (int, float)) else "--"
        vix_str = f"{vix_val:.1f}" if isinstance(vix_val, (int, float)) else "缺資料"
        prov = "（暫定門檻，待校準）" if low_zone.get("thresholds_provisional") else ""
        lines.append(
            f"- 低位區：{low_zone.get('status_label', '資料不足')}{prov}（TAIFEX PCR 5日均 `{pcr_ma5_str}` / 單日 `{pcr_day_str}` · VIX `{vix_str}`）"
        )

    ma_xinfa = bundle.get("ma_xinfa") or {}
    if ma_xinfa:
        mtt = ma_xinfa.get("ma_tui_tui") or {}
        mg = ma_xinfa.get("margin") or {}
        ratio = mg.get("maintenance_ratio")
        chg = mg.get("margin_5d_change_pct")
        ratio_str = f"{ratio:.2f}%" if isinstance(ratio, (int, float)) else "--"
        chg_str = f"{chg:+.1f}%" if isinstance(chg, (int, float)) else "--"
        ld_note = ""
        if mtt.get("limit_down_day"):
            ld_note = f" · {mtt.get('limit_down_date', '')} 出現過跌停日（事後標示）"
        lines.append(
            f"- 馬推推：待即時報價（無期貨／TXO 即時 feed）{ld_note}；"
            f"波波操：{ma_xinfa.get('bo_bo_cao_count', 0)} 檔符合"
            f"（大盤融資維持率 `{ratio_str}` · 融資餘額 5 日 `{chg_str}`）"
        )
    buy_list = bundle.get("buy_list") or []
    sell_list = bundle.get("sell_list") or []
    if buy_list or sell_list:
        lines.append(f"- 一鍵選（全池）：{len(buy_list)} 檔 / 一鍵賣（全池）：{len(sell_list)} 檔")

    if top35:
        lines.append("")
        lines.append("### 🏆 今日 DayTrader 主引擎優先名單前 5 名")
        for idx, item in enumerate(top35[:5], 1):
            tags: List[str] = []
            if item.get("dt_risk_verdict"):
                tags.append(str(item["dt_risk_verdict"]))
            if item.get("dt_entry_label"):
                tags.append(str(item["dt_entry_label"]))
            if item.get("orange_highlight"):
                tags.append("🔥橘框")
            tag_str = f" [{' · '.join(tags)}]" if tags else ""
            c_score = item.get("dt_final_score") if item.get("dt_final_score") is not None else item.get("consensus_score")
            price = item.get("price")
            chg = item.get("change_pct")
            tm = item.get("dt_tm") if isinstance(item.get("dt_tm"), dict) else {}
            tm_str = ""
            if tm.get("p_target") is not None and tm.get("avg_R") is not None:
                tm_str = f" · 時光機達標 `{tm['p_target'] * 100:.0f}%` (均R `{tm['avg_R']:+.2f}`)"
            chg_str = f"{chg:+.2f}%" if isinstance(chg, (int, float)) else "--"
            price_str = f"{price:.2f}" if isinstance(price, (int, float)) else "--"
            score_str = f"{c_score:.1f}" if isinstance(c_score, (int, float)) else "--"
            lines.append(
                f"{idx}. **{item.get('stock_name')} ({item.get('base_code')})**{tag_str} — "
                f"主評分 `{score_str}` · 現價 `{price_str}` ({chg_str}){tm_str}"
            )

    if pages_url:
        lines.append("")
        lines.append(f"🔗 **開啟互動戰情室（含 10,000 次時光機扇形圖與部位試算）**：{pages_url}")

    return "\n".join(lines)


def _persist_shared_radar_ai_notes(
    codes: Sequence[str],
    *,
    radar_wl_ai_notes: Dict[str, Dict[str, Any]],
    dt_results: Dict[str, Dict[str, Any]],
    radar_picks_by_code: Dict[str, Dict[str, Any]],
    radar_series_by_code: Dict[str, Dict[str, Any]],
) -> tuple[int, List[str]]:
    """Reuse verified Radar Groq AI notes for overlapping stocks (0 Groq calls).

    Enforces DayTrader BLOCK guardrail (caps score <= 45, advice = 賣出) and
    returns ``(reused_count, remaining_codes_needing_groq)``.
    """
    if not codes or not radar_wl_ai_notes:
        return 0, list(codes)

    from src.storage import AnalysisHistory, get_db

    reused = 0
    remaining: List[str] = []
    to_save: List[tuple[str, Dict[str, Any]]] = []

    for sc in codes:
        note = radar_wl_ai_notes.get(sc)
        if not isinstance(note, dict) or not str(note.get("summary") or "").strip():
            remaining.append(sc)
            continue
        to_save.append((sc, note))

    if to_save:
        db = get_db()
        with db.session_scope() as session:
            for sc, note in to_save:
                dt = dt_results.get(sc) or {}
                risk = dt.get("risk_gate") or {}
                plan = dt.get("exit_plan") or {}
                rp = radar_picks_by_code.get(sc) or {}
                rs = radar_series_by_code.get(sc) or {}
                name = str(rp.get("name") or rs.get("name") or sc)
                score = int(round(float(note.get("score") or 55.0)))
                act_raw = str(note.get("action") or "觀望")
                advice = "買進" if ("買" in act_raw or "低接" in act_raw) else ("賣出" if ("賣" in act_raw or "避開" in act_raw or "減碼" in act_raw) else "觀望")
                summary = str(note.get("summary") or "").strip()
                if risk.get("verdict") == "BLOCK":
                    score = min(score, 45)
                    advice = "賣出"
                    blocks = "; ".join((risk.get("block_reasons") or [])[:1])
                    if blocks and "風控攔截" not in summary:
                        summary = f"{summary}｜DayTrader風控攔截：{blocks}"
                model_used = str(note.get("model_used") or "radar-shared:groq")
                raw_obj = {
                    "code": sc,
                    "name": name,
                    "sentiment_score": score,
                    "operation_advice": advice,
                    "trend_prediction": "偏多格局" if advice == "買進" else ("轉弱警戒" if advice == "賣出" else "區間整理"),
                    "confidence_level": "高",
                    "analysis_summary": summary,
                    "model_used": model_used,
                    "dashboard": {
                        "core_conclusion": {"one_sentence": summary},
                        "battle_plan": {
                            "sniper_points": {
                                "ideal_buy": plan.get("entry"),
                                "stop_loss": plan.get("stop"),
                                "take_profit": plan.get("target"),
                            }
                        },
                    },
                }
                session.add(
                    AnalysisHistory(
                        query_id=f"radar_shared_{uuid.uuid4().hex[:10]}",
                        code=sc,
                        name=name,
                        report_type="simple",
                        sentiment_score=score,
                        operation_advice=advice,
                        trend_prediction=raw_obj["trend_prediction"],
                        analysis_summary=summary,
                        raw_result=json.dumps(raw_obj, ensure_ascii=False),
                        ideal_buy=plan.get("entry"),
                        stop_loss=plan.get("stop"),
                        take_profit=plan.get("target"),
                        created_at=datetime.now(),
                    )
                )
                reused += 1

    if reused:
        logger.info(
            "[CloudCockpit] Reused %d Radar AI notes (0 duplicate Groq calls); %d remaining targets",
            reused,
            len(remaining),
        )
    return reused, remaining


def _run_compact_groq_aux_batch(
    codes: Sequence[str],
    *,
    dt_results: Dict[str, Dict[str, Any]],
    radar_picks_by_code: Dict[str, Dict[str, Any]],
    radar_series_by_code: Dict[str, Dict[str, Any]],
    groq_api_keys: Sequence[str],
    batch_size: int = 5,
    max_stocks: int = 50,
) -> int:
    """Run TPM/OTPM-safe batched Groq AI auxiliary commentary grounded in DayTrader facts.

    Uses tiny prompts (~450 tokens) and max_tokens=700 (safely below Groq free-tier
    qwen3.8-27b 1,000 OTPM and gpt-oss 8,000 TPM caps) while rotating across models.
    `groq_api_keys` is an ordered key pool (key 1 first, key 2 backup). When a
    request fails with 401/403/429, the batch switches to the next key and
    retries the same model once; if every key fails the batch yields 0 records
    and the caller falls through to the Gemini-capable pipeline fallback.
    Logs carry only key labels ("key 1" / "key 2"), never key values.
    """
    import time
    import urllib.error
    import urllib.request
    from src.storage import AnalysisHistory, get_db

    keys = list(dict.fromkeys(k for k in (str(k or "").strip() for k in (groq_api_keys or [])) if k))
    if not keys or not codes:
        return 0
    # Key state persists across batches: once a key fails with 401/403/429 it
    # is not retried for the rest of this run.
    key_index = 0

    models = [
        "qwen/qwen3.8-27b",
        "openai/gpt-oss-120b",
        "openai/gpt-oss-20b",
    ]
    selected = list(codes)[:max_stocks]
    batches = [selected[i : i + batch_size] for i in range(0, len(selected), batch_size)]

    saved_records: List[Dict[str, Any]] = []
    for b_idx, batch in enumerate(batches):
        if b_idx > 0:
            time.sleep(1.8)

        stock_lines: List[str] = []
        for sc in batch:
            dt = dt_results.get(sc) or {}
            daily = dt.get("daily") or {}
            entry = dt.get("entry") or {}
            plan = dt.get("exit_plan") or {}
            tm = dt.get("timemachine") or {}
            risk = dt.get("risk_gate") or {}
            rp = radar_picks_by_code.get(sc) or {}
            rs = radar_series_by_code.get(sc) or {}
            name = str(rp.get("name") or rs.get("name") or sc)
            pt = f"{tm['p_target'] * 100:.0f}%" if isinstance(tm.get("p_target"), (int, float)) else "--"
            ps = f"{tm['p_stop'] * 100:.0f}%" if isinstance(tm.get("p_stop"), (int, float)) else "--"
            avgr = f"{tm['avg_R']:+.2f}R" if isinstance(tm.get("avg_R"), (int, float)) else "--"
            setups = ",".join(entry.get("all_setup_labels") or []) or "無"
            blocks = ";".join((risk.get("block_reasons") or [])[:1])
            stock_lines.append(
                f"{sc} {name}|價:{daily.get('close')}|5日:{daily.get('ret_5d_pct')}%|MA5乖離:{daily.get('bias_ma5')}%|"
                f"RSI:{daily.get('rsi14')}|型態:{setups}|風控:{risk.get('verdict')}{('('+blocks+')') if blocks else ''}|"
                f"時光機:達{pt}/損{ps}/{avgr}|營收YoY:{rp.get('rev_yoy_pct')}%"
            )

        prompt = (
            "你是台股交易輔助分析師，請根據以下 DayTrader 主引擎實測數據，對每檔股票給出精簡 3 點結構化繁體中文點評（結論｜操作重點｜風險提醒，共 55~90 字）。\n"
            "嚴格規則：若風控為 BLOCK，score 必須 <=45 且 advice 必為 賣出；僅輸出純 JSON 陣列，不要任何多餘文字或 markdown：\n"
            '[{"code":"2330.TW","score":72,"advice":"買進|觀望|賣出","summary":"結論：...｜操作：...｜風險：..."}]\n\n'
            + "\n".join(stock_lines)
        )

        # Try up to 3 models round-robin starting at b_idx % len(models).
        # On 401/403/429 the current key is exhausted: switch to the next key
        # in the pool and retry the same model once (labels only in logs).
        raw_content = ""
        used_model = ""
        for offset in range(len(models)):
            m = models[(b_idx + offset) % len(models)]
            body_dict: Dict[str, Any] = {
                "model": m,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.2,
                "max_tokens": 900,
            }
            if m.startswith("qwen/"):
                body_dict["reasoning_effort"] = "none"
            elif m.startswith("openai/gpt-oss"):
                body_dict["reasoning_effort"] = "low"
            body = json.dumps(body_dict).encode("utf-8")
            for _attempt in range(len(keys)):
                req = urllib.request.Request(
                    "https://api.groq.com/openai/v1/chat/completions",
                    data=body,
                    headers={
                        "Authorization": f"Bearer {keys[key_index]}",
                        "Content-Type": "application/json",
                        "User-Agent": "Mozilla/5.0 (compatible; DSA-Cloud-Cockpit/2.0)",
                    },
                )
                try:
                    with urllib.request.urlopen(req, timeout=20.0) as resp:
                        resp_json = json.loads(resp.read().decode("utf-8", "replace"))
                    msg = ((resp_json.get("choices") or [{}])[0]).get("message") or {}
                    txt = str(msg.get("content") or "").strip()
                    if txt:
                        raw_content = txt
                        used_model = f"groq/{m}"
                    break
                except urllib.error.HTTPError as exc:
                    code_http = exc.code
                    try:
                        exc.close()
                    except Exception:
                        pass
                    logger.warning(
                        "[CloudCockpit] Compact Groq batch %d/%d model %s HTTP %d (key %d)",
                        b_idx + 1, len(batches), m, code_http, key_index + 1,
                    )
                    if code_http in _GROQ_KEY_FAILOVER_STATUSES and key_index + 1 < len(keys):
                        key_index += 1
                        logger.warning(
                            "[CloudCockpit] Groq key %d failed (HTTP %d); switching to key %d and retrying once",
                            key_index, code_http, key_index + 1,
                        )
                        continue
                    if code_http == 429:
                        time.sleep(2.0)
                    break
                except Exception as exc:
                    logger.warning("[CloudCockpit] Compact Groq batch %d/%d model %s error: %s", b_idx + 1, len(batches), m, exc)
                    break
            if raw_content:
                break

        if not raw_content:
            continue

        # Extract JSON array from response
        start_i = raw_content.find("[")
        end_i = raw_content.rfind("]")
        if start_i < 0 or end_i <= start_i:
            continue
        try:
            parsed = json.loads(raw_content[start_i : end_i + 1])
        except Exception:
            continue
        if not isinstance(parsed, list):
            continue

        for row in parsed:
            if not isinstance(row, dict):
                continue
            sc = _normalize_tw_code_simple(str(row.get("code") or ""))
            if not sc or sc not in batch:
                continue
            try:
                sc_val = int(round(max(10.0, min(95.0, float(row.get("score") or 55)))))
            except (TypeError, ValueError):
                sc_val = 55
            adv = str(row.get("advice") or "觀望").strip()
            if adv not in ("買進", "觀望", "賣出"):
                adv = "買進" if sc_val >= 68 else ("觀望" if sc_val >= 50 else "賣出")
            summary = str(row.get("summary") or "").strip()[:120]
            if not summary:
                continue
            saved_records.append({
                "code": sc,
                "score": sc_val,
                "advice": adv,
                "summary": summary,
                "model_used": used_model,
            })

    if not saved_records:
        logger.warning("[CloudCockpit] Compact Groq AI batch produced 0 records; quant fallback will cover remaining stocks")
        return 0

    db = get_db()
    persisted = 0
    with db.session_scope() as session:
        for rec in saved_records:
            sc = rec["code"]
            dt = dt_results.get(sc) or {}
            plan = dt.get("exit_plan") or {}
            rp = radar_picks_by_code.get(sc) or {}
            rs = radar_series_by_code.get(sc) or {}
            name = str(rp.get("name") or rs.get("name") or sc)
            trend = "偏多格局" if rec["advice"] == "買進" else ("區間整理" if rec["advice"] == "觀望" else "轉弱警戒")
            ideal_buy = plan.get("entry")
            stop_loss = plan.get("stop")
            take_profit = plan.get("target")
            raw_obj = {
                "code": sc,
                "name": name,
                "sentiment_score": rec["score"],
                "operation_advice": rec["advice"],
                "trend_prediction": trend,
                "confidence_level": "高",
                "analysis_summary": rec["summary"],
                "model_used": rec["model_used"],
                "dashboard": {
                    "core_conclusion": {"one_sentence": rec["summary"]},
                    "battle_plan": {
                        "sniper_points": {
                            "ideal_buy": ideal_buy,
                            "stop_loss": stop_loss,
                            "take_profit": take_profit,
                        }
                    },
                },
            }
            session.add(
                AnalysisHistory(
                    query_id=f"cloud_ai_{uuid.uuid4().hex[:10]}",
                    code=sc,
                    name=name,
                    report_type="simple",
                    sentiment_score=rec["score"],
                    operation_advice=rec["advice"],
                    trend_prediction=trend,
                    analysis_summary=rec["summary"],
                    raw_result=json.dumps(raw_obj, ensure_ascii=False),
                    ideal_buy=ideal_buy,
                    stop_loss=stop_loss,
                    take_profit=take_profit,
                    created_at=datetime.now(),
                )
            )
            persisted += 1

    logger.info("[CloudCockpit] Compact Groq AI auxiliary persisted %d/%d stocks cleanly", persisted, len(selected))
    return persisted


def _send_cloud_notification(bundle: Dict[str, Any], *, force_notify: bool = False) -> bool:
    if not force_notify and not is_within_taipei_notify_window():
        logger.info("[CloudCockpit] Skipping notification outside Taipei 08:00-21:00 window")
        return False
    try:
        from src.notification import NotificationService

        notifier = NotificationService()
        if not notifier.is_available():
            logger.info("[CloudCockpit] No notification channels configured; skipping push")
            return False
        content = format_cloud_notification_markdown(bundle)
        ok = bool(notifier.send(content))
        logger.info("[CloudCockpit] Notification dispatched (success=%s)", ok)
        return ok
    except Exception as exc:
        logger.warning("[CloudCockpit] Notification failed safely: %s", exc)
        return False


def _publish_pages_llms_txt(output_dir: Path) -> None:
    """Copy repo-root llms.txt / llms-full.txt into the Pages output dir.

    Best effort: a missing source file must not fail the cockpit run.
    """
    for name in ("llms.txt", "llms-full.txt"):
        src = REPO_ROOT / name
        dst = Path(output_dir) / name
        try:
            dst.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
            logger.info("[CloudCockpit] Published %s to %s", name, dst)
        except Exception as exc:
            logger.warning("[CloudCockpit] Could not publish %s: %s", name, exc)


def run_cloud_cockpit(args: argparse.Namespace) -> Dict[str, Any]:
    """Execute the full cloud cockpit workflow end-to-end."""
    now_tpe = datetime.now(_TAIPEI_TZ)
    run_label = resolve_run_label(args.run_label, now_tpe=now_tpe)
    radar_url = str(args.radar_url or os.getenv("RADAR_PAGES_URL") or DEFAULT_RADAR_PAGES_URL).strip()
    pages_url = str(args.pages_url or os.getenv("DSA_PAGES_URL") or "").strip()

    llm_meta = configure_cloud_llm_env(use_ai=not args.no_ai, max_workers=args.max_workers)
    logger.info(
        "[CloudCockpit] Starting run (label=%s, ai_enabled=%s, detail=%s)",
        run_label,
        llm_meta["ai_enabled"],
        llm_meta["ai_engine_detail"],
    )

    from src.config import Config, get_config
    from src.services.radar_compare_service import (
        build_dual_engine_comparison,
        sync_latest_local_radar,
        sync_remote_radar_snapshot,
    )
    from src.services.watchlist_board_service import build_watchlist_board

    # Reset singleton so cloud env overrides take immediate effect.
    Config.reset_instance()
    cfg = get_config()

    # 1. Sync Radar Top 100 from GitHub Pages (with graceful local/DB fallback).
    radar_snapshot_meta: Optional[Dict[str, Any]] = None
    radar_picks_by_code: Dict[str, Dict[str, Any]] = {}
    radar_picks_list: List[Dict[str, Any]] = []
    radar_sync_failed: bool = False
    try:
        radar_snapshot_meta = sync_remote_radar_snapshot(radar_url, timeout=25.0)
        logger.info(
            "[CloudCockpit] Synced remote Radar snapshot (date=%s, picks=%d, url=%s)",
            radar_snapshot_meta.get("trade_date"),
            radar_snapshot_meta.get("pick_count", 0),
            radar_url,
        )
    except Exception as remote_exc:
        radar_sync_failed = True
        logger.warning("[CloudCockpit] Remote Radar sync failed (%s); attempting local fallback", remote_exc)
        try:
            radar_snapshot_meta = sync_latest_local_radar()
            logger.info("[CloudCockpit] Synced local Radar snapshot fallback")
        except Exception as local_exc:
            logger.warning("[CloudCockpit] Local Radar fallback unavailable: %s", local_exc)

    # Read synced Radar snapshot payload to pull Radar watchlist groups (自選股1..5) and STOCK_SERIES telemetry.
    radar_watchlist_groups: List[str] = []
    radar_watchlist_entries: List[Dict[str, Any]] = []
    radar_groups_by_code: Dict[str, List[str]] = {}
    radar_series_by_code: Dict[str, Dict[str, Any]] = {}
    radar_wl_chips_by_code: Dict[str, Dict[str, Any]] = {}
    radar_wl_ai_notes: Dict[str, Dict[str, Any]] = {}
    radar_anti_trap_by_code: Dict[str, Dict[str, Any]] = {}
    radar_anti_trap_status: str = "unknown"  # STK-04 matrix row 1: missing snapshot != ok
    radar_anti_trap_source_status: Dict[str, Any] = {}
    try:
        from src.services.radar_compare_service import extract_shared_watchlist
        from src.storage import RadarCompareSnapshot, get_db

        db = get_db()
        with db.session_scope() as session:
            # STK-02 DSA-12: unify snapshot ordering with build_dual_engine_comparison (trade_date DESC, created_at DESC)
            snap_row = (
                session.query(RadarCompareSnapshot)
                .order_by(
                    RadarCompareSnapshot.trade_date.desc(),
                    RadarCompareSnapshot.created_at.desc(),
                    RadarCompareSnapshot.id.desc(),
                )
                .first()
            )
            if snap_row is not None and snap_row.payload_json:
                snap_payload = json.loads(snap_row.payload_json)
                if isinstance(snap_payload.get("anti_trap_source_status"), dict):
                    radar_anti_trap_source_status = dict(snap_payload["anti_trap_source_status"])
                radar_anti_trap_status = _normalize_at_status(
                    snap_payload.get("anti_trap_status"), radar_anti_trap_source_status
                )
                radar_watchlist_groups = [
                    str(g).strip() for g in (snap_payload.get("watchlist_groups") or []) if str(g).strip()
                ]
                # Canonical shared watchlist (radar bridge export or HTML bridge).
                radar_watchlist_entries = extract_shared_watchlist(snap_payload)
                radar_series_by_code = dict(snap_payload.get("radar_series_by_code") or {})
                for raw_k, raw_v in (snap_payload.get("watchlist_chips_60d") or {}).items():
                    norm_k = _normalize_tw_code_simple(raw_k)
                    if norm_k and isinstance(raw_v, dict):
                        radar_wl_chips_by_code[norm_k] = raw_v
                for raw_k, raw_v in (snap_payload.get("watchlist_ai_notes") or {}).items():
                    norm_k = _normalize_tw_code_simple(raw_k)
                    if norm_k and isinstance(raw_v, dict):
                        radar_wl_ai_notes[norm_k] = raw_v
                for raw_k, raw_v in (snap_payload.get("anti_trap_by_code") or {}).items():
                    norm_k = _normalize_tw_code_simple(raw_k)
                    if norm_k and isinstance(raw_v, dict):
                        radar_anti_trap_by_code[norm_k] = raw_v
                # STK-02 X-01: fallback to STOCK_SERIES embedded anti_trap for watchlist-only stocks
                for raw_k, s_v in radar_series_by_code.items():
                    norm_k = _normalize_tw_code_simple(raw_k)
                    if norm_k and norm_k not in radar_anti_trap_by_code and isinstance(s_v, dict) and isinstance(s_v.get("anti_trap"), dict):
                        radar_anti_trap_by_code[norm_k] = dict(s_v["anti_trap"])
                for entry in radar_watchlist_entries:
                    radar_groups_by_code[entry["stock_code"]] = list(entry.get("groups") or [])
    except Exception as snap_exc:
        logger.warning("[CloudCockpit] Could not read Radar watchlist groups from snapshot: %s", snap_exc)

    # Load synced Radar picks for target selection.
    pre_cmp = build_dual_engine_comparison(watchlist_codes=(), radar_weight=0.5)
    for item in pre_cmp.get("all_items") or []:
        if item.get("in_radar") and item.get("stock_code"):
            pick_summary = {
                "stock_code": item["stock_code"],
                "code": item.get("base_code"),
                "name": item.get("stock_name"),
                "score": item.get("radar_score"),
                "close": item.get("price"),
                "rev_yoy_pct": item.get("radar_rev_yoy"),
                "foreign_5d_lots": item.get("radar_foreign_5d"),
                "trust_5d_lots": item.get("radar_trust_5d"),
                "reasons": item.get("radar_reasons") or [],
                "is_disposal": bool(item.get("is_disposal")),
                "is_notice": bool(item.get("is_notice")),
                "notice_count_5d": _safe_int(item.get("notice_count_5d")),
                "notice_count_10d": _safe_int(item.get("notice_count_10d")),
                "anti_trap": item.get("anti_trap") if isinstance(item.get("anti_trap"), dict) else None,
            }
            radar_picks_list.append(pick_summary)
            radar_picks_by_code[item["stock_code"]] = pick_summary

    # 2. Build deduplicated target universe = Radar Watchlist Groups (自選股1..5) + STOCK_LIST + Radar Top N.
    env_watchlist_codes = resolve_watchlist_codes()
    merged_watchlist: List[str] = []
    seen_wl: set[str] = set()
    for entry in radar_watchlist_entries:
        sc = _normalize_tw_code_simple(str(entry.get("stock_code") or entry.get("code") or ""))
        if sc and sc not in seen_wl:
            seen_wl.add(sc)
            merged_watchlist.append(sc)
    for sc in env_watchlist_codes:
        if sc and sc not in seen_wl:
            seen_wl.add(sc)
            merged_watchlist.append(sc)
    watchlist_codes = merged_watchlist

    target_codes = select_cloud_analysis_targets(
        watchlist_codes,
        radar_picks_list,
        radar_top_n=args.radar_top_n,
    )
    logger.info(
        "[CloudCockpit] Universe prepared (radar_wl=%d, groups=%d, total_watchlist=%d, radar_picks=%d, total_targets=%d)",
        len(radar_watchlist_entries),
        len(radar_watchlist_groups),
        len(watchlist_codes),
        len(radar_picks_list),
        len(target_codes),
    )

    # 3. Run Day-Trader-Skill PRIMARY engine FIRST across full universe (5 threads, 10,000 Monte Carlo replays + 5m ORB).
    from src.services.day_trader_engine import run_day_trader_batch

    dt_pre_context: Dict[str, Dict[str, Any]] = {}
    for sc in target_codes:
        rp = radar_picks_by_code.get(sc) or {}
        at_ctx = rp.get("anti_trap") if isinstance(rp.get("anti_trap"), dict) else radar_anti_trap_by_code.get(sc)
        dt_pre_context[sc] = {
            "is_disposal": bool(rp.get("is_disposal")) or bool((at_ctx or {}).get("is_disposal")),
            "is_notice": bool(rp.get("is_notice")),
            "notice_count_5d": max(_safe_int(rp.get("notice_count_5d")), _safe_int((at_ctx or {}).get("notice_count_5d"))),
            "notice_count_10d": max(
                _safe_int(rp.get("notice_count_10d")),
                _safe_int((at_ctx or {}).get("notice_count_10d")),
                _safe_int(rp.get("notice_count_5d")),
                _safe_int((at_ctx or {}).get("notice_count_5d")),
            ),
            "anti_trap": at_ctx,
            "anti_trap_status": radar_anti_trap_status,
            "radar_score": rp.get("score"),
        }
    dt_results = run_day_trader_batch(
        target_codes,
        context_by_code=dt_pre_context,
        max_workers=args.max_workers,
        replays=10000,
        fetch_intraday=True,
    )

    # 3b. Run TPM/OTPM-safe Compact Batched Groq AI auxiliary commentary grounded in DayTrader results.
    analyzed_count = 0
    pending_codes = (
        list(target_codes)
        if args.force_reanalyze
        else _filter_stale_targets(
            target_codes,
            freshness_hours=args.freshness_hours,
            require_ai=bool(llm_meta["ai_enabled"]),
        )
    )
    logger.info("[CloudCockpit] Pending DSA AI auxiliary targets: %d / %d", len(pending_codes), len(target_codes))

    if llm_meta["ai_enabled"] and pending_codes:
        reused_ai, pending_codes = _persist_shared_radar_ai_notes(
            pending_codes,
            radar_wl_ai_notes=radar_wl_ai_notes,
            dt_results=dt_results,
            radar_picks_by_code=radar_picks_by_code,
            radar_series_by_code=radar_series_by_code,
        )
        analyzed_count += reused_ai

    if llm_meta["ai_enabled"] and pending_codes:
        groq_keys = _resolve_groq_keys(os.environ)
        if groq_keys:
            batch_analyzed = _run_compact_groq_aux_batch(
                pending_codes,
                dt_results=dt_results,
                radar_picks_by_code=radar_picks_by_code,
                radar_series_by_code=radar_series_by_code,
                groq_api_keys=groq_keys,
                batch_size=5,
                max_stocks=60,
            )
            analyzed_count += batch_analyzed
        if not groq_keys or (analyzed_count == 0 and pending_codes):
            # No Groq key, or every Groq key exhausted (401/403/429 on each):
            # fall through to the existing Gemini-capable pipeline fallback.
            from src.core.pipeline import StockAnalysisPipeline

            pipeline = StockAnalysisPipeline(config=cfg, max_workers=min(2, args.max_workers))
            try:
                results = pipeline.run(
                    stock_codes=pending_codes[:25],
                    dry_run=False,
                    send_notification=False,
                    merge_notification=False,
                )
                analyzed_count = len(results or [])
            except Exception as pipe_exc:
                logger.error("[CloudCockpit] DSA AI auxiliary pipeline encountered error: %s", pipe_exc)

    # Fill any remaining targets with trend-aware deterministic quant fallback so DSA aux layer is always populated.
    if target_codes:
        fallback_saved = _persist_quant_fallback_records(
            target_codes,
            radar_picks_by_code,
            radar_series_by_code=radar_series_by_code,
        )
        analyzed_count += fallback_saved

    # 4. Aggregate Watchlist Cockpit + Dual-Engine Comparison & promote DayTrader to PRIMARY.
    watchlist_board = build_watchlist_board(watchlist_codes, force_refresh=True)
    # Enrich watchlist items with Radar watchlist groups (自選股1..5) and STOCK_SERIES telemetry when missing.
    watchlist_board["watchlist_groups"] = radar_watchlist_groups
    for item in watchlist_board.get("items") or []:
        sc = str(item.get("stock_code") or "").upper()
        item["radar_groups"] = list(radar_groups_by_code.get(sc) or [])
        r_ser = radar_series_by_code.get(sc) or {}
        if r_ser:
            if item.get("price") is None and r_ser.get("close") is not None:
                item["price"] = r_ser.get("close")
            if item.get("change_pct") is None and r_ser.get("pct_change") is not None:
                item["change_pct"] = r_ser.get("pct_change")
            if item.get("bias_ma5") is None and r_ser.get("bias_ma5") is not None:
                item["bias_ma5"] = r_ser.get("bias_ma5")
            if not item.get("sparkline") and r_ser.get("sparkline"):
                item["sparkline"] = list(r_ser["sparkline"])
            if item.get("pe_ratio") is None and r_ser.get("pe_ratio") is not None:
                item["pe_ratio"] = r_ser.get("pe_ratio")
            if item.get("dividend_yield") is None and r_ser.get("dividend_yield") is not None:
                item["dividend_yield"] = r_ser.get("dividend_yield")
            if r_ser.get("name") and (not item.get("stock_name") or item.get("stock_name") == item.get("base_code")):
                item["stock_name"] = r_ser["name"]
            if not item.get("chips_daily_60d") and r_ser.get("chips_daily_60d"):
                item["chips_daily_60d"] = list(r_ser["chips_daily_60d"])
            if not item.get("chips_windows") and r_ser.get("chips_windows"):
                item["chips_windows"] = dict(r_ser["chips_windows"])
            if not item.get("chips_days") and r_ser.get("chips_days"):
                item["chips_days"] = _safe_int(r_ser["chips_days"])
            if not item.get("chips_latest_date") and r_ser.get("chips_latest_date"):
                item["chips_latest_date"] = str(r_ser["chips_latest_date"])
            if not item.get("intraday_5m") and r_ser.get("intraday_5m"):
                item["intraday_5m"] = list(r_ser["intraday_5m"])
            if item.get("prev_close") is None and r_ser.get("prev_close") is not None:
                item["prev_close"] = r_ser["prev_close"]
            w5_ser = (r_ser.get("chips_windows") or {}).get("5")
            if isinstance(w5_ser, list) and len(w5_ser) >= 5:
                if item.get("radar_foreign_5d") is None:
                    item["radar_foreign_5d"] = w5_ser[0]
                if item.get("radar_trust_5d") is None:
                    item["radar_trust_5d"] = w5_ser[1]
                if item.get("radar_dealer_5d") is None:
                    item["radar_dealer_5d"] = w5_ser[3]
                if item.get("radar_total_5d") is None:
                    item["radar_total_5d"] = w5_ser[4]
        wl_ch = radar_wl_chips_by_code.get(sc) or {}
        if wl_ch:
            if not item.get("chips_daily_60d") and wl_ch.get("chips_daily_60d"):
                item["chips_daily_60d"] = list(wl_ch["chips_daily_60d"])
            if not item.get("chips_windows") and wl_ch.get("chips_windows"):
                item["chips_windows"] = dict(wl_ch["chips_windows"])
            if not item.get("chips_days") and wl_ch.get("chips_days"):
                item["chips_days"] = _safe_int(wl_ch["chips_days"])
            if not item.get("chips_latest_date") and wl_ch.get("latest_date"):
                item["chips_latest_date"] = str(wl_ch["latest_date"])
            if item.get("chips_1d") is None and wl_ch.get("latest_date"):
                item["chips_1d"] = {
                    "foreign": wl_ch.get("foreign_1d_lots"),
                    "trust": wl_ch.get("trust_1d_lots"),
                    "dealer": wl_ch.get("dealer_1d_lots"),
                    "total": wl_ch.get("total_1d_lots"),
                }
            if item.get("radar_foreign_5d") is None and wl_ch.get("foreign_5d_lots") is not None:
                item["radar_foreign_5d"] = wl_ch.get("foreign_5d_lots")
            if item.get("radar_trust_5d") is None and wl_ch.get("trust_5d_lots") is not None:
                item["radar_trust_5d"] = wl_ch.get("trust_5d_lots")
            if item.get("radar_dealer_5d") is None and wl_ch.get("dealer_5d_lots") is not None:
                item["radar_dealer_5d"] = wl_ch.get("dealer_5d_lots")
            if item.get("radar_total_5d") is None and wl_ch.get("total_5d_lots") is not None:
                item["radar_total_5d"] = wl_ch.get("total_5d_lots")
        at_wl = radar_anti_trap_by_code.get(sc)
        if isinstance(at_wl, dict) and item.get("anti_trap") is None:
            item["anti_trap"] = at_wl
            if "risk_tags" in at_wl and isinstance(at_wl.get("risk_tags"), list):
                item["anti_trap_flags"] = list(at_wl["risk_tags"])
            else:
                item["anti_trap_flags"] = list(at_wl.get("flags") or [])
            item["anti_trap_severity"] = str(at_wl.get("severity") or "none")
            item["anti_trap_summary"] = str(at_wl.get("summary") or "")
            item["anti_trap_reasons"] = list(at_wl.get("reasons") or [])
            item["anti_trap_badges"] = list(at_wl.get("badges") or [])
            if isinstance(at_wl.get("anti_pump_dump"), dict):
                item["anti_pump_dump"] = dict(at_wl["anti_pump_dump"])
            if item.get("notice_count_5d") is None:
                item["notice_count_5d"] = _safe_int(at_wl.get("notice_count_5d"))
            if item.get("notice_count_10d") is None:
                item["notice_count_10d"] = _safe_int(at_wl.get("notice_count_10d")) or _safe_int(at_wl.get("notice_count_5d"))
            if at_wl.get("is_disposal"):
                item["is_disposal"] = True

    comparison = build_dual_engine_comparison(
        watchlist_codes=watchlist_codes,
        radar_weight=0.5,
        force_refresh_quotes=True,
    )

    # Cover any additional comparison items not yet in dt_results
    extra_ctx: Dict[str, Dict[str, Any]] = {}
    extra_codes: List[str] = []
    for it in (comparison.get("all_items") or []):
        sc_e = str(it.get("stock_code") or "").upper()
        if sc_e and sc_e not in dt_results:
            extra_codes.append(sc_e)
            at_e = it.get("anti_trap") if isinstance(it.get("anti_trap"), dict) else radar_anti_trap_by_code.get(sc_e)
            extra_ctx[sc_e] = {
                "is_disposal": bool(it.get("is_disposal")),
                "is_notice": bool(it.get("is_notice")),
                "notice_count_5d": _safe_int(it.get("notice_count_5d")),
                "notice_count_10d": _safe_int(it.get("notice_count_10d")) or _safe_int(it.get("notice_count_5d")),
                "anti_trap": at_e,
                "anti_trap_status": radar_anti_trap_status,
                "radar_score": it.get("radar_score"),
            }
    if extra_codes:
        extra_dt = run_day_trader_batch(
            extra_codes[:40],
            context_by_code=extra_ctx,
            max_workers=args.max_workers,
            replays=5000,
            fetch_intraday=False,
        )
        dt_results.update(extra_dt)

    apply_daytrader_primary_layer(
        watchlist_board=watchlist_board,
        comparison=comparison,
        dt_results=dt_results,
    )

    # 4a. Backfill 60-day institutional + dealer daily chips and 5m intraday
    # curves for any pool item missing them from Radar bridge/STOCK_SERIES.
    try:
        from src.services.tw_chips_60d_service import (
            backfill_chips_60d_for_items,
            backfill_intraday_5m_for_items,
        )

        _pool_for_backfill = list(comparison.get("all_items") or []) + list(watchlist_board.get("items") or [])
        backfill_chips_60d_for_items(
            _pool_for_backfill,
            cache_path=REPO_ROOT / "data" / "chips_60d_cache.json",
            max_workers=4,
            timeout=10.0,
        )
        backfill_intraday_5m_for_items(
            _pool_for_backfill,
            max_workers=6,
            timeout=10.0,
        )
    except Exception as chips_exc:
        logger.warning("[CloudCockpit] 60d chips / 5m intraday backfill failed: %s", chips_exc)

    # 4b. 60-min 三刀流 (20/60/240 MA formation) per stock. Fail-open: a
    # symbol that cannot fetch 60m bars gets formation "insufficient".
    san_dao_liu_by_code: Dict[str, Dict[str, Any]] = {}
    try:
        from src.services.sixty_min_trend_service import evaluate_sixty_min_trends

        san_codes = sorted(
            {
                str(it.get("stock_code") or "").upper()
                for it in list(comparison.get("all_items") or []) + list(watchlist_board.get("items") or [])
                if it.get("stock_code")
            }
        )
        san_dao_liu_by_code = evaluate_sixty_min_trends(
            san_codes, max_workers=args.max_workers, timeout=15.0
        )
        _san_fields = (
            "bars", "price", "ma20", "ma60", "ma240", "formation", "formation_label",
            "above_ma60", "above_ma240", "reclaimed_ma240", "broke_below_ma60", "last_bar_date",
            "fetch_error",
        )
        for _item in list(comparison.get("all_items") or []) + list(watchlist_board.get("items") or []):
            _trend = san_dao_liu_by_code.get(str(_item.get("stock_code") or "").upper())
            if _trend:
                _item["san_dao_liu"] = {k: _trend.get(k) for k in _san_fields}
    except Exception as san_exc:
        logger.warning("[CloudCockpit] 60m SanDaoLiu evaluation failed: %s", san_exc)

    # 4c. Low zone: TAIFEX PCR (5-day avg + single day) + VIX panic /
    # capitulation status. Thresholds are provisional TAIFEX calibrations
    # (see src/services/low_zone_service.py) — never CBOE values.
    trade_date_str = (comparison.get("active_snapshot") or {}).get("trade_date") or now_tpe.strftime("%Y-%m-%d")
    low_zone: Dict[str, Any] = {}
    try:
        from data_provider.taifex_pcr_fetcher import fetch_taifex_pcr_history
        from src.services.cross_asset_context_service import get_default_cross_asset_context_service
        from src.services.low_zone_service import evaluate_low_zone

        pcr_rows = fetch_taifex_pcr_history(timeout=15.0)
        vix_value: Optional[float] = None
        try:
            cross_ctx = get_default_cross_asset_context_service().get_context("tw", trade_date_str)
            vix_entry = ((cross_ctx or {}).get("volatility") or {}).get("VIX") or {}
            vix_value = vix_entry.get("value")
            if vix_value is not None:
                vix_value = float(vix_value)
        except Exception as ctx_exc:
            logger.warning("[CloudCockpit] Cross-asset VIX context failed: %s", ctx_exc)
        low_zone = evaluate_low_zone(pcr_rows, vix_value)
    except Exception as lz_exc:
        logger.warning("[CloudCockpit] Low-zone evaluation failed: %s", lz_exc)
        from src.services.low_zone_service import evaluate_low_zone as _eval_lz

        low_zone = _eval_lz([], None)

    # 4d. Local-only holdings sharing (opt-in). The cloud workflow never
    # sets DSA_ENABLE_LOCAL_HOLDINGS, so cloud runs never read
    # holdings.yaml and never write holdings into the output HTML/JSON.
    holdings_lots: List[Dict[str, Any]] = []
    try:
        from src.services.radar_compare_service import is_local_holdings_enabled, load_shared_holdings

        if is_local_holdings_enabled():
            holdings_data = load_shared_holdings()
            holdings_lots = list(holdings_data.get("lots") or [])
            logger.info("[CloudCockpit] Local holdings loaded: %d lots", len(holdings_lots))
    except Exception as holdings_exc:
        logger.warning("[CloudCockpit] Local holdings load failed: %s", holdings_exc)

    # 4e. One-click buy / sell lists (three-layer buy gate, any-trigger sell).
    buy_list: List[Dict[str, Any]] = []
    sell_list: List[Dict[str, Any]] = []
    try:
        from src.services.buy_sell_list_service import build_buy_list, build_sell_list

        _all_candidates: Dict[str, Dict[str, Any]] = {}
        for _item in list(comparison.get("all_items") or []) + list(watchlist_board.get("items") or []):
            _code = str(_item.get("stock_code") or "").upper()
            if _code and _code not in _all_candidates:
                _all_candidates[_code] = _item
        _candidates = list(_all_candidates.values())
        # STK-04 matrix rows 1-3: stamp the authoritative snapshot status
        # onto every candidate so build_buy_list's only-ok rule applies
        # uniformly (watchlist items may not carry a per-item status).
        for _cand in _candidates:
            _cand["anti_trap_status"] = radar_anti_trap_status
        buy_list = build_buy_list(_candidates, san_dao_liu_by_code=san_dao_liu_by_code, low_zone=low_zone)
        if radar_anti_trap_status != "ok":
            logger.warning(
                "[CloudCockpit] Clearing buy_list: anti_trap_status=%s%s (only ok may pass)",
                radar_anti_trap_status,
                " (anti-trap disabled)" if radar_anti_trap_status == "disabled" else "",
            )
            buy_list = []
        sell_list = build_sell_list(
            _candidates,
            san_dao_liu_by_code=san_dao_liu_by_code,
            low_zone=low_zone,
            holdings_lots=holdings_lots,
        )
    except Exception as bs_exc:
        logger.warning("[CloudCockpit] Buy/sell list build failed: %s", bs_exc)

    # 4f. Ma Xinfa (馬克羊心法): TWSE margin snapshot -> market gate ->
    # per-stock BoBoCao badge flags + MaTuiTui monitor-card payload.
    # Fail-open like the low zone: any failure leaves ma_xinfa = {} and
    # the page renders "資料不足" instead of failing the run.
    ma_xinfa: Dict[str, Any] = {}
    try:
        from data_provider.twse_margin_fetcher import fetch_twse_margin_snapshot
        from src.services.ma_xinfa_service import (
            build_ma_xinfa_payload,
            evaluate_bo_bo_cao,
            evaluate_margin_gate,
        )

        _trade_date = trade_date_str
        try:
            _ref_date = datetime.fromisoformat(_trade_date).date()
        except (TypeError, ValueError):
            _ref_date = None
        _margin = fetch_twse_margin_snapshot(timeout=10.0, reference_date=_ref_date)
        _margin_gate = evaluate_margin_gate(_margin)
        _bbc_count = 0
        for _item in list(comparison.get("all_items") or []) + list(watchlist_board.get("items") or []):
            _flag = evaluate_bo_bo_cao(_item, _margin_gate, _trade_date)
            _item["bo_bo_cao"] = _flag
            if _flag.get("eligible"):
                _bbc_count += 1
        ma_xinfa = build_ma_xinfa_payload(_margin, _margin_gate, _bbc_count, _trade_date)
    except Exception as mx_exc:
        logger.warning("[CloudCockpit] Ma Xinfa evaluation failed: %s", mx_exc)

    from src.services.radar_compare_service import evaluate_radar_snapshot_freshness

    active_snap_trade_date = (comparison.get("active_snapshot") or {}).get("trade_date") or ""
    freshness_meta = evaluate_radar_snapshot_freshness(
        active_snap_trade_date,
        now_tpe=now_tpe,
        run_label=run_label,
        sync_failed=radar_sync_failed,
    )
    if freshness_meta.get("is_stale"):
        logger.warning(
            "[CloudCockpit] Radar snapshot is stale (snapshot=%s, expected=%s, lag=%s, sync_failed=%s)",
            freshness_meta.get("snapshot_trade_date"),
            freshness_meta.get("expected_trade_date"),
            freshness_meta.get("weekday_lag"),
            radar_sync_failed,
        )

    primary_engine_label = f"DayTrader 主引擎 (10,000次回測) ＋ {llm_meta['ai_mode_label']} 輔助"
    run_meta = {
        "generated_at": datetime.now(_TAIPEI_TZ).isoformat(timespec="seconds"),
        "trade_date": (
            active_snap_trade_date
            or now_tpe.strftime("%Y-%m-%d")
        ),
        "run_label": run_label,
        "ai_mode_label": primary_engine_label,
        "ai_engine_detail": llm_meta["ai_engine_detail"],
        "radar_source_url": radar_url,
        "radar_trade_date": active_snap_trade_date or now_tpe.strftime("%Y-%m-%d"),
        "radar_stale": bool(freshness_meta.get("is_stale")),
        "radar_stale_reason": str(freshness_meta.get("reason") or ""),
        "radar_sync_failed": bool(radar_sync_failed),
        "anti_trap_status": radar_anti_trap_status,
        "anti_trap_source_status": radar_anti_trap_source_status,
        "pages_url": pages_url,
        "analyzed_count": len(dt_results) or analyzed_count,
    }

    out_meta = write_cloud_cockpit_pages(
        output_dir=Path(args.output_dir),
        comparison=comparison,
        watchlist=watchlist_board,
        run_meta=run_meta,
        low_zone=low_zone,
        buy_list=buy_list,
        sell_list=sell_list,
        ma_xinfa=ma_xinfa,
    )

    _publish_pages_llms_txt(Path(args.output_dir))

    bundle = build_cloud_cockpit_bundle(
        comparison=comparison,
        watchlist=watchlist_board,
        run_meta=run_meta,
        low_zone=low_zone,
        buy_list=buy_list,
        sell_list=sell_list,
        ma_xinfa=ma_xinfa,
    )

    # 5. Optional summary notification (STK-02 DSA-12: suppress push if remote sync failed and snapshot is stale).
    if args.notify:
        if freshness_meta.get("is_stale") and radar_sync_failed and not args.force_notify:
            logger.warning(
                "[CloudCockpit] Suppressing notification because remote Radar sync failed and snapshot is stale (date=%s)",
                freshness_meta.get("snapshot_trade_date"),
            )
        else:
            _send_cloud_notification(bundle, force_notify=args.force_notify)

    return out_meta


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run Taiwan DSA Watchlist Cockpit & Dual-Engine Top 35 cloud pipeline."
    )
    parser.add_argument(
        "--radar-url",
        default=os.getenv("RADAR_PAGES_URL", DEFAULT_RADAR_PAGES_URL),
        help="tw_stock_radar Public GitHub Pages URL or bridge JSON URL.",
    )
    parser.add_argument(
        "--pages-url",
        default=os.getenv("DSA_PAGES_URL", ""),
        help="Public GitHub Pages URL for this DSA Cloud Cockpit (used in notifications).",
    )
    parser.add_argument(
        "--output-dir",
        default="outputs/pages",
        help="Directory to write static GitHub Pages files.",
    )
    parser.add_argument(
        "--radar-top-n",
        type=int,
        default=45,
        help="Number of top Radar picks to combine with Watchlist for DSA analysis.",
    )
    parser.add_argument(
        "--max-workers",
        type=int,
        default=5,
        help="Bounded concurrent analysis workers (default: 5 threads).",
    )
    parser.add_argument(
        "--freshness-hours",
        type=float,
        default=2.0,
        help="Reuse SQLite analysis records newer than N hours (0 forces full run).",
    )
    parser.add_argument(
        "--force-reanalyze",
        action="store_true",
        help="Ignore SQLite freshness cache and re-analyze all targets.",
    )
    parser.add_argument(
        "--no-ai",
        action="store_true",
        help="Skip cloud LLM calls and use deterministic quantitative scoring only.",
    )
    parser.add_argument(
        "--notify",
        action="store_true",
        help="Send summary notification via configured DSA channels (Discord/Telegram/etc).",
    )
    parser.add_argument(
        "--force-notify",
        action="store_true",
        help="Bypass Taipei 08:00-21:00 quiet-hours guardrail when --notify is enabled.",
    )
    parser.add_argument(
        "--run-label",
        default="auto",
        help="Session badge displayed on the report header (auto / 盤中即時 11:30 / 盤後完整 16:45).",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    )
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    summary = run_cloud_cockpit(args)
    logger.info(
        "[CloudCockpit] Finished successfully (index=%s, top35=%d, watchlist=%d)",
        summary["index_path"],
        summary["top35_count"],
        summary["watchlist_count"],
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
