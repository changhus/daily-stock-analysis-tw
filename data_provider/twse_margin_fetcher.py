"""TWSE 上市融資 (margin) snapshot fetcher.

Official sources only (no third-party aggregators):
- TWSE OpenAPI ``https://openapi.twse.com.tw/v1/exchangeReport/MI_MARGN``
  — per-stock margin balances (``融資今日餘額``, in lots / 張, no date field,
  latest trading day only).
- TWSE OpenAPI ``.../STOCK_DAY_ALL`` — per-stock closing prices plus the
  snapshot ``Date`` (ROC ``yyyMMdd``).
- TWSE OpenAPI ``.../MI_INDEX`` — ``發行量加權股價指數`` daily change %
  (latest trading day only), used for the after-the-fact limit-down-day flag.
- TWSE ``https://www.twse.com.tw/exchangeReport/MI_MARGN?response=json
  &date=yyyymmdd&selectType=MS`` — the aggregate 信用交易統計 table, which
  supplies ``融資金額(仟元) 今日餘額`` (the denominator) and the total lots
  for a cross-check. Queried day by day walking back from the reference
  date to build the 5-trading-day margin-amount series.

How the market maintenance ratio is computed (same method as the public
formula ``融資股票市值 / 融資金額`` — TWSE itself does NOT publish a daily
market-wide ratio; the daily number quoted in the press is always computed
from these two official tables):

    ratio = sum(close * margin_lots_today * 1000) / margin_amount_twd * 100

Numerator: every listed stock's close price times its margin balance
(includes listed ETFs, same as the press method). Denominator: the MS
table's ``融資金額`` for the SAME date as the price snapshot; if the dates
do not align the ratio is reported as None (never silently mixed).

Caveats, all surfaced in the returned dict (never hidden):
- The MS table's ``今日餘額`` is provisional: TWSE notes the next day's
  ``前日餘額`` is the final value.
- The per-stock MI_MARGN file carries no date; its date is assumed to be
  the STOCK_DAY_ALL date fetched at the same time, and the lots total is
  cross-checked against the MS aggregate (tolerance 2%). A mismatch voids
  the ratio instead of producing a wrong number.
- Data publishes in the evening (~21:30); a morning run sees the previous
  trading day. The payload always carries the data date it actually used.

Fail-open: any network/parse error logs a warning and returns a dict with
``None`` values and the failure recorded in ``errors`` so the cockpit can
render "資料不足" instead of failing the run. Only the Python standard
library is used (no new dependencies).
"""

from __future__ import annotations

import json
import logging
import re
import urllib.error
import urllib.request
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

TWSE_OPENAPI_BASE = "https://openapi.twse.com.tw/v1"
TWSE_MI_MARGN_URL = TWSE_OPENAPI_BASE + "/exchangeReport/MI_MARGN"
TWSE_STOCK_DAY_ALL_URL = TWSE_OPENAPI_BASE + "/exchangeReport/STOCK_DAY_ALL"
TWSE_MI_INDEX_URL = TWSE_OPENAPI_BASE + "/exchangeReport/MI_INDEX"
TWSE_MS_URL = "https://www.twse.com.tw/exchangeReport/MI_MARGN"
_USER_AGENT = "Mozilla/5.0 (compatible; DSA-Cloud-Cockpit/1.0)"

# TAIEX (發行量加權股價指數) has no hard 10% limit of its own, so a
# "limit-down day" is defined as a single-day drop of 9% or more — i.e.
# close to the 10% stock-level limit band. Documented threshold, not a
# TWSE-published flag.
LIMIT_DOWN_PCT = -9.0
# Lots cross-check tolerance between the per-stock file total and the MS
# aggregate total. Same publication, so any real gap means a bad join.
LOTS_CROSS_CHECK_TOLERANCE = 0.02
# Walk back at most this many calendar days collecting the MS series.
MS_MAX_LOOKBACK_DAYS = 10
# Trading days needed for the 5-day margin-amount change (latest + 5 ago).
MS_SERIES_DAYS = 6
# Abort the MS walk-back after this many consecutive fetch failures.
MS_MAX_CONSECUTIVE_FAILURES = 3

