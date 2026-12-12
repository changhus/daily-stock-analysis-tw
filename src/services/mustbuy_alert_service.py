# -*- coding: utf-8 -*-
"""STK-09 強勢警示（未回測）v1 — pure offline computation, stdlib only.

Shared definitions (muse 01 plan 2026-12-12, Pusen red-team final):
  A 地板反彈型: close within floor_pct of the 252-day adjusted-close low,
    close below MA20, volume >= volume_ratio x prior-5-day mean volume
    (today excluded). Confirmation: trigger day closes red and above the
    prior day's high (or in the upper half of its range); upgraded to
    確認 only if the next trading day does not break the trigger-day low.
    Before that it is 觀察 only. A parameterized turnover floor applies.
  B 布林突破型: Bollinger(20, 2σ, ddof=0) bandwidth expanding and upper
    band rising for bandwidth_days, mid-band slope up, close above mid,
    volume spike. Close below mid cancels. Gap-up limit-style expansion
    is labelled 跳空型 separately.
  Naming downgrade: display label is 強勢警示（未回測）with trigger
    numbers, never a buy instruction. anti_trap is shown side-by-side and
    never overridden; BLOCK greys the alert out.
  Price basis: adjusted close when every bar in the window carries
    adj_c; otherwise 未還原 and the alert level is capped at 觀察.
    Insufficient data fail-closed: no shorter window poses as 252 days.
"""

from __future__ import annotations

import math
import statistics
from typing import Any, Dict, List, Optional, Sequence

DEFAULT_PARAMS: Dict[str, float] = {
    "floor_pct": 10.0,
    "volume_ratio": 2.0,
    "volume_window": 5,
    "ma_window": 20,
    "bollinger_window": 20,
    "bollinger_k": 2.0,
    "bandwidth_days": 3,
    "low_window": 252,
    # Legacy single-day turnover floor (TWD), 0 = disabled. Superseded
    # as the default gate by liquidity_min_turnover_20d below; kept so
    # existing callers passing it keep their semantics.
    "min_turnover_twd": 0.0,
    # Liquidity gate (Pusen ruled 2026-12-12): mean daily turnover over
    # the last liquidity_window trading days (trigger day included)
    # must reach this TWD amount. Insufficient bars / zero-volume
    # history fail closed. 0 = disabled.
    "liquidity_min_turnover_20d": 10_000_000.0,
    "liquidity_window": 20,
    # Shares per volume unit: DSA bars carry shares (1), Radar lots (1000).
    "volume_unit_shares": 1.0,
    # Gap-up (跳空型) open vs prior close, percent.
    "gap_pct": 9.0,
}

_ANTI_TRAP_STATUSES = frozenset({"ok", "partial", "unavailable", "disabled", "unknown"})


