# -*- coding: utf-8 -*-
"""Taiwan-adapted Day-Trader-Skill primary analysis engine (stdlib only).

Faithfully ports and adapts the core deterministic methodologies from
`Jakeschincariol/day-trader-skill` (MIT) natively for Taiwan TWSE (`.TW`) and
TPEx (`.TWO`) equities & ETFs (Taipei UTC+8, 09:00-13:30 = 54 five-minute bars,
Taiwan tick-size rounding, 1,000-share lots / odd-lot sizing):

  1. Chart Scanner (`scan_daily_setups`, `scan_intraday_orb`)
     - Daily setups: `breakout_20d`, `bull_flag`, `reclaim_ma20`, `oversold`,
       `oversold_bounce`, plus Wilder RSI(14), ATR(14), MA5/MA20/MA60, streaks.
     - Intraday ORB: Taiwan 09:00-09:15 (15-min = 3 x 5m bars) opening-range
       high/low and first completed 5m close strictly above OR-high.
  2. Entry Timer (`evaluate_entry_signal`)
     - Classifies setup state: `triggered`, `waiting`, `expired`, `avoid`.
  3. Exit Planner (`build_exit_plan`)
     - Structural pre-trade stop-loss (OR-mid / Swing-Low / 1.5x ATR14, rounded
       down to valid Taiwan tick size) and R-multiple targets before entry.
  4. Time Machine (`run_intraday_timemachine`, `run_swing_timemachine`)
     - 10,000 deterministic Monte Carlo bootstrap replays (seed 19) using the
       stock's own recent bars with conservative stop-first collision rule,
       percentile fan-chart bands, plus real-bar historical setup backtest and
       honest break-even lean verdict.
  5. Risk Gate (`evaluate_risk_gate`)
     - Pre-trade PASS / WARN / BLOCK gate enforcing Taiwan disposal blocks,
       downtrend/falling-streak blocks, minimum Reward:Risk, stop-width bounds,
       and Time Machine statistical edge checks.
  6. Position Sizer (`calculate_tw_position_size`)
     - Computes exact Taiwan lots (`張`) and odd lots (`零股`) from account
       budget and max loss per trade.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
import json
import logging
import math
import random
import statistics
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple
import urllib.error
import urllib.parse
import urllib.request

logger = logging.getLogger(__name__)

_TAIPEI_TZ = timezone(timedelta(hours=8))
_YAHOO_HOSTS = ("https://query2.finance.yahoo.com", "https://query1.finance.yahoo.com")
_UA = "Mozilla/5.0 (compatible; TW-DayTrader-Engine/2.0; +https://github.com/Jakeschincariol/day-trader-skill)"

# Taiwan regular trading session: 09:00 - 13:30 Taipei (270 minutes = 54 five-minute bars)
TW_OPEN_MIN = 9 * 60
TW_CLOSE_MIN = 13 * 60 + 30
TW_FLAT_BY_MIN = 13 * 60 + 20
TW_BAR_MIN = 5
TW_SESSION_BARS = (TW_CLOSE_MIN - TW_OPEN_MIN) // TW_BAR_MIN  # 54 bars (09:00 .. 13:25)
TW_MIN_FULL_SESSIONS = 15

# Time Machine verdict thresholds (matching day-trader-skill/trader-timemachine)
TM_COIN_FLIP = 0.05
TM_STRONG = 0.15
TM_MANY_NEITHER = 0.40
TM_BAND_Q = (0.05, 0.25, 0.50, 0.75, 0.95)

SETUP_LABELS_ZH: Dict[str, str] = {
    "orb": "開盤區間突破 ORB",
    "breakout_20d": "20日新高突破",
    "bull_flag": "多頭旗形收斂",
    "reclaim_ma20": "站回月線 MA20",
    "oversold_bounce": "超賣反彈",
    "oversold": "RSI 超賣警戒",
}

# 1日 ~ 6個月 (營業日 / trading days) multi-timeframe specs: (key, zh_label, trading_days)
TIMEFRAME_SPECS: Tuple[Tuple[str, str, int], ...] = (
    ("1d", "1日", 1),
    ("2d", "2日", 2),
    ("3d", "3日", 3),
    ("4d", "4日", 4),
    ("5d", "5日", 5),
    ("7d", "7日", 7),
    ("10d", "10日", 10),
    ("11d", "11日", 11),
    ("12d", "12日", 12),
    ("13d", "13日", 13),
    ("14d", "14日", 14),
    ("15d", "15日", 15),
    ("16d", "16日", 16),
    ("18d", "18日", 18),
    ("1m", "1月", 20),
    ("21d", "21日", 21),
    ("23d", "23日", 23),
    ("24d", "24日", 24),
    ("1.5m", "1.5月", 30),
    ("2m", "2月", 40),
    ("2.5m", "2.5月", 50),
    ("3m", "3月", 60),
    ("4m", "4月", 80),
    ("6m", "6月", 120),
)


# ---------------------------------------------------------------------------
# Taiwan Tick-Size & Numeric Helpers
# ---------------------------------------------------------------------------

def is_tw_etf_code(code: str) -> bool:
    """Return True if a Taiwan stock code is an ETF (starts with '00', e.g. 0050.TW, 00878)."""
    base = str(code or "").strip().upper().split(".")[0]
    return base.startswith("00") and len(base) >= 4


def tw_tick_size(price: float, *, is_etf: bool = False) -> float:
    """Return official TWSE/TPEx tick size for a given TWD price.

    Taiwan ETFs (00xxx) use 0.01 below NT$50 and 0.05 at/above NT$50;
    regular equities follow the 6-tier TWSE/TPEx tick schedule.
    """
    if is_etf:
        return 0.01 if price < 50.0 else 0.05
    if price < 10.0:
        return 0.01
    if price < 50.0:
        return 0.05
    if price < 100.0:
        return 0.10
    if price < 500.0:
        return 0.50
    if price < 1000.0:
        return 1.00
    return 5.00


def round_tw_price(price: float, *, direction: str = "nearest", is_etf: bool = False) -> float:
    """Round price to a valid TWSE/TPEx tick size (`down`, `up`, or `nearest`)."""
    if price <= 0 or not math.isfinite(price):
        return 0.0
    tick = tw_tick_size(price, is_etf=is_etf)
    steps = price / tick
    if direction == "down":
        val = math.floor(steps + 1e-9) * tick
    elif direction == "up":
        val = math.ceil(steps - 1e-9) * tick
    else:
        val = round(steps) * tick
    return round(val, 2)


def _safe_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
        return num if math.isfinite(num) else None
    except (TypeError, ValueError):
        return None


def _safe_int(val: Any, default: int = 0) -> int:
    """STK-04 DSA-21: parse ints without crashing on '2次' / '1.0' / inf / None.

    A leading numeric prefix is honoured ('2次' -> 2) so a notice count
    written with a unit suffix still trips the regulatory gate instead of
    silently degrading to 0 (fail-visible, never fail-open).
    """
    num = _safe_float(val)
    if num is not None:
        return int(round(num))
    if isinstance(val, str):
        text = val.strip().replace(",", "")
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


# STK-04 / Pusen P0 residuals #1-#3: only an explicit "ok" means the
# anti-trap risk data actually ran clean. Missing / unknown / partial /
# disabled / unavailable must never be treated as ok (fail-closed).
ANTI_TRAP_STATUSES = frozenset({"ok", "partial", "unavailable", "disabled", "unknown"})


def normalize_anti_trap_status(val: Any) -> str:
    """Normalize an anti_trap_status value; anything unrecognized -> 'unknown'."""
    status = str(val or "").strip().lower()
    return status if status in ANTI_TRAP_STATUSES else "unknown"


def _percentile(sorted_vals: Sequence[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(q * len(sorted_vals))))
    return float(sorted_vals[idx])


def _clock_hhmm(minutes: int) -> str:
    h, m = divmod(int(minutes), 60)
    return f"{h:02d}:{m:02d}"


# ---------------------------------------------------------------------------
# Yahoo Finance v8 Fetcher & Parser (Zero-dependency, polite retry)
# ---------------------------------------------------------------------------

def _yahoo_fetch_json(symbol: str, *, rng: str, interval: str, timeout: float = 15.0) -> Optional[Dict[str, Any]]:
    path = f"/v8/finance/chart/{urllib.parse.quote(symbol)}?range={rng}&interval={interval}"
    for host_idx, host in enumerate(_YAHOO_HOSTS):
        if host_idx > 0:
            time.sleep(0.25)
        for attempt in range(2):
            req = urllib.request.Request(
                host + path,
                headers={"User-Agent": _UA, "Accept": "application/json"},
            )
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    return json.loads(resp.read().decode("utf-8", "replace"))
            except urllib.error.HTTPError as exc:
                code = exc.code
                try:
                    exc.close()
                except Exception:
                    pass
                if code == 429 and attempt == 0:
                    time.sleep(1.5)
                    continue
                if code in (429, 500, 502, 503, 504):
                    break
                return None
            except Exception:
                break
    return None


def parse_yahoo_chart_bars(payload: Dict[str, Any]) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Parse Yahoo v8 chart JSON into (meta, list of OHLCV bar dicts in Taipei time)."""
    if not isinstance(payload, dict):
        return {}, []
    results = ((payload.get("chart") or {}).get("result")) or []
    if not results or not isinstance(results[0], dict):
        return {}, []
    res = results[0]
    meta = res.get("meta") or {}
    timestamps = res.get("timestamp") or []
    quote = (((res.get("indicators") or {}).get("quote")) or [{}])[0] or {}
    opens = quote.get("open") or []
    highs = quote.get("high") or []
    lows = quote.get("low") or []
    closes = quote.get("close") or []
    vols = quote.get("volume") or []

    bars: List[Dict[str, Any]] = []
    for i, ts in enumerate(timestamps):
        if ts is None:
            continue
        c = _safe_float(closes[i] if i < len(closes) else None)
        if c is None or c <= 0:
            continue
        o = _safe_float(opens[i] if i < len(opens) else None) or c
        h = _safe_float(highs[i] if i < len(highs) else None) or max(o, c)
        lo = _safe_float(lows[i] if i < len(lows) else None) or min(o, c)
        v = int(_safe_float(vols[i] if i < len(vols) else None) or 0)
        dt_tpe = datetime.fromtimestamp(int(ts), _TAIPEI_TZ)
        bars.append({
            "t": int(ts),
            "date": dt_tpe.date().isoformat(),
            "time": dt_tpe.strftime("%H:%M"),
            "minutes": dt_tpe.hour * 60 + dt_tpe.minute,
            "second": dt_tpe.second,
            "o": float(o),
            "h": float(max(h, o, c)),
            "l": float(min(lo, o, c)),
            "c": float(c),
            "v": v,
        })
    return meta, bars