_ROC_DATE_RE = re.compile(r"^(\d{3})(\d{2})(\d{2})$")
_ROC_TEXT_RE = re.compile(r"(\d{2,3})[年/](\d{1,2})[月/](\d{1,2})")


def roc_to_iso(text: Any) -> Optional[str]:
    """Convert a TWSE ROC date to ISO ``YYYY-MM-DD``.

    Accepts ``1151207``, ``115/12/07`` and ``115年12月07日``. Returns None
    for anything else (never raises).
    """
    if text is None:
        return None
    raw = str(text).strip()
    match = _ROC_DATE_RE.match(raw)
    if match:
        roc_year, month, day = (int(part) for part in match.groups())
    else:
        text_match = _ROC_TEXT_RE.search(raw)
        if not text_match:
            return None
        roc_year, month, day = (int(part) for part in text_match.groups())
    try:
        return date(roc_year + 1911, month, day).isoformat()
    except ValueError:
        return None


def _parse_num(text: Any) -> Optional[float]:
    if text is None:
        return None
    raw = str(text).replace(",", "").strip()
    if raw in ("", "--", "-", "---"):
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def _fetch_json(url: str, *, timeout: float) -> Any:
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8", errors="ignore"))


def parse_margin_balances(rows: Any) -> Dict[str, float]:
    """Per-stock margin balance (lots / 張) from an MI_MARGN payload.

    Rows are ``{"股票代號": ..., "融資今日餘額": ...}``. Empty balances are
    skipped; malformed rows are ignored.
    """
    balances: Dict[str, float] = {}
    if not isinstance(rows, list):
        return balances
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = str(row.get("股票代號") or "").strip()
        lots = _parse_num(row.get("融資今日餘額"))
        if code and lots is not None:
            balances[code] = lots
    return balances


def parse_closes(rows: Any) -> Tuple[Optional[str], Dict[str, float]]:
    """Snapshot date + per-stock closes from a STOCK_DAY_ALL payload.

    Rows are ``{"Date": "1151207", "Code": ..., "ClosingPrice": ...}``.
    Returns ``(date_iso, {code: close})``; the date is None when no row
    carries a parseable date.
    """
    closes: Dict[str, float] = {}
    snapshot_date: Optional[str] = None
    if not isinstance(rows, list):
        return snapshot_date, closes
    for row in rows:
        if not isinstance(row, dict):
            continue
        if snapshot_date is None:
            snapshot_date = roc_to_iso(row.get("Date"))
        code = str(row.get("Code") or "").strip()
        close = _parse_num(row.get("ClosingPrice"))
        if code and close is not None:
            closes[code] = close
    return snapshot_date, closes


def parse_taiex_change(rows: Any) -> Tuple[Optional[str], Optional[float]]:
    """TAIEX daily change % from an MI_INDEX payload.

    Picks the ``發行量加權股價指數`` row. Returns ``(date_iso, pct)``;
    either element is None when the row or its change % is missing.
    """
    if not isinstance(rows, list):
        return None, None
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get("指數") or "").strip() != "發行量加權股價指數":
            continue
        return roc_to_iso(row.get("日期")), _parse_num(row.get("漲跌百分比"))
    return None, None


