#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fetch official Taiwan TWSE (.TW), TPEx (.TWO), and TPEx Emerging (.TWO) security lists.

Sources (Taiwan Government Open Data, OGDL v1, no API key):
  - TWSE listed:   https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL
  - TPEx OTC:      https://www.tpex.org.tw/openapi/v1/tpex_mainboard_quotes
  - TPEx Emerging: https://www.tpex.org.tw/openapi/v1/tpex_esb_latest_statistics

Outputs:
  scripts/stock_index_seeds/stock_list_tw.csv
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import unicodedata
from pathlib import Path
from typing import Dict, List, Tuple

import requests

TWSE_ALL_URL = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
TPEX_ALL_URL = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_quotes"
TPEX_ESB_URL = "https://www.tpex.org.tw/openapi/v1/tpex_esb_latest_statistics"
DEFAULT_OUTPUT = Path(__file__).parent / "stock_index_seeds" / "stock_list_tw.csv"

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

# Valid Taiwan security base symbols supported by Yahoo Finance (.TW / .TWO):
# - 4-digit ordinary stocks, ETFs, and Emerging stocks (e.g., 2330, 0050, 6488, 1260)
# - 5-6 char ETFs starting with "00", including active/bond/leveraged/inverse suffixes
#   (e.g., 00878, 006208, 00407A, 00631L, 00632R, 00679B, 00937B, 00980A, 00980D, 00980T)
# - Preferred stocks (e.g., 2881A, 2881B, 2887Z1, 8349A)
# - REITs (01xxxT) and ETNs (02xxxx / 02xxxL)
# - Taiwan Depositary Receipts / TDR (91xxxx)
# Excludes warrants (03xxxx-08xxxx, 70xxxx-73xxxx).
_TW_VALID_BASE_RE = re.compile(
    r"^(?:"
    r"\d{4}"                  # ordinary stocks, 4-digit ETFs, Emerging stocks
    r"|00\d{3,4}[A-Z]?"       # numeric & alphanumeric ETFs (00878, 006208, 00407A, 00631L, 00679B)
    r"|01\d{3}[A-Z]"          # REITs (01001T)
    r"|02\d{3}[0-9A-Z]"       # ETNs (020000, 02001L)
    r"|\d{4}[A-Z]\d?"         # preferred stocks (2881A, 2887Z1)
    r"|91\d{4}"               # TDRs (910322)
    r")$"
)