# ---------------------------------------------------------------------------
# Pillar 1: Technical Indicators & Chart Scanner (Daily + Taiwan 15m ORB)
# ---------------------------------------------------------------------------

def wilder_rsi(closes: Sequence[float], period: int = 14) -> Optional[float]:
    """Wilder's smoothed RSI (matching day-trader-skill/trader-scanner/scan.py)."""
    if len(closes) < period + 1:
        return None
    gains = [max(0.0, closes[i] - closes[i - 1]) for i in range(1, period + 1)]
    losses = [max(0.0, closes[i - 1] - closes[i]) for i in range(1, period + 1)]
    avg_g = sum(gains) / period
    avg_l = sum(losses) / period
    for i in range(period + 1, len(closes)):
        diff = closes[i] - closes[i - 1]
        g = max(0.0, diff)
        lo = max(0.0, -diff)
        avg_g = (avg_g * (period - 1) + g) / period
        avg_l = (avg_l * (period - 1) + lo) / period
    # STK-04 DSA-15: a perfectly flat series (no gains AND no losses,
    # e.g. halted / illiquid) is neutral RSI 50, not overbought 100.
    if avg_l <= 1e-12 and avg_g <= 1e-12:
        return 50.0
    if avg_l <= 1e-12:
        return 100.0
    rs = avg_g / avg_l
    return round(100.0 - 100.0 / (1.0 + rs), 1)


def compute_atr(bars: Sequence[Dict[str, Any]], period: int = 14) -> Optional[float]:
    """True-range Wilder ATR over OHLC bar dicts."""
    if len(bars) < 2:
        return None
    trs: List[float] = []
    for i in range(1, len(bars)):
        prev_c = bars[i - 1]["c"]
        h = bars[i]["h"]
        lo = bars[i]["l"]
        tr = max(h - lo, abs(h - prev_c), abs(lo - prev_c))
        trs.append(tr)
    if not trs:
        return None
    # STK-04 DSA-15: fewer true ranges than the period is not an ATR14;
    # return None (callers fall back) instead of a mislabelled mean.
    if len(trs) < period:
        return None
    atr = sum(trs[:period]) / period
    for tr in trs[period:]:
        atr = (atr * (period - 1) + tr) / period
    return round(atr, 3)


def _ema_series(vals: Sequence[float], period: int) -> List[float]:
    if not vals:
        return []
    k = 2.0 / (period + 1.0)
    out = [float(vals[0])]
    for v in vals[1:]:
        out.append(float(v) * k + out[-1] * (1.0 - k))
    return out


