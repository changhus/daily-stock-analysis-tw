"""One-click buy / sell list builder for the DSA cloud cockpit.

Buy list — ALL THREE layers must pass:
- Market layer: a capitulation day or panic zone has appeared
  (low-zone status "capitulation_day" or "panic_zone").
- Stock layer: 三刀流 reclaimed 小橘 (240MA) or bull alignment; daily
  close above MA20 and MA60; existing score passes (>= 60); liquidity
  fits (daily turnover >= NT$50M, the radar screener's
  ``min_turnover_m`` — skipped, not failed, when turnover is unknown).
- Risk layer: stop-loss price is known and risk/reward >= 1.5 (the
  existing ``scoring_weights`` bar).

Sell list — ANY trigger fires:
- 60-min K breaks below 小綠 (關羽 60MA);
- daily close breaks below MA20 or MA60;
- score turns bad (dt_final_score < 40) or risk verdict BLOCK or
  disposal flag;
- stop-loss / take-profit triggered;
- VIX >= 30 and a held lot is losing money (holdings-aware, local only).

Pure functions over cockpit item dicts (comparison all_items and
watchlist items share the needed keys after
``apply_daytrader_primary_layer``). No I/O, no network.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Sequence

logger = logging.getLogger(__name__)

BUY_MIN_SCORE = 60.0
SELL_BAD_SCORE = 40.0
BUY_MIN_TURNOVER_M = 50.0  # NT$ millions, matches radar screener min_turnover_m
BUY_MIN_RISK_REWARD = 1.5  # matches scoring_weights min_risk_reward_ratio

# STK-04 fail-open matrix (ChuShi 2026-12-12 ruling A): only an explicit
# anti_trap_status == "ok" may enter the buy list. Missing / unknown /
# partial / disabled / unavailable are all excluded (fail-closed).
_KNOWN_AT_SEVERITIES = frozenset({"none", "warn", "block"})


def _normalize_at_status(value: Any) -> str:
    status = str(value or "").strip().lower()
    return status if status in {"ok", "partial", "unavailable", "disabled", "unknown"} else "unknown"


def _safe_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and abs(number) != float("inf") else None


def _item_score(item: Dict[str, Any]) -> Optional[float]:
    for key in ("dt_final_score", "sentiment_score", "dsa_score", "radar_score", "consensus_score"):
        value = _safe_float(item.get(key))
        if value is not None:
            return value
    return None


def _item_stop(item: Dict[str, Any]) -> Optional[float]:
    plan = item.get("dt_plan") or {}
    for value in (plan.get("stop"), item.get("stop_loss"), item.get("dsa_stop_loss")):
        parsed = _safe_float(value)
        if parsed is not None:
            return parsed
    return None


def _item_target(item: Dict[str, Any]) -> Optional[float]:
    plan = item.get("dt_plan") or {}
    for value in (plan.get("target"), item.get("take_profit"), item.get("dsa_take_profit")):
        parsed = _safe_float(value)
        if parsed is not None:
            return parsed
    return None


def _item_risk_reward(item: Dict[str, Any]) -> Optional[float]:
    plan = item.get("dt_plan") or {}
    for value in (plan.get("target_r"), item.get("risk_reward_ratio")):
        parsed = _safe_float(value)
        if parsed is not None:
            return parsed
    return None


def _item_price(item: Dict[str, Any]) -> Optional[float]:
    return _safe_float(item.get("price"))


def build_buy_list(
    items: Sequence[Dict[str, Any]],
    *,
    san_dao_liu_by_code: Optional[Dict[str, Dict[str, Any]]] = None,
    low_zone: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Build the one-click buy list. Returns entries with reasons."""
    san_dao_liu_by_code = san_dao_liu_by_code or {}
    low_zone = low_zone or {}
    market_ok = (low_zone.get("status") in ("capitulation_day", "panic_zone"))
    market_label = str(low_zone.get("status_label") or "低位區狀態不明")
    buy_list: List[Dict[str, Any]] = []
    excluded_at_status = 0
    for item in items:
        code = str(item.get("stock_code") or "").upper()
        if not code:
            continue
        at_raw_buy = item.get("anti_trap") if isinstance(item.get("anti_trap"), dict) else {}
        # STK-03 X-10: check key presence rather than truthiness so explicit risk_tags=[] never resurrects legacy flags
        if "anti_trap_flags" in item and isinstance(item.get("anti_trap_flags"), list):
            eff_at_tags = list(item["anti_trap_flags"])
        elif "risk_tags" in at_raw_buy and isinstance(at_raw_buy.get("risk_tags"), list):
            eff_at_tags = list(at_raw_buy["risk_tags"])
        elif "risk_tags" in item and isinstance(item.get("risk_tags"), list):
            eff_at_tags = list(item["risk_tags"])
        else:
            eff_at_tags = list(at_raw_buy.get("flags") or [])
        at_sev_buy = str(item.get("anti_trap_severity") or at_raw_buy.get("severity") or "none").strip().lower()
        # Matrix rows 1-3: missing status is unknown, never ok.
        _raw_status_buy = item.get("anti_trap_status")
        if _raw_status_buy is None:
            _raw_status_buy = at_raw_buy.get("anti_trap_status")
        at_status_buy = _normalize_at_status(_raw_status_buy)
        if at_status_buy != "ok":
            excluded_at_status += 1
            logger.info(
                "[BuySell] %s excluded from buy_list: anti_trap_status=%s (only ok may pass)",
                code,
                at_status_buy,
            )
            continue
        # Matrix row 4: unknown severity is fail-closed, never silent.
        if at_sev_buy not in _KNOWN_AT_SEVERITIES:
            logger.warning(
                "[BuySell] %s excluded from buy_list: unknown anti-trap severity %r",
                code,
                at_sev_buy,
            )
            continue
        if (
            str(item.get("dt_risk_verdict") or "") == "BLOCK"
            or item.get("is_disposal")
            or ("REGULATORY_ALERT" in eff_at_tags)
            or at_sev_buy == "block"
        ):
            continue
        reasons: List[str] = []
        if not market_ok:
            continue  # market layer gate: no buy candidates without a low zone
        reasons.append(f"市場層：{market_label}已出現")
        trend = san_dao_liu_by_code.get(code) or {}
        formation = str(trend.get("formation") or "")
        if formation == "bull":
            reasons.append("個股層：三刀流多頭排列")
        elif trend.get("reclaimed_ma240"):
            reasons.append("個股層：三刀流收復小橘（240MA）")
        else:
            continue  # stock layer: needs bull alignment or 小橘 reclaim
        price = _item_price(item)
        ma20 = _safe_float(item.get("dt_ma20"))
        ma60 = _safe_float(item.get("dt_ma60"))
        if price is None or ma20 is None or ma60 is None:
            continue  # daily MA data missing: cannot confirm the daily leg
        if price <= ma20 or price <= ma60:
            continue
        reasons.append("個股層：日線站上 MA20／MA60")
        score = _item_score(item)
        if score is None or score < BUY_MIN_SCORE:
            continue
        reasons.append(f"個股層：評分 {score:.0f} 達標（≥{BUY_MIN_SCORE:.0f}）")
        turnover = _safe_float(item.get("radar_turnover_m"))
        if turnover is not None and turnover < BUY_MIN_TURNOVER_M:
            continue
        reasons.append(
            f"個股層：成交額 {turnover:.0f} 百萬（≥{BUY_MIN_TURNOVER_M:.0f}）"
            if turnover is not None
            else "個股層：成交額未知（未阻擋）"
        )
        stop = _item_stop(item)
        target = _item_target(item)
        # STK-03 DSA-02: strictly validate stop < price < target and recompute live RR from current price
        if stop is None or target is None or not (stop < price < target):
            continue
        live_risk = price - stop
        live_reward = target - price
        if live_risk <= 0:
            continue
        risk_reward = round(live_reward / live_risk, 2)
        if risk_reward < BUY_MIN_RISK_REWARD:
            continue
        reasons.append(
            f"風險層：現價 {price:.2f} 介於停損 {stop:.2f}～目標 {target:.2f}"
            f"、即時風報比 {risk_reward:.2f} ≥ {BUY_MIN_RISK_REWARD}"
        )
        df_buy = at_raw_buy.get("data_freshness") if isinstance(at_raw_buy.get("data_freshness"), dict) else {}
        pledge_month_buy = (
            df_buy.get("pledge_month")
            or at_raw_buy.get("pledge_month")
            or at_raw_buy.get("pledge_data_date")
            or None
        )
        buy_list.append(
            {
                "stock_code": code,
                "base_code": str(item.get("base_code") or code),
                "stock_name": str(item.get("stock_name") or code),
                "price": price,
                "score": score,
                "formation": formation,
                "formation_label": str(trend.get("formation_label") or ""),
                "stop_loss": stop,
                "target": target,
                "risk_reward": risk_reward,
                "reasons": reasons,
                "risk_tags": eff_at_tags,
                "anti_trap_status": at_status_buy,
                "anti_trap_severity": at_sev_buy,
                "anti_trap_badges": list(item.get("anti_trap_badges") or at_raw_buy.get("badges") or []),
                "pledge_month": pledge_month_buy,
            }
        )
    buy_list.sort(key=lambda entry: (-entry["score"], -entry["risk_reward"]))
    logger.info(
        "[BuySell] buy_list=%d (market=%s, excluded_anti_trap_status=%d)",
        len(buy_list),
        low_zone.get("status"),
        excluded_at_status,
    )
    return buy_list