def _f(val: Any) -> Optional[float]:
    try:
        out = float(val)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _clean_bars(bars: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by_date: Dict[str, Dict[str, Any]] = {}
    for b in bars or []:
        if not isinstance(b, dict):
            continue
        date = str(b.get("date") or "")[:10]
        c = _f(b.get("c"))
        if not date or c is None or c <= 0:
            continue
        o = _f(b.get("o")) or c
        h = _f(b.get("h")) or max(o, c)
        lo = _f(b.get("l")) or min(o, c)
        by_date[date] = {
            "date": date, "o": o, "h": max(h, o, c), "l": min(lo, o, c),
            "c": c, "v": max(0.0, _f(b.get("v")) or 0.0),
            "adj_c": _f(b.get("adj_c")),
            "turnover_twd": _f(b.get("turnover_twd")),
        }
    return [by_date[d] for d in sorted(by_date)]


def _vol_ratio(bars: List[Dict[str, Any]], idx: int, window: int) -> Optional[float]:
    if idx < window:
        return None
    prior = [b["v"] for b in bars[idx - window:idx]]
    mean = sum(prior) / len(prior)
    return bars[idx]["v"] / mean if mean > 0 else None


def _turnover(bar: Dict[str, Any], unit_shares: float) -> float:
    if bar.get("turnover_twd"):
        return float(bar["turnover_twd"])
    return bar["c"] * bar["v"] * unit_shares


def _avg_turnover(bars, idx, window, unit_shares):
    """Mean turnover over bars[idx-window+1..idx]; None if insufficient."""
    if window <= 0 or idx + 1 < window:
        return None
    vals = [_turnover(b, unit_shares) for b in bars[idx + 1 - window:idx + 1]]
    return sum(vals) / len(vals)


def _liquidity_ok(bars, idx, p) -> bool:
    floor = p["liquidity_min_turnover_20d"]
    if floor <= 0:
        return True
    avg = _avg_turnover(bars, idx, int(p["liquidity_window"]),
                        p["volume_unit_shares"])
    return avg is not None and avg >= floor


def _bollinger(series: List[float], window: int, k: float) -> List[Optional[Dict[str, float]]]:
    out: List[Optional[Dict[str, float]]] = []
    for i in range(len(series)):
        if i + 1 < window:
            out.append(None)
            continue
        win = series[i + 1 - window:i + 1]
        mid = statistics.fmean(win)
        sd = statistics.pstdev(win)  # ddof=0, chart convention
        upper, lower = mid + k * sd, mid - k * sd
        out.append({"mid": mid, "upper": upper, "lower": lower,
                    "bandwidth": (upper - lower) / mid if mid > 0 else 0.0})
    return out


def compute_mustbuy_alert(
    bars: Sequence[Dict[str, Any]],
    *,
    anti_trap_status: Optional[str] = None,
    anti_trap_severity: Optional[str] = None,
    params: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """Compute STK-09 A/B alerts. Pure: no I/O, no fabrication.

    anti_trap_status missing/unknown is fail-closed (never ok); the alert
    never overrides an anti_trap exclusion and never places an order.
    """
    p = dict(DEFAULT_PARAMS)
    if params:
        p.update({k: float(v) for k, v in params.items() if k in DEFAULT_PARAMS})
    floor_pct, vol_ratio_min = p["floor_pct"], p["volume_ratio"]
    vol_win, ma_win = int(p["volume_window"]), int(p["ma_window"])
    bb_win, bb_k = int(p["bollinger_window"]), p["bollinger_k"]
    bw_days, low_win = int(p["bandwidth_days"]), int(p["low_window"])

    clean = _clean_bars(bars)
    at_status = str(anti_trap_status or "").strip().lower()
    at_status = at_status if at_status in _ANTI_TRAP_STATUSES else "unknown"
    at_sev = str(anti_trap_severity or "").strip().lower()
    at_block = at_sev == "block"
    at_excluded = at_block or at_status != "ok"

    # Display name ruled by ChuShi 2026-12-12 11:21; switchable via params.
    display_label = str((params or {}).get("display_label") or "強勢警示（未回測）")
    base: Dict[str, Any] = {
        "label": display_label,
        "params": p,
        "anti_trap_status": at_status,
        "anti_trap_severity": at_sev or None,
        "anti_trap_excluded": at_excluded,
        "greyed_out": at_block,
        "overrides_anti_trap": False,
        "alerts": [],
        "any_triggered": False,
    }
    if not clean:
        base.update({"price_basis": "unadjusted", "data_status": "資料不足",
                     "metrics": {}, "display": []})
        return base

    # low_win+1: the idx-1 trigger re-check slices one bar before the
    # window, so that bar must also carry adj_c for an adjusted basis.
    window = clean[-(low_win + 1):]
    adjusted = len(window) >= ma_win and all(
        b["adj_c"] is not None and b["adj_c"] > 0 for b in window)
    # Bars older than the window may lack adj_c; they only feed early
    # Bollinger history that is never read, so fall back to close there
    # instead of letting None into the series.
    series = [(b["adj_c"] if adjusted and b["adj_c"] is not None
               and b["adj_c"] > 0 else b["c"]) for b in clean]
    base["price_basis"] = "adjusted" if adjusted else "unadjusted"
    last, prev = clean[-1], clean[-2] if len(clean) > 1 else None
    idx = len(clean) - 1
    vr = _vol_ratio(clean, idx, vol_win)
    ma20 = statistics.fmean(series[-ma_win:]) if len(series) >= ma_win else None
    low_252 = min(series[-low_win:]) if len(series) >= low_win else None
    dist_low_pct = ((series[-1] - low_252) / low_252 * 100.0
                    if low_252 and low_252 > 0 else None)
    bias_ma20 = ((series[-1] - ma20) / ma20 * 100.0 if ma20 else None)
    bb = _bollinger(series, bb_win, bb_k)
    bw_now = bb[-1]["bandwidth"] if bb[-1] else None
    bw_prev = bb[-1 - bw_days + 1]["bandwidth"] if len(bb) >= bw_days and bb[-bw_days] else None
    bw_change_pct = ((bw_now - bw_prev) / bw_prev * 100.0
                     if bw_now is not None and bw_prev else None)
    turnover = _turnover(last, p["volume_unit_shares"])
    avg20 = _avg_turnover(clean, idx, int(p["liquidity_window"]),
                          p["volume_unit_shares"])
    metrics = {
        "date": last["date"], "close": round(last["c"], 4),
        "low_252": round(low_252, 4) if low_252 else None,
        "dist_low_pct": round(dist_low_pct, 2) if dist_low_pct is not None else None,
        "ma20": round(ma20, 4) if ma20 else None,
        "bias_ma20_pct": round(bias_ma20, 2) if bias_ma20 is not None else None,
        "vol_ratio": round(vr, 2) if vr is not None else None,
        "bandwidth": round(bw_now, 4) if bw_now is not None else None,
        "bandwidth_change_pct": round(bw_change_pct, 2) if bw_change_pct is not None else None,
        "turnover_twd": round(turnover, 0),
        "turnover_avg_20d": (round(avg20, 0) if avg20 is not None else None),
        "liquidity_ok": _liquidity_ok(clean, idx, p),
    }
    base["metrics"] = metrics
    cap_observing = not adjusted  # 未還原降觀察級

    def _level(confirmed: bool) -> str:
        return "confirmed" if confirmed and not cap_observing else "observing"

    alerts: List[Dict[str, Any]] = []

    # ---- A 地板反彈型 -------------------------------------------------
    def _a_trigger(i: int) -> bool:
        if i + 1 < low_win or i + 1 < ma_win:
            return False
        low_i = min(series[i + 1 - low_win:i + 1])
        ma_i = statistics.fmean(series[i + 1 - ma_win:i + 1])
        vr_i = _vol_ratio(clean, i, vol_win)
        return (low_i > 0 and (series[i] - low_i) / low_i * 100.0 <= floor_pct
                and series[i] < ma_i
                and vr_i is not None and vr_i >= vol_ratio_min
                and _turnover(clean[i], p["volume_unit_shares"]) >= p["min_turnover_twd"]
                and _liquidity_ok(clean, i, p))

    def _a_shape(i: int) -> bool:
        b, pb = clean[i], clean[i - 1] if i > 0 else None
        red = b["c"] > b["o"]
        above_prev_high = pb is not None and b["c"] > pb["h"]
        upper_half = b["c"] >= (b["h"] + b["l"]) / 2.0
        return red and (above_prev_high or upper_half)

    if len(clean) < low_win:
        alerts.append({"type": "A", "type_label": "地板反彈型", "triggered": False,
                       "level": "data_insufficient", "data_status": "資料不足",
                       "reasons": [f"交易日 {len(clean)} < {low_win}，不以較短窗冒充一年低點"]})
    elif _a_trigger(idx):
        shape = _a_shape(idx)
        alerts.append({"type": "A", "type_label": "地板反彈型", "triggered": True,
                       "level": _level(False), "trigger_date": last["date"],
                       "confirmation": "pending_next_day" if shape else "shape_unconfirmed",
                       "reasons": [f"距一年低點 {metrics['dist_low_pct']}%（≤{floor_pct}%）",
                                   f"收盤低於月線（乖離 {metrics['bias_ma20_pct']}%）",
                                   f"量比 {metrics['vol_ratio']}（≥{vol_ratio_min}）",
                                   "觸發日收紅且站上前高/振幅上半部，待次日不破低確認"
                                   if shape else "觸發日未收紅站上前高，只標觀察"]})
    elif idx >= 1 and _a_trigger(idx - 1):
        trig = clean[idx - 1]
        if last["l"] < trig["l"]:
            alerts.append({"type": "A", "type_label": "地板反彈型", "triggered": False,
                           "level": "cancelled", "trigger_date": trig["date"],
                           "reasons": ["次一交易日跌破觸發日低點，警示取消"]})
        else:
            shape = _a_shape(idx - 1)
            alerts.append({"type": "A", "type_label": "地板反彈型", "triggered": True,
                           "level": _level(shape), "trigger_date": trig["date"],
                           "confirmation": "confirmed" if shape else "shape_unconfirmed",
                           "reasons": ["次一交易日未跌破觸發日低點"
                                       + ("，確認成立" if shape else "，但觸發日形狀未確認，只標觀察")]})
    else:
        alerts.append({"type": "A", "type_label": "地板反彈型", "triggered": False,
                       "level": "none", "reasons": []})

    # ---- B 布林突破型 -------------------------------------------------
    bb_tail = bb[-bw_days:] if len(bb) >= bw_days else []
    if len(bb_tail) < bw_days or any(x is None for x in bb_tail) or vr is None:
        alerts.append({"type": "B", "type_label": "布林突破型", "triggered": False,
                       "level": "data_insufficient", "data_status": "資料不足",
                       "reasons": [f"布林需 {bb_win + bw_days - 1} 日以上且量比可算"]})
    else:
        bw_rising = all(bb_tail[i]["bandwidth"] > bb_tail[i - 1]["bandwidth"]
                        for i in range(1, bw_days))
        upper_rising = all(bb_tail[i]["upper"] > bb_tail[i - 1]["upper"]
                           for i in range(1, bw_days))
        mid_slope_up = bb_tail[-1]["mid"] > bb_tail[0]["mid"]
        above_mid = series[-1] > bb_tail[-1]["mid"]
        vol_ok = vr >= vol_ratio_min and _liquidity_ok(clean, idx, p)
        gap = bool(prev and prev["c"] > 0
                   and (last["o"] / prev["c"] - 1.0) * 100.0 >= p["gap_pct"])
        if bw_rising and upper_rising and mid_slope_up and vol_ok and not above_mid:
            alerts.append({"type": "B", "type_label": "布林突破型", "triggered": False,
                           "level": "cancelled",
                           "reasons": ["收盤跌破中軌，當日取消警示"]})
        elif bw_rising and upper_rising and mid_slope_up and above_mid and vol_ok:
            alerts.append({"type": "B", "type_label": "布林突破型（跳空型）" if gap else "布林突破型",
                           "triggered": True, "level": _level(True),
                           "subtype": "gap_up" if gap else "gradual",
                           "trigger_date": last["date"],
                           "reasons": [f"帶寬連續 {bw_days} 日放大（變化 {metrics['bandwidth_change_pct']}%）",
                                       "上軌連續上揚、中軌斜率向上、收盤站上中軌",
                                       f"量比 {metrics['vol_ratio']}（≥{vol_ratio_min}）"]
                           + (["跳空漲停型帶寬放大，分開呈現"] if gap else [])})
        else:
            alerts.append({"type": "B", "type_label": "布林突破型", "triggered": False,
                           "level": "none", "reasons": []})

    for a in alerts:
        a["price_basis"] = base["price_basis"]
        if cap_observing and a["triggered"]:
            a["reasons"] = list(a["reasons"]) + ["未還原價，降觀察級，不與還原價畫面混比"]
        a["greyed_out"] = at_block
        a["anti_trap_status"] = at_status
    base["alerts"] = alerts
    base["any_triggered"] = any(a["triggered"] for a in alerts)
    base["data_status"] = "ok"
    base["display"] = [
        {"text": (f"{base['label']} {a['type_label']} "
                  f"{'確認' if a['level'] == 'confirmed' else '觀察'}"
                  f"｜距低點 {metrics['dist_low_pct']}% 量比 {metrics['vol_ratio']} "
                  f"帶寬變化 {metrics['bandwidth_change_pct']}%"
                  + ("｜未還原" if cap_observing else "")
                  + (f"｜anti_trap={at_status}"
                     + ("（BLOCK 灰顯）" if at_block else "（並列，不放行）")
                     if at_excluded else "")),
         "greyed_out": at_block, "type": a["type"], "level": a["level"]}
        for a in alerts if a["triggered"]
    ]
    return base
