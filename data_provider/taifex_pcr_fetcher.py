"""TAIFEX 台指選擇權 Put/Call 比 (PCR) fetcher.

Source: TAIFEX official page "臺指選擇權 Put/Call 比"
(https://www.taifex.com.tw/cht/3/pcRatio), a server-rendered HTML table
with ~22 recent trading days. Weekly-expiry and monthly contracts are
combined; volume includes the night session (per the page note).

Why a dedicated fetcher: Yahoo Finance has no PCR ticker, and CBOE
Put/Call thresholds (0.9 / 1.0 / 1.2) describe US options and must NOT be
applied to TAIFEX data. Thresholds live in
``src/services/low_zone_service.py`` and are calibrated from TAIFEX
history by a reproducible percentile method.

Fail-open: any network/parse error logs a warning and returns an empty
list so the cockpit can render "資料不足" instead of failing the run.
Only the Python standard library is used (no new dependencies).
"""

from __future__ import annotations

import logging
import re
import urllib.error
import urllib.request
from datetime import date
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

TAIFEX_PC_RATIO_URL = "https://www.taifex.com.tw/cht/3/pcRatio"
_USER_AGENT = "Mozilla/5.0 (compatible; DSA-Cloud-Cockpit/1.0)"
# Header text that identifies the PCR table on the TAIFEX page.
_HEADER_MARKER = "買賣權成交量比率"
_DATE_RE = re.compile(r"^(\d{4})/(\d{1,2})/(\d{1,2})$")


class _TableRowParser(HTMLParser):
    """Collect every table row as a list of stripped cell texts."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: List[List[str]] = []
        self._current_row: Optional[List[str]] = None
        self._current_cell: Optional[List[str]] = None

    def handle_starttag(self, tag: str, attrs: List[Any]) -> None:
        if tag == "tr":
            self._current_row = []
        elif tag in ("td", "th") and self._current_row is not None:
            self._current_cell = []

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._current_cell is not None and self._current_row is not None:
            self._current_row.append("".join(self._current_cell).strip())
            self._current_cell = None
        elif tag == "tr" and self._current_row is not None:
            if any(cell for cell in self._current_row):
                self.rows.append(self._current_row)
            self._current_row = None

    def handle_data(self, data: str) -> None:
        if self._current_cell is not None:
            self._current_cell.append(data)


def _parse_int(text: str) -> Optional[int]:
    try:
        return int(text.replace(",", "").strip())
    except (ValueError, AttributeError):
        return None


def _parse_float(text: str) -> Optional[float]:
    try:
        return float(text.replace(",", "").replace("%", "").strip())
    except (ValueError, AttributeError):
        return None


def parse_taifex_pcr_html(html_text: str) -> List[Dict[str, Any]]:
    """Parse the TAIFEX PCR table out of a page snapshot.

    Returns rows sorted ascending by date, each with:
    ``date`` (YYYY-MM-DD), ``put_volume``, ``call_volume``,
    ``volume_pcr_pct``, ``put_oi``, ``call_oi``, ``oi_pcr_pct``.
    Rows that do not parse cleanly are skipped.
    """
    parser = _TableRowParser()
    parser.feed(html_text)
    rows: List[Dict[str, Any]] = []
    header_seen = False
    for cells in parser.rows:
        if not header_seen:
            if any(_HEADER_MARKER in cell for cell in cells):
                header_seen = True
            continue
        if len(cells) < 7:
            continue
        match = _DATE_RE.match(cells[0].strip())
        if not match:
            continue
        year, month, day = (int(part) for part in match.groups())
        try:
            row_date = date(year, month, day)
        except ValueError:
            continue
        volume_pcr = _parse_float(cells[3])
        oi_pcr = _parse_float(cells[6])
        if volume_pcr is None or oi_pcr is None:
            continue
        rows.append(
            {
                "date": row_date.isoformat(),
                "put_volume": _parse_int(cells[1]),
                "call_volume": _parse_int(cells[2]),
                "volume_pcr_pct": volume_pcr,
                "put_oi": _parse_int(cells[4]),
                "call_oi": _parse_int(cells[5]),
                "oi_pcr_pct": oi_pcr,
            }
        )
    rows.sort(key=lambda row: row["date"])
    return rows


def fetch_taifex_pcr_history(
    *,
    timeout: float = 15.0,
    url: str = TAIFEX_PC_RATIO_URL,
) -> List[Dict[str, Any]]:
    """Fetch the TAIFEX PCR table. Fail-open: returns [] on any error."""
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            html_text = response.read().decode("utf-8", errors="ignore")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        logger.warning("[TAIFEX-PCR] Fetch failed (%s): %s", type(exc).__name__, exc)
        return []
    try:
        rows = parse_taifex_pcr_html(html_text)
    except Exception as exc:  # noqa: BLE001 - parser must never break the run
        logger.warning("[TAIFEX-PCR] Parse failed (%s): %s", type(exc).__name__, exc)
        return []
    first = rows[0]["date"] if rows else "-"
    last = rows[-1]["date"] if rows else "-"
    logger.info("[TAIFEX-PCR] Fetched %d rows (%s..%s)", len(rows), first, last)
    return rows


def pcr_5d_ma(rows: List[Dict[str, Any]]) -> Optional[float]:
    """5-day moving average of the volume PCR ratio (as a ratio, e.g. 0.98)."""
    if len(rows) < 5:
        return None
    values = [float(row["volume_pcr_pct"]) for row in rows[-5:]]
    return sum(values) / len(values) / 100.0
