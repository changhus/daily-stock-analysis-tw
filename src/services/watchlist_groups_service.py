# -*- coding: utf-8 -*-
"""Watchlist multi-category grouping service persisted in SQLite.

Allows users to organize their personal watchlist stocks into multiple custom
categories (e.g., Core Holdings, Swing, Dividend/ETF, Watch Radar, or custom
theme folders) without polluting `.env` STOCK_LIST.
"""

from __future__ import annotations

from datetime import datetime
import json
import logging
from typing import Any, Dict, List, Optional, Sequence

from src.data.stock_index_loader import resolve_tw_stock_code
from src.services.watchlist_service import watchlist_match_key
from src.storage import Base, WatchlistGroup, get_db

logger = logging.getLogger(__name__)

VALID_GROUP_COLORS = frozenset({"sky", "rose", "amber", "violet", "green", "cyan", "orange"})

DEFAULT_WATCHLIST_GROUPS: tuple[tuple[str, str, int], ...] = (
    ("核心持股", "sky", 10),
    ("短線波段", "rose", 20),
    ("存股高息", "amber", 30),
    ("觀察雷達", "violet", 40),
)


def _ensure_groups_table() -> None:
    """Create watchlist_groups table non-destructively if missing."""
    db = get_db()
    engine = getattr(db, "_engine", None) or getattr(db, "engine", None)
    if engine is not None:
        Base.metadata.create_all(bind=engine, tables=[WatchlistGroup.__table__], checkfirst=True)


def _normalize_group_code(raw: str) -> str:
    text = str(raw or "").strip().upper()
    if not text:
        return ""
    if text.endswith((".TW", ".TWO", ".SH", ".SZ", ".HK")):
        return text
    resolved = resolve_tw_stock_code(text)
    return resolved.upper() if resolved else text


def _parse_codes(raw_json: Optional[str]) -> List[str]:
    if not raw_json:
        return []
    try:
        data = json.loads(raw_json)
        if not isinstance(data, list):
            return []
        seen: set[str] = set()
        out: List[str] = []
        for item in data:
            code = _normalize_group_code(str(item or ""))
            key = watchlist_match_key(code)
            if code and key not in seen:
                seen.add(key)
                out.append(code)
        return out
    except Exception:
        return []


def _seed_defaults_if_empty(session: Any) -> None:
    count = session.query(WatchlistGroup).count()
    if count > 0:
        return
    for name, color, order in DEFAULT_WATCHLIST_GROUPS:
        session.add(
            WatchlistGroup(
                name=name,
                color=color,
                sort_order=order,
                stock_codes_json="[]",
            )
        )
    session.flush()
    logger.info("[WatchlistGroups] Seeded %d default Taiwan watchlist groups", len(DEFAULT_WATCHLIST_GROUPS))


def _serialize_groups(rows: Sequence[WatchlistGroup]) -> Dict[str, Any]:
    groups: List[Dict[str, Any]] = []
    stock_group_map: Dict[str, List[int]] = {}
    for row in rows:
        codes = _parse_codes(row.stock_codes_json)
        groups.append({
            "id": int(row.id),
            "name": row.name,
            "color": row.color if row.color in VALID_GROUP_COLORS else "sky",
            "sort_order": int(row.sort_order or 0),
            "stock_codes": codes,
            "stock_count": len(codes),
        })
        for code in codes:
            stock_group_map.setdefault(code, []).append(int(row.id))
            base = code.rsplit(".", 1)[0] if "." in code else code
            if base != code:
                stock_group_map.setdefault(base, [])
                if int(row.id) not in stock_group_map[base]:
                    stock_group_map[base].append(int(row.id))
    return {"groups": groups, "stock_group_map": stock_group_map}


def list_watchlist_groups() -> Dict[str, Any]:
    """List all watchlist groups (auto-seeding default Taiwan groups if empty)."""
    _ensure_groups_table()
    db = get_db()
    with db.session_scope() as session:
        _seed_defaults_if_empty(session)
        rows = (
            session.query(WatchlistGroup)
            .order_by(WatchlistGroup.sort_order.asc(), WatchlistGroup.id.asc())
            .all()
        )
        return _serialize_groups(rows)


