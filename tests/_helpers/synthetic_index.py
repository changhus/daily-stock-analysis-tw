# -*- coding: utf-8 -*-
"""Shared synthetic IndexRegistry and offshore stock-index test fixtures (RT-19/RT-20).

TW edition's bundled ``apps/dsa-web/public/stocks.index.json`` intentionally
contains TW stock/ETF entries only (no CN index or JP/KR entries). Contract
tests exercising CN index-elevation or offshore bare-code disambiguation import
these canonical fixtures instead of duplicating them across test files.
"""

from __future__ import annotations

from contextlib import ExitStack, contextmanager
from typing import Dict, Iterator, List, Tuple
from unittest.mock import patch

from src.services.stock_list_parser import IndexEntry, IndexRegistry


def synthetic_index_registry() -> IndexRegistry:
    """Return a canonical synthetic CN/CSI IndexRegistry with Traditional display names."""
    return IndexRegistry([
        IndexEntry(
            bare_code="000001", exchange="SH", canonical_id="sh000001",
            display_name="上證指數", aliases=("000001.SH",),
        ),
        IndexEntry(
            bare_code="000016", exchange="SH", canonical_id="sh000016",
            display_name="上證50", aliases=("000016.SH",),
        ),
        IndexEntry(
            bare_code="000300", exchange="SH", canonical_id="sh000300",
            display_name="滬深300", aliases=("000300.SH", "sz399300", "000300.CSI"),
        ),
        IndexEntry(
            bare_code="000688", exchange="SH", canonical_id="sh000688",
            display_name="科創50", aliases=("000688.SH",),
        ),
        IndexEntry(
            bare_code="399001", exchange="SZ", canonical_id="sz399001",
            display_name="深證成指", aliases=("399001.SZ",),
        ),
        IndexEntry(
            bare_code="930955", exchange="CSI", canonical_id="csi930955",
            display_name="紅利低波100", aliases=("930955.CSI",),
        ),
    ])


def synthetic_active_index_rows() -> List[list]:
    """Return exact 10-element wire-format rows matching ``_load_active_index_rows``."""
    return [
        ["sh000001", "sh000001", "上證指數", "", "", ["000001.SH"], "CN", "index", True, 0],
        ["sh000016", "sh000016", "上證50", "", "", ["000016.SH"], "CN", "index", True, 0],
        ["sh000300", "sh000300", "滬深300", "", "", ["000300.SH", "sz399300", "000300.CSI"], "CN", "index", True, 0],
        ["sh000688", "sh000688", "科創50", "", "", ["000688.SH"], "CN", "index", True, 0],
        ["sz399001", "sz399001", "深證成指", "", "", ["399001.SZ"], "CN", "index", True, 0],
        ["csi930955", "930955.CSI", "紅利低波100", "", "", ["930955.CSI"], "CN", "index", True, 0],
    ]


def synthetic_offshore_code_candidates() -> Dict[str, Tuple[str, ...]]:
    """Return synthetic JP/KR/CN bare-code candidates for offshore disambiguation tests."""
    return {
        "005930": ("005930.KS",),
        "005930.KS": ("005930.KS",),
        "000660": ("000660.KS", "000660.SZ"),
        "000660.KS": ("000660.KS",),
        "000660.SZ": ("000660.SZ",),
        "7203": ("7203.T",),
        "7203.T": ("7203.T",),
        "8035": ("08035.HK", "8035.T"),
        "8035.T": ("8035.T",),
        "08035.HK": ("08035.HK",),
    }


@contextmanager
def patch_synthetic_index_registry() -> Iterator[IndexRegistry]:
    """Patch both ``default_index_registry`` and ``_load_active_index_rows``."""
    registry = synthetic_index_registry()
    rows = synthetic_active_index_rows()
    with ExitStack() as stack:
        stack.enter_context(
            patch(
                "src.services.stock_list_parser.default_index_registry",
                return_value=registry,
            )
        )
        try:
            import src.data.stock_index_loader as stock_index_loader
        except ModuleNotFoundError:
            stock_index_loader = None
        if stock_index_loader is not None:
            stack.enter_context(
                patch.object(
                    stock_index_loader,
                    "_load_active_index_rows",
                    return_value=rows,
                )
            )
        yield registry
