"""Low-zone (低位區) evaluation service for the DSA cloud cockpit.

Two-stage panic / capitulation detection, calibrated on TAIFEX 台指選
PCR (NOT CBOE thresholds — CBOE's 0.9 / 1.0 / 1.2 describe US options
and must not be applied to TAIFEX data).

Calibration (percentile method, reproducible) — radar side, 709 trading
days, FinMind ``TaiwanOptionDaily`` (TXO) volume ratio, 2024-01-02..
2026-12-07 (see tw-stock-radar ``docs/LOW_ZONE_CALIBRATION.md`` and
commit 75c92929; DSA's own fetcher reads the same underlying TAIFEX
official PCR table, ``data_provider/taifex_pcr_fetcher.py``):
- Single-day volume PCR: p50 1.00, p90 1.17, p95 1.22, p99 1.30.
- 5-day MA of volume PCR: p50 1.00, p90 1.10, p95 1.13, p99 1.19.
- Panic zone: volume PCR 5-day avg >= 1.10 (p90 of the 5-day MA).
- Capitulation day: volume PCR single day >= 1.22 (p95 of daily values)
  AND VIX >= 30 that day.
- OI PCR is display-only reference; radar calibration gives it no
  threshold and it is NOT a confirmation condition.
- VIX >= 30 for capitulation-day confirmation (matches the radar
  極度恐慌 line and the CBOE framework's VIX leg).

⚠️ NOT VALIDATED as a Taiwan bottom signal ("尚未驗證、不得單獨作為
買進依據"). Radar's forward-return check over the same 709 days found
the opposite of the CBOE logic: the three crash days never reached the
capitulation line — 2024-08-05 single-day PCR 0.69, 2025-04-07 0.91,
2026-07-29 1.00 — and on crash days Call volume exceeded Put volume.
5-day MA >= 1.10 showed only a mild 20-day forward edge (+4.93% vs
+2.66% baseline) and no 5-day edge; the strongest 5-day rebounds came
from LOW single-day PCR (<= 0.75: +4.21%, win rate 88%, n=16 — too
small to adopt, kept as a research direction). Thresholds stay
provisional ("暫定、待校準") and are configurable via environment
variables; the radar side (tw-stock-radar) uses the same numbers.

Statuses:
- "capitulation_day": single-day volume PCR above the capitulation line
  AND VIX >= 30 (historical bottoms fall within ±3 days of such a day).
- "panic_zone": 5-day avg volume PCR above the panic line.
- "elevated": VIX >= 20 or single-day PCR above 1.0, but neither stage met.
- "normal": neither stage met.
- "insufficient_data": fewer than 5 PCR rows or no VIX value.
"""

from __future__ import annotations

import logging
import os
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# --- TAIFEX thresholds, radar 709-day calibration (see module docstring) ---
# Mark provisional: True while the signal is NOT validated as a Taiwan
# bottom indicator (see docstring).
THRESHOLDS_PROVISIONAL = True
NOT_VALIDATED_AS_BOTTOM_SIGNAL = True
VALIDATION_WARNING = "尚未驗證、不得單獨作為買進依據"
CALIBRATION_WINDOW = "2024-01-02..2026-12-07"
CALIBRATION_DAYS = 709
CALIBRATION_SOURCE = "FinMind TaiwanOptionDaily (TXO) 成交量比；radar 側校準（commit 75c92929）"

DEFAULT_PCR_PANIC_MA5 = 1.10
DEFAULT_PCR_CAPITULATION_DAY = 1.22
DEFAULT_VIX_CAPITULATION = 30.0
DEFAULT_VIX_ELEVATED = 20.0


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def load_low_zone_thresholds() -> Dict[str, float]:
    """Thresholds as configurable values (env overrides documented in .env.example)."""
    return {
        "pcr_panic_ma5": _env_float("TAIFEX_PCR_PANIC_MA5", DEFAULT_PCR_PANIC_MA5),
        "pcr_capitulation_day": _env_float("TAIFEX_PCR_CAPITULATION_DAY", DEFAULT_PCR_CAPITULATION_DAY),
        "vix_capitulation": _env_float("LOW_ZONE_VIX_CAPITULATION", DEFAULT_VIX_CAPITULATION),
        "vix_elevated": _env_float("LOW_ZONE_VIX_ELEVATED", DEFAULT_VIX_ELEVATED),
    }


