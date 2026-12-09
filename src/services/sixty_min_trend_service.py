"""60-minute K + 三刀流 (three-sword flow) trend service.

三刀流 is a swing-trading (波段交易) framework on hourly K:
- 張飛 20MA (blue): 開路先鋒, most sensitive, first to reflect turns.
- 關羽 60MA (green): 定生死 / 多空分水嶺; above = bullish bias.
- 劉備 240MA (orange): 定大局, slowest to turn, most weight.

Formation rule (三軍列陣才出手):
- 多方排列 (bull): price > 20MA > 60MA > 240MA — long only.
- 空方排列 (bear): price < 20MA < 60MA < 240MA — short only.
- 糾結 (tangled): the three lines are intertwined — wait, 收兵.

Confirmation in three steps: 跌破小綠 (關羽 60MA) -> no long positions;
收復小橘 (劉備 240MA) -> shorts end; 多頭排列 -> go long.

Taiwan adaptation: the TW session (09:00-13:30) yields ~4 full 60-min
bars per day plus a 30-min tail bar, so 240MA ≈ 53-60 trading days ≈
季線 — much slower than the same-named MA in near-24h overseas
futures. The 20 / 60 / 240 numbers and colors are kept unchanged, but
the TW day-count correspondence is stated here and in the UI; the
"1 week-1 month" holding period from the original material is NOT
presented as a Taiwan promise.

Data: Yahoo v8 chart, interval="60m", range="3mo" (Yahoo 60m lookback
is ~60 days, so 240 bars may not be fully available). 60-min K is
kept separate and is NEVER written into the daily SQLite StockDaily
table. When fewer than 240 bars are available, MA240 is None and the
formation is reported as "insufficient" (資料不足) — numbers are
never fabricated. MA math is a plain simple moving average of closes,
the same as ``src/agent/tools/analysis_tools.py`` ``calculate_ma``.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Optional, Sequence

from src.services.day_trader_engine import _yahoo_fetch_json, parse_yahoo_chart_bars

logger = logging.getLogger(__name__)

# 三刀流 colors — fixed by the framework definition, do not change.
SAN_DAO_LIU_COLORS = {
    "ma20": "#3b82f6",  # 張飛 blue
    "ma60": "#22c55e",  # 關羽 green
    "ma240": "#f59e0b",  # 劉備 orange
}
SAN_DAO_LIU_NAMES = {"ma20": "張飛", "ma60": "關羽", "ma240": "劉備"}
SAN_DAO_LIU_PERIODS = (20, 60, 240)
# TW session: ~4.5 sixty-minute bars per trading day, so 240 bars span
# roughly 53-60 trading days (about a quarterly line / 季線).
SAN_DAO_LIU_TW_NOTE = "台股 60 分 K 的 240MA ≈ 53–60 個交易日 ≈ 季線"
MIN_BARS_FOR_MA240 = 240


def _sma(closes: Sequence[float], period: int) -> Optional[float]:
    if len(closes) < period:
        return None
    return sum(closes[-period:]) / period


def compute_san_dao_liu(
    closes: Sequence[float],
    *,
    last_close: Optional[float] = None,
) -> Dict[str, Any]:
    """Pure formation judgement from a list of 60-min closes (ascending).

    Returns ma20/ma60/ma240 (None when samples are short), the formation
    ("bull" / "bear" / "tangled" / "insufficient"), above/below status
    for 關羽 (60MA) and 劉備 (240MA), and the bar count.
    """
    closes = [float(c) for c in closes if c is not None]
    price = float(last_close) if last_close is not None else (closes[-1] if closes else None)
    ma20 = _sma(closes, 20)
    ma60 = _sma(closes, 60)
    ma240 = _sma(closes, 240)
    result: Dict[str, Any] = {
        "bars": len(closes),
        "price": price,
        "ma20": ma20,
        "ma60": ma60,
        "ma240": ma240,
        "formation": "insufficient",
        "formation_label": "資料不足",
        "above_ma60": None,  # 關羽 (小綠)
        "above_ma240": None,  # 劉備 (小橘)
        "reclaimed_ma240": False,
        "broke_below_ma60": False,
        "tw_note": SAN_DAO_LIU_TW_NOTE,
    }
    if price is None or ma240 is None:
        return result
    result["above_ma60"] = price > ma60 if ma60 is not None else None
    result["above_ma240"] = price > ma240
    # Match Radar compute_technicals_60m crossover semantics:
    # reclaimed_ma240 = previous bar close <= prev MA240 and current close > MA240
    # broke_below_ma60 = previous bar close >= prev MA60 and current close < MA60
    prev_closes = closes[:-1]
    prev_price = prev_closes[-1] if prev_closes else None
    prev_ma60 = _sma(prev_closes, 60)
    prev_ma240 = _sma(prev_closes, 240)
    result["reclaimed_ma240"] = bool(
        prev_price is not None
        and prev_ma240 is not None
        and prev_price <= prev_ma240
        and price > ma240
    )
    result["broke_below_ma60"] = bool(
        ma60 is not None
        and prev_price is not None
        and prev_ma60 is not None
        and prev_price >= prev_ma60
        and price < ma60
    )
    if ma20 is not None and ma60 is not None:
        if price > ma20 > ma60 > ma240:
            result["formation"] = "bull"
            result["formation_label"] = "多頭排列"
        elif price < ma20 < ma60 < ma240:
            result["formation"] = "bear"
            result["formation_label"] = "空頭排列"
        else:
            result["formation"] = "tangled"
            result["formation_label"] = "糾結觀望"
    return result


def _alt_tw_symbol(symbol: str) -> Optional[str]:
    upper = str(symbol or "").strip().upper()
    if upper.endswith(".TW"):
        return upper[:-3] + ".TWO"
    if upper.endswith(".TWO"):
        return upper[:-4] + ".TW"
    return None


def fetch_sixty_min_closes(
    symbol: str,
    *,
    range_: str = "3mo",
    timeout: float = 15.0,
) -> Dict[str, Any]:
    """Fetch 60-min closes for one Yahoo symbol. Fail-open per symbol, with .TW/.TWO fallback."""
    used_symbol = symbol
    payload = _yahoo_fetch_json(symbol, rng=range_, interval="60m", timeout=timeout)
    if not payload:
        alt = _alt_tw_symbol(symbol)
        if alt:
            alt_payload = _yahoo_fetch_json(alt, rng=range_, interval="60m", timeout=timeout)
            if alt_payload:
                payload = alt_payload
                used_symbol = alt
    if not payload:
        return {
            "symbol": symbol, "closes": [], "bars": 0,
            "last_close": None, "last_bar_date": None, "error": "fetch_failed",
        }
    _, bars = parse_yahoo_chart_bars(payload)
    closes = [float(bar["c"]) for bar in bars]
    return {
        "symbol": used_symbol,
        "closes": closes,
        "bars": len(closes),
        "last_close": closes[-1] if closes else None,
        "last_bar_date": bars[-1]["date"] if bars else None,
        "error": None,
    }


def evaluate_sixty_min_trends(
    codes: Sequence[str],
    *,
    max_workers: int = 8,
    timeout: float = 15.0,
    range_: str = "3mo",
) -> Dict[str, Dict[str, Any]]:
    """Fetch 60-min K and compute 三刀流 for each code (concurrent).

    Returns {code: san_dao_liu dict}. Codes that fail to fetch get
    formation "insufficient" with bars=0 — never fabricated.
    """
    codes = [str(c).strip() for c in codes if str(c).strip()]
    results: Dict[str, Dict[str, Any]] = {}
    if not codes:
        return results
    with ThreadPoolExecutor(max_workers=max(1, min(16, max_workers))) as pool:
        futures = {pool.submit(fetch_sixty_min_closes, code, range_=range_, timeout=timeout): code for code in codes}
        for future in as_completed(futures):
            code = futures[future]
            try:
                fetched = future.result()
            except Exception as exc:  # noqa: BLE001 - one symbol must not break the run
                logger.warning("[SanDaoLiu] %s fetch raised (%s): %s", code, type(exc).__name__, exc)
                fetched = {
                    "symbol": code, "closes": [], "bars": 0,
                    "last_close": None, "last_bar_date": None, "error": "exception",
                }
            trend = compute_san_dao_liu(fetched["closes"], last_close=fetched["last_close"])
            trend["symbol"] = code
            trend["last_bar_date"] = fetched["last_bar_date"]
            trend["fetch_error"] = fetched["error"]
            results[code] = trend
    bar_counts = sorted(trend["bars"] for trend in results.values())
    full = sum(1 for trend in results.values() if trend["bars"] >= MIN_BARS_FOR_MA240)
    logger.info(
        "[SanDaoLiu] 60m evaluated codes=%d ma240_ready=%d bars_min=%s bars_median=%s bars_max=%s",
        len(results),
        full,
        bar_counts[0] if bar_counts else 0,
        bar_counts[len(bar_counts) // 2] if bar_counts else 0,
        bar_counts[-1] if bar_counts else 0,
    )
    return results
