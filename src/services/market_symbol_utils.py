# -*- coding: utf-8 -*-
"""Shared market-symbol helpers for suffix-only offshore markets.

Keep this module dependency-light so it can be used by data providers, market
context, trading calendars, stock-index loading, and API input normalization
without introducing import cycles.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

# Valid Taiwan TWSE (.TW) / TPEx & Emerging (.TWO) base codes:
# - 4-6 digit stocks, ETFs, ETNs, TDRs (e.g. 2330, 0050, 00878, 006208, 910322)
# - Alphanumeric ETFs, REITs, ETNs, preferred stocks (e.g. 00407A, 00631L, 00679B, 01001T, 2881A, 2887Z1)
TW_BASE_CODE_RE = re.compile(r"^(?:\d{4,6}|\d{4,5}[A-Z]\d?)$")


def is_valid_tw_base_code(base: str) -> bool:
    """Return True for valid Taiwan base security codes (numeric or alphanumeric ETF/preferred)."""
    normalized = (base or "").strip().upper()
    return bool(normalized and normalized.isascii() and TW_BASE_CODE_RE.fullmatch(normalized))


@dataclass(frozen=True)
class SuffixMarketSpec:
    """A suffix-only Yahoo Finance market rule."""

    market: str
    suffixes: tuple[str, ...]
    digit_lengths: tuple[int, ...]
    alphanumeric: bool = False
    base_pattern: Optional[re.Pattern[str]] = None


_SUFFIX_MARKET_SPECS: tuple[SuffixMarketSpec, ...] = (
    SuffixMarketSpec("au", ("AX",), (1, 2, 3, 4, 5, 6), alphanumeric=True),
    SuffixMarketSpec("jp", ("T",), (4, 5)),
    SuffixMarketSpec("kr", ("KS", "KQ"), (6,)),
    # Taiwan support mirrors the same suffix-only pattern; allow alphanumeric
    # suffixes for active/bond/leveraged ETFs (00407A, 00631L, 00679B) and preferred stocks (2881A, 2887Z1).
    SuffixMarketSpec("tw", ("TW", "TWO"), (4, 5, 6), base_pattern=TW_BASE_CODE_RE),
)

_MARKET_TO_SPEC = {spec.market: spec for spec in _SUFFIX_MARKET_SPECS}
_SUFFIX_TO_SPEC = {
    suffix: spec
    for spec in _SUFFIX_MARKET_SPECS
    for suffix in spec.suffixes
}


def split_suffix_symbol(stock_code: str) -> tuple[str, str] | None:
    """Return ``(base, suffix)`` for dotted symbols, upper-cased and stripped."""

    code = (stock_code or "").strip().upper()
    if "." not in code:
        return None
    base, suffix = code.rsplit(".", 1)
    if not base or not suffix:
        return None
    return base, suffix


def get_suffix_market(stock_code: str) -> Optional[str]:
    """Return jp/kr/tw for supported suffix-only Yahoo symbols, else None."""

    parts = split_suffix_symbol(stock_code)
    if parts is None:
        return None
    base, suffix = parts
    spec = _SUFFIX_TO_SPEC.get(suffix)
    if spec is None:
        return None
    if spec.base_pattern is not None:
        valid_base = base.isascii() and bool(spec.base_pattern.fullmatch(base))
    else:
        valid_base = base.isascii() and (base.isalnum() if spec.alphanumeric else base.isdigit())
    if not (valid_base and len(base) in spec.digit_lengths):
        return None
    return spec.market


def is_suffix_market_symbol(stock_code: str, market: Optional[str] = None) -> bool:
    """Return whether a stock code is a supported suffix-only Yahoo symbol."""

    detected = get_suffix_market(stock_code)
    if market is None:
        return detected is not None
    return detected == (market or "").strip().lower()


def is_jp_suffix_symbol(stock_code: str) -> bool:
    return is_suffix_market_symbol(stock_code, "jp")


def is_kr_suffix_symbol(stock_code: str) -> bool:
    return is_suffix_market_symbol(stock_code, "kr")


def is_tw_suffix_symbol(stock_code: str) -> bool:
    return is_suffix_market_symbol(stock_code, "tw")


def normalize_suffix_market_symbol(stock_code: str) -> Optional[str]:
    """Normalize supported suffix-only symbols to upper-case Yahoo form."""

    parts = split_suffix_symbol(stock_code)
    if parts is None:
        return None
    base, suffix = parts
    if get_suffix_market(f"{base}.{suffix}") is None:
        return None
    return f"{base}.{suffix}"


def suffix_base_lookup_allowed(canonical_code: str) -> bool:
    """Return True when a suffix-market code may be resolved from its bare base.

    JP/KR intentionally allow stock-index-backed bare-code lookup to support the
    existing MVP behavior. TW remains strict suffix-only for now because its
    follow-up index work is not part of this issue.
    """

    return get_suffix_market(canonical_code) in {"jp", "kr"}


def market_suffixes(market: str) -> tuple[str, ...]:
    spec = _MARKET_TO_SPEC.get((market or "").strip().lower())
    return spec.suffixes if spec else ()
