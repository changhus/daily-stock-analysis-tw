"""馬克羊心法 (Ma Xinfa) evaluation service for the DSA cloud cockpit.

Implements the two confirmed, rule-bound practices plus the methodology
notes. Content is restricted to the confirmed heart-method points (see
``docs/ma-xinfa.md``); nothing here invents a trigger, a threshold, or a
return claim.

- 馬推推 (practice 1, market-level event arbitrage): two triggers that
  need a real-time quote feed the system does NOT have (futures
  per-spec bid/ask, TXO per-strike quotes). The monitor card therefore
  always reports "待即時報價" and never fabricates a live trigger. Daily
  data can only flag, after the fact, that a limit-down day occurred.
- 波波操 (practice 2, seasonal + margin-wash swing longs): a per-stock
  badge behind three gates that must ALL pass — market (TWSE margin),
  season (December), stock (low valuation + strong essential electronics
  chain). Forward PE is not available in the system, so trailing PE plus
  revenue growth stand in as documented proxy indicators.
- 心法層面 (positive expected value, leverage scale, long-biased):
  methodology only, recorded in ``docs/ma-xinfa.md``.
"""

from __future__ import annotations

import logging
import os
from datetime import date
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# --- Market gate (margin wash) ---
# Method trigger: market maintenance ratio below 130% (e.g. 120%+).
# NOTE: the regulatory margin-call line itself moved from 130% to 120% on
# 2026-11-24 (TWSE announcement); 130% stays the METHOD's observation
# line, not a claim about the current call line.
DEFAULT_MAINTENANCE_MAX = 130.0
# "融資餘額大幅減少", defined: margin amount down >= 5% over 5 trading
# days. 5% is a deliberate, labelled-provisional choice: a weekly
# deleveraging of that size is material against typical daily moves of
# ~1-2%; it is a definition, not a backtested optimum.
DEFAULT_MARGIN_5D_DECLINE_PCT = 5.0

# --- Season gate ---
SEASON_MONTH = 12

# --- Stock gate (forward-PE proxy) ---
# The system has no forward PE. Trailing PE (pe_ratio / radar_pe) plus
# revenue YoY stand in, and the badge / card always say so.
DEFAULT_MAX_PE = 15.0
# 15x is taken as the lower edge of the TAIEX long-run average PE band:
# a clearly below-market valuation in a high-valuation tape. Provisional
# threshold, configurable via environment.
# Strong essential electronics chain, by TWSE industry label (proxy):
# 半導體業 covers memory / HBM names; 電子零組件業 covers passive
# components. It is a sector-label proxy, not a precise product-line
# classification — documented wherever the badge is shown.
STRONG_DEMAND_INDUSTRY_KEYWORDS = ("半導體", "電子零組件")
# High-PE dream stocks to avoid, by TWSE industry label (proxy):
# 光通訊 names sit in 光電業. Any stock in an excluded industry fails
# the stock gate even if its PE looks low.
DREAM_STOCK_INDUSTRY_KEYWORDS = ("光電",)

# --- Limit-down flag (TAIEX daily drop, after the fact) ---
# Defined in data_provider.twse_margin_fetcher (LIMIT_DOWN_PCT = -9.0):
# the index itself has no 10% limit, so 9% is the near-limit proxy.
LIMIT_DOWN_PCT = -9.0

BO_BO_CAO_WARNING = "季節性與籌碼訊號是歷史傾向，不是保證。"
MA_TUI_TUI_STATUS = "待即時報價"