def parse_ms_margin_amount(payload: Any) -> Tuple[Optional[str], Optional[float], Optional[float]]:
    """Margin amount + total lots from one MS (信用交易統計) payload.

    Supports both the current TWSE RWD ``tables`` schema
    (``{"stat": "OK", "date": "20261208", "tables": [{"title": ..., "data": [...]}]}``)
    and the legacy ``creditList`` / ``creditTitle`` schema.

    Returns ``(date_iso, margin_amount_twd, total_lots)``. The amount row
    is ``融資金額(仟元)`` (今日餘額, in thousands of TWD); the lots row is
    ``融資(交易單位)`` (今日餘額, in lots). Either value is None when its
    row is absent.
    """
    if not isinstance(payload, dict) or payload.get("stat") != "OK":
        return None, None, None

    title_date = roc_to_iso(payload.get("creditTitle"))
    rows: Optional[List[Any]] = payload.get("creditList") if isinstance(payload.get("creditList"), list) else None

    if rows is None:
        tables = payload.get("tables")
        if isinstance(tables, list):
            for tbl in tables:
                if not isinstance(tbl, dict):
                    continue
                t_data = tbl.get("data")
                if not isinstance(t_data, list):
                    continue
                has_margin_row = any(
                    isinstance(r, list) and r and str(r[0] or "").strip().startswith("融資金額")
                    for r in t_data
                )
                if has_margin_row:
                    rows = t_data
                    if title_date is None:
                        title_date = roc_to_iso(tbl.get("title"))
                    break

    if title_date is None:
        raw_date = str(payload.get("date") or "").strip()
        if len(raw_date) == 8 and raw_date.isdigit():
            try:
                title_date = date(int(raw_date[:4]), int(raw_date[4:6]), int(raw_date[6:8])).isoformat()
            except ValueError:
                title_date = None

    if not isinstance(rows, list):
        return title_date, None, None

    amount_twd: Optional[float] = None
    total_lots: Optional[float] = None
    for row in rows:
        if not isinstance(row, list) or len(row) < 2:
            continue
        label = str(row[0] or "").strip()
        # 今日餘額 is the LAST column (fields end with 今日餘額).
        value = _parse_num(row[-1])
        if value is None:
            continue
        if label.startswith("融資金額"):
            amount_twd = value * 1000.0  # 仟元 -> 元
        elif label.startswith("融資("):
            total_lots = value
    return title_date, amount_twd, total_lots


def compute_maintenance_ratio(
    balances: Dict[str, float],
    closes: Dict[str, float],
    margin_amount_twd: Optional[float],
) -> Optional[float]:
    """Market maintenance ratio (%) = margin collateral value / margin loans.

    Numerator is ``sum(close * lots * 1000)`` over stocks present in both
    files. Returns None when the amount is missing/non-positive or when no
    stock joins (never invents a ratio from partial data).
    """
    if not margin_amount_twd or margin_amount_twd <= 0:
        return None
    numerator = 0.0
    joined = 0
    for code, lots in balances.items():
        close = closes.get(code)
        if close is None:
            continue
        numerator += close * lots * 1000.0
        joined += 1
    if joined == 0 or numerator <= 0:
        return None
    return numerator / margin_amount_twd * 100.0


def margin_5d_change_pct(series: List[Dict[str, Any]]) -> Optional[float]:
    """% change of the margin amount over the series (needs 6 trading days:
    latest vs 5 trading days ago). ``series`` is ascending by date."""
    if len(series) < MS_SERIES_DAYS:
        return None
    latest = series[-1].get("margin_amount_twd")
    oldest = series[-MS_SERIES_DAYS].get("margin_amount_twd")
    if not latest or not oldest:
        return None
    return (float(latest) - float(oldest)) / float(oldest) * 100.0


