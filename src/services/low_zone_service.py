"""Low-zone (低位區) evaluation service for the DSA cloud cockpit.

Two-stage panic / capitulation detection, calibrated on TAIFEX 台指選
PCR (NOT CBOE thresholds — CBOE's 0.9 / 1.0 / 1.2 describe US options
and must not be applied to TAIFEX data).

Calibration (percentile method, reproducible):
- Data: TAIFEX official PCR table, 22 trading days, 2026-11-09..2026-12-08
  (``data_provider/taifex_pcr_fetcher.py``). Volume PCR (%): min 54.21,
  p25 79.53, median 88.94, mean 90.14, p75 98.54, p90 114.96, p95 118.23,
  max 120.91. 5-day MA of volume PCR: median 91.26, p75 99.90, max 106.13.
  OI PCR (%): median 53.94, p75 59.80, p90 66.67, max 72.42.
- Panic zone: volume PCR 5-day avg > 1.00 (~p75 of the 5-day MA).
- Capitulation day: volume PCR single day > 1.15 (~p90 of daily values).
- Supporting confirmation: OI PCR > 0.65 (~p90 of OI PCR).
- VIX >= 30 for capitulation-day confirmation (matches the radar
  極度恐慌 line and the CBOE framework's VIX leg).

Status: these thresholds are PROVISIONAL ("暫定、待校準") — only 22 days
of history, no capitulation event inside the window, and the 2026-07-29
Taiwan crash sits outside it. Thresholds are configurable via
environment variables and must be re-calibrated once a longer TAIFEX
history (or a real capitulation event) is available. The radar side
(tw-stock-radar) should align on the same numbers.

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

# --- Provisional TAIFEX thresholds (see module docstring) ---
# Mark provisional: True while calibrated on only 22 trading days.
THRESHOLDS_PROVISIONAL = True
CALIBRATION_WINDOW = "2026-11-09..2026-12-08"
CALIBRATION_DAYS = 22

DEFAULT_PCR_PANIC_MA5 = 1.00
DEFAULT_PCR_CAPITULATION_DAY = 1.15
DEFAULT_PCR_OI_CONFIRM = 0.65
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
        "pcr_oi_confirm": _env_float("TAIFEX_PCR_OI_CONFIRM", DEFAULT_PCR_OI_CONFIRM),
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
        "calibration_window": CALIBRATION_WINDOW,
        "calibration_days": CALIBRATION_DAYS,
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

    oi_confirms = oi_pcr >= cfg["pcr_oi_confirm"]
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
        if oi_confirms:
            result["reasons"].append(f"OI PCR {oi_pcr:.2f} ≥ {cfg['pcr_oi_confirm']:.2f}（佐證）")
        else:
            result["reasons"].append(f"OI PCR {oi_pcr:.2f} 未達 {cfg['pcr_oi_confirm']:.2f}，佐證不足")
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
