# -*- coding: utf-8 -*-
"""Fast aggregation service for the full-width Watchlist Cockpit board.

Combines:
1. Batch TWSE MIS realtime quotes (+ TWSE/TPEx/Emerging OpenAPI fallback)
2. Whole-market official TWSE/TPEx PE, PB, and Dividend Yield
3. Whole-market official TWSE/TPEx MOPS material announcements
4. Whole-market cached TWSE/TPEx Three-Institutional net flows (lots)
5. Local SQLite batch snapshot of latest AI analysis & 7-day sparkline/MA5
6. Active async analysis task queue states & hybrid LLM engine readiness
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import logging
import os
import socket
import threading
import time
from typing import Any, Dict, List, Optional, Sequence
from urllib.parse import urlparse

from sqlalchemy import desc

from data_provider.tw_exchange_batch_fetcher import (
    build_tw_external_links,
    fetch_tw_mis_realtime_batch,
    get_tw_mops_announcements_table,
    get_tw_valuation_table,
)
from data_provider.tw_institutional_fetcher import TwInstitutionalFetcher
from src.config import get_config
from src.data.stock_index_loader import TWSE_LISTED_SUFFIX_OVERRIDES, get_index_stock_name
from src.report_language import infer_decision_type_from_advice
from src.schemas.decision_action import display_action_fields
from src.services.task_queue import TaskStatus, get_task_queue
from src.storage import AnalysisHistory, StockDaily, get_db

logger = logging.getLogger(__name__)

_TAIPEI_TZ = timezone(timedelta(hours=8))
_TW_INST_FETCHER = TwInstitutionalFetcher(cache_ttl_seconds=900, min_request_interval=0.5, timeout=5)
_INST_BACKOFF_LOCK = threading.Lock()
_INST_EMPTY_UNTIL: Dict[str, float] = {}
_INST_EMPTY_BACKOFF_SECONDS = 120.0

_STRATA_PROBE_LOCK = threading.Lock()
_STRATA_PROBE_CACHE: tuple[float, bool] = (0.0, False)
_STRATA_PROBE_TTL_SECONDS = 10.0


def _split_tw_code(stock_code: str) -> tuple[str, str, str]:
    upper = str(stock_code or "").strip().upper()
    if upper.endswith(".TWO"):
        return upper, upper[:-4], "TWO"
    if upper.endswith(".TW"):
        return upper, upper[:-3], "TW"
    return upper, upper, ""


def _safe_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(str(value).replace(",", "").replace("%", "").strip())
        return num if num == num else None
    except (TypeError, ValueError):
        return None


def _safe_int(value: Any) -> Optional[int]:
    num = _safe_float(value)
    return int(round(num)) if num is not None else None


def _probe_strata_tcp_online() -> bool:
    """Fast cached TCP probe (~5ms loopback) to report live local Strata server status."""
    global _STRATA_PROBE_CACHE
    now = time.monotonic()
    with _STRATA_PROBE_LOCK:
        ts, online = _STRATA_PROBE_CACHE
        if (now - ts) < _STRATA_PROBE_TTL_SECONDS:
            return online

    base_url = str(os.getenv("LLM_STRATA_BASE_URL", "") or "").strip()
    if not base_url:
        return False
    parsed = urlparse(base_url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    online = False
    try:
        with socket.create_connection((host, port), timeout=0.2):
            online = True
    except OSError:
        online = False

    with _STRATA_PROBE_LOCK:
        _STRATA_PROBE_CACHE = (time.monotonic(), online)
    return online


def _build_llm_engine_status() -> Dict[str, Any]:
    from src.analyzer import (
        _get_strata_max_concurrency,
        _is_local_strata_route,
        _is_strata_groq_overflow_enabled,
        _is_strata_reachable,
    )

    cfg = get_config()
    primary = str(getattr(cfg, "litellm_model", "") or "")
    fallbacks = list(getattr(cfg, "litellm_fallback_models", None) or [])
    strata_enabled = _is_local_strata_route(primary, cfg)
    strata_online = _probe_strata_tcp_online() if strata_enabled else False
    groq_count = sum(1 for m in [primary, *fallbacks] if str(m).lower().startswith("groq/"))
    return {
        "primary_model": primary,
        "strata_enabled": strata_enabled,
        "strata_online": strata_online,
        "strata_reachable": _is_strata_reachable() and strata_online if strata_enabled else False,
        "strata_max_concurrency": _get_strata_max_concurrency(),
        "groq_overflow_enabled": _is_strata_groq_overflow_enabled() and groq_count > 0,
        "groq_model_count": groq_count,
        "max_workers": int(getattr(cfg, "max_workers", 1) or 1),
    }


def _code_variants(stock_code: str) -> List[str]:
    canonical, base, suffix = _split_tw_code(stock_code)
    variants = [canonical]
    if base and base != canonical:
        variants.append(base)
    if suffix:
        variants.append(canonical.lower())
    return list(dict.fromkeys(v for v in variants if v))


def _query_local_db_snapshot(
    codes: Sequence[str],
) -> tuple[Dict[str, AnalysisHistory], Dict[str, List[StockDaily]]]:
    """Batch-load latest AnalysisHistory and recent 7 StockDaily rows for all codes."""
    if not codes:
        return {}, {}

    variant_to_canonical: Dict[str, str] = {}
    all_variants: List[str] = []
    for raw in codes:
        canonical, _, _ = _split_tw_code(raw)
        for v in _code_variants(canonical):
            variant_to_canonical.setdefault(v.upper(), canonical)
            all_variants.append(v)

    latest_history: Dict[str, AnalysisHistory] = {}
    daily_bars: Dict[str, List[StockDaily]] = {}

    try:
        db = get_db()
        with db.session_scope() as session:
            # 1. Latest AnalysisHistory rows across the watchlist (recent 400 rows covers 40-100 stocks).
            hist_rows = (
                session.query(AnalysisHistory)
                .filter(AnalysisHistory.code.in_(all_variants))
                .order_by(desc(AnalysisHistory.created_at), desc(AnalysisHistory.id))
                .limit(max(200, len(codes) * 6))
                .all()
            )
            for row in hist_rows:
                canon = variant_to_canonical.get(str(row.code or "").strip().upper())
                if canon and canon not in latest_history:
                    session.expunge(row)
                    latest_history[canon] = row

            # 2. Last 14 calendar days of StockDaily rows for sparklines and MA5.
            cutoff_date = (datetime.now(_TAIPEI_TZ) - timedelta(days=20)).date()
            bar_rows = (
                session.query(StockDaily)
                .filter(StockDaily.code.in_(all_variants), StockDaily.date >= cutoff_date)
                .order_by(StockDaily.code.asc(), StockDaily.date.asc())
                .all()
            )
            for bar in bar_rows:
                canon = variant_to_canonical.get(str(bar.code or "").strip().upper())
                if canon:
                    session.expunge(bar)
                    daily_bars.setdefault(canon, []).append(bar)
    except Exception as exc:
        logger.warning("[WatchlistBoard] Local DB snapshot query failed: %s", exc)

    return latest_history, daily_bars


def _fetch_institutional_batch(codes: Sequence[str]) -> Dict[str, Dict[str, Any]]:
    """Fetch cached whole-market TWSE + TPEx three-institutional flows for Taiwan codes."""
    out: Dict[str, Dict[str, Any]] = {}
    tw_codes = [c for c in codes if str(c).upper().endswith((".TW", ".TWO"))]
    if not tw_codes:
        return out

    now = time.monotonic()
    first_twse = next((c for c in tw_codes if c.upper().endswith(".TW")), None)
    first_tpex = next((c for c in tw_codes if c.upper().endswith(".TWO")), None)

    def _prime_market(market: str, sample_code: str) -> Dict[str, dict]:
        cached = _TW_INST_FETCHER._read_cache((market, None))
        if cached:
            return cached
        with _INST_BACKOFF_LOCK:
            if now < _INST_EMPTY_UNTIL.get(market, 0.0):
                return {}
        try:
            _TW_INST_FETCHER.get_institutional_net(sample_code)
        except Exception:
            pass
        table = _TW_INST_FETCHER._read_cache((market, None)) or {}
        if not table:
            with _INST_BACKOFF_LOCK:
                _INST_EMPTY_UNTIL[market] = time.monotonic() + _INST_EMPTY_BACKOFF_SECONDS
        return table

    twse_table: Dict[str, dict] = {}
    tpex_table: Dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="tw_inst_") as pool:
        f_twse = pool.submit(_prime_market, "twse", first_twse) if first_twse else None
        f_tpex = pool.submit(_prime_market, "tpex", first_tpex) if first_tpex else None
        if f_twse is not None:
            try:
                twse_table = f_twse.result(timeout=6.0) or {}
            except Exception:
                twse_table = {}
        if f_tpex is not None:
            try:
                tpex_table = f_tpex.result(timeout=6.0) or {}
            except Exception:
                tpex_table = {}

    for code in tw_codes:
        upper = code.upper()
        base = upper.rsplit(".", 1)[0]
        rec = tpex_table.get(base) if upper.endswith(".TWO") else twse_table.get(base)
        if rec:
            out[upper] = rec
    return out


def _extract_history_fields(record: Optional[AnalysisHistory]) -> Dict[str, Any]:
    if record is None:
        return {}
    raw_obj: Dict[str, Any] = {}
    if record.raw_result:
        try:
            parsed = json.loads(record.raw_result)
            if isinstance(parsed, dict):
                raw_obj = parsed
        except Exception:
            raw_obj = {}

    dashboard = raw_obj.get("dashboard") if isinstance(raw_obj.get("dashboard"), dict) else {}
    core = dashboard.get("core_conclusion") if isinstance(dashboard.get("core_conclusion"), dict) else {}
    data_persp = dashboard.get("data_perspective") if isinstance(dashboard.get("data_perspective"), dict) else {}
    price_pos = data_persp.get("price_position") if isinstance(data_persp.get("price_position"), dict) else {}

    one_sentence = (
        str(core.get("one_sentence") or "").strip()
        or str(record.analysis_summary or "").strip()
        or None
    )
    if one_sentence and len(one_sentence) > 140:
        one_sentence = one_sentence[:137].rstrip() + "..."

    advice = str(record.operation_advice or raw_obj.get("operation_advice") or "").strip() or None
    decision_type = str(raw_obj.get("decision_type") or "").strip().lower()
    if decision_type not in {"buy", "hold", "sell"} and advice:
        decision_type = infer_decision_type_from_advice(advice)

    action_fields = display_action_fields(
        operation_advice=advice,
        explicit_action=raw_obj.get("action"),
        action_label=raw_obj.get("action_label"),
        report_type=record.report_type,
        report_language="zh-tw",
        sentiment_score=record.sentiment_score,
    )
    resolved_action = action_fields.get("action")
    if resolved_action in {"buy", "add"}:
        bucket = "buy"
    elif resolved_action in {"reduce", "sell", "avoid", "alert"}:
        bucket = "sell"
    elif resolved_action in {"hold", "watch"}:
        bucket = "hold"
    elif decision_type in {"buy", "hold", "sell"}:
        bucket = decision_type
    else:
        bucket = None

    bias_ma5 = _safe_float(price_pos.get("bias_ma5"))
    if bias_ma5 is None and record.context_snapshot:
        try:
            ctx = json.loads(record.context_snapshot)
            trend = ctx.get("trend_analysis") if isinstance(ctx, dict) else None
            if isinstance(trend, dict):
                bias_ma5 = _safe_float(trend.get("bias_ma5"))
        except Exception:
            pass

    created_at = record.created_at
    taipei_today = datetime.now(_TAIPEI_TZ).date()
    analyzed_today = False
    analyzed_at_iso = None
    if created_at is not None:
        analyzed_at_iso = created_at.isoformat()
        rec_date = (
            created_at.astimezone(_TAIPEI_TZ).date()
            if created_at.tzinfo is not None
            else created_at.date()
        )
        analyzed_today = rec_date == taipei_today

    return {
        "record_id": record.id,
        "query_id": record.query_id,
        "stock_name": str(record.name or "").strip() or None,
        "sentiment_score": record.sentiment_score,
        "operation_advice": advice,
        "action": bucket,
        "action_label": action_fields.get("action_label") or advice,
        "trend_prediction": str(record.trend_prediction or "").strip() or None,
        "confidence_level": str(raw_obj.get("confidence_level") or "").strip() or None,
        "ideal_buy": _safe_float(record.ideal_buy),
        "secondary_buy": _safe_float(record.secondary_buy),
        "stop_loss": _safe_float(record.stop_loss),
        "take_profit": _safe_float(record.take_profit),
        "one_sentence": one_sentence,
        "model_used": str(raw_obj.get("model_used") or "").strip() or None,
        "analyzed_at": analyzed_at_iso,
        "analyzed_today": analyzed_today,
        "report_bias_ma5": bias_ma5,
    }


def _classify_market_badge(stock_code: str, quote_source: Optional[str]) -> str:
    upper = str(stock_code or "").strip().upper()
    if quote_source == "tpex_esb":
        return "興櫃"
    if upper.endswith(".TWO"):
        return "上櫃"
    if upper.endswith(".TW"):
        return "上市"
    return "自選"


def build_watchlist_board(
    codes: Sequence[str],
    *,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    """Assemble full Watchlist Cockpit payload in parallel (<1.5s cold, <0.25s warm)."""
    t0 = time.perf_counter()
    clean_codes = [str(c).strip().upper() for c in codes if str(c).strip()]
    # Collapse same-base suffix twins (e.g. 3529.TW vs 3529.TWO from a
    # stale history record or watchlist merge) to one canonical code so
    # the board can never emit both variants; the TWSE-listed override
    # wins over a stale .TWO.
    deduped_codes: List[str] = []
    seen_bases: set[str] = set()
    for _c in clean_codes:
        _base = _c.rsplit(".", 1)[0] if "." in _c else _c
        _canon = TWSE_LISTED_SUFFIX_OVERRIDES.get(_base) or _c
        _canon_base = _canon.rsplit(".", 1)[0]
        if _canon_base in seen_bases:
            logger.warning(
                "[WatchlistBoard] Duplicate base code %s (%s) skipped; keeping %s",
                _canon_base,
                _c,
                _canon,
            )
            continue
        seen_bases.add(_canon_base)
        deduped_codes.append(_canon)
    clean_codes = deduped_codes
    tw_codes = [c for c in clean_codes if c.endswith((".TW", ".TWO"))]

    quotes_map: Dict[str, Dict[str, Any]] = {}
    valuation_map: Dict[str, Dict[str, Any]] = {}
    mops_map: Dict[str, List[Dict[str, str]]] = {}
    inst_map: Dict[str, Dict[str, Any]] = {}
    latest_history: Dict[str, AnalysisHistory] = {}
    daily_bars: Dict[str, List[StockDaily]] = {}

    with ThreadPoolExecutor(max_workers=5, thread_name_prefix="wl_board_") as pool:
        f_quotes = (
            pool.submit(
                fetch_tw_mis_realtime_batch,
                tw_codes,
                timeout=6.0,
                force_refresh=force_refresh,
            )
            if tw_codes
            else None
        )
        f_val = (
            pool.submit(get_tw_valuation_table, timeout=8.0, force_refresh=force_refresh)
            if tw_codes
            else None
        )
        f_mops = (
            pool.submit(get_tw_mops_announcements_table, timeout=8.0, force_refresh=force_refresh)
            if tw_codes
            else None
        )
        f_inst = pool.submit(_fetch_institutional_batch, tw_codes) if tw_codes else None
        f_db = pool.submit(_query_local_db_snapshot, clean_codes)

        if f_quotes is not None:
            try:
                quotes_map = f_quotes.result(timeout=9.0) or {}
            except Exception as exc:
                logger.debug("[WatchlistBoard] Realtime quote batch failed: %s", exc)
        if f_val is not None:
            try:
                valuation_map = f_val.result(timeout=9.0) or {}
            except Exception as exc:
                logger.debug("[WatchlistBoard] Valuation table failed: %s", exc)
        if f_mops is not None:
            try:
                mops_map = f_mops.result(timeout=9.0) or {}
            except Exception as exc:
                logger.debug("[WatchlistBoard] MOPS table failed: %s", exc)
        if f_inst is not None:
            try:
                inst_map = f_inst.result(timeout=9.0) or {}
            except Exception as exc:
                logger.debug("[WatchlistBoard] Institutional batch failed: %s", exc)
        try:
            latest_history, daily_bars = f_db.result(timeout=6.0)
        except Exception as exc:
            logger.debug("[WatchlistBoard] DB snapshot failed: %s", exc)

    # Active queue tasks keyed by canonical uppercase code
    active_task_map: Dict[str, Dict[str, Any]] = {}
    running_tasks = 0
    try:
        for task in get_task_queue().list_pending_tasks():
            key = str(task.stock_code or "").strip().upper()
            if task.status in (TaskStatus.PENDING, TaskStatus.PROCESSING):
                running_tasks += 1
                active_task_map[key] = {
                    "task_status": task.status.value,
                    "task_progress": int(task.progress or 0),
                    "task_message": task.message,
                }
    except Exception:
        pass

    items: List[Dict[str, Any]] = []
    analyzed_today_count = 0
    buy_count = 0
    hold_count = 0
    sell_count = 0
    rising_count = 0
    falling_count = 0

    for canonical in clean_codes:
        _, base_code, suffix = _split_tw_code(canonical)
        quote = quotes_map.get(canonical) or {}
        val = valuation_map.get(base_code) or {}
        mops_rows = mops_map.get(base_code) or []
        inst = inst_map.get(canonical) or {}
        hist = _extract_history_fields(latest_history.get(canonical))
        bars = daily_bars.get(canonical) or []
        task_info = active_task_map.get(canonical) or {}

        # Sparkline (last 7 daily closes) + MA5
        recent_bars = bars[-7:]
        sparkline = [round(float(b.close), 2) for b in recent_bars if b.close is not None]
        latest_bar = bars[-1] if bars else None
        ma5 = _safe_float(getattr(latest_bar, "ma5", None))
        if ma5 is None and len(sparkline) >= 5:
            ma5 = round(sum(sparkline[-5:]) / 5.0, 2)

        price = _safe_float(quote.get("price"))
        change_pct = _safe_float(quote.get("change_pct"))
        change_amount = _safe_float(quote.get("change_amount"))
        quote_source = quote.get("source")

        if price is None and latest_bar is not None and latest_bar.close is not None:
            price = round(float(latest_bar.close), 2)
            change_pct = _safe_float(latest_bar.pct_chg)
            quote_source = "db"

        if price is not None and sparkline:
            if abs(sparkline[-1] - price) > 1e-4:
                sparkline = (sparkline + [round(price, 2)])[-7:]
        elif price is not None:
            sparkline = [round(price, 2)]

        bias_ma5 = hist.get("report_bias_ma5")
        if price is not None and ma5 is not None and ma5 > 0:
            bias_ma5 = round(((price - ma5) / ma5) * 100.0, 2)

        stock_name = (
            str(quote.get("name") or "").strip()
            or (get_index_stock_name(canonical) if suffix else "")
            or str(hist.get("stock_name") or "").strip()
            or base_code
        )

        # Convert institutional shares -> Taiwan lots (張 = shares / 1000)
        def _to_lots(shares_val: Any) -> Optional[int]:
            num = _safe_float(shares_val)
            return int(round(num / 1000.0)) if num is not None else None

        links = build_tw_external_links(canonical) if suffix else {
            "yahoo_url": f"https://finance.yahoo.com/quote/{canonical}",
            "twse_url": "",
            "mops_url": "",
        }

        if hist.get("analyzed_today"):
            analyzed_today_count += 1
        action = hist.get("action")
        if action == "buy":
            buy_count += 1
        elif action == "hold":
            hold_count += 1
        elif action == "sell":
            sell_count += 1
        if change_pct is not None:
            if change_pct > 0:
                rising_count += 1
            elif change_pct < 0:
                falling_count += 1

        items.append({
            "stock_code": canonical,
            "base_code": base_code,
            "stock_name": stock_name,
            "market_badge": _classify_market_badge(canonical, quote_source),
            "price": price,
            "pre_close": _safe_float(quote.get("pre_close")),
            "change_amount": change_amount,
            "change_pct": change_pct,
            "open": _safe_float(quote.get("open")),
            "high": _safe_float(quote.get("high")),
            "low": _safe_float(quote.get("low")),
            "volume_lots": _safe_int(quote.get("volume_lots")),
            "quote_time": quote.get("quote_time"),
            "quote_date": quote.get("quote_date") or (
                latest_bar.date.isoformat() if latest_bar is not None and latest_bar.date else None
            ),
            "quote_source": quote_source,
            "pe_ratio": _safe_float(val.get("pe_ratio")),
            "pb_ratio": _safe_float(val.get("pb_ratio")),
            "dividend_yield": _safe_float(val.get("dividend_yield")),
            "foreign_net_lots": _to_lots(inst.get("foreign_net")),
            "trust_net_lots": _to_lots(inst.get("trust_net")),
            "dealer_net_lots": _to_lots(inst.get("dealer_net")),
            "inst_total_lots": _to_lots(inst.get("total_net")),
            "inst_date": inst.get("date"),
            "mops_count": len(mops_rows),
            "mops_latest_title": mops_rows[0]["title"] if mops_rows else None,
            "mops_latest_date": mops_rows[0]["published_date"] if mops_rows else None,
            "sparkline": sparkline,
            "ma5": ma5,
            "bias_ma5": bias_ma5,
            "record_id": hist.get("record_id"),
            "query_id": hist.get("query_id"),
            "sentiment_score": hist.get("sentiment_score"),
            "operation_advice": hist.get("operation_advice"),
            "action": action,
            "action_label": hist.get("action_label"),
            "trend_prediction": hist.get("trend_prediction"),
            "confidence_level": hist.get("confidence_level"),
            "ideal_buy": hist.get("ideal_buy"),
            "secondary_buy": hist.get("secondary_buy"),
            "stop_loss": hist.get("stop_loss"),
            "take_profit": hist.get("take_profit"),
            "one_sentence": hist.get("one_sentence"),
            "model_used": hist.get("model_used"),
            "analyzed_at": hist.get("analyzed_at"),
            "analyzed_today": bool(hist.get("analyzed_today")),
            "task_status": task_info.get("task_status"),
            "task_progress": task_info.get("task_progress"),
            "task_message": task_info.get("task_message"),
            "yahoo_url": links["yahoo_url"],
            "twse_url": links["twse_url"],
            "mops_url": links["mops_url"],
        })

    elapsed = time.perf_counter() - t0
    logger.info(
        "[WatchlistBoard] Built board for %d stock(s) in %.2fs (quotes=%d, val=%d, inst=%d, hist=%d)",
        len(items),
        elapsed,
        len(quotes_map),
        len(valuation_map),
        len(inst_map),
        len(latest_history),
    )

    return {
        "updated_at": datetime.now(_TAIPEI_TZ).isoformat(timespec="seconds"),
        "total": len(items),
        "summary": {
            "analyzed_today": analyzed_today_count,
            "pending_today": max(0, len(items) - analyzed_today_count),
            "buy_count": buy_count,
            "hold_count": hold_count,
            "sell_count": sell_count,
            "rising_count": rising_count,
            "falling_count": falling_count,
            "running_tasks": running_tasks,
        },
        "llm_engine": _build_llm_engine_status(),
        "items": items,
    }