def create_watchlist_group(name: str, color: str = "sky") -> Dict[str, Any]:
    """Create a new custom watchlist category."""
    clean_name = str(name or "").strip()
    if not clean_name:
        raise ValueError("分類名稱不能為空")
    if len(clean_name) > 24:
        raise ValueError("分類名稱請控制在 24 字以內")
    clean_color = color if color in VALID_GROUP_COLORS else "sky"

    _ensure_groups_table()
    db = get_db()
    with db.session_scope() as session:
        _seed_defaults_if_empty(session)
        dup = session.query(WatchlistGroup).filter(WatchlistGroup.name == clean_name).first()
        if dup is not None:
            raise ValueError(f"分類「{clean_name}」已存在")
        max_order = (
            session.query(WatchlistGroup.sort_order)
            .order_by(WatchlistGroup.sort_order.desc())
            .first()
        )
        next_order = (int(max_order[0]) if max_order and max_order[0] is not None else 0) + 10
        row = WatchlistGroup(
            name=clean_name,
            color=clean_color,
            sort_order=next_order,
            stock_codes_json="[]",
        )
        session.add(row)
        session.flush()
        rows = (
            session.query(WatchlistGroup)
            .order_by(WatchlistGroup.sort_order.asc(), WatchlistGroup.id.asc())
            .all()
        )
        logger.info("[WatchlistGroups] Created group id=%d color=%s", row.id, clean_color)
        result = _serialize_groups(rows)
        result["created_id"] = int(row.id)
        return result


def update_watchlist_group(
    group_id: int,
    *,
    name: Optional[str] = None,
    color: Optional[str] = None,
) -> Dict[str, Any]:
    """Rename or recolor an existing watchlist category."""
    _ensure_groups_table()
    db = get_db()
    with db.session_scope() as session:
        row = session.query(WatchlistGroup).filter(WatchlistGroup.id == group_id).first()
        if row is None:
            raise KeyError(f"找不到分類 #{group_id}")
        if name is not None:
            clean_name = name.strip()
            if not clean_name:
                raise ValueError("分類名稱不能為空")
            if len(clean_name) > 24:
                raise ValueError("分類名稱請控制在 24 字以內")
            dup = (
                session.query(WatchlistGroup)
                .filter(WatchlistGroup.name == clean_name, WatchlistGroup.id != group_id)
                .first()
            )
            if dup is not None:
                raise ValueError(f"分類「{clean_name}」已存在")
            row.name = clean_name
        if color is not None and color in VALID_GROUP_COLORS:
            row.color = color
        row.updated_at = datetime.now()
        session.flush()
        rows = (
            session.query(WatchlistGroup)
            .order_by(WatchlistGroup.sort_order.asc(), WatchlistGroup.id.asc())
            .all()
        )
        return _serialize_groups(rows)


def delete_watchlist_group(group_id: int) -> Dict[str, Any]:
    """Delete a category (does NOT delete stocks from personal STOCK_LIST)."""
    _ensure_groups_table()
    db = get_db()
    with db.session_scope() as session:
        row = session.query(WatchlistGroup).filter(WatchlistGroup.id == group_id).first()
        if row is None:
            raise KeyError(f"找不到分類 #{group_id}")
        session.delete(row)
        session.flush()
        rows = (
            session.query(WatchlistGroup)
            .order_by(WatchlistGroup.sort_order.asc(), WatchlistGroup.id.asc())
            .all()
        )
        logger.info("[WatchlistGroups] Deleted group id=%d", group_id)
        return _serialize_groups(rows)


def assign_stock_to_groups(
    *,
    stock_code: str,
    group_ids: Optional[Sequence[int]] = None,
    toggle_group_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Set exact group membership for a stock, or toggle membership in one group."""
    canon = _normalize_group_code(stock_code)
    if not canon:
        raise ValueError("無效的股票代號")
    target_key = watchlist_match_key(canon)

    _ensure_groups_table()
    db = get_db()
    with db.session_scope() as session:
        _seed_defaults_if_empty(session)
        rows = (
            session.query(WatchlistGroup)
            .order_by(WatchlistGroup.sort_order.asc(), WatchlistGroup.id.asc())
            .all()
        )

        if toggle_group_id is not None:
            matched = next((r for r in rows if int(r.id) == int(toggle_group_id)), None)
            if matched is None:
                raise KeyError(f"找不到分類 #{toggle_group_id}")
            codes = _parse_codes(matched.stock_codes_json)
            exists = any(watchlist_match_key(c) == target_key for c in codes)
            if exists:
                codes = [c for c in codes if watchlist_match_key(c) != target_key]
            else:
                codes.append(canon)
            matched.stock_codes_json = json.dumps(codes, ensure_ascii=False)
            matched.updated_at = datetime.now()
        elif group_ids is not None:
            desired_ids = {int(gid) for gid in group_ids}
            for row in rows:
                codes = _parse_codes(row.stock_codes_json)
                has_stock = any(watchlist_match_key(c) == target_key for c in codes)
                want_stock = int(row.id) in desired_ids
                if want_stock and not has_stock:
                    codes.append(canon)
                    row.stock_codes_json = json.dumps(codes, ensure_ascii=False)
                    row.updated_at = datetime.now()
                elif not want_stock and has_stock:
                    codes = [c for c in codes if watchlist_match_key(c) != target_key]
                    row.stock_codes_json = json.dumps(codes, ensure_ascii=False)
                    row.updated_at = datetime.now()
        else:
            raise ValueError("請指定 group_ids 或 toggle_group_id")

        session.flush()
        return _serialize_groups(rows)
