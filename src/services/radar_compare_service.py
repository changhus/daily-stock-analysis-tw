# -*- coding: utf-8 -*-
"""Dual-Engine Comparison (tw_stock_radar x DSA) & Three-Way T+N Accuracy Showdown.

Isolated from the user's personal `.env` STOCK_LIST: imported Radar Top 100 /
Industry Top 35 snapshots live in dedicated SQLite table `radar_compare_snapshots`.
Supports:
  1. Importing `radar_dsa_bridge.v1` JSON, legacy `audit_*.json`, or CSV exports.
  2. One-click local sync from `tw_stock_radar/outputs/` (auto-detects newest export/audit).
  3. Deterministic dual-engine scoring with tunable Radar/DSA weight slider,
     hard regulatory disposal veto, four-bucket consensus/divergence classification,
     and live TWSE MIS quote enrichment.
  4. Three-way T+5 / T+10 / T+20 accuracy showdown comparing:
     - Radar Top 35 alone
     - DSA Top 35 alone
     - Dual-Engine Consensus Top 35
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import date, datetime, timedelta, timezone
from io import StringIO
import json
import logging
import math
import os
from pathlib import Path
import re
from statistics import median
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlparse
from urllib.request import Request, urlopen
import uuid

from sqlalchemy import desc

from data_provider.tw_exchange_batch_fetcher import (
    build_tw_external_links,
    fetch_tw_mis_realtime_batch,
    format_inst_streak_label,
    get_tw_institutional_streaks,
)
from src.data.stock_index_loader import TWSE_LISTED_SUFFIX_OVERRIDES, get_index_stock_name, resolve_tw_stock_code
from src.services.radar_html_bridge import (
    extract_js_json_var as _extract_js_json_var,
    parse_radar_html_to_bridge_raw,
)
from src.services.task_queue import TaskStatus, get_task_queue
from src.services.watchlist_board_service import (
    _extract_history_fields,
    _query_local_db_snapshot,
)
from src.services.watchlist_service import watchlist_match_key
from src.storage import Base, RadarCompareSnapshot, StockDaily, get_db

logger = logging.getLogger(__name__)

_TAIPEI_TZ = timezone(timedelta(hours=8))
# tw_stock_radar local root (the folder that holds outputs/ and config/).
# Set RADAR_LOCAL_ROOT to the Drive checkout, e.g.
#   E:\Gdriver\0 Ai agent\0 gu\tw_stock_radar
# The old hard-coded paths below are kept only as a deprecated fallback
# for existing local setups and log a warning when used.
RADAR_LOCAL_ROOT_ENV = "RADAR_LOCAL_ROOT"
RADAR_HOLDINGS_PATH_ENV = "DSA_HOLDINGS_PATH"
# Opt-in flag for local-only holdings sharing. Default OFF: the cloud
# GitHub Actions workflow never sets it and therefore never reads
# holdings.yaml. Local runs must set DSA_ENABLE_LOCAL_HOLDINGS=1.
LOCAL_HOLDINGS_ENABLED_ENV = "DSA_ENABLE_LOCAL_HOLDINGS"
_SIBLING_RADAR_OUTPUTS_DIR = str(Path(__file__).resolve().parents[3] / "tw_stock_radar" / "outputs")
_DEFAULT_RADAR_OUTPUTS_DIR = _SIBLING_RADAR_OUTPUTS_DIR
_FALLBACK_RADAR_OUTPUTS_DIRS: Tuple[str, ...] = (
    _SIBLING_RADAR_OUTPUTS_DIR,
    r"E:\Gdriver\0 Ai agent\0 gu\tw_stock_radar\outputs",
    r"D:\Gdriver\0 Ai agent\0 gu\tw_stock_radar\outputs",
)
# Legacy paths from before the `0 Ai agent` layer was added (missing the
# layer, kept only as a last-resort fallback for old local checkouts).
_LEGACY_RADAR_OUTPUTS_DIRS: Tuple[str, ...] = (
    r"E:\Gdriver\0 gu\tw_stock_radar\outputs",
    r"D:\Gdriver\0 gu\tw_stock_radar\outputs",
)
DEFAULT_RADAR_PAGES_URL = "https://changhus.github.io/tw-stock-radar/"
_REMOTE_USER_AGENT = "Mozilla/5.0 (compatible; DSA-Cloud-Cockpit/1.0)"


def resolve_radar_local_root() -> Optional[Path]:
    """Resolve the tw_stock_radar local root from RADAR_LOCAL_ROOT.

    Falls back to the parent of a known outputs dir when the env var is
    unset. Returns None when nothing exists on this machine (e.g. cloud).
    """
    env_root = os.getenv(RADAR_LOCAL_ROOT_ENV, "").strip()
    if env_root:
        candidate = Path(env_root)
        if candidate.is_dir():
            return candidate
        logger.warning("[RadarCompare] RADAR_LOCAL_ROOT does not exist: %s", env_root)
    for outputs_dir in list(_FALLBACK_RADAR_OUTPUTS_DIRS) + list(_LEGACY_RADAR_OUTPUTS_DIRS):
        outputs_path = Path(outputs_dir)
        if outputs_path.is_dir():
            if outputs_dir in _LEGACY_RADAR_OUTPUTS_DIRS:
                logger.warning(
                    "[RadarCompare] Using legacy radar outputs dir (missing '0 Ai agent' layer): %s; "
                    "set RADAR_LOCAL_ROOT to the correct tw_stock_radar root",
                    outputs_dir,
                )
            return outputs_path.parent
    return None


def resolve_radar_outputs_dir() -> Optional[Path]:
    """Resolve tw_stock_radar/outputs (env-driven, legacy fallback)."""
    root = resolve_radar_local_root()
    if root is not None:
        outputs = root / "outputs"
        if outputs.is_dir():
            return outputs
    return None


def resolve_radar_config_dir() -> Optional[Path]:
    """Resolve tw_stock_radar/config (holds watchlist.yaml / holdings.yaml)."""
    root = resolve_radar_local_root()
    if root is not None:
        config = root / "config"
        if config.is_dir():
            return config
    return None


def resolve_radar_holdings_path() -> Optional[Path]:
    """Resolve the shared holdings.yaml path (local Drive only).

    Explicit DSA_HOLDINGS_PATH wins; otherwise <radar root>/config/
    holdings.yaml. Returns None when the file is not present.
    """
    env_path = os.getenv(RADAR_HOLDINGS_PATH_ENV, "").strip()
    if env_path:
        candidate = Path(env_path)
        return candidate if candidate.is_file() else None
    config_dir = resolve_radar_config_dir()
    if config_dir is not None:
        candidate = config_dir / "holdings.yaml"
        if candidate.is_file():
            return candidate
    return None


def is_local_holdings_enabled() -> bool:
    """True only when the local run explicitly opts into holdings sharing."""
    return os.getenv(LOCAL_HOLDINGS_ENABLED_ENV, "").strip().lower() in {"1", "true", "yes", "on"}


def extract_shared_watchlist(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Canonicalize the radar bridge watchlist into shared entries.

    Accepts the radar bridge ``radar_watchlist`` entries (code/name/
    groups/market, in either English or Chinese field names) and returns
    deduplicated entries: stock_code, base_code, stock_name, market,
    groups. Returns [] when the payload carries no watchlist — the radar
    side has not added it to its bridge export yet.
    """
    raw_list = payload.get("radar_watchlist") or payload.get("watchlist") or []
    entries: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for raw in raw_list:
        if not isinstance(raw, dict):
            continue
        stock_code = _canonical_tw_code(raw.get("stock_code") or raw.get("code"), raw.get("market"))
        if not stock_code or stock_code in seen:
            continue
        seen.add(stock_code)
        groups_raw = raw.get("groups") or raw.get("group") or raw.get("watchlist_groups") or []
        if isinstance(groups_raw, list):
            groups = [str(g).strip() for g in groups_raw if str(g).strip()]
        else:
            groups = [str(groups_raw).strip()] if str(groups_raw).strip() else []
        entries.append(
            {
                "stock_code": stock_code,
                "base_code": stock_code.rsplit(".", 1)[0],
                "stock_name": str(raw.get("stock_name") or raw.get("name") or stock_code),
                "market": str(raw.get("market") or ("TWO" if stock_code.endswith(".TWO") else "TW")),
                "groups": groups,
            }
        )
    return entries


