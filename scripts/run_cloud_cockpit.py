#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Cloud runner for Taiwan DSA Watchlist Cockpit & Dual-Engine Consensus Top 35.

Designed for GitHub Actions (Mon-Fri 11:30 intraday & 16:45 post-market) and local runs:
1. Configures cloud LLM routing: Groq primary (multi-model pool) + Gemini fallback
   (explicitly disables local Strata loopback 127.0.0.1:8080; degrades cleanly to
   deterministic quantitative scoring if no API keys are provided).
2. Fetches the latest Top 100 + Industry Top 35 + disposal/notice lists from
   tw_stock_radar Public GitHub Pages (zero changes to tw_stock_radar required).
3. Builds deduplicated target universe = Watchlist (STOCK_LIST) + Radar Top N (default 45),
   runs DSA analysis with bounded concurrency, and persists results into SQLite.
4. Builds Watchlist Cockpit + Dual-Engine Comparison Top 35/100 and renders
   self-contained static HTML (with 1366/1080P/4K auto-adaptive display & live CNYES quotes)
   into `outputs/pages/` ready for GitHub Pages deployment.
5. Sends an optional concise summary notification (Discord / Telegram / configured channels)
   within Taipei quiet-hours guardrail (08:00-21:00).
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

DEFAULT_GROQ_PRIMARY_MODEL = "groq/llama-3.3-70b-versatile"
DEFAULT_GROQ_FALLBACK_MODELS: tuple[str, ...] = (
    "groq/llama-3.1-8b-instant",
    "groq/qwen/qwen3-32b",
)
DEFAULT_GEMINI_PRIMARY_MODEL = "gemini/gemini-2.5-flash"
DEFAULT_GEMINI_FALLBACK_MODELS: tuple[str, ...] = ("gemini/gemini-2.0-flash",)
DEFAULT_RADAR_PAGES_URL = "https://changhus.github.io/tw-stock-radar/"


def _first_non_empty(*values: Optional[str]) -> str:
    for v in values:
        text = str(v or "").strip()
        if text:
            return text
    return ""


def _split_keys(raw: str) -> List[str]:
    return [part.strip() for part in str(raw or "").replace("\n", ",").split(",") if part.strip()]