def compute_multi_timeframe_metrics(daily_bars: Sequence[Dict[str, Any]]) -> Tuple[Dict[str, Dict[str, Any]], List[List[Any]]]:
    """Compute 1日 ~ 6個月 multi-timeframe metrics (ret, OHLC candle, MACD, MA bias, trapped%, vol) + 60d chart bars."""
    by_date: Dict[str, Dict[str, Any]] = {b["date"]: b for b in daily_bars}
    bars = [by_date[d] for d in sorted(by_date)]
    if len(bars) < 2:
        return {}, []

    closes = [float(b["c"]) for b in bars]
    last_c = closes[-1]

    # Daily MACD (12, 26, 9)
    ema12 = _ema_series(closes, 12)
    ema26 = _ema_series(closes, 26)
    dif_series = [a - b for a, b in zip(ema12, ema26)]
    dea_series = _ema_series(dif_series, 9)
    hist_series = [d - e for d, e in zip(dif_series, dea_series)]

    tf_map: Dict[str, Dict[str, Any]] = {}
    for key, label, n_days in TIMEFRAME_SPECS:
        if len(bars) < 2:
            continue
        win_len = min(n_days, len(bars))
        window = bars[-win_len:]
        # Reference close right before the window for period return
        if len(bars) > n_days:
            ref_c = float(bars[-n_days - 1]["c"])
        else:
            ref_c = float(window[0]["o"]) or float(window[0]["c"])
        ret_pct = round(((last_c / ref_c) - 1.0) * 100.0, 2) if ref_c > 0 else 0.0

        # Aggregated multi-day candlestick OHLC
        agg_o = round(float(window[0]["o"]), 2)
        agg_h = round(max(float(b["h"]) for b in window), 2)
        agg_l = round(min(float(b["l"]) for b in window), 2)
        agg_c = round(last_c, 2)

        # Period moving average bias (for 1d use None/MA5, for >=2d use exact N-day MA)
        if n_days >= 2 and len(closes) >= n_days:
            ma_n = sum(closes[-n_days:]) / float(n_days)
            bias_pct: Optional[float] = round(((last_c - ma_n) / ma_n) * 100.0, 2) if ma_n > 0 else None
        elif n_days == 1 and len(closes) >= 5:
            ma5 = sum(closes[-5:]) / 5.0
            bias_pct = round(((last_c - ma5) / ma5) * 100.0, 2) if ma5 > 0 else None
        else:
            bias_pct = None

        # Period MACD / momentum normalized to price (%)
        if n_days <= 5:
            hist_now = hist_series[-1]
            hist_prev = hist_series[-2] if len(hist_series) >= 2 else hist_now
        else:
            # Average histogram slope over recent sub-window for medium/long horizons
            sub = max(2, min(len(hist_series), n_days // 4))
            hist_now = sum(hist_series[-sub:]) / float(sub)
            prev_slice = hist_series[-2 * sub : -sub]
            hist_prev = (sum(prev_slice) / float(len(prev_slice))) if prev_slice else hist_now

        macd_norm = round((hist_now / last_c) * 100.0, 3) if last_c > 0 else 0.0
        macd_rising = hist_now >= hist_prev

        # Volume-weighted overhead trapped supply % within max(n_days, 20) lookback
        trap_win = bars[-min(len(bars), max(n_days, 20)):]
        tot_v = 0.0
        above_v = 0.0
        for b in trap_win:
            typical = (float(b["h"]) + float(b["l"]) + float(b["c"])) / 3.0
            w = max(1.0, float(b.get("v") or 1))
            tot_v += w
            if typical > last_c * 1.003:
                above_v += w
        trapped_pct = round((above_v / tot_v) * 100.0, 0) if tot_v > 0 else 0.0

        avg_vol_lots = int(round((sum(float(b.get("v") or 0) for b in window) / float(len(window))) / 1000.0))
        tf_map[key] = {
            "label": label,
            "days": n_days,
            "ret": ret_pct,
            "o": agg_o,
            "h": agg_h,
            "l": agg_l,
            "c": agg_c,
            "bias": bias_pct,
            "macd": macd_norm,
            "macd_up": bool(macd_rising),
            "trapped": int(trapped_pct),
            "vol_lots": avg_vol_lots,
        }

    # Compact 155-trading-day daily OHLCV bars (6 calendar months + MA20 headroom) for interactive Detail Modal chart & dynamic client-side horizons
    chart_bars = [
        [
            b["date"][5:],  # MM-DD
            round(float(b["o"]), 2),
            round(float(b["h"]), 2),
            round(float(b["l"]), 2),
            round(float(b["c"]), 2),
            int(round(float(b.get("v") or 0) / 1000.0)),
        ]
        for b in bars[-155:]
    ]
    return tf_map, chart_bars


def scan_daily_setups(daily_bars: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Run Day-Trader-Skill daily chart scanner on Taiwan daily OHLCV bars."""
    # Deduplicate by date (latest bar wins)
    by_date: Dict[str, Dict[str, Any]] = {}
    for b in daily_bars:
        by_date[b["date"]] = b
    bars = [by_date[d] for d in sorted(by_date)]
    if len(bars) < 6:
        return {
            "bars_count": len(bars),
            "setups": [],
            "setup_labels": [],
            "close": bars[-1]["c"] if bars else None,
            "change_pct": None,
            "trend_regime": "unknown",
        }

    closes = [b["c"] for b in bars]
    vols = [b["v"] for b in bars]
    last_bar = bars[-1]
    prev_bar = bars[-2]
    last_c = last_bar["c"]
    change_pct = round(((last_c - prev_bar["c"]) / prev_bar["c"]) * 100.0, 2) if prev_bar["c"] > 0 else 0.0

    ma5 = round(sum(closes[-5:]) / 5.0, 2) if len(closes) >= 5 else None
    ma20 = round(sum(closes[-20:]) / 20.0, 2) if len(closes) >= 20 else None
    ma60 = round(sum(closes[-60:]) / 60.0, 2) if len(closes) >= 60 else None
    bias_ma5 = round(((last_c - ma5) / ma5) * 100.0, 2) if (ma5 and ma5 > 0) else None
    bias_ma20 = round(((last_c - ma20) / ma20) * 100.0, 2) if (ma20 and ma20 > 0) else None

    rsi14 = wilder_rsi(closes, 14)
    rsi14_prev = wilder_rsi(closes[:-1], 14) if len(closes) > 15 else None
    atr14 = compute_atr(bars[-30:], 14)
    atr_pct = round((atr14 / last_c) * 100.0, 2) if (atr14 and last_c > 0) else None

    vol_ma5 = (sum(vols[-6:-1]) / 5.0) if len(vols) >= 6 else (sum(vols[:-1]) / max(1, len(vols) - 1))
    vol_ratio = round(last_bar["v"] / vol_ma5, 2) if vol_ma5 > 0 else None

    # Consecutive up / down closing streak
    up_streak = 0
    down_streak = 0
    for i in range(len(closes) - 1, 0, -1):
        if closes[i] > closes[i - 1]:
            if down_streak > 0:
                break
            up_streak += 1
        elif closes[i] < closes[i - 1]:
            if up_streak > 0:
                break
            down_streak += 1
        else:
            break

    ret_5d = round(((last_c / closes[-6]) - 1.0) * 100.0, 2) if len(closes) >= 6 and closes[-6] > 0 else None
    ret_20d = round(((last_c / closes[-21]) - 1.0) * 100.0, 2) if len(closes) >= 21 and closes[-21] > 0 else None

    high_20d = round(max(closes[-21:-1]), 2) if len(closes) >= 21 else round(max(closes[:-1]), 2)
    swing_low_5d = round(min(b["l"] for b in bars[-5:]), 2)
    swing_low_10d = round(min(b["l"] for b in bars[-10:]), 2) if len(bars) >= 10 else swing_low_5d

    # Exact Day-Trader-Skill setups (from trader-scanner/scan.py::find_setups)
    setups: List[str] = []
    if len(closes) >= 21:
        hi20 = max(closes[-21:-1])
        ma20_prev = sum(closes[-21:-1]) / 20.0
        if last_c > hi20:
            setups.append("breakout_20d")
        if len(closes) >= 16:
            run = closes[-6] / closes[-16] - 1.0
            rng5 = (max(closes[-5:]) - min(closes[-5:])) / last_c if last_c > 0 else 1.0
            if run > 0.10 and rng5 < 0.05:
                setups.append("bull_flag")
        if ma20 is not None and closes[-2] < ma20_prev and last_c > ma20:
            setups.append("reclaim_ma20")
    if rsi14 is not None and rsi14 < 30.0:
        setups.append("oversold")
    if rsi14_prev is not None and rsi14_prev < 30.0 and last_c > closes[-2]:
        setups.append("oversold_bounce")

    # Trend regime classification
    if ma5 is not None and ma20 is not None:
        if last_c > ma5 > ma20 and (ma60 is None or ma20 >= ma60) and down_streak == 0:
            trend_regime = "strong_bull"
        elif last_c > ma20 and down_streak < 2:
            trend_regime = "bull"
        elif last_c < ma5 and last_c < ma20 and (down_streak >= 2 or (ret_5d is not None and ret_5d <= -3.0)):
            trend_regime = "downtrend"
        elif last_c < ma5 or last_c < ma20:
            trend_regime = "weak"
        else:
            trend_regime = "range"
    else:
        trend_regime = "weak" if down_streak >= 2 else "range"

    return {
        "bars_count": len(bars),
        "last_date": last_bar["date"],
        "close": round(last_c, 2),
        "change_pct": change_pct,
        "sparkline": [round(c, 2) for c in closes[-10:]],
        "ma5": ma5,
        "ma20": ma20,
        "ma60": ma60,
        "bias_ma5": bias_ma5,
        "bias_ma20": bias_ma20,
        "rsi14": rsi14,
        "rsi14_prev": rsi14_prev,
        "atr14": atr14,
        "atr_pct": atr_pct,
        "vol_ratio": vol_ratio,
        "up_streak": up_streak,
        "down_streak": down_streak,
        "ret_5d_pct": ret_5d,
        "ret_20d_pct": ret_20d,
        "high_20d": high_20d,
        "swing_low_5d": swing_low_5d,
        "swing_low_10d": swing_low_10d,
        "setups": setups,
        "setup_labels": [SETUP_LABELS_ZH.get(s, s) for s in setups],
        "trend_regime": trend_regime,
    }


def split_tw_5m_sessions(intraday_bars: Sequence[Dict[str, Any]]) -> Dict[str, Dict[int, Dict[str, Any]]]:
    """Group 5-minute Taipei bars into {date: {slot 0..53: bar}}."""
    days: Dict[str, Dict[int, Dict[str, Any]]] = {}
    for b in intraday_bars:
        if b.get("second", 0) != 0:
            continue
        mins = int(b["minutes"])
        if mins < TW_OPEN_MIN or mins >= TW_CLOSE_MIN:
            continue
        offset = mins - TW_OPEN_MIN
        if offset % TW_BAR_MIN != 0:
            continue
        slot_idx = offset // TW_BAR_MIN
        if 0 <= slot_idx < TW_SESSION_BARS:
            days.setdefault(b["date"], {})[slot_idx] = b
    return days


def scan_intraday_orb(
    days_5m: Dict[str, Dict[int, Dict[str, Any]]],
    *,
    or_minutes: int = 15,
    reference_date: Optional[str] = None,
    is_etf: bool = False,
) -> Dict[str, Any]:
    """Evaluate Taiwan 15-minute Opening-Range Breakout (09:00-09:15) on the latest session.

    STK-04 DSA-05 freshness/invalidation rules:
    - When ``reference_date`` is given (daily last_date offline, today
      Taipei live), the latest 5m session must be that exact date;
      an older session is stale and can never report ``triggered``
      (no Friday ORB posing as a Monday entry).
    - A breakout that has since fallen back to/below or_high is
      invalidated: ``triggered`` False with ``invalidated`` True.
    """
    if not days_5m:
        return {"available": False, "triggered": False}
    n_range = max(1, or_minutes // TW_BAR_MIN)
    latest_date = max(days_5m.keys())
    day_slots = days_5m[latest_date]
    if not all(i in day_slots for i in range(n_range)):
        return {"available": False, "date": latest_date, "triggered": False}

    or_bars = [day_slots[i] for i in range(n_range)]
    or_high = max(b["h"] for b in or_bars)
    or_low = min(b["l"] for b in or_bars)
    # STK-04 DSA-14: ETF tick schedule for the OR-mid stop anchor.
    or_mid = round_tw_price((or_high + or_low) / 2.0, direction="down", is_etf=is_etf)

    ordered_slots = sorted(s for s in day_slots if s >= n_range)
    last_slot = ordered_slots[-1] if ordered_slots else (n_range - 1)
    last_close = day_slots[last_slot]["c"]

    base: Dict[str, Any] = {
        "available": True,
        "date": latest_date,
        "triggered": False,
        "or_minutes": or_minutes,
        "or_high": round(or_high, 2),
        "or_low": round(or_low, 2),
        "or_mid": or_mid,
        "last_price": round(last_close, 2),
        "stale": False,
        "invalidated": False,
    }

    if reference_date is not None and str(reference_date)[:10] != latest_date:
        logger.warning(
            "[DayTrader] Stale ORB session %s != reference %s; not triggered",
            latest_date,
            reference_date,
        )
        return {
            **base,
            "available": False,
            "stale": True,
            "reference_date": str(reference_date)[:10],
            "trigger_bar": last_slot,
            "trigger_time": _clock_hhmm(TW_OPEN_MIN + (last_slot + 1) * TW_BAR_MIN),
        }

    for k in ordered_slots:
        bar = day_slots[k]
        if bar["c"] > or_high:
            close_min = TW_OPEN_MIN + (k + 1) * TW_BAR_MIN
            # DSA-05: breakout must still hold at the latest close.
            still_above = last_close > or_high
            return {
                **base,
                "triggered": still_above,
                "invalidated": not still_above,
                "trigger_bar": k,
                "trigger_time": _clock_hhmm(close_min),
                "trigger_price": round(bar["c"], 2),
                "pct_over": round(((last_close / or_high) - 1.0) * 100.0, 2) if or_high > 0 else 0.0,
            }

    return {
        **base,
        "trigger_bar": last_slot,
        "trigger_time": _clock_hhmm(TW_OPEN_MIN + (last_slot + 1) * TW_BAR_MIN),
    }


# ---------------------------------------------------------------------------
# Pillar 2 & 3: Entry Timer + Pre-Trade Structural Exit Planner
# ---------------------------------------------------------------------------

def evaluate_entry_and_exit_plan(
    daily: Dict[str, Any],
    orb: Dict[str, Any],
    *,
    is_disposal: bool = False,
    target_r: float = 1.5,
    is_etf: bool = False,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Determine Entry Timer status and disciplined Pre-Trade Exit Plan (Taiwan ticks)."""
    price = _safe_float(daily.get("close")) or _safe_float(orb.get("trigger_price")) or _safe_float(orb.get("last_price"))
    if price is None or price <= 0:
        return (
            {"status": "no_data", "status_label": "無報價", "setup": "none", "reason": "缺少有效K線報價"},
            {"valid": False},
        )

    setups = list(daily.get("setups") or [])
    if orb.get("triggered") and "orb" not in setups:
        setups.insert(0, "orb")

    bullish_setups = [s for s in setups if s in ("orb", "breakout_20d", "bull_flag", "reclaim_ma20", "oversold_bounce")]
    trend_regime = str(daily.get("trend_regime") or "range")
    down_streak = int(daily.get("down_streak") or 0)
    bias_ma5 = _safe_float(daily.get("bias_ma5"))
    rsi14 = _safe_float(daily.get("rsi14"))
    atr14 = _safe_float(daily.get("atr14"))
    swing_low_5d = _safe_float(daily.get("swing_low_5d"))
    high_20d = _safe_float(daily.get("high_20d"))

    # Entry Timer status
    primary_setup = bullish_setups[0] if bullish_setups else ("oversold" if "oversold" in setups else "trend_watch")
    if is_disposal:
        entry_status = "avoid"
        entry_label = "處置禁追"
        entry_reason = "官方處置股流動性受限，風控禁止追價進場"
    elif trend_regime == "downtrend" or (down_streak >= 2 and primary_setup not in ("oversold_bounce", "reclaim_ma20")):
        entry_status = "avoid"
        entry_label = "轉弱迴避"
        entry_reason = f"連跌 {down_streak} 日且位處均線下方，尚未止穩前不建議進場" if down_streak >= 2 else "日線處於空頭弱勢區，暫時迴避"
    elif (bias_ma5 is not None and bias_ma5 > 8.0) or (rsi14 is not None and rsi14 >= 82.0):
        entry_status = "expired"
        entry_label = "過熱勿追"
        entry_reason = f"短線乖離過大（MA5 {bias_ma5:+.1f}%），錯過最佳進場點，靜待拉回" if bias_ma5 is not None else "RSI 過熱，靜待拉回"
    elif bullish_setups and trend_regime != "downtrend":
        entry_status = "triggered"
        entry_label = "已觸發進場"
        entry_reason = "觸發型態：" + " + ".join(SETUP_LABELS_ZH.get(s, s) for s in bullish_setups[:2])
    else:
        entry_status = "waiting"
        entry_label = "等待確認"
        if high_20d is not None and high_20d > price:
            entry_reason = f"尚未突破關鍵位，觀察是否站上 20日高點 {high_20d:.2f}"
        elif daily.get("ma20") is not None and price < float(daily["ma20"]):
            entry_reason = f"目前在月線 {float(daily['ma20']):.2f} 下方，靜待站回月線確認"
        else:
            entry_reason = "型態整理中，等待量價突破確認"

    # Structural Stop-Loss & Target Planner (long side, Taiwan tick-rounded)
    # STK-04 DSA-05: a still-valid ORB entry is priced at the latest close,
    # never the stale historical trigger_price. DSA-14: ETF tick schedule.
    _orb_entry_px = _safe_float(orb.get("last_price")) or _safe_float(orb.get("trigger_price"))
    entry_px = round_tw_price(
        float(_orb_entry_px) if (primary_setup == "orb" and orb.get("triggered") and _orb_entry_px) else price,
        direction="nearest",
        is_etf=is_etf,
    )

    # Candidate stops: OR-mid (for ORB), 1.5x ATR, 5d swing low, capped within [1.5%, 7.5%] for swing / [0.5%, 4.5%] for ORB
    if primary_setup == "orb" and orb.get("triggered") and orb.get("or_mid"):
        raw_stop = float(orb["or_mid"])
        stop_rule = "or_mid"
        min_stop = entry_px * 0.955
        max_stop = entry_px * 0.995
        stop_px = round_tw_price(min(max_stop, max(min_stop, raw_stop)), direction="down", is_etf=is_etf)
        plan_horizon = "intraday_orb"
        effective_r = 1.5
    else:
        candidates: List[Tuple[str, float]] = []
        if atr14 is not None and atr14 > 0:
            candidates.append(("atr_1.5x", entry_px - 1.5 * atr14))
        if swing_low_5d is not None and swing_low_5d < entry_px:
            candidates.append(("swing_low_5d", swing_low_5d * 0.995))
        if not candidates:
            candidates.append(("pct_4", entry_px * 0.96))
        # Pick the highest structural stop within sane bounds [2.0%, 7.5%] risk
        best_rule, best_val = max(candidates, key=lambda kv: kv[1])
        clamped = min(entry_px * 0.98, max(entry_px * 0.925, best_val))
        stop_px = round_tw_price(clamped, direction="down", is_etf=is_etf)
        stop_rule = best_rule
        plan_horizon = "swing_10d"
        effective_r = target_r

    if stop_px >= entry_px:
        stop_px = round_tw_price(entry_px * 0.97, direction="down", is_etf=is_etf)

    risk_per_share = round(entry_px - stop_px, 2)
    risk_pct = round((risk_per_share / entry_px) * 100.0, 2) if entry_px > 0 else 0.0
    target_px = round_tw_price(entry_px + effective_r * risk_per_share, direction="up", is_etf=is_etf)
    actual_rr = round((target_px - entry_px) / risk_per_share, 2) if risk_per_share > 0 else 0.0

    entry_info = {
        "status": entry_status,
        "status_label": entry_label,
        "primary_setup": primary_setup,
        "primary_setup_label": SETUP_LABELS_ZH.get(primary_setup, "趨勢追蹤"),
        "all_setups": setups,
        "all_setup_labels": [SETUP_LABELS_ZH.get(s, s) for s in setups],
        "reason": entry_reason,
    }
    exit_plan = {
        "valid": risk_per_share > 0,
        "horizon": plan_horizon,
        "entry": entry_px,
        "stop": stop_px,
        "target": target_px,
        "stop_rule": stop_rule,
        "risk_per_share": risk_per_share,
        "risk_pct": risk_pct,
        "target_r": actual_rr,
        "flat_by": "13:20" if plan_horizon == "intraday_orb" else "10交易日波段",
    }
    return entry_info, exit_plan


# ---------------------------------------------------------------------------
# Pillar 4: Time Machine (10,000 Monte Carlo Replays + Historical Replay)
# ---------------------------------------------------------------------------

def _tm_lean_and_verdict(p_target: float, p_stop: float, p_neither: float, r_target: float, avg_r: float) -> Dict[str, Any]:
    """Compute honest Day-Trader-Skill break-even comparison & zh-TW verdict."""
    decided = p_target + p_stop
    break_even = 1.0 / (1.0 + max(0.1, r_target))
    if decided <= 1e-9:
        return {
            "target_share": None,
            "break_even_share": round(break_even, 4),
            "edge_pct": 0.0,
            "verdict_tier": "neutral",
            "verdict_label": "未觸及區間",
            "verdict_text": "模擬路徑幾乎未觸及停利或停損，多數以到期收盤價結算。",
        }
    share = p_target / decided
    diff = share - break_even
    if abs(diff) < TM_COIN_FLIP:
        tier = "coin_flip"
        label = "接近損益兩平" if abs(r_target - 1.0) >= 0.05 else "接近五五波"
    elif diff >= TM_STRONG:
        tier = "strong_target"
        label = "強勢偏目標"
    elif diff > 0:
        tier = "lean_target"
        label = "偏多目標"
    elif diff <= -TM_STRONG:
        tier = "strong_stop"
        label = "高風險停損"
    else:
        tier = "lean_stop"
        label = "偏空停損"

    text = (
        f"{label}：在 {r_target:.1f}R 下需 {break_even * 100:.0f}% 達標率才兩平，"
        f"10,000次模擬實測 {share * 100:.0f}%（先達標 {p_target * 100:.1f}% vs 先停損 {p_stop * 100:.1f}%，均R {avg_r:+.2f}）"
    )
    return {
        "target_share": round(share, 4),
        "break_even_share": round(break_even, 4),
        "edge_pct": round(diff * 100.0, 1),
        "verdict_tier": tier,
        "verdict_label": label,
        "verdict_text": text,
    }


def run_intraday_timemachine(
    days_5m: Dict[str, Dict[int, Dict[str, Any]]],
    *,
    entry: float,
    stop: float,
    target: float,
    entry_slot: int = 3,
    or_minutes: int = 15,
    replays: int = 10000,
    seed: int = 19,
    window: int = 2,
    is_etf: bool = False,
) -> Optional[Dict[str, Any]]:
    """Run 10,000 Taiwan 5-minute session replays (09:00-13:20) + 60-day ORB history replay."""
    if not days_5m or not (stop < entry < target):
        return None
    latest_date = max(days_5m.keys())
    full_sessions: List[Tuple[str, List[Dict[str, Any]]]] = []
    for d in sorted(days_5m):
        if d >= latest_date:
            continue
        slots = days_5m[d]
        if len(slots) >= TW_SESSION_BARS - 2 and all(i in slots for i in range(0, min(TW_SESSION_BARS - 2, max(slots) + 1))):
            # Fill up to TW_SESSION_BARS using consecutive slots if 52-54 bars present
            ordered = [slots[i] for i in sorted(slots) if i < TW_SESSION_BARS]
            if len(ordered) >= 50:
                full_sessions.append((d, ordered))

    if len(full_sessions) < TW_MIN_FULL_SESSIONS:
        return None

    max_len = min(len(s[1]) for s in full_sessions)
    last_slot = min(max_len - 1, (TW_FLAT_BY_MIN - TW_OPEN_MIN) // TW_BAR_MIN - 1)
    k = max(1, min(entry_slot, last_slot - 2))

    # Build slot-indexed ratio pool (matching timemachine.py::build_pool)
    pool: List[List[Tuple[float, float, float, float]]] = [[] for _ in range(max_len)]
    for _, bars in full_sessions:
        for i in range(1, max_len):
            pc = bars[i - 1]["c"]
            if pc > 0:
                b = bars[i]
                pool[i].append((b["o"] / pc, b["h"] / pc, b["l"] / pc, b["c"] / pc))

    if any(not pool[i] for i in range(k + 1, last_slot + 1)):
        return None

    risk = entry - stop
    r_target = round((target - entry) / risk, 3)
    rng = random.Random(seed)
    choice = rng.choice
    randint = rng.randint

    n_target = 0
    n_stop = 0
    n_green = 0
    r_sum = 0.0
    closes: List[float] = []
    band_paths_n = min(1000, replays)
    steps = last_slot - k
    band_cols: List[List[float]] = [[] for _ in range(steps + 1)]

    for n in range(replays):
        p = entry
        outcome = None
        keep_band = n < band_paths_n
        if keep_band:
            band_cols[0].append(p)
        for step_idx, i in enumerate(range(k + 1, last_slot + 1), 1):
            j = i if window == 0 else min(max_len - 1, max(1, i + randint(-window, window)))
            _, h, lo, c = choice(pool[j])
            if outcome is None:
                if p * lo <= stop:
                    outcome = "stop"
                elif p * h >= target:
                    outcome = "target"
            p = p * c
            if keep_band:
                band_cols[step_idx].append(p)
        closes.append(p)
        if outcome == "target":
            n_target += 1
            n_green += 1
            r_sum += r_target
        elif outcome == "stop":
            n_stop += 1
            r_sum -= 1.0
        else:
            if p > entry:
                n_green += 1
            r_sum += (p - entry) / risk

    p_target = n_target / replays
    p_stop = n_stop / replays
    p_neither = max(0.0, 1.0 - p_target - p_stop)
    p_green = n_green / replays
    avg_r = round(r_sum / replays, 3)
    closes.sort()

    # Downsample fan-chart bands to at most 14 points for compact JSON/SVG
    stride = max(1, len(band_cols) // 12)
    idxs = list(range(0, len(band_cols), stride))
    if idxs[-1] != len(band_cols) - 1:
        idxs.append(len(band_cols) - 1)
    bands = []
    for idx in idxs:
        col = sorted(band_cols[idx])
        bands.append([round(_percentile(col, q), 2) for q in TM_BAND_Q])

    # Historical ORB real-bar backtest across all past full sessions
    n_or = max(1, or_minutes // TW_BAR_MIN)
    h_target = h_stop = h_close = h_green = 0
    h_rs: List[float] = []
    for _, bars in full_sessions:
        oh = max(b["h"] for b in bars[:n_or])
        ol = min(b["l"] for b in bars[:n_or])
        kk = next((i for i in range(n_or, last_slot + 1) if bars[i]["c"] > oh), None)
        if kk is None:
            continue
        e = bars[kk]["c"]
        s = round_tw_price((oh + ol) / 2.0, direction="down", is_etf=is_etf)
        rk = e - s
        if rk <= 0:
            continue
        t = round_tw_price(e + r_target * rk, direction="up", is_etf=is_etf)
        oc = None
        for b in bars[kk + 1 : last_slot + 1]:
            if b["l"] <= s:
                oc = "stop"
                break
            if b["h"] >= t:
                oc = "target"
                break
        cl = bars[last_slot]["c"]
        r_val = ((t - e) / rk) if oc == "target" else (-1.0 if oc == "stop" else (cl - e) / rk)
        h_rs.append(r_val)
        if oc == "target":
            h_target += 1
        elif oc == "stop":
            h_stop += 1
        else:
            h_close += 1
        if r_val > 0:
            h_green += 1

    verdict = _tm_lean_and_verdict(p_target, p_stop, p_neither, r_target, avg_r)
    return {
        "mode": "intraday_5m",
        "mode_label": "盤中5分K時光機 (10,000次)",
        "replays": replays,
        "seed": seed,
        "pool_sessions": len(full_sessions),
        "horizon_label": f"至 {_clock_hhmm(TW_OPEN_MIN + (last_slot + 1) * TW_BAR_MIN)}",
        "p_target": round(p_target, 4),
        "p_stop": round(p_stop, 4),
        "p_neither": round(p_neither, 4),
        "p_green": round(p_green, 4),
        "avg_R": avg_r,
        "r_at_target": r_target,
        "median_close": round(_percentile(closes, 0.50), 2),
        "p5_close": round(_percentile(closes, 0.05), 2),
        "p95_close": round(_percentile(closes, 0.95), 2),
        "bands": bands,
        "history": {
            "sessions": len(full_sessions),
            "triggered": len(h_rs),
            "target": h_target,
            "stop": h_stop,
            "close": h_close,
            "green": h_green,
            "avg_R": round(statistics.mean(h_rs), 3) if h_rs else None,
        },
        **verdict,
    }


def run_swing_timemachine(
    daily_bars: Sequence[Dict[str, Any]],
    *,
    entry: float,
    stop: float,
    target: float,
    horizon_days: int = 10,
    replays: int = 10000,
    seed: int = 19,
) -> Optional[Dict[str, Any]]:
    """Run 10,000 multi-day swing replays using the stock's own recent daily OHLC bars."""
    by_date: Dict[str, Dict[str, Any]] = {b["date"]: b for b in daily_bars}
    bars = [by_date[d] for d in sorted(by_date)]
    if len(bars) < 25 or not (stop < entry < target):
        return None

    # Build daily relative OHLC ratio pool from last 90 trading days (more weight to recent 30 days)
    recent_bars = bars[-95:]
    ratios: List[Tuple[float, float, float, float]] = []
    for i in range(1, len(recent_bars)):
        pc = recent_bars[i - 1]["c"]
        if pc > 0:
            b = recent_bars[i]
            tup = (b["o"] / pc, b["h"] / pc, b["l"] / pc, b["c"] / pc)
            ratios.append(tup)
            # Mild recency emphasis (2x weight for most recent 25 sessions so downtrends show real risk!)
            if i >= len(recent_bars) - 25:
                ratios.append(tup)

    if len(ratios) < 20:
        return None

    risk = entry - stop
    r_target = round((target - entry) / risk, 3)
    rng = random.Random(seed)
    choice = rng.choice

    n_target = 0
    n_stop = 0
    n_green = 0
    r_sum = 0.0
    closes: List[float] = []
    band_paths_n = min(1000, replays)
    band_cols: List[List[float]] = [[] for _ in range(horizon_days + 1)]

    for n in range(replays):
        p = entry
        outcome = None
        keep_band = n < band_paths_n
        if keep_band:
            band_cols[0].append(p)
        for day_i in range(1, horizon_days + 1):
            _, h, lo, c = choice(ratios)
            if outcome is None:
                if p * lo <= stop:
                    outcome = "stop"
                elif p * h >= target:
                    outcome = "target"
            p = p * c
            if keep_band:
                band_cols[day_i].append(p)
        closes.append(p)
        if outcome == "target":
            n_target += 1
            n_green += 1
            r_sum += r_target
        elif outcome == "stop":
            n_stop += 1
            r_sum -= 1.0
        else:
            if p > entry:
                n_green += 1
            r_sum += (p - entry) / risk

    p_target = n_target / replays
    p_stop = n_stop / replays
    p_neither = max(0.0, 1.0 - p_target - p_stop)
    p_green = n_green / replays
    avg_r = round(r_sum / replays, 3)
    closes.sort()
    bands = [[round(_percentile(sorted(col), q), 2) for q in TM_BAND_Q] for col in band_cols]

    # Historical rolling 10-day real-bar replay across past 60 sessions
    risk_frac = risk / entry
    h_target = h_stop = h_close = h_green = 0
    h_rs: List[float] = []
    hist_start = max(1, len(bars) - 70)
    hist_end = len(bars) - horizon_days
    for i in range(hist_start, max(hist_start, hist_end)):
        e = bars[i]["c"]
        if e <= 0:
            continue
        s = e * (1.0 - risk_frac)
        t = e + r_target * (e - s)
        oc = None
        for fwd in bars[i + 1 : i + 1 + horizon_days]:
            if fwd["l"] <= s:
                oc = "stop"
                break
            if fwd["h"] >= t:
                oc = "target"
                break
        cl = bars[i + horizon_days]["c"]
        r_val = r_target if oc == "target" else (-1.0 if oc == "stop" else (cl - e) / (e - s))
        h_rs.append(r_val)
        if oc == "target":
            h_target += 1
        elif oc == "stop":
            h_stop += 1
        else:
            h_close += 1
        if r_val > 0:
            h_green += 1

    verdict = _tm_lean_and_verdict(p_target, p_stop, p_neither, r_target, avg_r)
    return {
        "mode": "swing_daily",
        "mode_label": f"波段{horizon_days}日時光機 (10,000次)",
        "replays": replays,
        "seed": seed,
        "pool_sessions": len(recent_bars) - 1,
        "horizon_label": f"未來 {horizon_days} 交易日",
        "p_target": round(p_target, 4),
        "p_stop": round(p_stop, 4),
        "p_neither": round(p_neither, 4),
        "p_green": round(p_green, 4),
        "avg_R": avg_r,
        "r_at_target": r_target,
        "median_close": round(_percentile(closes, 0.50), 2),
        "p5_close": round(_percentile(closes, 0.05), 2),
        "p95_close": round(_percentile(closes, 0.95), 2),
        "bands": bands,
        "history": {
            "sessions": len(h_rs),
            "triggered": len(h_rs),
            "target": h_target,
            "stop": h_stop,
            "close": h_close,
            "green": h_green,
            "avg_R": round(statistics.mean(h_rs), 3) if h_rs else None,
        },
        **verdict,
    }


# ---------------------------------------------------------------------------
# Pillar 5 & 6: Risk Gate + Taiwan Position Sizer + Primary Scoring
# ---------------------------------------------------------------------------

def evaluate_risk_gate(
    *,
    daily: Dict[str, Any],
    entry_info: Dict[str, Any],
    exit_plan: Dict[str, Any],
    timemachine: Optional[Dict[str, Any]],
    is_disposal: bool = False,
    is_notice: bool = False,
    notice_count_5d: int = 0,
    notice_count_10d: int = 0,
    anti_trap: Optional[Dict[str, Any]] = None,
    anti_trap_status: Optional[str] = None,
    inst_streak_days: Optional[int] = None,
    min_rr: float = 1.0,
) -> Dict[str, Any]:
    """Disciplined Day-Trader-Skill Risk Gate (v2.0: PASS / WARN / BLOCK with explicit reasons)."""
    blocks: List[str] = []
    warns: List[str] = []

    at_dict = anti_trap if isinstance(anti_trap, dict) else {}
    # STK-03 X-10: distinguish explicit empty risk_tags=[] from missing key so legacy flags never resurrect
    if "risk_tags" in at_dict and isinstance(at_dict.get("risk_tags"), list):
        raw_tags_src = at_dict["risk_tags"]
    else:
        raw_tags_src = at_dict.get("flags") or []
    at_flags = [
        str(f).strip().upper()
        for f in raw_tags_src
        if str(f).strip()
    ]
    at_sev = str(at_dict.get("severity") or "none").strip().lower()
    df_dict = at_dict.get("data_freshness") if isinstance(at_dict.get("data_freshness"), dict) else {}
    risk_dt = str(at_dict.get("risk_data_date") or df_dict.get("margin_date") or df_dict.get("notice_date") or "").strip()
    pledge_dt = str(
        df_dict.get("pledge_month")
        or at_dict.get("pledge_month")
        or at_dict.get("pledge_data_date")
        or at_dict.get("pledge_data_month")
        or ""
    ).strip()
    dt_suffix = f"（資料：{risk_dt}）" if risk_dt else ""
    pm_suffix = f"（質押：{pledge_dt}）" if pledge_dt else "（月資料）"
    eff_notice_5d = max(_safe_int(notice_count_5d), _safe_int(at_dict.get("notice_count_5d")))
    eff_notice_10d = max(eff_notice_5d, _safe_int(notice_count_10d), _safe_int(at_dict.get("notice_count_10d")))
    eff_disposal = bool(is_disposal) or bool(at_dict.get("is_disposal"))
    # STK-04 fail-open matrix rows 1-3 (ChuShi 2026-12-12 ruling A):
    # missing/unknown/partial/disabled/unavailable all floor at WARN;
    # only an explicit "ok" may PASS. Never default a missing status to ok.
    _raw_at_status = anti_trap_status if anti_trap_status is not None else at_dict.get("anti_trap_status")
    eff_at_status = normalize_anti_trap_status(_raw_at_status)
    if eff_at_status != "ok":
        _status_warn = {
            "unavailable": "風控資料缺失（Radar 反養套殺關鍵來源不可用，禁止靜默 PASS）",
            "partial": "風控資料不完整（anti_trap_status=partial，處置/注意可能漏抓，禁止靜默 PASS）",
            "disabled": "風控未啟用（anti_trap_status=disabled，反養套殺已停用，禁止靜默 PASS）",
            "unknown": "風控狀態未知（anti_trap_status 缺失或未知值，禁止靜默 PASS）",
        }[eff_at_status]
        if eff_at_status == "unknown" and str(_raw_at_status or "").strip().lower() not in ("", "unknown"):
            logger.warning("[DayTrader] Unknown anti_trap_status value: %r", _raw_at_status)
        warns.append(f"{_status_warn}{dt_suffix}")

    # Spec v2.0 §5 + §0.3 (STK-03 DSA-01): ONLY REGULATORY_ALERT / disposal / notice>=2 has veto power -> BLOCK.
    # REGULATORY_NOTICE_WARN (single notice) MUST NEVER BLOCK (max WARN).
    if eff_disposal:
        blocks.append(f"官方處置股（一票否決，分盤交易流動性風險高）{dt_suffix}")
    elif (
        eff_notice_5d >= 2
        or eff_notice_10d >= 2
        or "REGULATORY_ALERT" in at_flags
        or "REGULATORY_DISPOSAL" in at_flags
    ):
        clauses = [str(c) for c in (at_dict.get("notice_reasons") or []) if str(c).strip()]
        cl_s = f"（{'、'.join(clauses[:3])}）" if clauses else ""
        if eff_notice_5d >= 2:
            blocks.append(f"注意股警戒：近 5 日列入 {eff_notice_5d} 次{cl_s}（一票否決 BLOCK）{dt_suffix}")
        elif eff_notice_10d >= 2:
            blocks.append(f"注意股警戒：近 10 日列入 {eff_notice_10d} 次{cl_s}（一票否決 BLOCK）{dt_suffix}")
        else:
            blocks.append(f"注意股警戒{cl_s}（一票否決 BLOCK）{dt_suffix}")
    elif is_notice or "REGULATORY_NOTICE_WARN" in at_flags:
        warns.append(f"官方注意股（單次列入，波動放大）{dt_suffix}")

    if "HIGH_PLEDGE_RISK" in at_flags:
        p_ratio = _safe_float(at_dict.get("director_pledge_ratio"))
        p_pct = (p_ratio * 100.0) if p_ratio is not None else _safe_float(at_dict.get("director_pledge_pct"))
        warns.append(
            f"董監高質押：本人設質比 {p_pct:.1f}% > 20%{pm_suffix}"
            if p_pct is not None
            else f"董監高質押（本人 > 20%）{pm_suffix}"
        )
    if "RELATED_PLEDGE_RISK" in at_flags:
        r_ratio = _safe_float(at_dict.get("related_pledge_ratio"))
        c_ratio = _safe_float(at_dict.get("chairman_related_pledge_ratio"))
        eff_r = max([v for v in (r_ratio, c_ratio) if v is not None], default=None)
        warns.append(
            f"董監關係人高質押：設質比 {eff_r * 100.0:.1f}% > 40%{pm_suffix}"
            if eff_r is not None
            else f"董監關係人高質押（> 40%）{pm_suffix}"
        )
    if "HIGH_MARGIN_RISK" in at_flags:
        # v2.0 decimal 0.0–1.0 primary (multiply by 100 for display); legacy _pct fallback
        m_u_dec = _safe_float(at_dict.get("margin_utilization_rate"))
        m_u = (m_u_dec * 100.0) if m_u_dec is not None else _safe_float(at_dict.get("margin_utilization_rate_pct"))
        if m_u is None:
            m_u = _safe_float(at_dict.get("margin_util_pct"))
        m_5_dec = _safe_float(at_dict.get("margin_5d_change"))
        m_5 = (m_5_dec * 100.0) if m_5_dec is not None else _safe_float(at_dict.get("margin_5d_change_pct"))
        if m_5 is None:
            m_5 = _safe_float(at_dict.get("margin_5d_chg_pct"))
        m_detail = (
            f"融資使用率 {m_u:.2f}%" if m_u is not None else "高融資擁擠"
        ) + (f" / 5日 {m_5:+.1f}%" if m_5 is not None else "")
        warns.append(f"高融資散戶擁擠（{m_detail}）{dt_suffix}")
    if "SUSPECTED_FAKE_FOREIGN" in at_flags:
        f5_sh = _safe_float(at_dict.get("foreign_5d_buy_share"))
        f5_s = f"外資5日佔量 {f5_sh * 100.0:.1f}%、" if f5_sh is not None else ""
        warns.append(f"疑似假外資拉抬（{f5_s}投信無認同＋高融資/高質押中小型股，屬疑似非定論）{dt_suffix}")
    if "BLACKLIST_BROKER_DUMP" in at_flags or "BLACKLIST_BRANCH_SIGNAL" in at_flags:
        bk_hits = [str(x) for x in (at_dict.get("blacklist_brokers_hit") or []) if str(x).strip()]
        warns.append(
            f"分點隔日沖倒貨行為（{'、'.join(bk_hits[:3])}）{dt_suffix}"
            if bk_hits
            else f"分點隔日沖倒貨行為{dt_suffix}"
        )
    if "DAYTRADE_PUMP_TRACE" in at_flags:
        dt_r = _safe_float(at_dict.get("daytrade_ratio"))
        sh_r = _safe_float(at_dict.get("upper_shadow_ratio"))
        amp_r = _safe_float(at_dict.get("amplitude"))
        parts_d3 = []
        if dt_r is not None:
            parts_d3.append(f"當沖 {dt_r * 100.0:.1f}%")
        if sh_r is not None:
            parts_d3.append(f"上影 {sh_r * 100.0:.1f}%")
        if amp_r is not None:
            parts_d3.append(f"振幅 {amp_r * 100.0:.1f}%")
        d3_s = f"（{'、'.join(parts_d3)}）" if parts_d3 else ""
        warns.append(f"當沖拉抬痕跡{d3_s}{dt_suffix}")
    if "INSIDER_TRANSFER_SELL" in at_flags:
        ins_lots = _safe_float(at_dict.get("insider_transfer_sell_lots"))
        warns.append(
            f"內部人申報轉讓賣出 {int(ins_lots):,} 張{dt_suffix}"
            if ins_lots is not None and ins_lots > 0
            else f"內部人申報轉讓賣出{dt_suffix}"
        )
    if "SBL_SHORT_SURGE" in at_flags:
        sbl_chg = _safe_float(at_dict.get("sbl_net_change_lots"))
        warns.append(
            f"借券賣出增空 {int(sbl_chg):+,} 張{dt_suffix}"
            if sbl_chg is not None
            else f"借券賣出增空異常{dt_suffix}"
        )

    # STK-03 DSA-01 / X-10: unknown tags & severity fail-visible (NEVER silently PASS)
    _known_at_tags = {
        "REGULATORY_ALERT",
        "REGULATORY_DISPOSAL",
        "REGULATORY_NOTICE_WARN",
        "HIGH_PLEDGE_RISK",
        "RELATED_PLEDGE_RISK",
        "HIGH_MARGIN_RISK",
        "SUSPECTED_FAKE_FOREIGN",
        "BLACKLIST_BROKER_DUMP",
        "BLACKLIST_BRANCH_SIGNAL",
        "DAYTRADE_PUMP_TRACE",
        "INSIDER_TRANSFER_SELL",
        "SBL_SHORT_SURGE",
    }
    unknown_tags = [t for t in at_flags if t not in _known_at_tags]
    if unknown_tags:
        logger.warning("[DayTrader] Unknown anti-trap risk tags encountered: %s", ",".join(unknown_tags))
        warns.append(f"未知風控標籤（{'、'.join(unknown_tags[:4])}），保守降級警示{dt_suffix}")
    if at_sev == "block" and not blocks:
        blocks.append(f"反養套殺高危警戒（severity=block，未附已知標籤亦禁止放行）{dt_suffix}")
    elif at_sev == "warn" and not blocks and not warns:
        warns.append(f"反養套殺風控警示（severity=warn，禁止靜默放行）{dt_suffix}")
    elif at_sev not in ("none", "warn", "block"):
        # STK-04 matrix row 4: unknown severity (e.g. "critical" / typo)
        # is fail-closed WARN + log, never a silent PASS.
        logger.warning("[DayTrader] Unknown anti-trap severity value: %r", at_sev)
        warns.append(f"未知風控等級（unknown severity={at_sev}），保守降級警示{dt_suffix}")

    if not exit_plan.get("valid"):
        blocks.append("缺少有效的進出場與停損價位")
    else:
        rr = _safe_float(exit_plan.get("target_r")) or 0.0
        risk_pct = _safe_float(exit_plan.get("risk_pct")) or 0.0
        if rr < min_rr:
            blocks.append(f"風報比 {rr:.2f}x 低於最低紀律門檻 {min_rr:.1f}x")
        if risk_pct > 8.5:
            blocks.append(f"停損距離過寬（{risk_pct:.1f}% > 8.5%）")
        elif risk_pct > 6.5:
            warns.append(f"停損距離偏寬（{risk_pct:.1f}%），請縮減部位")
        elif risk_pct < 0.35:
            warns.append(f"停損距離過窄（{risk_pct:.2f}%），易被盤中雜訊洗出")

    trend_regime = str(daily.get("trend_regime") or "range")
    down_streak = int(daily.get("down_streak") or 0)
    bias_ma5 = _safe_float(daily.get("bias_ma5"))
    ret_5d = _safe_float(daily.get("ret_5d_pct"))

    if trend_regime == "downtrend":
        blocks.append("跌破 MA5 與 MA20 呈弱勢空頭，禁止逆勢接刀")
    elif down_streak >= 3:
        blocks.append(f"日線已連跌 {down_streak} 日尚未止穩")
    elif down_streak == 2 and entry_info.get("status") != "triggered":
        warns.append("近 2 日連續收黑，待站回均線再行動")

    if ret_5d is not None and ret_5d <= -6.0 and entry_info.get("primary_setup") != "oversold_bounce":
        blocks.append(f"近 5 日跌幅達 {ret_5d:+.1f}%，短線動能疲弱")

    if bias_ma5 is not None and bias_ma5 > 8.0:
        warns.append(f"MA5 正乖離過熱（{bias_ma5:+.1f}%），追高風險大")

    if timemachine:
        avg_r = _safe_float(timemachine.get("avg_R"))
        tier = str(timemachine.get("verdict_tier") or "")
        if tier == "strong_stop" or (avg_r is not None and avg_r <= -0.15):
            blocks.append(f"時光機回測負期望值（均R {avg_r:+.2f}，明顯偏向停損）")
        elif tier == "lean_stop" or (avg_r is not None and avg_r < -0.02):
            warns.append(f"時光機模擬略偏停損（均R {avg_r:+.2f}），勝率優勢不足")

    if inst_streak_days is not None and inst_streak_days <= -3:
        warns.append(f"三大法人連賣 {abs(inst_streak_days)} 日，留意籌碼壓力")

    if blocks:
        verdict = "BLOCK"
        label = "⛔ 風控擋下"
    elif warns:
        verdict = "WARN"
        label = "⚠️ 警示觀察"
    else:
        verdict = "PASS"
        label = "✅ 風控通過"

    return {
        "verdict": verdict,
        "label": label,
        "block_reasons": blocks,
        "warn_reasons": warns,
        "anti_trap_flags": at_flags,
        "anti_trap_severity": at_sev,
        "anti_trap_status": eff_at_status,
    }


def calculate_tw_position_size(
    *,
    entry: float,
    stop: float,
    budget_twd: float = 500000.0,
    max_loss_twd: float = 5000.0,
    max_position_pct: float = 35.0,
    cash_buffer_pct: float = 10.0,
) -> Dict[str, Any]:
    """Calculate Taiwan whole lots (張 = 1,000 shares) & odd lots (零股) from risk budget."""
    if entry <= 0 or stop <= 0 or stop >= entry:
        return {"shares": 0, "lots": 0, "odd_shares": 0, "notional_twd": 0, "max_loss_at_stop_twd": 0}
    risk_per_share = entry - stop
    by_loss = math.floor(max_loss_twd / risk_per_share)
    by_pos_cap = math.floor((budget_twd * (max_position_pct / 100.0)) / entry)
    by_cash = math.floor((budget_twd * (1.0 - cash_buffer_pct / 100.0)) / entry)
    shares = max(0, min(by_loss, by_pos_cap, by_cash))
    lots = shares // 1000
    odd_shares = shares % 1000
    return {
        "shares": int(shares),
        "lots": int(lots),
        "odd_shares": int(odd_shares),
        "notional_twd": int(round(shares * entry)),
        "max_loss_at_stop_twd": int(round(shares * risk_per_share)),
    }


def compute_primary_daytrader_score(
    *,
    daily: Dict[str, Any],
    entry_info: Dict[str, Any],
    exit_plan: Dict[str, Any],
    timemachine: Optional[Dict[str, Any]],
    risk_gate: Dict[str, Any],
    dsa_score: Optional[float] = None,
    radar_score: Optional[float] = None,
    inst_streak_days: Optional[int] = None,
) -> Dict[str, Any]:
    """Compute primary Day-Trader-Skill score (75% primary + 25% DSA/Radar auxiliary)."""
    # 1. Chart Setup & Trend Structure (0..35)
    trend = str(daily.get("trend_regime") or "range")
    struct_pts = {"strong_bull": 24.0, "bull": 18.0, "range": 12.0, "weak": 6.0, "downtrend": 2.0}.get(trend, 10.0)
    setups = set(entry_info.get("all_setups") or [])
    if "orb" in setups:
        struct_pts += 7.0
    if "breakout_20d" in setups:
        struct_pts += 7.0
    if "bull_flag" in setups:
        struct_pts += 8.0
    if "reclaim_ma20" in setups:
        struct_pts += 5.0
    if "oversold_bounce" in setups:
        struct_pts += 5.0
    down_streak = int(daily.get("down_streak") or 0)
    if down_streak >= 3:
        struct_pts -= 10.0
    elif down_streak == 2:
        struct_pts -= 5.0
    struct_pts = max(0.0, min(35.0, struct_pts))

    # 2. Time Machine 10,000-Replay Edge (0..35)
    tm_pts = 15.0
    if timemachine:
        avg_r = _safe_float(timemachine.get("avg_R")) or 0.0
        edge_pct = _safe_float(timemachine.get("edge_pct")) or 0.0
        p_green = _safe_float(timemachine.get("p_green")) or 0.5
        tm_pts = 17.5 + (edge_pct * 0.65) + (avg_r * 18.0) + ((p_green - 0.5) * 14.0)
        hist = timemachine.get("history") or {}
        h_avg = _safe_float(hist.get("avg_R"))
        if h_avg is not None:
            tm_pts += max(-5.0, min(5.0, h_avg * 6.0))
    tm_pts = max(0.0, min(35.0, tm_pts))

    # 3. Risk Gate & Entry Discipline (0..30)
    verdict = str(risk_gate.get("verdict") or "WARN")
    gate_pts = {"PASS": 26.0, "WARN": 15.0, "BLOCK": 4.0}.get(verdict, 12.0)
    if entry_info.get("status") == "triggered" and verdict == "PASS":
        gate_pts += 4.0
    elif entry_info.get("status") in ("avoid", "expired"):
        gate_pts = min(gate_pts, 8.0)

    dt_raw = round(max(0.0, min(100.0, struct_pts + tm_pts + gate_pts)), 1)

    # 4. Auxiliary Confirmation Layer (DSA AI + Radar Fundamental + Chips, max +/- 10 pts)
    aux_scores: List[float] = []
    if dsa_score is not None:
        aux_scores.append(float(dsa_score))
    if radar_score is not None:
        aux_scores.append(float(radar_score))
    aux_avg = statistics.mean(aux_scores) if aux_scores else 55.0
    aux_adj = max(-8.0, min(10.0, (aux_avg - 55.0) * 0.25))
    if inst_streak_days is not None:
        if inst_streak_days >= 3:
            aux_adj += 2.5
        elif inst_streak_days <= -3:
            aux_adj -= 3.5

    final_score = round(max(5.0, min(99.0, dt_raw + aux_adj)), 1)

    # Hard Risk-Gate Cap: BLOCKED or avoid setups can NEVER score >= 52 or become BUY
    if verdict == "BLOCK" or entry_info.get("status") == "avoid":
        final_score = min(final_score, 46.0)
        action = "sell"
        action_label = "風控迴避"
    elif verdict == "PASS" and entry_info.get("status") == "triggered" and final_score >= 66.0:
        action = "buy"
        action_label = "觸發進場"
    elif verdict == "PASS" and final_score >= 70.0 and (timemachine is None or (timemachine.get("avg_R") or 0) >= 0.05):
        action = "buy"
        action_label = "偏多布局"
    elif final_score >= 52.0:
        action = "hold"
        action_label = "觀察等待"
    else:
        action = "sell"
        action_label = "轉弱警戒"

    return {
        "daytrader_score": dt_raw,
        "final_score": final_score,
        "aux_adjustment": round(aux_adj, 1),
        "action": action,
        "action_label": action_label,
    }


# ---------------------------------------------------------------------------
# Single-Stock & Batch Concurrent Runner
# ---------------------------------------------------------------------------

def analyze_stock_from_bars(
    stock_code: str,
    *,
    daily_bars: Sequence[Dict[str, Any]],
    intraday_bars: Sequence[Dict[str, Any]] = (),
    is_disposal: bool = False,
    is_notice: bool = False,
    notice_count_5d: int = 0,
    notice_count_10d: int = 0,
    anti_trap: Optional[Dict[str, Any]] = None,
    anti_trap_status: Optional[str] = None,
    inst_streak_days: Optional[int] = None,
    dsa_score: Optional[float] = None,
    radar_score: Optional[float] = None,
    replays: int = 10000,
    seed: int = 19,
    budget_twd: float = 500000.0,
    max_loss_twd: float = 5000.0,
    reference_date: Optional[str] = None,
) -> Dict[str, Any]:
    """Run complete offline-pure Day-Trader-Skill analysis on pre-fetched bars.

    ``anti_trap_status=None`` (missing) is fail-closed unknown in the
    risk gate, never ok. ``reference_date`` anchors ORB freshness
    (DSA-05): defaults to the daily last_date; live callers pass today
    (Taipei) so a prior session's ORB cannot pose as today's entry.
    """
    # STK-04 DSA-14: ETF tick schedule threaded from the code itself.
    is_etf = is_tw_etf_code(stock_code)
    daily = scan_daily_setups(daily_bars)
    timeframes, chart_bars = compute_multi_timeframe_metrics(daily_bars)
    days_5m = split_tw_5m_sessions(intraday_bars) if intraday_bars else {}
    _orb_ref = reference_date or daily.get("last_date") or "__missing_daily_date__"
    orb = (
        scan_intraday_orb(days_5m, or_minutes=15, reference_date=_orb_ref, is_etf=is_etf)
        if days_5m
        else {"available": False, "triggered": False}
    )

    entry_info, exit_plan = evaluate_entry_and_exit_plan(daily, orb, is_disposal=is_disposal, is_etf=is_etf)

    tm_intraday: Optional[Dict[str, Any]] = None
    tm_swing: Optional[Dict[str, Any]] = None
    if exit_plan.get("valid"):
        e_px = float(exit_plan["entry"])
        s_px = float(exit_plan["stop"])
        t_px = float(exit_plan["target"])
        if days_5m and exit_plan.get("horizon") == "intraday_orb":
            tm_intraday = run_intraday_timemachine(
                days_5m,
                entry=e_px,
                stop=s_px,
                target=t_px,
                entry_slot=int(orb.get("trigger_bar") or 3),
                replays=replays,
                seed=seed,
                is_etf=is_etf,
            )
        tm_swing = run_swing_timemachine(
            daily_bars,
            entry=e_px,
            stop=s_px,
            target=t_px,
            horizon_days=10,
            replays=replays,
            seed=seed,
        )
        # Also compute intraday 5m Time Machine when 5m data is available even on swing plans
        if tm_intraday is None and days_5m:
            # Use ORB midpoint or tight intraday 1.5% stop for 5m intraday perspective
            intra_stop = round_tw_price(e_px * 0.985, direction="down", is_etf=is_etf)
            intra_target = round_tw_price(e_px + 1.5 * (e_px - intra_stop), direction="up", is_etf=is_etf)
            if intra_stop < e_px < intra_target:
                tm_intraday = run_intraday_timemachine(
                    days_5m,
                    entry=e_px,
                    stop=intra_stop,
                    target=intra_target,
                    entry_slot=3,
                    replays=min(5000, replays),
                    seed=seed,
                    is_etf=is_etf,
                )

    primary_tm = tm_intraday if (exit_plan.get("horizon") == "intraday_orb" and tm_intraday) else (tm_swing or tm_intraday)

    risk_gate = evaluate_risk_gate(
        daily=daily,
        entry_info=entry_info,
        exit_plan=exit_plan,
        timemachine=primary_tm,
        is_disposal=is_disposal,
        is_notice=is_notice,
        notice_count_5d=notice_count_5d,
        notice_count_10d=notice_count_10d,
        anti_trap=anti_trap,
        anti_trap_status=anti_trap_status,
        inst_streak_days=inst_streak_days,
    )
    sizing = (
        calculate_tw_position_size(
            entry=float(exit_plan["entry"]),
            stop=float(exit_plan["stop"]),
            budget_twd=budget_twd,
            max_loss_twd=max_loss_twd,
        )
        if exit_plan.get("valid")
        else {"shares": 0, "lots": 0, "odd_shares": 0, "notional_twd": 0, "max_loss_at_stop_twd": 0}
    )
    scoring = compute_primary_daytrader_score(
        daily=daily,
        entry_info=entry_info,
        exit_plan=exit_plan,
        timemachine=primary_tm,
        risk_gate=risk_gate,
        dsa_score=dsa_score,
        radar_score=radar_score,
        inst_streak_days=inst_streak_days,
    )

    # STK-09: 強勢警示（未回測）A/B, side-by-side with anti_trap, never overriding it.
    try:
        from src.services.mustbuy_alert_service import compute_mustbuy_alert
    except Exception:  # direct-module import fallback
        from mustbuy_alert_service import compute_mustbuy_alert  # type: ignore
    _at = anti_trap if isinstance(anti_trap, dict) else {}
    mustbuy_alert = compute_mustbuy_alert(
        daily_bars,
        anti_trap_status=anti_trap_status,
        anti_trap_severity=_at.get("severity") or _at.get("anti_trap_severity"),
    )
    return {
        "stock_code": stock_code.upper(),
        "mustbuy_alert": mustbuy_alert,
        "daily": daily,
        "timeframes": timeframes,
        "chart_bars": chart_bars,
        "orb": orb,
        "entry": entry_info,
        "exit_plan": exit_plan,
        "timemachine": primary_tm,
        "timemachine_intraday": tm_intraday,
        "timemachine_swing": tm_swing,
        "risk_gate": risk_gate,
        "position_size": sizing,
        "scoring": scoring,
    }


def analyze_stock_live(
    stock_code: str,
    *,
    is_disposal: bool = False,
    is_notice: bool = False,
    notice_count_5d: int = 0,
    notice_count_10d: int = 0,
    anti_trap: Optional[Dict[str, Any]] = None,
    anti_trap_status: Optional[str] = None,
    inst_streak_days: Optional[int] = None,
    dsa_score: Optional[float] = None,
    radar_score: Optional[float] = None,
    fetch_intraday: bool = True,
    replays: int = 10000,
    seed: int = 19,
) -> Dict[str, Any]:
    """Fetch Yahoo v8 daily (9mo for full 1d-6m horizons) + 5m bars for a Taiwan stock and run Day-Trader-Skill."""
    sym = stock_code.strip().upper()
    daily_payload = _yahoo_fetch_json(sym, rng="9mo", interval="1d")
    _, daily_bars = parse_yahoo_chart_bars(daily_payload or {})
    intraday_bars: List[Dict[str, Any]] = []
    if fetch_intraday:
        intra_payload = _yahoo_fetch_json(sym, rng="60d", interval="5m")
        _, intraday_bars = parse_yahoo_chart_bars(intra_payload or {})

    return analyze_stock_from_bars(
        sym,
        daily_bars=daily_bars,
        intraday_bars=intraday_bars,
        is_disposal=is_disposal,
        is_notice=is_notice,
        notice_count_5d=notice_count_5d,
        notice_count_10d=notice_count_10d,
        anti_trap=anti_trap,
        anti_trap_status=anti_trap_status,
        inst_streak_days=inst_streak_days,
        dsa_score=dsa_score,
        radar_score=radar_score,
        replays=replays,
        seed=seed,
        # DSA-05: live ORB must be today's Taipei session.
        reference_date=datetime.now(_TAIPEI_TZ).date().isoformat(),
    )


def run_day_trader_batch(
    codes: Sequence[str],
    *,
    context_by_code: Optional[Dict[str, Dict[str, Any]]] = None,
    max_workers: int = 5,
    replays: int = 10000,
    fetch_intraday: bool = True,
) -> Dict[str, Dict[str, Any]]:
    """Run Day-Trader-Skill primary analysis concurrently across Taiwan stocks."""
    unique_codes: List[str] = []
    seen: set[str] = set()
    for c in codes:
        cu = str(c or "").strip().upper()
        if cu and cu not in seen:
            seen.add(cu)
            unique_codes.append(cu)

    ctx_map = context_by_code or {}
    results: Dict[str, Dict[str, Any]] = {}
    if not unique_codes:
        return results

    workers = max(1, min(int(max_workers or 5), 6))
    logger.info(
        "[DayTrader] Starting primary batch scan (stocks=%d, workers=%d, replays=%d, intraday=%s)",
        len(unique_codes),
        workers,
        replays,
        fetch_intraday,
    )
    t0 = time.time()

    def _worker(sym: str) -> Tuple[str, Dict[str, Any]]:
        ctx = ctx_map.get(sym) or {}
        res = analyze_stock_live(
            sym,
            is_disposal=bool(ctx.get("is_disposal", False)),
            is_notice=bool(ctx.get("is_notice", False)),
            notice_count_5d=_safe_int(ctx.get("notice_count_5d")),
            notice_count_10d=_safe_int(ctx.get("notice_count_10d")),
            anti_trap=ctx.get("anti_trap") if isinstance(ctx.get("anti_trap"), dict) else None,
            anti_trap_status=ctx.get("anti_trap_status"),
            inst_streak_days=ctx.get("inst_streak_days"),
            dsa_score=_safe_float(ctx.get("dsa_score")),
            radar_score=_safe_float(ctx.get("radar_score")),
            fetch_intraday=fetch_intraday,
            replays=replays,
        )
        return sym, res

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(_worker, sym): sym for sym in unique_codes}
        for fut in as_completed(futs):
            sym = futs[fut]
            try:
                k, val = fut.result()
                results[k] = val
            except Exception as exc:
                logger.warning("[DayTrader] Analysis failed for %s: %s", sym, exc)

    elapsed = time.time() - t0
    passed = sum(1 for v in results.values() if (v.get("risk_gate") or {}).get("verdict") == "PASS")
    blocked = sum(1 for v in results.values() if (v.get("risk_gate") or {}).get("verdict") == "BLOCK")
    logger.info(
        "[DayTrader] Completed primary batch scan (%d/%d ok, PASS=%d, BLOCK=%d, elapsed=%.1fs)",
        len(results),
        len(unique_codes),
        passed,
        blocked,
        elapsed,
    )
    return results