TRIGGER_A_TEXT = (
    "招式 A｜價差套利：大台／小台／微台同標的，正常價差極小；"
    "某規格貴出 50～60 點等不合理價差時，等量反向、沖銷釋放保證金、可重複循環。"
)
TRIGGER_B_TEXT = (
    "招式 B｜跌停 Put：台指期跌停／接近跌停時，履約價低於次日跌停價的 Put 規則上必歸零；"
    "造市商定價失靈時報價可達 10 點／500 元至 800 元以上，賣出賺權利金。"
)
FEED_NOTE_TEXT = (
    "待即時報價：期貨各規格買賣價、TXO 各履約價報價尚未接入，"
    "本卡不顯示即時觸發訊號。"
)
RISK_NOTES = [
    "招式 A 風險：交易所可能認定錯誤交易而取消；兩腿不一定同時成交。",
    "招式 B 風險：「必歸零」只對快到期 Put 成立；長到期 Put 之後幾天連續跌停仍可進價內。大量賣出有尾部風險。",
    "招式 A 在官方修復後短期難再出現。",
    "「穩賺不賠」只是暱稱，不保證獲利。",
]


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def load_ma_xinfa_thresholds() -> Dict[str, float]:
    """Thresholds as configurable values (env overrides documented in .env.example)."""
    return {
        "maintenance_max": _env_float("MA_XINFA_MAINTENANCE_MAX", DEFAULT_MAINTENANCE_MAX),
        "margin_5d_decline_pct": _env_float(
            "MA_XINFA_MARGIN_5D_DECLINE_PCT", DEFAULT_MARGIN_5D_DECLINE_PCT
        ),
        "max_pe": _env_float("MA_XINFA_MAX_PE", DEFAULT_MAX_PE),
    }


def _trade_month(trade_date: Any) -> Optional[int]:
    if isinstance(trade_date, date):
        return trade_date.month
    if isinstance(trade_date, str):
        try:
            return date.fromisoformat(trade_date[:10]).month
        except ValueError:
            return None
    return None