# Curated aliases & popularity boost for flagship Taiwan equities and ETFs.
_CURATED_TW_METADATA: Dict[str, Tuple[str, List[str], int]] = {
    "2330.TW": ("Taiwan Semiconductor Manufacturing", ["TSMC", "台积电", "台灣積體電路"], 150),
    "2317.TW": ("Hon Hai Precision Industry", ["Foxconn", "鸿海", "富士康"], 145),
    "2454.TW": ("MediaTek Inc.", ["MediaTek", "联发科"], 145),
    "2308.TW": ("Delta Electronics", ["Delta", "台达电"], 140),
    "2382.TW": ("Quanta Computer", ["Quanta", "广达"], 140),
    "2881.TW": ("Fubon Financial Holding", ["富邦金控"], 135),
    "2882.TW": ("Cathay Financial Holding", ["国泰金", "國泰金控"], 135),
    "2891.TW": ("CTBC Financial Holding", ["中信金控"], 130),
    "2303.TW": ("United Microelectronics", ["UMC", "联电"], 135),
    "3711.TW": ("ASE Technology Holding", ["ASE", "日月光", "日月光投控"], 130),
    "2412.TW": ("Chunghwa Telecom", ["中华电", "中華電信"], 130),
    "3231.TW": ("Wistron Corporation", ["Wistron", "纬创"], 130),
    "2357.TW": ("ASUSTeK Computer", ["ASUS", "华硕"], 130),
    "3008.TW": ("Largan Precision", ["Largan", "大立光"], 130),
    "2603.TW": ("Evergreen Marine", ["长荣", "長榮海運"], 130),
    "2609.TW": ("Yang Ming Marine", ["阳明"], 125),
    "2615.TW": ("Wan Hai Lines", ["万海"], 125),
    "2002.TW": ("China Steel", ["中钢"], 125),
    "1301.TW": ("Formosa Plastics", ["台塑"], 125),
    "1303.TW": ("Nan Ya Plastics", ["南亚"], 120),
    "6669.TW": ("Wiwynn Corporation", ["Wiwynn", "纬颖"], 130),
    "2345.TW": ("Accton Technology", ["智邦"], 125),
    "3017.TW": ("Asia Vital Components", ["奇鋐"], 125),
    "2379.TW": ("Realtek Semiconductor", ["Realtek", "瑞昱"], 125),
    "3034.TW": ("Novatek Microelectronics", ["Novatek", "联咏"], 125),
    "0050.TW": ("Yuanta Taiwan Top 50 ETF", ["台灣50", "台湾50", "元大台湾50"], 150),
    "0056.TW": ("Yuanta Taiwan High Dividend ETF", ["高股息", "元大高股息"], 145),
    "00878.TW": ("Cathay MSCI Taiwan ESG High Dividend ETF", ["国泰永续高股息", "國泰高股息"], 145),
    "006208.TW": ("Fubon FTSE TWSE Taiwan 50 ETF", ["富邦台灣50", "富邦台50"], 140),
    "00919.TW": ("Capital TIP Customized Taiwan Select High Dividend ETF", ["群益台湾精选高息"], 140),
    "00929.TW": ("Fuh Hwa Taiwan Technology Dividend Highlight ETF", ["复华台湾科技优息"], 140),
    "00940.TW": ("Yuanta Taiwan Value High Dividend ETF", ["元大台湾价值高息"], 135),
    "00713.TW": ("Yuanta Taiwan High Dividend Low Volatility ETF", ["元大台湾高息低波"], 135),
    "00631L.TW": ("Yuanta Daily Taiwan 50 Bull 2X ETF", ["台灣50正2", "元大台灣50正2", "正2"], 140),
    "00632R.TW": ("Yuanta Daily Taiwan 50 Bear -1X ETF", ["台灣50反1", "元大台灣50反1", "反1"], 135),
    "00679B.TWO": ("Yuanta US Treasury 20+ Year Bond ETF", ["元大美債20年", "美債20年"], 140),
    "00687B.TWO": ("Cathay US Treasury 20+ Year Bond ETF", ["國泰20年美債", "國泰美債20年"], 135),
    "00937B.TWO": ("Capital ESG Investment Grade 20+ Year Bond ETF", ["群益ESG投等債20+", "群益投等債"], 135),
    "00719B.TWO": ("Yuanta US Treasury 1-3 Year Bond ETF", ["元大美債1-3"], 130),
    "6488.TWO": ("GlobalWafers Co., Ltd.", ["GlobalWafers", "环球晶"], 135),
    "8069.TWO": ("E Ink Holdings", ["E Ink", "元太"], 135),
    "5483.TWO": ("Sino-American Silicon Products", ["中美晶"], 130),
    "3529.TWO": ("eMemory Technology", ["eMemory", "力旺"], 130),
    "5274.TWO": ("ASPEED Technology", ["ASPEED", "信骅"], 135),
    "6446.TWO": ("PharmaEssentia", ["药华药"], 125),
    "3293.TWO": ("International Games System", ["鈊象"], 130),
}


def _normalize_text(value: object) -> str:
    return unicodedata.normalize("NFKC", str(value or "")).strip()


def _is_valid_tw_base(code: str) -> bool:
    return bool(_TW_VALID_BASE_RE.fullmatch(code.upper()))


def _infer_asset_type(base_code: str) -> str:
    return "etf" if base_code.startswith(("00", "02")) else "stock"


def _fetch_json(url: str, timeout: int = 20) -> list:
    resp = requests.get(
        url,
        headers={"User-Agent": _USER_AGENT, "Accept": "application/json"},
        timeout=timeout,
    )
    resp.raise_for_status()
    payload = resp.json()
    if not isinstance(payload, list):
        raise ValueError(f"Unexpected payload type from {url}: {type(payload).__name__}")
    return payload