def fetch_twse_margin_snapshot(
    *,
    timeout: float = 10.0,
    reference_date: Optional[date] = None,
) -> Dict[str, Any]:
    """Fetch the TWSE margin snapshot. Fail-open: returns Nones + errors.

    ``reference_date`` is the date to walk the MS aggregate back from
    (defaults to today); the per-stock files have no date parameter and
    always return the latest trading day.
    """
    ref = reference_date or date.today()
    result: Dict[str, Any] = {
        "date": None,
        "maintenance_ratio": None,
        "maintenance_ratio_date": None,
        "margin_amount_twd": None,
        "margin_total_lots": None,
        "margin_series": [],
        "margin_5d_change_pct": None,
        "taiex_change_pct": None,
        "taiex_date": None,
        "limit_down_day": False,
        "date_aligned": False,
        "errors": [],
    }

    balances: Dict[str, float] = {}
    closes: Dict[str, float] = {}
    snapshot_date: Optional[str] = None
    try:
        balances = parse_margin_balances(_fetch_json(TWSE_MI_MARGN_URL, timeout=timeout))
    except Exception as exc:  # noqa: BLE001 - fetcher must never break the run
        result["errors"].append(f"MI_MARGN fetch failed: {type(exc).__name__}")
        logger.warning("[TWSE-Margin] MI_MARGN fetch failed (%s): %s", type(exc).__name__, exc)
    try:
        snapshot_date, closes = parse_closes(_fetch_json(TWSE_STOCK_DAY_ALL_URL, timeout=timeout))
    except Exception as exc:  # noqa: BLE001 - fetcher must never break the run
        result["errors"].append(f"STOCK_DAY_ALL fetch failed: {type(exc).__name__}")
        logger.warning("[TWSE-Margin] STOCK_DAY_ALL fetch failed (%s): %s", type(exc).__name__, exc)
    result["date"] = snapshot_date

    try:
        taiex_date, taiex_pct = parse_taiex_change(_fetch_json(TWSE_MI_INDEX_URL, timeout=timeout))
        result["taiex_date"] = taiex_date
        result["taiex_change_pct"] = taiex_pct
        if taiex_pct is not None and taiex_pct <= LIMIT_DOWN_PCT:
            result["limit_down_day"] = True
    except Exception as exc:  # noqa: BLE001 - fetcher must never break the run
        result["errors"].append(f"MI_INDEX fetch failed: {type(exc).__name__}")
        logger.warning("[TWSE-Margin] MI_INDEX fetch failed (%s): %s", type(exc).__name__, exc)

    # MS aggregate series, walking back from the reference date. The
    # endpoint needs an explicit date; holidays return stat != "OK" and
    # are skipped. Abort early on repeated failures (network down).
    series: List[Dict[str, Any]] = []
    consecutive_failures = 0
    for back in range(MS_MAX_LOOKBACK_DAYS):
        if len(series) >= MS_SERIES_DAYS or consecutive_failures >= MS_MAX_CONSECUTIVE_FAILURES:
            break
        day = ref - timedelta(days=back)
        url = f"{TWSE_MS_URL}?response=json&date={day.strftime('%Y%m%d')}&selectType=MS"
        try:
            ms_date, amount_twd, total_lots = parse_ms_margin_amount(_fetch_json(url, timeout=timeout))
        except Exception as exc:  # noqa: BLE001 - fetcher must never break the run
            consecutive_failures += 1
            logger.warning("[TWSE-Margin] MS fetch failed for %s (%s)", day.isoformat(), type(exc).__name__)
            continue
        consecutive_failures = 0
        if ms_date is None or amount_twd is None:
            continue
        series.append(
            {"date": ms_date, "margin_amount_twd": amount_twd, "margin_total_lots": total_lots}
        )
    series.sort(key=lambda row: row["date"])
    result["margin_series"] = series
    result["margin_5d_change_pct"] = margin_5d_change_pct(series)

    # The ratio needs the MS amount for the SAME date as the price
    # snapshot. If no MS row matches the snapshot date, report None
    # rather than mixing dates.
    matched = next((row for row in series if row["date"] == snapshot_date), None)
    if matched is not None:
        result["date_aligned"] = True
        result["margin_amount_twd"] = matched["margin_amount_twd"]
        result["margin_total_lots"] = matched["margin_total_lots"]
        lots_total = sum(balances.values())
        ms_lots = matched["margin_total_lots"]
        if ms_lots and lots_total > 0:
            gap = abs(lots_total - ms_lots) / ms_lots
            if gap > LOTS_CROSS_CHECK_TOLERANCE:
                result["errors"].append(
                    "Per-stock lots total disagrees with MS aggregate "
                    f"({lots_total:,.0f} vs {ms_lots:,.0f}); ratio withheld"
                )
                logger.warning("[TWSE-Margin] Lots cross-check mismatch: %.1f%%", gap * 100.0)
            else:
                result["maintenance_ratio"] = compute_maintenance_ratio(
                    balances, closes, matched["margin_amount_twd"]
                )
                result["maintenance_ratio_date"] = snapshot_date
        else:
            result["maintenance_ratio"] = compute_maintenance_ratio(
                balances, closes, matched["margin_amount_twd"]
            )
            result["maintenance_ratio_date"] = snapshot_date
    elif series:
        result["errors"].append(
            f"MS series ends {series[-1]['date']} but price snapshot is "
            f"{snapshot_date}; dates do not align, ratio withheld"
        )

    if result["maintenance_ratio"] is not None:
        logger.info(
            "[TWSE-Margin] ratio=%.2f%% date=%s margin_5d_change=%s taiex_pct=%s",
            result["maintenance_ratio"],
            result["maintenance_ratio_date"],
            result["margin_5d_change_pct"],
            result["taiex_change_pct"],
        )
    return result