def evaluate_margin_gate(
    margin: Optional[Dict[str, Any]],
    *,
    thresholds: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """Market gate: maintenance ratio < 130% AND margin amount down >= 5% / 5d.

    ``margin`` is the dict from ``data_provider.twse_margin_fetcher``.
    Never raises on bad input; returns ``insufficient_data`` instead.
    """
    cfg = thresholds or load_ma_xinfa_thresholds()
    result: Dict[str, Any] = {
        "status": "insufficient_data",
        "status_label": "資料不足",
        "passed": False,
        "maintenance_ratio": None,
        "maintenance_ratio_date": None,
        "margin_5d_change_pct": None,
        "margin_date": None,
        "thresholds": cfg,
        "reasons": [],
    }
    margin = margin or {}
    ratio = margin.get("maintenance_ratio")
    change = margin.get("margin_5d_change_pct")
    result["maintenance_ratio"] = ratio if isinstance(ratio, (int, float)) else None
    result["maintenance_ratio_date"] = margin.get("maintenance_ratio_date")
    result["margin_5d_change_pct"] = change if isinstance(change, (int, float)) else None
    result["margin_date"] = margin.get("date")
    if result["maintenance_ratio"] is None:
        result["reasons"].append("無大盤融資維持率（TWSE 融資資料未取回或日期未對齊）")
    if result["margin_5d_change_pct"] is None:
        result["reasons"].append("無融資餘額 5 日變化（需 6 個交易日資料）")
    if result["reasons"]:
        return result
    ratio_ok = result["maintenance_ratio"] < cfg["maintenance_max"]
    decline_ok = result["margin_5d_change_pct"] <= -cfg["margin_5d_decline_pct"]
    if ratio_ok:
        result["reasons"].append(
            f"大盤融資維持率 {result['maintenance_ratio']:.2f}% ＜ {cfg['maintenance_max']:.0f}%"
        )
    else:
        result["reasons"].append(
            f"大盤融資維持率 {result['maintenance_ratio']:.2f}% 未低於 {cfg['maintenance_max']:.0f}%"
        )
    if decline_ok:
        result["reasons"].append(
            f"融資餘額 5 日 {result['margin_5d_change_pct']:+.1f}%（減少 ≥ {cfg['margin_5d_decline_pct']:.0f}%）"
        )
    else:
        result["reasons"].append(
            f"融資餘額 5 日 {result['margin_5d_change_pct']:+.1f}%（未達減少 ≥ {cfg['margin_5d_decline_pct']:.0f}%）"
        )
    result["passed"] = bool(ratio_ok and decline_ok)
    result["status"] = "pass" if result["passed"] else "not_triggered"
    result["status_label"] = "市場閘門通過" if result["passed"] else "市場閘門未通過"
    logger.info(
        "[MaXinfa] Margin gate passed=%s ratio=%s change_5d=%s",
        result["passed"],
        result["maintenance_ratio"],
        result["margin_5d_change_pct"],
    )
    return result


def _stock_pe(item: Dict[str, Any]) -> Optional[float]:
    for key in ("pe_ratio", "radar_pe"):
        value = item.get(key)
        if isinstance(value, (int, float)) and value > 0:
            return float(value)
    return None


def _stock_rev_yoy(item: Dict[str, Any]) -> Optional[float]:
    value = item.get("radar_rev_yoy")
    if isinstance(value, (int, float)):
        return float(value)
    return None


def evaluate_bo_bo_cao(
    item: Dict[str, Any],
    margin_gate: Optional[Dict[str, Any]],
    trade_date: Any,
    *,
    thresholds: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """Per-stock 波波操 badge: all three gates must pass.

    Returns ``{"eligible": bool, "label": "波波操", "gates": {...},
    "title": ..., "reasons": [...], "warning": ...}``. Never raises.
    """
    cfg = thresholds or load_ma_xinfa_thresholds()
    result: Dict[str, Any] = {
        "eligible": False,
        "label": "波波操",
        "gates": {"market": False, "season": False, "stock": False},
        "pe": None,
        "pe_proxy": True,
        "industry": None,
        "rev_yoy": None,
        "title": "",
        "reasons": [],
        "warning": BO_BO_CAO_WARNING,
    }
    try:
        item = item or {}
        base = str(item.get("base_code") or item.get("stock_code") or "").strip()
        industry = str(item.get("radar_industry") or "").strip()
        result["industry"] = industry or None
        result["pe"] = _stock_pe(item)
        result["rev_yoy"] = _stock_rev_yoy(item)

        # Market gate (shared, evaluated once per run).
        market_ok = bool((margin_gate or {}).get("passed"))
        result["gates"]["market"] = market_ok

        # Season gate: December.
        month = _trade_month(trade_date)
        if month is None:
            month = date.today().month
        season_ok = month == SEASON_MONTH
        result["gates"]["season"] = season_ok

        # Stock gate: low valuation + strong essential electronics chain,
        # no high-PE dream stocks. ETFs (00开头) are not swing-long stocks.
        stock_reasons: List[str] = []
        stock_ok = True
        if base.startswith("00"):
            stock_ok = False
            stock_reasons.append("ETF 不列入波波操")
        if not industry:
            stock_ok = False
            stock_reasons.append("無產業資料")
        elif any(key in industry for key in DREAM_STOCK_INDUSTRY_KEYWORDS):
            stock_ok = False
            stock_reasons.append(f"{industry}屬高本益比夢想股產業（光通訊為例），避開")
        elif not any(key in industry for key in STRONG_DEMAND_INDUSTRY_KEYWORDS):
            stock_ok = False
            stock_reasons.append(f"{industry}非強剛需電子鏈（記憶體／HBM、半導體、被動元件）")
        if result["pe"] is None:
            stock_ok = False
            stock_reasons.append("無本益比資料（forward PE 代理指標缺失）")
        elif result["pe"] > cfg["max_pe"]:
            stock_ok = False
            stock_reasons.append(f"本益比 {result['pe']:.1f} 高於低估值門檻 {cfg['max_pe']:.0f} 倍")
        if result["rev_yoy"] is None:
            stock_ok = False
            stock_reasons.append("無營收年增資料")
        elif result["rev_yoy"] <= 0:
            stock_ok = False
            stock_reasons.append(f"營收年增 {result['rev_yoy']:+.1f}% 未為正")
        result["gates"]["stock"] = stock_ok
        result["reasons"].extend(stock_reasons)
        if not market_ok:
            result["reasons"].append("市場閘門未通過")
        if not season_ok:
            result["reasons"].append("非 12 月，季節閘門未開啟")

        result["eligible"] = bool(market_ok and season_ok and stock_ok)
        if result["eligible"]:
            gate = margin_gate or {}
            result["title"] = (
                "波波操：大盤融資維持率 "
                f"{gate.get('maintenance_ratio'):.2f}%（＜{cfg['maintenance_max']:.0f}%）"
                f" · 融資餘額 5 日 {gate.get('margin_5d_change_pct'):+.1f}%"
                f"（減少 ≥ {cfg['margin_5d_decline_pct']:.0f}%）"
                f" · 12 月 · {industry} · 本益比 {result['pe']:.1f}"
                "（以本益比＋營收成長代理 forward PE 與強剛需電子鏈）"
                f" · 營收年增 {result['rev_yoy']:+.1f}%。"
                f"{BO_BO_CAO_WARNING}"
            )
    except Exception as exc:  # noqa: BLE001 - badge evaluation must never break the run
        logger.warning("[MaXinfa] BoBoCao evaluation failed (%s): %s", type(exc).__name__, exc)
        result["eligible"] = False
        result["reasons"].append("評估異常")
    return result


def build_ma_tui_tui(margin: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """馬推推 monitor-card payload (market level, not a stock label).

    The card always carries the two trigger conditions and the risk notes
    (static method content); live values degrade to "資料不足" when the
    margin / index fetch failed. ``realtime_feed_available`` is False:
    there is no futures / TXO live-quote feed in the system, so the card
    must show "待即時報價" and never an invented live trigger.
    """
    margin = margin or {}
    taiex_pct = margin.get("taiex_change_pct")
    taiex_date = margin.get("taiex_date")
    limit_down = bool(margin.get("limit_down_day"))
    if isinstance(taiex_pct, (int, float)) and taiex_date:
        if limit_down:
            limit_down_line = (
                f"最近交易日 {taiex_date}：加權指數 {taiex_pct:+.2f}%。"
                "出現過跌停日（事後標示，不代表當下可交易）。"
            )
        else:
            limit_down_line = (
                f"最近交易日 {taiex_date}：加權指數 {taiex_pct:+.2f}%。未出現跌停日。"
            )
    else:
        limit_down_line = "大盤日資料不足，無法判定是否出現過跌停日。"
    return {
        "status": MA_TUI_TUI_STATUS,
        "realtime_feed_available": False,
        "feed_note": FEED_NOTE_TEXT,
        "trigger_a": TRIGGER_A_TEXT,
        "trigger_b": TRIGGER_B_TEXT,
        "limit_down_day": limit_down,
        "limit_down_date": taiex_date if limit_down else None,
        "limit_down_line": limit_down_line,
        "taiex_change_pct": taiex_pct if isinstance(taiex_pct, (int, float)) else None,
        "taiex_date": taiex_date,
        "risk_notes": list(RISK_NOTES),
    }


def build_ma_xinfa_payload(
    margin: Optional[Dict[str, Any]],
    margin_gate: Optional[Dict[str, Any]],
    bo_bo_cao_count: int,
    trade_date: Any,
) -> Dict[str, Any]:
    """Assemble the ``ma_xinfa`` bundle payload for the cockpit page."""
    margin = margin or {}
    gate = margin_gate or {}
    return {
        "ma_tui_tui": build_ma_tui_tui(margin),
        "margin": {
            "status": gate.get("status", "insufficient_data"),
            "status_label": gate.get("status_label", "資料不足"),
            "passed": bool(gate.get("passed")),
            "maintenance_ratio": gate.get("maintenance_ratio"),
            "maintenance_ratio_date": gate.get("maintenance_ratio_date"),
            "margin_5d_change_pct": gate.get("margin_5d_change_pct"),
            "margin_date": gate.get("margin_date"),
            "reasons": list(gate.get("reasons") or []),
            "errors": list(margin.get("errors") or []),
        },
        "bo_bo_cao_count": int(bo_bo_cao_count),
        "trade_date": str(trade_date or ""),
        "warning": BO_BO_CAO_WARNING,
    }