def evaluate_low_zone(
    pcr_rows: List[Dict[str, Any]],
    vix_value: Optional[float],
    *,
    thresholds: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """Evaluate the low-zone (panic / capitulation) status.

    ``pcr_rows``: TAIFEX PCR rows from ``data_provider.taifex_pcr_fetcher``
    (ascending by date). ``vix_value``: current VIX index level or None.
    Never raises on bad input; returns ``insufficient_data`` instead.
    """
    cfg = thresholds or load_low_zone_thresholds()
    result: Dict[str, Any] = {
        "status": "insufficient_data",
        "status_label": "資料不足",
        "pcr_day": None,
        "pcr_5d_ma": None,
        "oi_pcr": None,
        "vix": vix_value,
        "pcr_date": None,
        "thresholds": cfg,
        "thresholds_provisional": THRESHOLDS_PROVISIONAL,
        "not_validated": NOT_VALIDATED_AS_BOTTOM_SIGNAL,
        "validation_warning": VALIDATION_WARNING,
        "calibration_window": CALIBRATION_WINDOW,
        "calibration_days": CALIBRATION_DAYS,
        "calibration_source": CALIBRATION_SOURCE,
        "reasons": [],
        "gaps": {},
    }
    if not pcr_rows:
        result["reasons"].append("無 TAIFEX PCR 資料")
        return result
    latest = pcr_rows[-1]
    try:
        pcr_day = float(latest["volume_pcr_pct"]) / 100.0
        oi_pcr = float(latest["oi_pcr_pct"]) / 100.0
    except (KeyError, TypeError, ValueError):
        result["reasons"].append("TAIFEX PCR 資料格式異常")
        return result
    result["pcr_day"] = round(pcr_day, 4)
    result["oi_pcr"] = round(oi_pcr, 4)
    result["pcr_date"] = str(latest.get("date") or "")
    if len(pcr_rows) >= 5:
        ma5 = sum(float(row["volume_pcr_pct"]) for row in pcr_rows[-5:]) / 5.0 / 100.0
        result["pcr_5d_ma"] = round(ma5, 4)
    else:
        result["reasons"].append(f"TAIFEX PCR 僅 {len(pcr_rows)} 筆，未滿 5 日均線所需樣本")
        return result

    pcr_day = result["pcr_day"]
    ma5 = result["pcr_5d_ma"]
    vix = vix_value
    result["gaps"] = {
        "pcr_5d_ma_to_panic": round(cfg["pcr_panic_ma5"] - ma5, 4),
        "pcr_day_to_capitulation": round(cfg["pcr_capitulation_day"] - pcr_day, 4),
        "vix_to_capitulation": (round(cfg["vix_capitulation"] - vix, 1) if vix is not None else None),
    }

    if (
        pcr_day >= cfg["pcr_capitulation_day"]
        and vix is not None
        and vix >= cfg["vix_capitulation"]
    ):
        result["status"] = "capitulation_day"
        result["status_label"] = "投降日"
        result["reasons"].append(
            f"單日 PCR {pcr_day:.2f} ≥ {cfg['pcr_capitulation_day']:.2f}"
            f" 且 VIX {vix:.1f} ≥ {cfg['vix_capitulation']:.0f}"
        )
        # OI PCR is display-only reference (oi_pcr is still in the result);
        # radar calibration gives it no threshold, so it never confirms
        # or blocks a capitulation day.
        result["reasons"].append(f"OI PCR {oi_pcr:.2f}（僅供參考，不作確認條件）")
    elif ma5 >= cfg["pcr_panic_ma5"]:
        result["status"] = "panic_zone"
        result["status_label"] = "恐慌區"
        result["reasons"].append(f"PCR 5 日均 {ma5:.2f} ≥ {cfg['pcr_panic_ma5']:.2f}")
        if vix is not None and vix >= cfg["vix_capitulation"]:
            result["reasons"].append(f"VIX {vix:.1f} 已達投降門檻，等待單日 PCR 確認")
    elif (vix is not None and vix >= cfg["vix_elevated"]) or pcr_day >= 1.0:
        result["status"] = "elevated"
        result["status_label"] = "情緒升溫"
        if vix is not None and vix >= cfg["vix_elevated"]:
            result["reasons"].append(f"VIX {vix:.1f} ≥ {cfg['vix_elevated']:.0f}")
        if pcr_day >= 1.0:
            result["reasons"].append(f"單日 PCR {pcr_day:.2f} ≥ 1.00")
    else:
        result["status"] = "normal"
        result["status_label"] = "正常"
        result["reasons"].append("未達恐慌區或投降日門檻")

    logger.info(
        "[LowZone] status=%s pcr_day=%s pcr_5d_ma=%s oi_pcr=%s vix=%s",
        result["status"],
        result["pcr_day"],
        result["pcr_5d_ma"],
        result["oi_pcr"],
        vix,
    )
    return result