def load_shared_holdings(
    holdings_path: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Load the shared holdings.yaml (local Drive only, never cloud).

    The file is the same one tw-stock-radar reads (HoldingLot fields:
    lot_id, code, name, market, buy_date, buy_price, shares, buy_fee,
    fee_discount). Callers must gate on ``is_local_holdings_enabled()``;
    this loader itself never raises and returns ``available=False`` when
    the file is missing or unparsable.
    """
    result: Dict[str, Any] = {"available": False, "source": None, "lots": [], "realized_trades": [], "dividends": []}
    path = Path(holdings_path) if holdings_path else resolve_radar_holdings_path()
    if path is None or not path.is_file():
        return result
    try:
        import yaml  # lazy: PyYAML is a declared dependency, not needed at import time
    except ImportError:
        logger.warning("[RadarCompare] PyYAML unavailable, cannot read holdings.yaml")
        return result
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception as exc:  # noqa: BLE001 - bad local file must not break the run
        logger.warning("[RadarCompare] Failed to parse holdings file %s (%s): %s", path, type(exc).__name__, exc)
        return result
    lots: List[Dict[str, Any]] = []
    for raw in data.get("holdings") or []:
        if not isinstance(raw, dict):
            continue
        stock_code = _canonical_tw_code(raw.get("code") or raw.get("stock_code"), raw.get("market"))
        if not stock_code:
            continue
        try:
            buy_price = float(raw.get("buy_price"))
            shares = int(raw.get("shares"))
        except (TypeError, ValueError):
            continue
        if buy_price <= 0 or shares <= 0:
            continue
        lots.append(
            {
                "lot_id": str(raw.get("lot_id") or ""),
                "code": stock_code.rsplit(".", 1)[0],
                "stock_code": stock_code,
                "name": str(raw.get("name") or ""),
                "market": str(raw.get("market") or ("TWO" if stock_code.endswith(".TWO") else "TW")),
                "buy_date": str(raw.get("buy_date") or ""),
                "buy_price": buy_price,
                "shares": shares,
                "buy_fee": raw.get("buy_fee"),
                "fee_discount": raw.get("fee_discount", 0.6),
                "note": str(raw.get("note") or ""),
            }
        )
    result.update(
        {
            "available": True,
            "source": str(path),
            "lots": lots,
            "realized_trades": list(data.get("realized_trades") or []),
            "dividends": list(data.get("dividends") or []),
        }
    )
    logger.info("[RadarCompare] Loaded shared holdings: %d lots from %s", len(lots), path)
    return result


def _ensure_snapshot_table() -> None:
    """Create radar_compare_snapshots table non-destructively if missing."""
    db = get_db()
    engine = getattr(db, "_engine", None) or getattr(db, "engine", None)
    if engine is not None:
        Base.metadata.create_all(bind=engine, tables=[RadarCompareSnapshot.__table__], checkfirst=True)


def _safe_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        text = str(value).replace(",", "").replace("%", "").strip()
        if not text or text in {"-", "--", "–", "N/A", "null", "None"}:
            return None
        num = float(text)
        return num if math.isfinite(num) else None
    except (TypeError, ValueError):
        return None


def _safe_int(value: Any, default: int = 0) -> int:
    """STK-04 DSA-21: never crash on '2次' / '1.0' / inf / None.

    A leading numeric prefix is honoured ('2次' -> 2) so a unit-suffixed
    notice count still trips the regulatory gate (fail-visible).
    """
    num = _safe_float(value)
    if num is not None:
        return int(round(num))
    if isinstance(value, str):
        text = value.strip().replace(",", "")
        sign = -1 if text.startswith("-") else 1
        digits = ""
        for ch in text.lstrip("+-"):
            if ch.isdigit() or (ch == "." and "." not in digits):
                digits += ch
            else:
                break
        parsed = _safe_float(digits) if digits not in ("", ".") else None
        if parsed is not None:
            return sign * int(round(parsed))
    return default


# STK-04 fail-open matrix (ChuShi 2026-12-12 ruling A): only an explicit
# "ok" means anti-trap data ran clean; missing/unknown/partial/disabled/
# unavailable floor at WARN and are excluded from the buy list.
_AT_STATUSES = frozenset({"ok", "partial", "unavailable", "disabled", "unknown"})
_AT_SOURCE_BAD = frozenset(
    {"partial", "unavailable", "disabled", "unknown", "failed", "failure", "error", "missing", "stale"}
)


def _normalize_at_status(value: Any) -> str:
    status = str(value or "").strip().lower()
    return status if status in _AT_STATUSES else "unknown"


def _degraded_at_sources(source_status: Any) -> List[str]:
    """Matrix row 4: manual_brokers / D2 / any source failure must be
    reflected in the overall status, never hidden behind an overall ok."""
    bad: List[str] = []
    if not isinstance(source_status, dict):
        return bad
    for name, val in source_status.items():
        raw = val.get("status") if isinstance(val, dict) else val
        if str(raw or "").strip().lower() in _AT_SOURCE_BAD:
            bad.append(str(name))
    return bad


def _resolve_at_status(raw_status: Any, source_status: Any) -> str:
    """Overall status with source-failure aggregation (fail-closed)."""
    status = _normalize_at_status(raw_status)
    bad = _degraded_at_sources(source_status)
    if bad and status == "ok":
        logger.warning(
            "[RadarCompare] anti_trap overall ok but sources degraded %s; downgrading to partial",
            ",".join(sorted(bad)),
        )
        return "partial"
    return status


def _parse_trade_date_value(value: Any) -> Optional[str]:
    """Parse an explicit trade_date (YYYY-MM-DD / YYYY/MM/DD / YYYYMMDD).

    Returns None when absent/unparseable; callers must not fabricate a
    date (DSA-08) -- unknown trade_date stays unknown and is excluded
    from T+N evaluation by the existing unparseable-date skip.
    """
    text = str(value or "").strip()[:10]
    for fmt_text in (text, text.replace("/", "-")):
        try:
            return date.fromisoformat(fmt_text).isoformat()
        except ValueError:
            pass
    compact = re.sub(r"\D", "", str(value or ""))
    if len(compact) == 8:
        try:
            return date(int(compact[:4]), int(compact[4:6]), int(compact[6:8])).isoformat()
        except ValueError:
            return None
    return None


def _extract_date_from_text(text: Any) -> Optional[str]:
    """Extract YYYY-MM-DD / YYYYMMDD from a filename-like string (DSA-08)."""
    raw = str(text or "")
    m = re.search(r"(20\d{2})[-_/](\d{1,2})[-_/](\d{1,2})", raw)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            return None
    m = re.search(r"(20\d{2})(\d{2})(\d{2})", raw)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            return None
    return None


def _merge_sparkline_price(
    sparkline: List[float],
    price: Optional[float],
    *,
    quote_date: str = "",
    last_bar_date: str = "",
) -> List[float]:
    """DSA-13: append live price only for a strictly newer session date;
    same-session price replaces the tail (no duplicated today point)."""
    if price is None:
        return sparkline
    if not sparkline:
        return [round(price, 2)]
    if quote_date and last_bar_date and quote_date > last_bar_date:
        if abs(sparkline[-1] - price) > 1e-4:
            return (sparkline + [round(price, 2)])[-7:]
        return sparkline
    return sparkline[:-1] + [round(price, 2)]


def _canonical_tw_code(raw_code: Any, market_hint: Any = None) -> Optional[str]:
    text = str(raw_code or "").strip().upper()
    if not text:
        return None
    if "." in text:
        base, suffix = text.rsplit(".", 1)
        if suffix in ("TW", "TWO"):
            # Curated TWSE-listing override wins over a stale .TWO suffix
            # from the radar bridge (3529/5274/6245/6590 are TWSE-listed;
            # the bundled stock index itself maps them to .TWO). The
            # resolver is NOT consulted for these codes.
            override = TWSE_LISTED_SUFFIX_OVERRIDES.get(base)
            if override is not None and override != text:
                logger.warning(
                    "[RadarCompare] TWSE listing override: %s corrected to %s",
                    text,
                    override,
                )
                return override
            return text
        text = base
    override = TWSE_LISTED_SUFFIX_OVERRIDES.get(text)
    if override is not None:
        return override
    try:
        resolved = resolve_tw_stock_code(text)
    except Exception:
        resolved = None
    if resolved:
        return resolved.upper()
    mkt = str(market_hint or "").strip().upper()
    suffix = "TWO" if mkt == "TWO" else "TW"
    return f"{text}.{suffix}"


def _normalize_pick(raw: Dict[str, Any], rank: int, disposal_set: set[str], notice_set: set[str]) -> Optional[Dict[str, Any]]:
    raw_code = raw.get("stock_code") or raw.get("code")
    market_hint = raw.get("market")
    stock_code = _canonical_tw_code(raw_code, market_hint)
    if not stock_code:
        return None
    base = stock_code.rsplit(".", 1)[0]
    suffix = stock_code.rsplit(".", 1)[1] if "." in stock_code else "TW"
    name = str(raw.get("name") or "").strip() or get_index_stock_name(stock_code) or base
    score = _safe_float(raw.get("score"))
    return {
        "rank": _safe_int(raw.get("rank"), rank) or rank,
        "stock_code": stock_code,
        "code": base,
        "name": name,
        "market": "TWO" if suffix == "TWO" else "TW",
        "industry": str(raw.get("industry") or "").strip(),
        "recommendation": str(raw.get("recommendation") or "趨勢觀察").strip(),
        "score": round(score, 2) if score is not None else 0.0,
        "close": _safe_float(raw.get("close")),
        "pct_change": _safe_float(raw.get("pct_change")),
        "turnover_m": _safe_float(raw.get("turnover_m")),
        "volume_lots": _safe_int(raw.get("volume_lots")),
        "pe_ratio": _safe_float(raw.get("pe_ratio")),
        "pb_ratio": _safe_float(raw.get("pb_ratio")),
        "dividend_yield_pct": _safe_float(raw.get("dividend_yield_pct")),
        "rev_yoy_pct": _safe_float(raw.get("rev_yoy_pct")),
        "rev_cum_yoy_pct": _safe_float(raw.get("rev_cum_yoy_pct")),
        "foreign_5d_lots": _safe_int(raw.get("foreign_5d_lots")),
        "trust_5d_lots": _safe_int(raw.get("trust_5d_lots")),
        "dealer_5d_lots": _safe_int(raw.get("dealer_5d_lots")),
        "total_5d_lots": _safe_int(raw.get("total_5d_lots")),
        "foreign_1d_lots": _safe_int(raw.get("foreign_1d_lots")),
        "trust_1d_lots": _safe_int(raw.get("trust_1d_lots")),
        "dealer_1d_lots": _safe_int(raw.get("dealer_1d_lots")),
        "total_1d_lots": _safe_int(raw.get("total_1d_lots")),
        "chips_latest_date": str(raw.get("chips_latest_date") or "").strip(),
        "chips_windows": dict(raw.get("chips_windows") or {}) if isinstance(raw.get("chips_windows"), dict) else {},
        "chips_days": _safe_int(raw.get("chips_days")),
        "chips_daily_60d": list(raw.get("chips_daily_60d") or []) if isinstance(raw.get("chips_daily_60d"), list) else [],
        "is_cyclical": bool(raw.get("is_cyclical", False)),
        "is_inst_liquid": bool(raw.get("is_inst_liquid", False)),
        "risk_level": str(raw.get("risk_level") or "medium").strip().lower(),
        "sig_tags": list(raw.get("sig_tags") or []) if isinstance(raw.get("sig_tags"), list) else [],
        "theme_tags": list(raw.get("theme_tags") or []) if isinstance(raw.get("theme_tags"), list) else [],
        "reasons": list(raw.get("reasons") or []) if isinstance(raw.get("reasons"), list) else [],
        "is_disposal": bool(raw.get("is_disposal")) or (stock_code in disposal_set) or (base in disposal_set),
        "is_notice": bool(raw.get("is_notice")) or (stock_code in notice_set) or (base in notice_set),
        "risk_tags": list(raw.get("risk_tags") or []) if isinstance(raw.get("risk_tags"), list) else [],
        "risk_data_date": str(raw.get("risk_data_date") or "").strip() or None,
        "data_freshness": dict(raw.get("data_freshness") or {}) if isinstance(raw.get("data_freshness"), dict) else {},
        "notice_count_5d": _safe_int(raw.get("notice_count_5d")),
        "notice_count_10d": _safe_int(raw.get("notice_count_10d")),
        "notice_reasons": list(raw.get("notice_reasons") or []) if isinstance(raw.get("notice_reasons"), list) else [],
        "margin_utilization_rate": _safe_float(raw.get("margin_utilization_rate")),
        "margin_5d_change": _safe_float(raw.get("margin_5d_change")),
        "margin_balance_lots": _safe_int(raw.get("margin_balance_lots")) if raw.get("margin_balance_lots") is not None else None,
        "short_balance_lots": _safe_int(raw.get("short_balance_lots")) if raw.get("short_balance_lots") is not None else None,
        "margin_short_ratio": _safe_float(raw.get("margin_short_ratio")),
        "director_pledge_ratio": _safe_float(raw.get("director_pledge_ratio")),
        "related_pledge_ratio": _safe_float(raw.get("related_pledge_ratio")),
        "chairman_related_pledge_ratio": _safe_float(raw.get("chairman_related_pledge_ratio")),
        "foreign_5d_buy_share": _safe_float(raw.get("foreign_5d_buy_share")),
        "daytrade_ratio": _safe_float(raw.get("daytrade_ratio")),
        "upper_shadow_ratio": _safe_float(raw.get("upper_shadow_ratio")),
        "amplitude": _safe_float(raw.get("amplitude")),
        "fake_foreign_suspected": bool(raw.get("fake_foreign_suspected", False)),
        "blacklist_broker_dump": bool(raw.get("blacklist_broker_dump", False)),
        "daytrade_pump_trace": bool(raw.get("daytrade_pump_trace", False)),
        "anti_trap": dict(raw.get("anti_trap")) if isinstance(raw.get("anti_trap"), dict) else None,
        "anti_pump_dump": dict(raw.get("anti_pump_dump")) if isinstance(raw.get("anti_pump_dump"), dict) else None,
    }


def normalize_radar_import_json(data: Dict[str, Any], *, source_name: str = "tw_stock_radar") -> Dict[str, Any]:
    """Normalize radar_dsa_bridge.v1 JSON OR tw_stock_radar audit_*.json into unified bridge payload."""
    if not isinstance(data, dict):
        raise ValueError("Invalid JSON object for Radar import")

    # Format 1: Native radar_dsa_bridge.v1
    # STK-04 X-18: an unknown/missing schema_version is degraded to
    # anti_trap_status=unknown (WARN + buy-list exclusion), never silently
    # accepted just because `picks` is a list.
    _schema_version = str(data.get("schema_version") or "").strip()
    _schema_known = _schema_version == "radar_dsa_bridge.v1"
    if _schema_known or isinstance(data.get("picks"), list):
        if not _schema_known:
            logger.warning(
                "[RadarCompare] Unknown/missing schema_version %r; degrading anti_trap_status to unknown",
                _schema_version or None,
            )
        disposal_codes = [
            c for c in (_canonical_tw_code(x) for x in (data.get("disposal_codes") or [])) if c
        ]
        notice_codes = [
            c for c in (_canonical_tw_code(x) for x in (data.get("notice_codes") or [])) if c
        ]
        disp_set = set(disposal_codes) | {c.rsplit(".", 1)[0] for c in disposal_codes}
        notice_set = set(notice_codes) | {c.rsplit(".", 1)[0] for c in notice_codes}

        picks: List[Dict[str, Any]] = []
        seen = set()
        for idx, raw in enumerate(data.get("picks") or [], 1):
            if not isinstance(raw, dict):
                continue
            norm = _normalize_pick(raw, idx, disp_set, notice_set)
            if norm and norm["stock_code"] not in seen:
                seen.add(norm["stock_code"])
                picks.append(norm)

        ind_map: Dict[str, List[Dict[str, Any]]] = {}
        raw_ind = data.get("industry_top_picks")
        if isinstance(raw_ind, dict):
            for ind_name, ind_list in raw_ind.items():
                if not isinstance(ind_list, list):
                    continue
                norm_ind: List[Dict[str, Any]] = []
                for idx, raw in enumerate(ind_list, 1):
                    if isinstance(raw, dict):
                        norm = _normalize_pick(raw, idx, disp_set, notice_set)
                        if norm:
                            norm_ind.append(norm)
                if norm_ind:
                    ind_map[str(ind_name)] = norm_ind

        generated_at = str(data.get("generated_at") or datetime.now(_TAIPEI_TZ).isoformat(timespec="seconds"))
        # DSA-08/X-18: never fabricate trade_date from generated_at/import day.
        trade_date = _parse_trade_date_value(data.get("trade_date"))
        # STK-02 X-01: accept both HTML bridge `radar_watchlist` and typed JSON bridge `watchlist`
        raw_watchlist = list(data.get("radar_watchlist") or data.get("watchlist") or [])
        wl_groups = [str(g).strip() for g in (data.get("watchlist_groups") or []) if str(g).strip()]
        if not wl_groups and raw_watchlist:
            seen_g: set[str] = set()
            for wl_it in raw_watchlist:
                if not isinstance(wl_it, dict):
                    continue
                g_raw = wl_it.get("groups") or wl_it.get("group") or []
                g_seq = g_raw if isinstance(g_raw, list) else [g_raw]
                for g_name in g_seq:
                    gs = str(g_name).strip()
                    if gs and gs not in seen_g:
                        seen_g.add(gs)
                        wl_groups.append(gs)

        series_by_code = dict(data.get("radar_series_by_code") or {})
        anti_trap_map = dict(data.get("anti_trap_by_code") or {}) if isinstance(data.get("anti_trap_by_code"), dict) else {}
        for pk_at in picks:
            if isinstance(pk_at.get("anti_trap"), dict):
                sc_at = str(pk_at.get("stock_code") or "").upper()
                if sc_at and sc_at not in anti_trap_map:
                    anti_trap_map[sc_at] = dict(pk_at["anti_trap"])
        for sc_s, s_val in series_by_code.items():
            if isinstance(s_val, dict) and isinstance(s_val.get("anti_trap"), dict):
                sc_norm = _canonical_tw_code(sc_s)
                if sc_norm and sc_norm not in anti_trap_map:
                    anti_trap_map[sc_norm] = dict(s_val["anti_trap"])

        at_source_status_norm = (
            dict(data.get("anti_trap_source_status") or {})
            if isinstance(data.get("anti_trap_source_status"), dict)
            else {}
        )
        # Matrix rows 1-4: missing status -> unknown; disabled preserved;
        # manual_brokers/D2 source failure aggregates into overall.
        at_status_norm = (
            _resolve_at_status(data.get("anti_trap_status"), at_source_status_norm)
            if _schema_known
            else "unknown"
        )
        _notes = [str(n) for n in (data.get("notes") or [])]
        if not _schema_known:
            _notes.append(
                f"未知 schema_version（{_schema_version or '缺失'}）：風控狀態降級 unknown，買進清單排除"
            )
        if trade_date is None:
            _notes.append("trade_date 缺失或無法解析：標記 unknown，不進 T+N 評估")

        return {
            "schema_version": "radar_dsa_bridge.v1",
            "source": str(data.get("source") or source_name),
            "generated_at": generated_at,
            "trade_date": trade_date,
            "scope": str(data.get("scope") or "all"),
            "universe_scanned": _safe_int(data.get("universe_scanned")),
            "passed_liquidity": _safe_int(data.get("passed_liquidity")),
            "red_flag_excluded": _safe_int(data.get("red_flag_excluded")),
            "picks": picks,
            "industry_top_picks": ind_map,
            "disposal_codes": sorted(set(disposal_codes)),
            "notice_codes": sorted(set(notice_codes)),
            "notes": _notes,
            "watchlist_groups": wl_groups,
            "radar_watchlist": raw_watchlist,
            "radar_series_by_code": series_by_code,
            "watchlist_chips_60d": dict(data.get("watchlist_chips_60d") or {}) if isinstance(data.get("watchlist_chips_60d"), dict) else {},
            "watchlist_ai_notes": dict(data.get("watchlist_ai_notes") or {}) if isinstance(data.get("watchlist_ai_notes"), dict) else {},
            "anti_trap_by_code": anti_trap_map,
            "anti_trap_status": at_status_norm,
            "anti_trap_source_status": at_source_status_norm,
            "frozen_dsa_baselines": {},
        }

    # Format 2: tw_stock_radar outputs/audits/audit_YYYY-MM-DD.json (contains `screener`)
    screener = data.get("screener")
    if isinstance(screener, dict):
        disposal_codes = sorted({
            c
            for a in (screener.get("disposal_list") or [])
            if isinstance(a, dict) and a.get("is_active", True)
            for c in [_canonical_tw_code(a.get("code"), a.get("market"))]
            if c
        })
        notice_codes = sorted({
            c
            for a in (screener.get("notice_list") or [])
            if isinstance(a, dict) and a.get("is_active", True)
            for c in [_canonical_tw_code(a.get("code"), a.get("market"))]
            if c
        })
        disp_set = set(disposal_codes) | {c.rsplit(".", 1)[0] for c in disposal_codes}
        notice_set = set(notice_codes) | {c.rsplit(".", 1)[0] for c in notice_codes}

        raw_curated = (
            list(screener.get("add_picks") or [])
            + list(screener.get("hold_picks") or [])
            + list(screener.get("watch_picks") or [])
        )
        picks = []
        seen = set()
        for idx, raw in enumerate(raw_curated, 1):
            if not isinstance(raw, dict):
                continue
            norm = _normalize_pick(raw, idx, disp_set, notice_set)
            if norm and norm["stock_code"] not in seen:
                seen.add(norm["stock_code"])
                picks.append(norm)

        ind_map = {}
        raw_ind = screener.get("industry_top_picks")
        if isinstance(raw_ind, dict):
            for ind_name, ind_list in raw_ind.items():
                if not isinstance(ind_list, list):
                    continue
                norm_ind = []
                for idx, raw in enumerate(ind_list, 1):
                    if isinstance(raw, dict):
                        norm = _normalize_pick(raw, idx, disp_set, notice_set)
                        if norm:
                            norm_ind.append(norm)
                if norm_ind:
                    ind_map[str(ind_name)] = norm_ind

        generated_at = str(
            screener.get("generated_at")
            or data.get("generated_at")
            or datetime.now(_TAIPEI_TZ).isoformat(timespec="seconds")
        )
        # DSA-08/X-18: trade_date only from explicit fields, never generated_at.
        trade_date = (
            _parse_trade_date_value(data.get("trade_date"))
            or _parse_trade_date_value(screener.get("trade_date"))
            or _parse_trade_date_value(screener.get("date"))
        )
        _f2_source_status = (
            dict(data.get("anti_trap_source_status") or screener.get("anti_trap_source_status") or {})
            if isinstance(data.get("anti_trap_source_status") or screener.get("anti_trap_source_status"), dict)
            else {}
        )
        # Matrix row 1: audit JSON without an explicit status is unknown.
        _f2_at_status = _resolve_at_status(
            data.get("anti_trap_status") or screener.get("anti_trap_status"),
            _f2_source_status,
        )
        _f2_notes = [str(n) for n in (screener.get("notes") or [])]
        if trade_date is None:
            _f2_notes.append("trade_date 缺失或無法解析：標記 unknown，不進 T+N 評估")
        return {
            "schema_version": "radar_dsa_bridge.v1",
            "source": source_name,
            "generated_at": generated_at,
            "trade_date": trade_date,
            "scope": "all",
            "universe_scanned": _safe_int(screener.get("universe_scanned")),
            "passed_liquidity": _safe_int(screener.get("passed_liquidity")),
            "red_flag_excluded": _safe_int(screener.get("red_flag_excluded")),
            "picks": picks,
            "industry_top_picks": ind_map,
            "disposal_codes": disposal_codes,
            "notice_codes": notice_codes,
            "notes": _f2_notes,
            # Format 2 (audit JSON) carries no watchlist; keep the keys so
            # callers can rely on the same contract as Format 1.
            "watchlist_groups": [],
            "radar_watchlist": [],
            "anti_trap_by_code": dict(data.get("anti_trap_by_code") or {}) if isinstance(data.get("anti_trap_by_code"), dict) else {
                p["stock_code"]: p["anti_trap"] for p in picks if isinstance(p.get("anti_trap"), dict)
            },
            "radar_series_by_code": {},
            "anti_trap_status": _f2_at_status,
            "anti_trap_source_status": _f2_source_status,
            "frozen_dsa_baselines": {},
        }

    raise ValueError("Unsupported JSON schema; expected radar_dsa_bridge.v1 or tw_stock_radar audit JSON")


def normalize_radar_import_csv(csv_text: str, *, source_name: str = "tw_stock_radar_csv") -> Dict[str, Any]:
    """Parse tw_stock_radar exported CSV into unified radar_dsa_bridge.v1 payload."""
    cleaned = str(csv_text or "").lstrip("\ufeff").strip()
    if not cleaned:
        raise ValueError("CSV content is empty")
    reader = csv.DictReader(StringIO(cleaned))
    picks: List[Dict[str, Any]] = []
    seen = set()
    # DSA-08: trade_date only from an explicit CSV column or the source
    # filename; never fabricated as the import day.
    csv_trade_date: Optional[str] = _extract_date_from_text(source_name)
    for idx, row in enumerate(reader, 1):
        raw_code = (
            row.get("股票代號")
            or row.get("stock_code")
            or row.get("代號")
            or row.get("code")
            or ""
        )
        stock_code = _canonical_tw_code(raw_code)
        if not stock_code or stock_code in seen:
            continue
        seen.add(stock_code)
        if csv_trade_date is None:
            csv_trade_date = (
                _parse_trade_date_value(row.get("交易日期"))
                or _parse_trade_date_value(row.get("trade_date"))
                or _parse_trade_date_value(row.get("日期"))
                or _parse_trade_date_value(row.get("date"))
            )
        reasons_raw = str(row.get("初篩理由") or row.get("reasons") or "").strip()
        # DSA-08: 日成交額(億) is in NT$100M; turnover_m is NT$M -> x100.
        # A plain turnover_m column is already NT$M and passes through.
        _turnover_yi = _safe_float(row.get("日成交額(億)"))
        _turnover_m = (
            round(_turnover_yi * 100.0, 2)
            if _turnover_yi is not None
            else _safe_float(row.get("turnover_m"))
        )
        reasons = [r.strip() for r in reasons_raw.replace(";", "；").split("；") if r.strip()]
        norm = _normalize_pick(
            {
                "rank": _safe_int(row.get("排名"), idx),
                "stock_code": stock_code,
                "name": row.get("名稱") or row.get("股票名稱") or row.get("name"),
                "industry": row.get("官方產業") or row.get("industry") or "",
                "recommendation": row.get("初篩分級") or row.get("recommendation") or "趨勢觀察",
                "score": row.get("雷達分數") or row.get("score") or 0,
                "close": row.get("收盤") or row.get("close"),
                "pct_change": row.get("漲跌幅(%)") or row.get("pct_change"),
                "turnover_m": _turnover_m,
                "pe_ratio": row.get("PE") or row.get("pe_ratio"),
                "pb_ratio": row.get("PB") or row.get("pb_ratio"),
                "dividend_yield_pct": row.get("殖利率(%)") or row.get("dividend_yield_pct"),
                "rev_yoy_pct": row.get("月營收YoY(%)") or row.get("rev_yoy_pct"),
                "foreign_5d_lots": row.get("5日外資(張)") or row.get("foreign_5d_lots"),
                "trust_5d_lots": row.get("5日投信(張)") or row.get("trust_5d_lots"),
                "reasons": reasons,
            },
            idx,
            set(),
            set(),
        )
        if norm:
            picks.append(norm)

    if not picks:
        raise ValueError("No valid Taiwan stock rows parsed from CSV")

    _csv_notes = ["CSV 匯入無風控資料（anti_trap_status=unknown）：gate 最低 WARN、買進清單排除"]
    if csv_trade_date is None:
        _csv_notes.append("CSV trade_date 無法解析：標記 unknown，不進 T+N 評估")
    return {
        "schema_version": "radar_dsa_bridge.v1",
        "source": source_name,
        "generated_at": datetime.now(_TAIPEI_TZ).isoformat(timespec="seconds"),
        # DSA-08: None = unknown; save_radar_snapshot stores a sentinel
        # column value instead of fabricating the import day.
        "trade_date": csv_trade_date,
        "scope": "all",
        "universe_scanned": 0,
        "passed_liquidity": len(picks),
        "red_flag_excluded": 0,
        "picks": picks,
        "industry_top_picks": {},
        "disposal_codes": [],
        "notice_codes": [],
        "notes": _csv_notes,
        "watchlist_groups": [],
        "radar_watchlist": [],
        "radar_series_by_code": {},
        "anti_trap_by_code": {},
        # X-18 / matrix row 1: CSV carries no anti-trap data at all.
        "anti_trap_status": "unknown",
        "anti_trap_source_status": {},
        "frozen_dsa_baselines": {},
    }


def _freeze_current_dsa_baselines(payload: Dict[str, Any]) -> None:
    """Capture current DSA scores & entry prices on snapshot import for T+N backtest fairness."""
    picks = payload.get("picks") or []
    codes = [p["stock_code"] for p in picks if isinstance(p, dict) and p.get("stock_code")]
    if not codes:
        return
    latest_history, _ = _query_local_db_snapshot(codes)
    baselines: Dict[str, Dict[str, Any]] = dict(payload.get("frozen_dsa_baselines") or {})
    for p in picks:
        code = p["stock_code"]
        hist = _extract_history_fields(latest_history.get(code))
        if hist.get("sentiment_score") is not None:
            baselines[code] = {
                "dsa_score": hist.get("sentiment_score"),
                "dsa_action": hist.get("action"),
                "bias_ma5": hist.get("report_bias_ma5"),
                "entry_close": p.get("close"),
                "captured_at": datetime.now(_TAIPEI_TZ).isoformat(timespec="seconds"),
            }
    payload["frozen_dsa_baselines"] = baselines


def save_radar_snapshot(payload: Dict[str, Any], *, source_label: Optional[str] = None) -> Dict[str, Any]:
    """Persist normalized Radar snapshot in SQLite (isolated from .env STOCK_LIST)."""
    _ensure_snapshot_table()
    _freeze_current_dsa_baselines(payload)

    # DSA-08: an unknown trade_date is stored as the unparseable sentinel
    # "0000-00-00" (freshness gate flags it stale, T+N skips it, and it
    # sorts oldest so it never hijacks the active snapshot) -- never
    # fabricated as the import day. Payload trade_date stays None.
    trade_date = _parse_trade_date_value(payload.get("trade_date")) or "0000-00-00"
    scope = str(payload.get("scope") or "all")[:64]
    source_name = str(source_label or payload.get("source") or "tw_stock_radar")[:128]
    picks = payload.get("picks") or []
    if not picks:
        raise ValueError("Radar snapshot contains 0 picks")

    db = get_db()
    with db.session_scope() as session:
        # Upsert when same trade_date + scope + source_name is re-imported on the same day.
        existing = (
            session.query(RadarCompareSnapshot)
            .filter(
                RadarCompareSnapshot.trade_date == trade_date,
                RadarCompareSnapshot.scope == scope,
                RadarCompareSnapshot.source_name == source_name,
            )
            .order_by(desc(RadarCompareSnapshot.created_at))
            .first()
        )
        if existing is not None:
            # Preserve previously frozen baselines while adding any new ones.
            try:
                old_payload = json.loads(existing.payload_json)
                merged_baselines = dict(old_payload.get("frozen_dsa_baselines") or {})
                merged_baselines.update(payload.get("frozen_dsa_baselines") or {})
                payload["frozen_dsa_baselines"] = merged_baselines
            except Exception:
                pass
            existing.universe_scanned = _safe_int(payload.get("universe_scanned"))
            existing.passed_liquidity = _safe_int(payload.get("passed_liquidity"))
            existing.red_flag_excluded = _safe_int(payload.get("red_flag_excluded"))
            existing.pick_count = len(picks)
            existing.payload_json = json.dumps(payload, ensure_ascii=False)
            existing.created_at = datetime.now()
            snapshot_id = existing.snapshot_id
        else:
            snapshot_id = f"radar_{trade_date.replace('-', '')}_{uuid.uuid4().hex[:8]}"
            row = RadarCompareSnapshot(
                snapshot_id=snapshot_id,
                trade_date=trade_date,
                source_name=source_name,
                scope=scope,
                universe_scanned=_safe_int(payload.get("universe_scanned")),
                passed_liquidity=_safe_int(payload.get("passed_liquidity")),
                red_flag_excluded=_safe_int(payload.get("red_flag_excluded")),
                pick_count=len(picks),
                payload_json=json.dumps(payload, ensure_ascii=False),
            )
            session.add(row)

    logger.info(
        "[RadarCompare] Saved snapshot %s (date=%s, scope=%s, picks=%d, source=%s)",
        snapshot_id,
        trade_date,
        scope,
        len(picks),
        source_name,
    )
    return {
        "snapshot_id": snapshot_id,
        "trade_date": trade_date,
        "source_name": source_name,
        "scope": scope,
        "pick_count": len(picks),
        "universe_scanned": _safe_int(payload.get("universe_scanned")),
        "disposal_count": len(payload.get("disposal_codes") or []),
        "notice_count": len(payload.get("notice_codes") or []),
    }


def extract_radar_bridge_from_html(
    html_text: str,
    *,
    source_name: str = "tw_stock_radar_pages",
) -> Dict[str, Any]:
    """Reconstruct a normalized radar_dsa_bridge.v1 payload from tw_stock_radar HTML report."""
    bridge_raw = parse_radar_html_to_bridge_raw(html_text, source_name=source_name)
    return normalize_radar_import_json(bridge_raw, source_name=source_name)


def fetch_remote_radar_bridge(
    url: str = DEFAULT_RADAR_PAGES_URL,
    *,
    timeout: float = 20.0,
) -> Dict[str, Any]:
    """Fetch and normalize Radar Top 100 bridge data from a GitHub Pages HTML or JSON URL."""
    target = str(url or DEFAULT_RADAR_PAGES_URL).strip()
    if not target:
        target = DEFAULT_RADAR_PAGES_URL

    parsed = urlparse(target)
    if parsed.scheme in {"http", "https"}:
        req = Request(
            target,
            headers={
                "User-Agent": _REMOTE_USER_AGENT,
                "Accept": "application/json, text/html;q=0.9, */*;q=0.8",
            },
        )
        with urlopen(req, timeout=max(5.0, float(timeout))) as resp:
            content_type = str(resp.headers.get("Content-Type") or "").lower()
            raw_bytes = resp.read()
        text = raw_bytes.decode("utf-8", errors="replace")
        source_label = f"remote:{parsed.netloc}{parsed.path.rstrip('/') or '/'}"
    else:
        local_path = Path(parsed.path if parsed.scheme == "file" else target)
        if not local_path.is_file():
            raise FileNotFoundError(f"Radar bridge source not found: {target}")
        content_type = "application/json" if local_path.suffix.lower() == ".json" else "text/html"
        text = local_path.read_text(encoding="utf-8", errors="replace")
        source_label = f"file:{local_path.name}"

    stripped = text.lstrip("\ufeff \t\r\n")
    if "json" in content_type or stripped.startswith("{"):
        data = json.loads(stripped)
        return normalize_radar_import_json(data, source_name=source_label)

    if stripped.lower().startswith(("<!doctype", "<html")) or "SCREENER_INDUSTRIES" in text:
        return extract_radar_bridge_from_html(text, source_name=source_label)

    if target.lower().endswith(".csv"):
        return normalize_radar_import_csv(text, source_name=source_label)

    raise ValueError(f"Unsupported Radar payload format from {target}")


def _prev_weekday(d: date) -> date:
    cur = d - timedelta(days=1)
    while cur.weekday() >= 5:
        cur -= timedelta(days=1)
    return cur


def _count_weekdays_between(older: date, newer: date) -> int:
    if older >= newer:
        return 0
    cnt = 0
    cur = older + timedelta(days=1)
    while cur <= newer:
        if cur.weekday() < 5:
            cnt += 1
        cur += timedelta(days=1)
    return cnt


def evaluate_radar_snapshot_freshness(
    snapshot_trade_date: Optional[str],
    *,
    now_tpe: Optional[datetime] = None,
    run_label: str = "",
    sync_failed: bool = False,
) -> Dict[str, Any]:
    """Deterministic trade_date freshness gate for Radar snapshots (STK-02 X-03 / DSA-12).

    - Post-close afternoon sessions (>= 15:00 Asia/Taipei on weekdays, or label contains '盤後'):
      expect today's trading date; consuming previous trading day marks stale.
    - Morning/intraday sessions (< 15:00 Asia/Taipei on weekdays):
      expect previous weekday (T-1); lag > 1 weekday marks stale.
    - Weekends: expect Friday.
    """
    now = now_tpe or datetime.now(_TAIPEI_TZ)
    if now.tzinfo is None:
        now = now.replace(tzinfo=_TAIPEI_TZ)
    today = now.date()
    is_afternoon = (today.weekday() < 5 and now.hour >= 15) or ("盤後" in str(run_label or ""))
    if today.weekday() == 5:
        expected = today - timedelta(days=1)
    elif today.weekday() == 6:
        expected = today - timedelta(days=2)
    elif is_afternoon:
        expected = today
    else:
        expected = _prev_weekday(today)

    snap_str = str(snapshot_trade_date or "").strip()[:10]
    try:
        snap_d = date.fromisoformat(snap_str)
    except ValueError:
        return {
            "is_stale": True,
            "expected_trade_date": expected.isoformat(),
            "snapshot_trade_date": snap_str,
            "weekday_lag": 99,
            "sync_failed": bool(sync_failed),
            "reason": "Radar 快照缺少有效 trade_date",
        }

    lag = _count_weekdays_between(snap_d, expected)
    is_stale = False
    reason = ""
    if lag >= 2:
        is_stale = True
        reason = f"Radar 快照落後 {lag} 個交易日（快照 {snap_str}，預期 {expected.isoformat()}）"
    elif is_afternoon and lag >= 1:
        is_stale = True
        reason = f"盤後場次仍沿用舊交易日 Radar 快照（快照 {snap_str}，預期當日 {expected.isoformat()}）"
    elif sync_failed and lag >= 1:
        is_stale = True
        reason = f"遠端 Radar 同步失敗且本機快照已過期（快照 {snap_str}，預期 {expected.isoformat()}）"

    return {
        "is_stale": is_stale,
        "expected_trade_date": expected.isoformat(),
        "snapshot_trade_date": snap_str,
        "weekday_lag": lag,
        "sync_failed": bool(sync_failed),
        "reason": reason,
    }


def sync_remote_radar_snapshot(
    url: Optional[str] = None,
    *,
    timeout: float = 20.0,
) -> Dict[str, Any]:
    """Download Radar Top 100 from GitHub Pages (HTML or JSON) and save into SQLite."""
    target_url = str(url or os.getenv("RADAR_PAGES_URL") or DEFAULT_RADAR_PAGES_URL).strip()
    payload = fetch_remote_radar_bridge(target_url, timeout=timeout)
    meta = save_radar_snapshot(payload, source_label=payload.get("source") or "tw_stock_radar_pages")
    meta["source_url"] = target_url
    return meta


def find_latest_local_radar_file(outputs_dir: Optional[str] = None) -> Optional[Path]:
    """Locate the newest tw_stock_radar bridge export or audit JSON on local disk."""
    candidate_dirs: List[Path] = []
    if outputs_dir:
        candidate_dirs.append(Path(outputs_dir))
    elif os.getenv("RADAR_EXPORT_DIR"):
        candidate_dirs.append(Path(os.getenv("RADAR_EXPORT_DIR") or ""))
    else:
        resolved = resolve_radar_outputs_dir()
        if resolved is not None:
            candidate_dirs.append(resolved)

    base = next((p for p in candidate_dirs if p.exists()), None)
    if base is None:
        return None

    candidates: List[Path] = []
    exports_dir = base / "exports"
    if exports_dir.is_dir():
        latest_fixed = exports_dir / "radar_screener_latest.json"
        if latest_fixed.is_file():
            candidates.append(latest_fixed)
        candidates.extend(sorted(exports_dir.glob("radar_screener_*.json"), key=lambda p: p.stat().st_mtime, reverse=True))

    audits_dir = base / "audits"
    if audits_dir.is_dir():
        candidates.extend(sorted(audits_dir.glob("audit_*.json"), key=lambda p: p.stat().st_mtime, reverse=True))

    # Deduplicate and pick newest mtime file that parses with >= 1 pick.
    unique_paths = sorted(set(candidates), key=lambda p: p.stat().st_mtime, reverse=True)
    for path in unique_paths:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            norm = normalize_radar_import_json(raw)
            if norm.get("picks"):
                return path
        except Exception:
            continue
    return None


def sync_latest_local_radar(outputs_dir: Optional[str] = None) -> Dict[str, Any]:
    """One-click sync from local tw_stock_radar outputs folder."""
    target = find_latest_local_radar_file(outputs_dir)
    if target is None:
        base_str = outputs_dir or os.getenv("RADAR_EXPORT_DIR") or _DEFAULT_RADAR_OUTPUTS_DIR
        raise FileNotFoundError(
            f"在 {base_str} 找不到有效的 tw_stock_radar 匯出檔或審計檔，請先執行雷達掃描或改用手動上傳 JSON。"
        )
    raw = json.loads(target.read_text(encoding="utf-8"))
    payload = normalize_radar_import_json(raw, source_name=f"local:{target.name}")
    meta = save_radar_snapshot(payload, source_label=f"local:{target.name}")
    meta["file_path"] = str(target)
    return meta


def list_radar_snapshots(limit: int = 30) -> List[Dict[str, Any]]:
    _ensure_snapshot_table()
    db = get_db()
    with db.session_scope() as session:
        rows = (
            session.query(RadarCompareSnapshot)
            .order_by(desc(RadarCompareSnapshot.trade_date), desc(RadarCompareSnapshot.created_at))
            .limit(limit)
            .all()
        )
        return [
            {
                "snapshot_id": r.snapshot_id,
                "trade_date": r.trade_date,
                "source_name": r.source_name,
                "scope": r.scope,
                "pick_count": r.pick_count,
                "universe_scanned": r.universe_scanned,
                "passed_liquidity": r.passed_liquidity,
                "red_flag_excluded": r.red_flag_excluded,
                "created_at": r.created_at.isoformat(timespec="seconds") if r.created_at else None,
            }
            for r in rows
        ]


def compute_dual_engine_metrics(
    *,
    radar_score: Optional[float],
    dsa_score: Optional[int],
    dsa_action: Optional[str],
    bias_ma5: Optional[float],
    is_disposal: bool,
    is_regulatory_block: bool = False,
    radar_weight: float = 0.5,
) -> Tuple[Optional[float], str, str]:
    """Deterministic dual-engine consensus score & 4-bucket classification."""
    rw = max(0.0, min(1.0, float(radar_weight)))
    dw = 1.0 - rw

    if is_disposal or is_regulatory_block:
        raw_base = (
            (rw * radar_score + dw * float(dsa_score))
            if (radar_score is not None and dsa_score is not None)
            else (radar_score if radar_score is not None else float(dsa_score or 0))
        )
        capped = round(max(0.0, min(35.0, raw_base - 30.0)), 1)
        label = "官方處置排雷警示" if is_disposal else "官方注意警戒排雷（BLOCK）"
        return capped, "veto_disposal", label

    if radar_score is not None and dsa_score is not None:
        base = rw * float(radar_score) + dw * float(dsa_score)
        not_overheated = bias_ma5 is None or bias_ma5 <= 5.0
        synergy = 5.0 if (radar_score >= 65.0 and (dsa_score >= 58 or dsa_action == "buy") and not_overheated) else 0.0
        overheat_penalty = -6.0 if (bias_ma5 is not None and bias_ma5 > 6.0) else 0.0
        consensus = round(max(0.0, min(100.0, base + synergy + overheat_penalty)), 1)

        if radar_score >= 65.0 and (dsa_score >= 58 or dsa_action == "buy") and not_overheated:
            return consensus, "s_consensus", "雙引擎高度共識"
        if radar_score >= 65.0:
            if bias_ma5 is not None and bias_ma5 > 5.0:
                return consensus, "radar_strong_overheated", "財報強・乖離過熱等回踩"
            return consensus, "radar_strong_overheated", "財報強・DSA 暫觀望"
        return consensus, "neutral_overlap", "雙引擎一般重疊"

    if radar_score is not None:
        return None, "pending_dsa", "待 DSA 深度覆核"

    if dsa_score is not None:
        return None, "dsa_strong_only", "僅 DSA 強勢・未入前百"

    return None, "pending_dsa", "待覆核"


def compute_price_up_streak(
    bars: Sequence[StockDaily],
    *,
    live_change_pct: Optional[float] = None,
    live_date: Optional[str] = None,
) -> Optional[int]:
    """Count consecutive trailing trading days with strictly positive daily gain (pct_chg > 0)."""
    changes: List[Tuple[Optional[str], float]] = []
    prev_close: Optional[float] = None
    for bar in bars:
        bar_date = bar.date.isoformat() if getattr(bar, "date", None) is not None else None
        pct = _safe_float(getattr(bar, "pct_chg", None))
        close_val = _safe_float(getattr(bar, "close", None))
        if pct is None and close_val is not None and prev_close is not None and prev_close > 0:
            pct = ((close_val - prev_close) / prev_close) * 100.0
        if close_val is not None and close_val > 0:
            prev_close = close_val
        if pct is not None:
            changes.append((bar_date, pct))

    if live_change_pct is not None:
        if not changes:
            changes.append((live_date, live_change_pct))
        else:
            last_d = changes[-1][0]
            if live_date and last_d and live_date == last_d:
                changes[-1] = (live_date, live_change_pct)
            elif not live_date or not last_d or live_date > last_d:
                changes.append((live_date, live_change_pct))

    if not changes:
        return None

    streak = 0
    for _, chg in reversed(changes):
        if chg > 0:
            streak += 1
        else:
            break
    return streak


def compute_risk_reward_and_distance(
    *,
    price: Optional[float],
    ideal_buy: Optional[float],
    stop_loss: Optional[float],
    take_profit: Optional[float],
) -> Tuple[Optional[float], Optional[float]]:
    """Compute Risk/Reward ratio ((take_profit - ref) / (ref - stop_loss)) & distance to ideal buy (%)."""
    dist_pct: Optional[float] = None
    if price is not None and ideal_buy is not None and ideal_buy > 0:
        dist_pct = round(((price - ideal_buy) / ideal_buy) * 100.0, 2)

    ref = price if (price is not None and price > 0) else ideal_buy
    rr_ratio: Optional[float] = None
    if ref is not None and stop_loss is not None and take_profit is not None:
        risk = ref - stop_loss
        reward = take_profit - ref
        if risk > 0:
            rr_ratio = round(reward / risk, 2)
    return rr_ratio, dist_pct


def evaluate_orange_breakthrough(
    *,
    price_up_streak: Optional[int],
    radar_score: Optional[float],
    is_disposal: bool,
    is_blocked: bool = False,
    risk_reward_ratio: Optional[float],
    rev_yoy: Optional[float],
    rev_cum_yoy: Optional[float],
) -> Dict[str, Any]:
    """Evaluate the 5-criteria Orange Breakthrough card highlight (all 5 met -> orange border)."""
    c1 = price_up_streak is not None and price_up_streak >= 3
    c2 = radar_score is not None and radar_score >= 70.0 and not is_disposal and not is_blocked
    c3 = risk_reward_ratio is not None and risk_reward_ratio > 1.0
    c4 = rev_yoy is not None and rev_yoy >= 30.0
    c5 = rev_cum_yoy is not None and rev_cum_yoy >= 20.0
    checks = {
        "price_up_three_days": c1,
        "healthy_quality": c2,
        "rr_above_one": c3,
        "rev_yoy_thirty": c4,
        "rev_cum_yoy_twenty": c5,
    }
    score = sum(1 for v in checks.values() if v)
    return {
        "orange_highlight": score == 5,
        "orange_score": score,
        "orange_checks": checks,
    }


def build_dual_engine_comparison(
    *,
    snapshot_id: Optional[str] = None,
    radar_weight: float = 0.5,
    industry_filter: str = "all",
    watchlist_codes: Sequence[str] = (),
    force_refresh_quotes: bool = False,
) -> Dict[str, Any]:
    """Build full Dual-Engine Comparison & Super-Selected Top 35 payload."""
    _ensure_snapshot_table()
    snapshots = list_radar_snapshots(limit=30)
    local_file = find_latest_local_radar_file()

    db = get_db()
    snap_row: Optional[RadarCompareSnapshot] = None
    with db.session_scope() as session:
        if snapshot_id:
            snap_row = (
                session.query(RadarCompareSnapshot)
                .filter(RadarCompareSnapshot.snapshot_id == snapshot_id)
                .first()
            )
        if snap_row is None:
            snap_row = (
                session.query(RadarCompareSnapshot)
                .order_by(desc(RadarCompareSnapshot.trade_date), desc(RadarCompareSnapshot.created_at))
                .first()
            )
        if snap_row is not None:
            session.expunge(snap_row)

    if snap_row is None:
        return {
            "has_snapshot": False,
            "local_radar_detected": local_file is not None,
            "local_radar_path": str(local_file) if local_file else None,
            "snapshots": snapshots,
            "active_snapshot": None,
            "radar_weight": radar_weight,
            "available_industries": [],
            "summary": {
                "radar_total": 0,
                "dsa_covered": 0,
                "pending_dsa": 0,
                "s_consensus_count": 0,
                "overheated_count": 0,
                "dsa_only_count": 0,
                "veto_count": 0,
                "top35_count": 0,
                "top100_count": 0,
                "orange_highlight_count": 0,
                "near_orange_count": 0,
                "inst_buy_streak_count": 0,
                "inst_sell_streak_count": 0,
                "running_tasks": 0,
            },
            "pending_radar_top35_codes": [],
            "pending_radar_top100_codes": [],
            "pending_radar_all_codes": [],
            "industry_top_picks": {},
            "top35": [],
            "top100": [],
            "all_items": [],
        }

    payload = json.loads(snap_row.payload_json)
    ind_top_map: Dict[str, List[Dict[str, Any]]] = payload.get("industry_top_picks") or {}
    available_industries = sorted(ind_top_map.keys())
    if industry_filter and industry_filter != "all" and industry_filter in ind_top_map:
        active_picks = list(ind_top_map[industry_filter])
    else:
        active_picks = list(payload.get("picks") or [])

    disposal_codes = set(payload.get("disposal_codes") or [])
    notice_codes = set(payload.get("notice_codes") or [])
    disposal_bases = {c.rsplit(".", 1)[0] for c in disposal_codes}
    notice_bases = {c.rsplit(".", 1)[0] for c in notice_codes}

    radar_by_code: Dict[str, Dict[str, Any]] = {}
    for p in active_picks:
        code = str(p.get("stock_code") or "").upper()
        if code:
            radar_by_code[code] = p

    wl_clean = [str(c).strip().upper() for c in watchlist_codes if str(c).strip()]
    wl_keys = {watchlist_match_key(c) for c in wl_clean}
    union_codes = list(dict.fromkeys(list(radar_by_code.keys()) + wl_clean))

    # Runtime guard: one base code must never enter the union under two
    # suffixes (e.g. 3529.TW from the watchlist vs 3529.TWO from a stale
    # radar bridge). Collapse to the canonical code and re-key its radar
    # pick so no stock is analyzed twice or shown as a twin.
    _base_groups: Dict[str, List[str]] = {}
    for _uc in union_codes:
        _base_groups.setdefault(_uc.rsplit(".", 1)[0], []).append(_uc)
    for _base, _codes in _base_groups.items():
        _distinct = sorted(set(_codes))
        if len(_distinct) < 2:
            continue
        _canonical = _canonical_tw_code(_base) or _distinct[0]
        logger.warning(
            "[RadarCompare] Suffix conflict for %s: %s; keeping %s",
            _base,
            _distinct,
            _canonical,
        )
        for _old in _distinct:
            if _old == _canonical:
                continue
            if _old in radar_by_code:
                radar_by_code.setdefault(_canonical, radar_by_code.pop(_old))
            union_codes = [u for u in union_codes if u != _old]
        if _canonical not in union_codes:
            union_codes.append(_canonical)

    # Batch load DSA AnalysisHistory, StockDaily (MA5/sparkline), live TWSE MIS quotes,
    # and whole-market consecutive Three-Institutional buy/sell streaks in parallel!
    latest_history, daily_bars = _query_local_db_snapshot(union_codes)
    tw_union = [c for c in union_codes if c.endswith((".TW", ".TWO"))]
    quotes_map: Dict[str, Dict[str, Any]] = {}
    inst_streaks_map: Dict[str, Dict[str, Any]] = {}
    if tw_union:
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="radar_cmp_batch_") as pool:
            f_quotes = pool.submit(
                fetch_tw_mis_realtime_batch,
                tw_union,
                timeout=6.0,
                force_refresh=force_refresh_quotes,
            )
            f_inst = pool.submit(
                get_tw_institutional_streaks,
                target_days=8,
                timeout=6.0,
                force_refresh=force_refresh_quotes,
            )
            try:
                quotes_map = f_quotes.result(timeout=9.0) or {}
            except Exception as exc:
                logger.debug("[RadarCompare] Realtime quote batch failed: %s", exc)
            try:
                inst_streaks_map = f_inst.result(timeout=14.0) or {}
            except Exception as exc:
                logger.debug("[RadarCompare] Institutional streak batch failed: %s", exc)

    # Also backfill snapshot's frozen DSA baselines for newly covered stocks on same/latest snapshot
    frozen_baselines: Dict[str, Dict[str, Any]] = dict(payload.get("frozen_dsa_baselines") or {})
    radar_series_by_code: Dict[str, Dict[str, Any]] = dict(payload.get("radar_series_by_code") or {})
    anti_trap_by_code: Dict[str, Dict[str, Any]] = dict(payload.get("anti_trap_by_code") or {}) if isinstance(payload.get("anti_trap_by_code"), dict) else {}
    baselines_dirty = False

    active_task_map: Dict[str, Dict[str, Any]] = {}
    running_tasks = 0
    try:
        for task in get_task_queue().list_pending_tasks():
            k = str(task.stock_code or "").strip().upper()
            if task.status in (TaskStatus.PENDING, TaskStatus.PROCESSING):
                running_tasks += 1
                active_task_map[k] = {
                    "task_status": task.status.value,
                    "task_progress": int(task.progress or 0),
                    "task_message": task.message,
                }
    except Exception:
        pass

    all_items: List[Dict[str, Any]] = []
    pending_radar_codes: List[str] = []

    for code in union_codes:
        r_pick = radar_by_code.get(code)
        hist = _extract_history_fields(latest_history.get(code))
        in_wl = watchlist_match_key(code) in wl_keys

        # For non-Radar watchlist items, include them only when DSA gives a notable bullish/strong signal (>=58 or buy)
        # so the Divergence Radar clearly surfaces DSA-only strong ideas without cluttering the list.
        if r_pick is None:
            if not (
                hist.get("sentiment_score") is not None
                and (hist.get("sentiment_score") >= 58 or hist.get("action") == "buy")
            ):
                continue

        base_code = code.rsplit(".", 1)[0]
        r_series = radar_series_by_code.get(code) or {}
        quote = quotes_map.get(code) or {}
        bars = daily_bars.get(code) or []
        sparkline = [round(float(b.close), 2) for b in bars[-7:] if b.close is not None]
        if not sparkline and isinstance(r_series.get("sparkline"), list):
            sparkline = [round(float(x), 2) for x in r_series["sparkline"][-7:] if _safe_float(x) is not None]
        latest_bar = bars[-1] if bars else None
        ma5 = _safe_float(getattr(latest_bar, "ma5", None))
        if ma5 is None and r_series:
            ma5 = _safe_float(r_series.get("ma5"))
        if ma5 is None and len(sparkline) >= 5:
            ma5 = round(sum(sparkline[-5:]) / 5.0, 2)

        price = _safe_float(quote.get("price"))
        change_pct = _safe_float(quote.get("change_pct"))
        # DSA-13: change_pct == 0.0 is a legitimate flat day; only a
        # missing (None) value may fall back to an older source.
        if price is None and r_series:
            price = _safe_float(r_series.get("close"))
            if change_pct is None:
                change_pct = _safe_float(r_series.get("pct_change"))
        elif change_pct is None and r_series:
            change_pct = _safe_float(r_series.get("pct_change"))
        if price is None and r_pick is not None:
            price = _safe_float(r_pick.get("close"))
            if change_pct is None:
                change_pct = _safe_float(r_pick.get("pct_change"))
        if price is None and latest_bar is not None and latest_bar.close is not None:
            price = round(float(latest_bar.close), 2)
            if change_pct is None:
                change_pct = _safe_float(latest_bar.pct_chg)

        sparkline = _merge_sparkline_price(
            sparkline,
            price,
            quote_date=str(quote.get("date") or "").strip()[:10],
            last_bar_date=(
                str(getattr(latest_bar, "date", "") or "")[:10] if latest_bar is not None else ""
            ),
        )

        bias_ma5 = hist.get("report_bias_ma5")
        if price is not None and ma5 is not None and ma5 > 0:
            bias_ma5 = round(((price - ma5) / ma5) * 100.0, 2)
        elif bias_ma5 is None and r_series:
            bias_ma5 = _safe_float(r_series.get("bias_ma5"))

        is_disposal = bool(
            (r_pick and r_pick.get("is_disposal"))
            or code in disposal_codes
            or base_code in disposal_bases
        )
        is_notice = bool(
            (r_pick and r_pick.get("is_notice"))
            or code in notice_codes
            or base_code in notice_bases
        )
        at_raw = (
            (r_pick.get("anti_trap") if (r_pick and isinstance(r_pick.get("anti_trap"), dict)) else None)
            or (anti_trap_by_code.get(code) if isinstance(anti_trap_by_code.get(code), dict) else None)
            or (anti_trap_by_code.get(base_code) if isinstance(anti_trap_by_code.get(base_code), dict) else None)
            or (r_series.get("anti_trap") if (isinstance(r_series, dict) and isinstance(r_series.get("anti_trap"), dict)) else None)
        )
        notice_count_5d = max(
            _safe_int(r_pick.get("notice_count_5d")) if r_pick else 0,
            _safe_int(at_raw.get("notice_count_5d")) if isinstance(at_raw, dict) else 0,
        )
        notice_count_10d = max(
            notice_count_5d,
            _safe_int(r_pick.get("notice_count_10d")) if r_pick else 0,
            _safe_int(at_raw.get("notice_count_10d")) if isinstance(at_raw, dict) else 0,
        )

        radar_score = _safe_float(r_pick.get("score")) if r_pick else None
        # If Radar's full watchlist telemetry (STOCK_SERIES) reports a lower composite score or weak momentum,
        # align radar_score with the true composite score so falling stocks aren't inflated by screener-only score.
        series_composite = _safe_float(r_series.get("radar_composite_score")) if r_series else None
        if series_composite is not None:
            if radar_score is None:
                radar_score = round(series_composite, 1)
            elif series_composite < radar_score:
                radar_score = round(series_composite, 1)
        dsa_score = hist.get("sentiment_score")
        dsa_action = hist.get("action")

        if r_pick is not None and dsa_score is None:
            pending_radar_codes.append(code)

        if r_pick is not None and dsa_score is not None and code not in frozen_baselines:
            frozen_baselines[code] = {
                "dsa_score": dsa_score,
                "dsa_action": dsa_action,
                "bias_ma5": bias_ma5,
                "entry_close": r_pick.get("close") or price,
                "captured_at": datetime.now(_TAIPEI_TZ).isoformat(timespec="seconds"),
            }
            baselines_dirty = True

        # STK-03 X-09 / X-10: extract anti_trap flags with key-presence check & detect non-disposal REGULATORY_ALERT BLOCK
        if isinstance(at_raw, dict) and "risk_tags" in at_raw and isinstance(at_raw.get("risk_tags"), list):
            resolved_at_flags = list(at_raw["risk_tags"])
        elif isinstance(r_pick, dict) and "risk_tags" in r_pick and isinstance(r_pick.get("risk_tags"), list):
            resolved_at_flags = list(r_pick["risk_tags"])
        elif isinstance(at_raw, dict) and isinstance(at_raw.get("flags"), list):
            resolved_at_flags = list(at_raw["flags"])
        else:
            resolved_at_flags = []
        resolved_at_sev = str(at_raw.get("severity") or "none").strip().lower() if isinstance(at_raw, dict) else "none"
        is_reg_block = bool(
            is_disposal
            or notice_count_5d >= 2
            or notice_count_10d >= 2
            or ("REGULATORY_ALERT" in resolved_at_flags)
            or resolved_at_sev == "block"
        )

        consensus_score, tier, tier_label = compute_dual_engine_metrics(
            radar_score=radar_score,
            dsa_score=dsa_score,
            dsa_action=dsa_action,
            bias_ma5=bias_ma5,
            is_disposal=is_disposal,
            is_regulatory_block=is_reg_block,
            radar_weight=radar_weight,
        )

        # Consecutive institutional net buy/sell streak ('連2'..'連6+', '跑2'..'跑6+')
        inst_info = inst_streaks_map.get(code) or {}
        inst_streak_days: Optional[int] = (
            int(inst_info["total_streak"]) if "total_streak" in inst_info else None
        )
        inst_streak_label: Optional[str] = (
            inst_info.get("streak_label")
            if "streak_label" in inst_info
            else format_inst_streak_label(inst_streak_days)
        )

        # Consecutive price up days ('連三日漲' check)
        live_quote_date = str(quote.get("date") or "").strip()[:10] or None
        price_up_streak = compute_price_up_streak(
            bars,
            live_change_pct=_safe_float(quote.get("change_pct")),
            live_date=live_quote_date,
        )

        # Risk/Reward ratio & distance to ideal buy
        risk_reward_ratio, distance_to_ideal_buy_pct = compute_risk_reward_and_distance(
            price=price,
            ideal_buy=hist.get("ideal_buy"),
            stop_loss=hist.get("stop_loss"),
            take_profit=hist.get("take_profit"),
        )

        rev_yoy_val = _safe_float(r_pick.get("rev_yoy_pct")) if r_pick else None
        rev_cum_yoy_val = _safe_float(r_pick.get("rev_cum_yoy_pct")) if r_pick else None
        orange_meta = evaluate_orange_breakthrough(
            price_up_streak=price_up_streak,
            radar_score=radar_score,
            is_disposal=is_disposal,
            is_blocked=is_reg_block,
            risk_reward_ratio=risk_reward_ratio,
            rev_yoy=rev_yoy_val,
            rev_cum_yoy=rev_cum_yoy_val,
        )

        radar_foreign_5d = (
            _safe_int(r_pick.get("foreign_5d_lots"))
            if r_pick is not None
            else (int(inst_info["foreign_5d_lots"]) if "foreign_5d_lots" in inst_info else None)
        )
        radar_trust_5d = (
            _safe_int(r_pick.get("trust_5d_lots"))
            if r_pick is not None
            else (int(inst_info["trust_5d_lots"]) if "trust_5d_lots" in inst_info else None)
        )

        stock_name = (
            (str(r_pick.get("name") or "").strip() if r_pick else "")
            or str(quote.get("name") or "").strip()
            or str(hist.get("stock_name") or "").strip()
            or get_index_stock_name(code)
            or base_code
        )
        links = build_tw_external_links(code)
        task_info = active_task_map.get(code) or {}

        all_items.append({
            "stock_code": code,
            "base_code": base_code,
            "stock_name": stock_name,
            "market_badge": "上櫃" if code.endswith(".TWO") else "上市",
            "in_personal_watchlist": in_wl,
            "price": price,
            "change_pct": change_pct,
            "sparkline": sparkline,
            # Institutional & price streaks + Risk/Reward + Orange Breakthrough
            "inst_streak_days": inst_streak_days,
            "inst_streak_label": inst_streak_label,
            "price_up_streak": price_up_streak,
            "risk_reward_ratio": risk_reward_ratio,
            "distance_to_ideal_buy_pct": distance_to_ideal_buy_pct,
            "orange_highlight": orange_meta["orange_highlight"],
            "orange_score": orange_meta["orange_score"],
            "orange_checks": orange_meta["orange_checks"],
            # Consensus
            "consensus_score": consensus_score,
            "consensus_tier": tier,
            "consensus_label": tier_label,
            "is_disposal": is_disposal,
            "is_notice": is_notice,
            "notice_count_5d": notice_count_5d,
            "notice_count_10d": notice_count_10d,
            "anti_trap": at_raw,
            "anti_trap_status": _resolve_at_status(
                payload.get("anti_trap_status"), payload.get("anti_trap_source_status")
            ),
            "anti_trap_flags": resolved_at_flags,
            "anti_trap_severity": resolved_at_sev,
            "anti_trap_summary": str(at_raw.get("summary") or "") if isinstance(at_raw, dict) else "",
            "anti_trap_reasons": list(at_raw.get("reasons") or []) if isinstance(at_raw, dict) else [],
            "anti_trap_badges": list(at_raw.get("badges") or []) if isinstance(at_raw, dict) else [],
            "anti_pump_dump": dict(at_raw.get("anti_pump_dump") or {}) if isinstance(at_raw, dict) and isinstance(at_raw.get("anti_pump_dump"), dict) else None,
            # Radar fields
            "in_radar": r_pick is not None,
            "radar_rank": _safe_int(r_pick.get("rank")) if r_pick else None,
            "radar_score": radar_score,
            "radar_recommendation": str(r_pick.get("recommendation") or "") if r_pick else None,
            "radar_industry": str(r_pick.get("industry") or "") if r_pick else None,
            "radar_pe": _safe_float(r_pick.get("pe_ratio")) if r_pick else None,
            "radar_pb": _safe_float(r_pick.get("pb_ratio")) if r_pick else None,
            "radar_yield": _safe_float(r_pick.get("dividend_yield_pct")) if r_pick else None,
            "radar_rev_yoy": rev_yoy_val,
            "radar_rev_cum_yoy": rev_cum_yoy_val,
            "radar_foreign_5d": radar_foreign_5d,
            "radar_trust_5d": radar_trust_5d,
            "radar_dealer_5d": _safe_int(r_pick.get("dealer_5d_lots")) if r_pick else None,
            "radar_total_5d": _safe_int(r_pick.get("total_5d_lots")) if r_pick else None,
            "chips_latest_date": str(r_pick.get("chips_latest_date") or "") if r_pick else "",
            "chips_1d": {
                "foreign": _safe_int(r_pick.get("foreign_1d_lots")),
                "trust": _safe_int(r_pick.get("trust_1d_lots")),
                "dealer": _safe_int(r_pick.get("dealer_1d_lots")),
                "total": _safe_int(r_pick.get("total_1d_lots")),
            } if r_pick and (r_pick.get("chips_latest_date") or r_pick.get("foreign_1d_lots") is not None) else None,
            "chips_windows": dict(r_pick.get("chips_windows") or {}) if r_pick else {},
            "chips_days": _safe_int(r_pick.get("chips_days")) if r_pick else 0,
            "chips_daily_60d": list(r_pick.get("chips_daily_60d") or []) if r_pick else [],
            "radar_turnover_m": _safe_float(r_pick.get("turnover_m")) if r_pick else None,
            "radar_risk_level": str(r_pick.get("risk_level") or "") if r_pick else None,
            "radar_reasons": list(r_pick.get("reasons") or []) if r_pick else [],
            "radar_theme_tags": list(r_pick.get("theme_tags") or []) if r_pick else [],
            # DSA fields
            "dsa_covered": dsa_score is not None,
            "dsa_record_id": hist.get("record_id"),
            "dsa_score": dsa_score,
            "dsa_action": dsa_action,
            "dsa_action_label": hist.get("action_label"),
            "dsa_bias_ma5": bias_ma5,
            "dsa_ideal_buy": hist.get("ideal_buy"),
            "dsa_stop_loss": hist.get("stop_loss"),
            "dsa_take_profit": hist.get("take_profit"),
            "dsa_one_sentence": hist.get("one_sentence"),
            "dsa_model_used": hist.get("model_used"),
            "dsa_analyzed_at": hist.get("analyzed_at"),
            "dsa_analyzed_today": bool(hist.get("analyzed_today")),
            # Live task + external links
            "task_status": task_info.get("task_status"),
            "task_progress": task_info.get("task_progress"),
            "yahoo_url": links["yahoo_url"],
            "twse_url": links["twse_url"],
            "mops_url": links["mops_url"],
        })

    if baselines_dirty:
        try:
            payload["frozen_dsa_baselines"] = frozen_baselines
            with db.session_scope() as session:
                row_to_update = (
                    session.query(RadarCompareSnapshot)
                    .filter(RadarCompareSnapshot.snapshot_id == snap_row.snapshot_id)
                    .first()
                )
                if row_to_update is not None:
                    row_to_update.payload_json = json.dumps(payload, ensure_ascii=False)
        except Exception as exc:
            logger.debug("[RadarCompare] Baseline freeze update skipped: %s", exc)

    tier_order = {
        "s_consensus": 5,
        "radar_strong_overheated": 4,
        "neutral_overlap": 3,
        "dsa_strong_only": 2,
        "pending_dsa": 1,
        "veto_disposal": 0,
    }
    all_items.sort(
        key=lambda x: (
            1 if x["orange_highlight"] else 0,
            tier_order.get(x["consensus_tier"], 0),
            x["consensus_score"] if x["consensus_score"] is not None else -1.0,
            x["radar_score"] if x["radar_score"] is not None else -1.0,
            x["dsa_score"] if x["dsa_score"] is not None else -1,
        ),
        reverse=True,
    )

    # Super-selected Top 100 / Top 35 (STK-03 DSA-03 / X-09): exclude disposal AND any REGULATORY_ALERT / BLOCK stocks.
    dual_covered = [
        x for x in all_items
        if x["in_radar"]
        and x["dsa_covered"]
        and not x["is_disposal"]
        and x.get("anti_trap_severity") != "block"
        and "REGULATORY_ALERT" not in (x.get("anti_trap_flags") or [])
        and x.get("consensus_tier") != "veto_disposal"
    ]
    top35 = dual_covered[:35]
    top100 = dual_covered[:100]

    radar_items = [x for x in all_items if x["in_radar"]]
    return {
        "has_snapshot": True,
        "local_radar_detected": local_file is not None,
        "local_radar_path": str(local_file) if local_file else None,
        "snapshots": snapshots,
        "active_snapshot": {
            "snapshot_id": snap_row.snapshot_id,
            "trade_date": snap_row.trade_date,
            "source_name": snap_row.source_name,
            "scope": snap_row.scope,
            "pick_count": snap_row.pick_count,
            "universe_scanned": snap_row.universe_scanned,
            "passed_liquidity": snap_row.passed_liquidity,
            "red_flag_excluded": snap_row.red_flag_excluded,
            "disposal_count": len(disposal_codes),
            "notice_count": len(notice_codes),
            "anti_trap_status": _resolve_at_status(payload.get("anti_trap_status"), payload.get("anti_trap_source_status")),
            "anti_trap_source_status": dict(payload.get("anti_trap_source_status") or {}) if isinstance(payload.get("anti_trap_source_status"), dict) else {},
            "created_at": snap_row.created_at.isoformat(timespec="seconds") if snap_row.created_at else None,
        },
        "anti_trap_status": _resolve_at_status(payload.get("anti_trap_status"), payload.get("anti_trap_source_status")),
        "anti_trap_source_status": dict(payload.get("anti_trap_source_status") or {}) if isinstance(payload.get("anti_trap_source_status"), dict) else {},
        "radar_weight": round(max(0.0, min(1.0, float(radar_weight))), 2),
        "available_industries": available_industries,
        "summary": {
            "radar_total": len(radar_items),
            "dsa_covered": sum(1 for x in radar_items if x["dsa_covered"]),
            "pending_dsa": len(pending_radar_codes),
            "s_consensus_count": sum(1 for x in all_items if x["consensus_tier"] == "s_consensus"),
            "overheated_count": sum(1 for x in all_items if x["consensus_tier"] == "radar_strong_overheated"),
            "dsa_only_count": sum(1 for x in all_items if x["consensus_tier"] == "dsa_strong_only"),
            "veto_count": sum(1 for x in all_items if x["consensus_tier"] == "veto_disposal"),
            "top35_count": len(top35),
            "top100_count": len(top100),
            "orange_highlight_count": sum(1 for x in top100 if x["orange_highlight"]),
            "near_orange_count": sum(1 for x in top100 if x["orange_score"] == 4),
            "inst_buy_streak_count": sum(
                1 for x in all_items if (x["inst_streak_days"] is not None and x["inst_streak_days"] >= 2)
            ),
            "inst_sell_streak_count": sum(
                1 for x in all_items if (x["inst_streak_days"] is not None and x["inst_streak_days"] <= -2)
            ),
            "running_tasks": running_tasks,
        },
        "pending_radar_top35_codes": pending_radar_codes[:35],
        "pending_radar_top100_codes": pending_radar_codes[:100],
        "pending_radar_all_codes": pending_radar_codes,
        "industry_top_picks": ind_top_map,
        "top35": top35,
        "top100": top100,
        "all_items": all_items,
    }


def _evaluate_horizon_return(
    bars: List[StockDaily],
    snapshot_date: date,
    entry_close_fallback: Optional[float],
    horizon_days: int,
) -> Tuple[str, Optional[float], Optional[float], Optional[float], Optional[str]]:
    """Compute real T+H trading-day return strictly from StockDaily bars (zero fabrication)."""
    # Find entry bar on/before snapshot_date, and trading bars strictly after snapshot_date.
    entry_price = entry_close_fallback
    after_bars: List[StockDaily] = []
    for bar in bars:
        if bar.date is None or bar.close is None or bar.close <= 0:
            continue
        if bar.date <= snapshot_date:
            entry_price = float(bar.close)
        else:
            after_bars.append(bar)

    if entry_price is None or entry_price <= 0:
        return "missing_data", None, None, None, None
    if len(after_bars) < horizon_days:
        return "pending", entry_price, None, None, None

    exit_bar = after_bars[horizon_days - 1]
    exit_price = float(exit_bar.close)
    ret_pct = round(((exit_price - entry_price) / entry_price) * 100.0, 2)
    return "evaluated", round(entry_price, 2), round(exit_price, 2), ret_pct, exit_bar.date.isoformat()


def evaluate_three_way_accuracy(
    *,
    horizons: Sequence[int] = (5, 10, 20),
    radar_weight: float = 0.5,
    top_n: int = 35,
) -> Dict[str, Any]:
    """Evaluate real T+5/T+10/T+20 performance of Radar Top N vs DSA Top N vs Consensus Top N."""
    cap = max(5, min(100, int(top_n or 35)))
    _ensure_snapshot_table()
    db = get_db()
    with db.session_scope() as session:
        snaps = (
            session.query(RadarCompareSnapshot)
            .order_by(desc(RadarCompareSnapshot.trade_date), desc(RadarCompareSnapshot.created_at))
            .limit(20)
            .all()
        )
        for s in snaps:
            session.expunge(s)

    if not snaps:
        return {
            "snapshots_total": 0,
            "top_n": cap,
            "horizons": [int(h) for h in horizons],
            "engines": {
                "radar_top35": {"label": f"tw_stock_radar Top {cap}", "by_horizon": {}},
                "dsa_top35": {"label": f"DSA 單引擎 Top {cap}", "by_horizon": {}},
                "consensus_top35": {"label": f"雙引擎比對超精選 Top {cap}", "by_horizon": {}},
            },
            "recent_trades": [],
            "note": "尚未有比對快照；請先同步或匯入一次 tw_stock_radar 快照即可開始追蹤真實 T+5 / T+10 / T+20 勝率。",
        }

    # Collect all referenced codes & earliest snapshot date for one single SQLite StockDaily query.
    parsed_snaps: List[Tuple[RadarCompareSnapshot, Dict[str, Any], date]] = []
    all_codes: set[str] = set()
    earliest_date: Optional[date] = None
    for s in snaps:
        try:
            pl = json.loads(s.payload_json)
            d_obj = date.fromisoformat(str(s.trade_date)[:10])
        except Exception:
            continue
        parsed_snaps.append((s, pl, d_obj))
        if earliest_date is None or d_obj < earliest_date:
            earliest_date = d_obj
        for p in pl.get("picks") or []:
            c = str(p.get("stock_code") or "").upper()
            if c:
                all_codes.add(c)
        for c in (pl.get("frozen_dsa_baselines") or {}).keys():
            all_codes.add(str(c).upper())

    bars_by_code: Dict[str, List[StockDaily]] = {}
    if all_codes and earliest_date is not None:
        cutoff = earliest_date - timedelta(days=7)
        variants = list(all_codes) + [c.rsplit(".", 1)[0] for c in all_codes]
        with db.session_scope() as session:
            rows = (
                session.query(StockDaily)
                .filter(StockDaily.code.in_(variants), StockDaily.date >= cutoff)
                .order_by(StockDaily.code.asc(), StockDaily.date.asc())
                .all()
            )
            for bar in rows:
                session.expunge(bar)
                canon = _canonical_tw_code(bar.code)
                if canon:
                    bars_by_code.setdefault(canon, []).append(bar)

    engine_keys = ("radar_top35", "dsa_top35", "consensus_top35")
    buckets: Dict[str, Dict[int, List[Dict[str, Any]]]] = {
        ek: {int(h): [] for h in horizons} for ek in engine_keys
    }
    pending_counts: Dict[str, Dict[int, int]] = {
        ek: {int(h): 0 for h in horizons} for ek in engine_keys
    }
    recent_trades: List[Dict[str, Any]] = []

    for snap_row, pl, snap_date in parsed_snaps:
        picks = [p for p in (pl.get("picks") or []) if isinstance(p, dict) and not p.get("is_disposal")]
        baselines: Dict[str, Dict[str, Any]] = pl.get("frozen_dsa_baselines") or {}

        # Build candidate universes for the 3 portfolios (Top 35 or Top 100)
        radar_ranked = sorted(picks, key=lambda p: float(p.get("score") or 0), reverse=True)[:cap]
        dsa_candidates = []
        consensus_candidates = []
        for p in picks:
            c = str(p.get("stock_code") or "").upper()
            bl = baselines.get(c)
            if bl and bl.get("dsa_score") is not None:
                dsa_sc = int(bl["dsa_score"])
                cons_sc, tier, _ = compute_dual_engine_metrics(
                    radar_score=float(p.get("score") or 0),
                    dsa_score=dsa_sc,
                    dsa_action=bl.get("dsa_action"),
                    bias_ma5=bl.get("bias_ma5"),
                    is_disposal=False,
                    radar_weight=radar_weight,
                )
                dsa_candidates.append((dsa_sc, p, bl))
                if cons_sc is not None:
                    consensus_candidates.append((1 if tier == "s_consensus" else 0, cons_sc, p, bl))

        dsa_ranked = [t[1] for t in sorted(dsa_candidates, key=lambda t: t[0], reverse=True)[:cap]]
        consensus_ranked = [
            t[2]
            for t in sorted(consensus_candidates, key=lambda t: (t[0], t[1]), reverse=True)[:cap]
        ]

        portfolios = {
            "radar_top35": radar_ranked,
            "dsa_top35": dsa_ranked,
            "consensus_top35": consensus_ranked,
        }

        for ek, port_picks in portfolios.items():
            for p in port_picks:
                code = str(p.get("stock_code") or "").upper()
                bl = baselines.get(code) or {}
                entry_fallback = _safe_float(bl.get("entry_close")) or _safe_float(p.get("close"))
                stock_bars = bars_by_code.get(code) or []
                for h in horizons:
                    hi = int(h)
                    status, entry_p, exit_p, ret_pct, exit_d = _evaluate_horizon_return(
                        stock_bars,
                        snap_date,
                        entry_fallback,
                        hi,
                    )
                    if status == "evaluated" and ret_pct is not None:
                        rec = {
                            "engine": ek,
                            "horizon": hi,
                            "trade_date": snap_row.trade_date,
                            "stock_code": code,
                            "stock_name": str(p.get("name") or code),
                            "radar_score": _safe_float(p.get("score")),
                            "dsa_score": bl.get("dsa_score"),
                            "entry_price": entry_p,
                            "exit_price": exit_p,
                            "exit_date": exit_d,
                            "return_pct": ret_pct,
                        }
                        buckets[ek][hi].append(rec)
                        if len(recent_trades) < 60:
                            recent_trades.append(rec)
                    elif status == "pending":
                        pending_counts[ek][hi] += 1

    def _summarize_list(recs: List[Dict[str, Any]], pend: int) -> Dict[str, Any]:
        if not recs:
            return {
                "evaluated_count": 0,
                "pending_count": pend,
                "win_rate_pct": None,
                "avg_return_pct": None,
                "median_return_pct": None,
                "best_return_pct": None,
                "worst_return_pct": None,
            }
        rets = [r["return_pct"] for r in recs]
        wins = sum(1 for r in rets if r > 0)
        return {
            "evaluated_count": len(rets),
            "pending_count": pend,
            "win_rate_pct": round((wins / len(rets)) * 100.0, 1),
            "avg_return_pct": round(sum(rets) / len(rets), 2),
            "median_return_pct": round(float(median(rets)), 2),
            "best_return_pct": round(max(rets), 2),
            "worst_return_pct": round(min(rets), 2),
        }

    labels = {
        "radar_top35": f"tw_stock_radar Top {cap}",
        "dsa_top35": f"DSA 單引擎 Top {cap}",
        "consensus_top35": f"雙引擎比對超精選 Top {cap}",
    }
    engines_out = {
        ek: {
            "label": labels[ek],
            "by_horizon": {
                str(int(h)): _summarize_list(buckets[ek][int(h)], pending_counts[ek][int(h)])
                for h in horizons
            },
        }
        for ek in engine_keys
    }

    total_eval = sum(len(buckets[ek][int(h)]) for ek in engine_keys for h in horizons)
    note = (
        f"已累積 {len(parsed_snaps)} 份比對快照（Top {cap} 基準），完成 {total_eval} 筆真實收盤報酬驗證。"
        if total_eval > 0
        else f"已建立 {len(parsed_snaps)} 份比對快照（Top {cap} 基準）；需待滿 5 / 10 / 20 個交易日後自動以真實收盤價結算三方勝率（絕不捏造回測數據）。"
    )
    return {
        "snapshots_total": len(parsed_snaps),
        "top_n": cap,
        "horizons": [int(h) for h in horizons],
        "engines": engines_out,
        "recent_trades": recent_trades,
        "note": note,
    }
