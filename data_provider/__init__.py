# -*- coding: utf-8 -*-
"""
===================================
数据源策略层 - 包初始化
===================================

本包实现策略模式管理多个数据源，实现：
1. 统一的数据获取接口
2. 自动故障切换
3. 防封禁流控策略

数据源优先级（动态调整）：
【配置了 TUSHARE_TOKEN 时】
1. TushareFetcher (Priority 0) - 🔥 最高优先级（动态提升）
2. EfinanceFetcher (Priority 0) - 同优先级
3. AkshareFetcher (Priority 1) - 来自 akshare 库
4. PytdxFetcher (Priority 2) - 来自 pytdx 库（通达信）
5. BaostockFetcher (Priority 3) - 来自 baostock 库
6. YfinanceFetcher (Priority 4) - 来自 yfinance 库
7. TencentFetcher (Priority 5) - 腾讯直连日 K 最终兜底

【未配置 TUSHARE_TOKEN 时】
1. EfinanceFetcher (Priority 0) - 最高优先级，来自 efinance 库
2. AkshareFetcher (Priority 1) - 来自 akshare 库
3. PytdxFetcher (Priority 2) - 来自 pytdx 库（通达信）
4. TushareFetcher (Priority 2) - 来自 tushare 库（不可用）
5. BaostockFetcher (Priority 3) - 来自 baostock 库
6. YfinanceFetcher (Priority 4) - 来自 yfinance 库
7. TencentFetcher (Priority 5) - 腾讯直连日 K 最终兜底
8. LongbridgeFetcher (Priority 5) - 长桥 OpenAPI（美股/港股兜底，与 Tencent 市场不重叠）

提示：优先级数字越小越优先，同优先级按初始化顺序排列
"""

import importlib
from typing import Any

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    'BaseFetcher': ('.base', 'BaseFetcher'),
    'DataFetcherManager': ('.base', 'DataFetcherManager'),
    'EfinanceFetcher': ('.efinance_fetcher', 'EfinanceFetcher'),
    'TencentFetcher': ('.tencent_fetcher', 'TencentFetcher'),
    'AkshareFetcher': ('.akshare_fetcher', 'AkshareFetcher'),
    'is_hk_stock_code': ('.akshare_fetcher', 'is_hk_stock_code'),
    'TushareFetcher': ('.tushare_fetcher', 'TushareFetcher'),
    'PytdxFetcher': ('.pytdx_fetcher', 'PytdxFetcher'),
    'BaostockFetcher': ('.baostock_fetcher', 'BaostockFetcher'),
    'YfinanceFetcher': ('.yfinance_fetcher', 'YfinanceFetcher'),
    'LongbridgeFetcher': ('.longbridge_fetcher', 'LongbridgeFetcher'),
    'FinnhubFetcher': ('.finnhub_fetcher', 'FinnhubFetcher'),
    'AlphaVantageFetcher': ('.alphavantage_fetcher', 'AlphaVantageFetcher'),
    'is_us_index_code': ('.us_index_mapping', 'is_us_index_code'),
    'is_us_stock_code': ('.us_index_mapping', 'is_us_stock_code'),
    'get_us_index_yf_symbol': ('.us_index_mapping', 'get_us_index_yf_symbol'),
    'US_INDEX_MAPPING': ('.us_index_mapping', 'US_INDEX_MAPPING'),
}

_MINI_RACER_INITIALIZED = False


def __getattr__(name: str) -> Any:
    """Lazy-load legacy A-share/US fetchers on demand (PEP 562).

    Prevents lightweight stdlib Taiwan fetchers (e.g. ``twse_margin_fetcher``,
    ``taifex_pcr_fetcher``) from pulling in heavy optional dependencies
    (tenacity, efinance, akshare, baostock, tushare) on package import.
    """
    global _MINI_RACER_INITIALIZED
    target = _LAZY_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    if not _MINI_RACER_INITIALIZED:
        try:
            from src.utils.mini_racer_guard import ensure_mini_racer_thread_safety
            ensure_mini_racer_thread_safety()
        except Exception:
            pass
        _MINI_RACER_INITIALIZED = True
    mod_name, attr_name = target
    mod = importlib.import_module(mod_name, __name__)
    val = getattr(mod, attr_name)
    globals()[name] = val
    return val


__all__ = list(_LAZY_EXPORTS.keys())