def configure_cloud_llm_env(
    env: Optional[MutableMapping[str, str]] = None,
    *,
    use_ai: bool = True,
    max_workers: int = 3,
) -> Dict[str, Any]:
    """Configure Groq-primary + Gemini-fallback cloud LLM routing and disable local Strata."""
    target = os.environ if env is None else env

    # Never call loopback local Strata or Hermes from GitHub-hosted cloud runners.
    target["LLM_STRATA_ENABLED"] = "false"
    target["LLM_STRATA_GROQ_OVERFLOW_ENABLED"] = "false"
    target.pop("LLM_STRATA_BASE_URL", None)
    target["LLM_HERMES_ENABLED"] = "false"
    target["REPORT_LANGUAGE"] = _first_non_empty(target.get("REPORT_LANGUAGE"), "zh")
    target["GENERATION_BACKEND"] = "litellm"
    target["MAX_WORKERS"] = str(max(1, min(int(max_workers or 3), 6)))

    groq_keys = _split_keys(_first_non_empty(target.get("GROQ_API_KEY"), target.get("GROQ_API_KEYS")))
    gemini_keys = _split_keys(_first_non_empty(target.get("GEMINI_API_KEY"), target.get("GEMINI_API_KEYS")))

    if not use_ai or (not groq_keys and not gemini_keys):
        reason = "disabled by --no-ai flag" if not use_ai else "no GROQ_API_KEY or GEMINI_API_KEY configured"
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
            mode_label = "Groq 主力 + Gemini 備援"
            detail = f"primary={primary}, fallbacks={len(fallbacks)} (groq+gemini)"
        else:
            mode_label = "Groq 雲端主力池"
            detail = f"primary={primary}, fallbacks={len(fallbacks)} (groq)"
    else:
        primary = custom_primary or DEFAULT_GEMINI_PRIMARY_MODEL
        for gm in DEFAULT_GEMINI_FALLBACK_MODELS:
            if gm != primary and gm not in fallbacks:
                fallbacks.append(gm)
        mode_label = "Gemini 雲端引擎"
        detail = f"primary={primary}, fallbacks={len(fallbacks)} (gemini)"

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
        return text
    try:
        from src.data.stock_index_loader import resolve_tw_stock_code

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
) -> int:
    """Populate deterministic quantitative DSA records for codes lacking recent analysis."""
    from src.storage import AnalysisHistory, get_db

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
            radar_score = float(r_pick.get("score") or 58.0)
            close = r_pick.get("close")
            rev_yoy = r_pick.get("rev_yoy_pct")
            f5 = int(r_pick.get("foreign_5d_lots") or 0)
            t5 = int(r_pick.get("trust_5d_lots") or 0)
            inst_bonus = 6 if (f5 > 0 and t5 > 0) else (3 if (f5 + t5) > 0 else (-4 if (f5 + t5) < 0 else 0))
            rev_bonus = 5 if (rev_yoy is not None and float(rev_yoy) >= 20.0) else 0
            q_score = int(round(max(25.0, min(92.0, radar_score * 0.88 + inst_bonus + rev_bonus))))
            if q_score >= 68:
                advice = "買進"
                trend = "偏多格局"
            elif q_score >= 52:
                advice = "觀望"
                trend = "區間整理"
            else:
                advice = "賣出"
                trend = "轉弱警戒"

            ideal_buy = round(float(close) * 0.985, 2) if close else None
            stop_loss = round(float(close) * 0.93, 2) if close else None
            take_profit = round(float(close) * 1.12, 2) if close else None
            summary = "；".join(list(r_pick.get("reasons") or [])[:2]) or "量化動能與籌碼評分覆核完成"
            raw_obj = {
                "code": code,
                "name": r_pick.get("name") or code,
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
                    name=str(r_pick.get("name") or code),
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


def _filter_stale_targets(codes: Sequence[str], *, freshness_hours: float = 2.0) -> List[str]:
    """Return targets that have not been analyzed within the last `freshness_hours`."""
    if freshness_hours <= 0:
        return list(codes)
    from src.storage import AnalysisHistory, get_db

    cutoff = datetime.now() - timedelta(hours=freshness_hours)
    db = get_db()
    with db.session_scope() as session:
        rows = (
            session.query(AnalysisHistory.code)
            .filter(AnalysisHistory.code.in_(list(codes)), AnalysisHistory.created_at >= cutoff)
            .all()
        )
        fresh = {str(r[0]).upper() for r in rows if r and r[0]}
    return [c for c in codes if c.upper() not in fresh]


def format_cloud_notification_markdown(bundle: Dict[str, Any]) -> str:
    """Build a crisp Traditional Chinese push summary for Discord / Telegram."""
    trade_date = bundle.get("trade_date") or ""
    run_label = bundle.get("run_label") or "雲端更新"
    ai_mode = bundle.get("ai_mode_label") or ""
    ws = bundle.get("watchlist_summary") or {}
    cs = bundle.get("comparison_summary") or {}
    top35 = list(bundle.get("top35") or [])
    pages_url = str(bundle.get("pages_url") or "").strip()

    lines = [
        f"## 📊 台股 DSA 戰情室 × 雙引擎超精選 Top 35（{trade_date} · {run_label}）",
        f"- 雲端引擎：`{ai_mode}`",
        f"- 自選股：{len(bundle.get('watchlist_items') or [])} 檔（🔴買進 {ws.get('buy_count', 0)} / 🟡觀望 {ws.get('hold_count', 0)} / 🟢賣出 {ws.get('sell_count', 0)}）",
        f"- 雙引擎 Top 35：{len(top35)} 檔（S級共識 {cs.get('s_consensus_count', 0)} · 🔥橘框爆發 {cs.get('orange_highlight_count', 0)} · ⛔處置排雷 {cs.get('veto_count', 0)}）",
    ]

    if top35:
        lines.append("")
        lines.append("### 🏆 今日雙引擎精選前 5 名")
        for idx, item in enumerate(top35[:5], 1):
            tags: List[str] = []
            if item.get("orange_highlight"):
                tags.append("🔥橘框")
            if item.get("inst_streak_label"):
                tags.append(str(item["inst_streak_label"]))
            tag_str = f" [{' '.join(tags)}]" if tags else ""
            c_score = item.get("consensus_score")
            price = item.get("price")
            chg = item.get("change_pct")
            chg_str = f"{chg:+.2f}%" if isinstance(chg, (int, float)) else "--"
            price_str = f"{price:.2f}" if isinstance(price, (int, float)) else "--"
            score_str = f"{c_score:.1f}" if isinstance(c_score, (int, float)) else "--"
            lines.append(
                f"{idx}. **{item.get('stock_name')} ({item.get('base_code')})**{tag_str} — "
                f"共識 `{score_str}` · 現價 `{price_str}` ({chg_str})"
            )

    if pages_url:
        lines.append("")
        lines.append(f"🔗 **開啟互動戰情室（支援 1366 / 1080P / 4K 與盤中即時報價）**：{pages_url}")

    return "\n".join(lines)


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
    try:
        radar_snapshot_meta = sync_remote_radar_snapshot(radar_url, timeout=25.0)
        logger.info(
            "[CloudCockpit] Synced remote Radar snapshot (date=%s, picks=%d, url=%s)",
            radar_snapshot_meta.get("trade_date"),
            radar_snapshot_meta.get("pick_count", 0),
            radar_url,
        )
    except Exception as remote_exc:
        logger.warning("[CloudCockpit] Remote Radar sync failed (%s); attempting local fallback", remote_exc)
        try:
            radar_snapshot_meta = sync_latest_local_radar()
            logger.info("[CloudCockpit] Synced local Radar snapshot fallback")
        except Exception as local_exc:
            logger.warning("[CloudCockpit] Local Radar fallback unavailable: %s", local_exc)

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
            }
            radar_picks_list.append(pick_summary)
            radar_picks_by_code[item["stock_code"]] = pick_summary

    # 2. Build deduplicated target universe = Watchlist + Radar Top N.
    watchlist_codes = resolve_watchlist_codes()
    target_codes = select_cloud_analysis_targets(
        watchlist_codes,
        radar_picks_list,
        radar_top_n=args.radar_top_n,
    )
    logger.info(
        "[CloudCockpit] Universe prepared (watchlist=%d, radar_picks=%d, total_targets=%d)",
        len(watchlist_codes),
        len(radar_picks_list),
        len(target_codes),
    )

    # 3. Run DSA AI analysis (or deterministic quant fallback if no AI keys / --no-ai).
    analyzed_count = 0
    pending_codes = (
        list(target_codes)
        if args.force_reanalyze
        else _filter_stale_targets(target_codes, freshness_hours=args.freshness_hours)
    )
    logger.info("[CloudCockpit] Pending analysis targets: %d / %d", len(pending_codes), len(target_codes))

    if llm_meta["ai_enabled"] and pending_codes:
        from src.core.pipeline import StockAnalysisPipeline

        pipeline = StockAnalysisPipeline(config=cfg, max_workers=args.max_workers)
        try:
            results = pipeline.run(
                stock_codes=pending_codes,
                dry_run=False,
                send_notification=False,
                merge_notification=False,
            )
            analyzed_count = len(results or [])
            logger.info("[CloudCockpit] AI pipeline completed (%d/%d results)", analyzed_count, len(pending_codes))
        except Exception as pipe_exc:
            logger.error("[CloudCockpit] AI pipeline encountered error: %s", pipe_exc)

    # Fill any unanalyzed targets with deterministic quant fallback so Top 35 is always complete.
    if target_codes:
        fallback_saved = _persist_quant_fallback_records(target_codes, radar_picks_by_code)
        analyzed_count += fallback_saved

    # 4. Aggregate Watchlist Cockpit + Dual-Engine Comparison & write static Pages.
    watchlist_board = build_watchlist_board(watchlist_codes, force_refresh_quotes=True)
    comparison = build_dual_engine_comparison(
        watchlist_codes=watchlist_codes,
        radar_weight=0.5,
        force_refresh_quotes=True,
    )

    run_meta = {
        "generated_at": datetime.now(_TAIPEI_TZ).isoformat(timespec="seconds"),
        "trade_date": (
            (comparison.get("active_snapshot") or {}).get("trade_date")
            or now_tpe.strftime("%Y-%m-%d")
        ),
        "run_label": run_label,
        "ai_mode_label": llm_meta["ai_mode_label"],
        "ai_engine_detail": llm_meta["ai_engine_detail"],
        "radar_source_url": radar_url,
        "radar_trade_date": (comparison.get("active_snapshot") or {}).get("trade_date") or now_tpe.strftime("%Y-%m-%d"),
        "pages_url": pages_url,
        "analyzed_count": analyzed_count,
    }

    out_meta = write_cloud_cockpit_pages(
        output_dir=Path(args.output_dir),
        comparison=comparison,
        watchlist=watchlist_board,
        run_meta=run_meta,
    )

    bundle = build_cloud_cockpit_bundle(
        comparison=comparison,
        watchlist=watchlist_board,
        run_meta=run_meta,
    )

    # 5. Optional summary notification.
    if args.notify:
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
        default=3,
        help="Bounded concurrent analysis workers (friendly to Groq/Gemini free tiers).",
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