def build_sell_list(
    items: Sequence[Dict[str, Any]],
    *,
    san_dao_liu_by_code: Optional[Dict[str, Dict[str, Any]]] = None,
    low_zone: Optional[Dict[str, Any]] = None,
    holdings_lots: Optional[Sequence[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Build the one-click sell list. Any single trigger fires."""
    san_dao_liu_by_code = san_dao_liu_by_code or {}
    low_zone = low_zone or {}
    vix = _safe_float(low_zone.get("vix"))
    vix_extreme = vix is not None and vix >= 30.0
    holdings_by_code: Dict[str, List[Dict[str, Any]]] = {}
    for lot in holdings_lots or []:
        lot_code = str(lot.get("code") or lot.get("stock_code") or "").upper()
        if lot_code:
            holdings_by_code.setdefault(lot_code, []).append(lot)
    sell_list: List[Dict[str, Any]] = []
    for item in items:
        code = str(item.get("stock_code") or "").upper()
        if not code:
            continue
        triggers: List[str] = []
        price = _item_price(item)
        trend = san_dao_liu_by_code.get(code) or {}
        if trend.get("broke_below_ma60"):
            triggers.append("60 分 K 跌破小綠（關羽 60MA）")
        ma20 = _safe_float(item.get("dt_ma20"))
        ma60 = _safe_float(item.get("dt_ma60"))
        if price is not None and ma20 is not None and price < ma20:
            triggers.append("日線跌破 MA20")
        if price is not None and ma60 is not None and price < ma60:
            triggers.append("日線跌破 MA60")
        score = _item_score(item)
        if score is not None and score < SELL_BAD_SCORE:
            triggers.append(f"評分轉差（{score:.0f} < {SELL_BAD_SCORE:.0f}）")
        if str(item.get("dt_risk_verdict") or "") == "BLOCK":
            triggers.append("風控 BLOCK（紅旗）")
        if item.get("is_disposal"):
            triggers.append("處置股警示")
        _at_sev_sell = str(item.get("anti_trap_severity") or "none").strip().lower()
        if _at_sev_sell == "block":
            at_sum = str(item.get("anti_trap_summary") or "").strip()
            triggers.append(f"反養套殺高危警戒（{at_sum[:48]}）" if at_sum else "反養套殺高危警戒（BLOCK）")
        elif _at_sev_sell not in _KNOWN_AT_SEVERITIES:
            logger.warning("[BuySell] %s unknown anti-trap severity %r (sell list)", code, _at_sev_sell)
            triggers.append(f"未知風控等級（unknown severity={_at_sev_sell}），保守警示")
        stop = _item_stop(item)
        target = _item_target(item)
        if price is not None and stop is not None and price <= stop:
            triggers.append(f"停損觸發（現價 {price:.2f} ≤ 停損 {stop:.2f}）")
        if price is not None and target is not None and price >= target:
            triggers.append(f"停利觸發（現價 {price:.2f} ≥ 目標 {target:.2f}）")
        lots = holdings_by_code.get(code) or []
        holdings_note = None
        if vix_extreme and lots and price is not None:
            losing = []
            for lot in lots:
                buy_price = _safe_float(lot.get("buy_price"))
                if buy_price and buy_price > 0:
                    unrealized = (price - buy_price) / buy_price * 100.0
                    if unrealized < 0:
                        losing.append(unrealized)
            if losing:
                worst = min(losing)
                triggers.append(f"VIX {vix:.1f} ≥ 30 且持股虧損擴大（最差 {worst:.1f}%）")
                holdings_note = f"持有 {len(lots)} 批，最差未實現 {worst:.1f}%"
        if not triggers:
            continue
        sell_list.append(
            {
                "stock_code": code,
                "base_code": str(item.get("base_code") or code),
                "stock_name": str(item.get("stock_name") or code),
                "price": price,
                "score": score,
                "triggers": triggers,
                "holdings_note": holdings_note,
            }
        )
    sell_list.sort(key=lambda entry: -len(entry["triggers"]))
    logger.info("[BuySell] sell_list=%d (vix=%s)", len(sell_list), vix)
    return sell_list