def fetch_tw_stock_rows(timeout: int = 20) -> List[Dict[str, str]]:
    """Fetch combined TWSE (.TW) and TPEx (.TWO) security rows."""
    by_code: Dict[str, Dict[str, str]] = {}

    twse_items = _fetch_json(TWSE_ALL_URL, timeout=timeout)
    for item in twse_items:
        if not isinstance(item, dict):
            continue
        base = _normalize_text(item.get("Code")).upper()
        name = _normalize_text(item.get("Name"))
        if not base or not name or not _is_valid_tw_base(base):
            continue
        ts_code = f"{base}.TW"
        enname, aliases, popularity = _CURATED_TW_METADATA.get(ts_code, ("", [], 110))
        by_code[ts_code] = {
            "ts_code": ts_code,
            "symbol": ts_code,
            "name": name,
            "enname": enname,
            "aliases": "|".join(aliases),
            "asset_type": _infer_asset_type(base),
            "popularity": str(popularity),
        }

    tpex_items = _fetch_json(TPEX_ALL_URL, timeout=timeout)
    for item in tpex_items:
        if not isinstance(item, dict):
            continue
        base = _normalize_text(item.get("SecuritiesCompanyCode")).upper()
        name = _normalize_text(item.get("CompanyName"))
        if not base or not name or not _is_valid_tw_base(base):
            continue
        ts_code = f"{base}.TWO"
        # TWSE takes precedence if a code ever appears in both feeds
        if f"{base}.TW" in by_code:
            continue
        enname, aliases, popularity = _CURATED_TW_METADATA.get(ts_code, ("", [], 105))
        by_code[ts_code] = {
            "ts_code": ts_code,
            "symbol": ts_code,
            "name": name,
            "enname": enname,
            "aliases": "|".join(aliases),
            "asset_type": _infer_asset_type(base),
            "popularity": str(popularity),
        }

    # TPEx Emerging Stock Board (興櫃, Yahoo Finance suffix `.TWO`; fail-open if unavailable)
    try:
        esb_items = _fetch_json(TPEX_ESB_URL, timeout=timeout)
    except Exception:
        esb_items = []
    for item in esb_items:
        if not isinstance(item, dict):
            continue
        base = _normalize_text(item.get("SecuritiesCompanyCode")).upper()
        name = _normalize_text(item.get("CompanyName"))
        if not base or not name or not _is_valid_tw_base(base):
            continue
        ts_code = f"{base}.TWO"
        if f"{base}.TW" in by_code or ts_code in by_code:
            continue
        enname, aliases, popularity = _CURATED_TW_METADATA.get(ts_code, ("", [], 95))
        by_code[ts_code] = {
            "ts_code": ts_code,
            "symbol": ts_code,
            "name": name,
            "enname": enname,
            "aliases": "|".join(aliases),
            "asset_type": _infer_asset_type(base),
            "popularity": str(popularity),
        }

    return sorted(by_code.values(), key=lambda row: row["ts_code"])


def write_tw_seed_csv(rows: List[Dict[str, str]], output_path: Path = DEFAULT_OUTPUT) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["ts_code", "symbol", "name", "enname", "aliases", "asset_type", "popularity"]
    with output_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return output_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch official TWSE/TPEx stock & ETF seed list")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Output CSV path")
    parser.add_argument("--timeout", type=int, default=20, help="HTTP timeout in seconds")
    args = parser.parse_args()

    rows = fetch_tw_stock_rows(timeout=args.timeout)
    if not rows:
        print("[Error] No Taiwan securities fetched from TWSE/TPEx", file=sys.stderr)
        return 1

    twse_count = sum(1 for r in rows if r["ts_code"].endswith(".TW"))
    tpex_count = sum(1 for r in rows if r["ts_code"].endswith(".TWO"))
    etf_count = sum(1 for r in rows if r["asset_type"] == "etf")

    out = write_tw_seed_csv(rows, args.output)
    print(f"Wrote {len(rows)} Taiwan securities to {out} (TWSE={twse_count}, TPEx={tpex_count}, ETF={etf_count})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
