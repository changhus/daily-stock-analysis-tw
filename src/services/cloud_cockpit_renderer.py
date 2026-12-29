# -*- coding: utf-8 -*-
"""Static GitHub Pages HTML renderer for the Taiwan DSA Cloud Cockpit & Dual-Engine Top 35.

Pure-stdlib deterministic renderer (zero network or database side effects):
- Renders Watchlist Cockpit + Dual-Engine Consensus Top 35/100 + Divergence & Disposal Veto Radar
- Auto-adaptive display density for 1366 / 1080P / 4K with manual override persisted in localStorage
- Strictly unified Taiwan Red-Up / Green-Down color conventions, institutional streak badges,
  and 5-criteria Orange Breakthrough highlights
- Browser-side live CNYES CORS quote sync during Taipei trading hours (with manual refresh button)
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import html
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)
from .stock_focus_view import STOCK_FOCUS_CSS, render_dsa_stock_focus_tail

_TAIPEI_TZ = timezone(timedelta(hours=8))


def _js_safe_json(obj: Any) -> str:
    """Serialize Python object to JSON safe for embedding inside an HTML <script> tag."""
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return raw.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else ""), quote=True)


def build_cloud_cockpit_bundle(
    *,
    comparison: Dict[str, Any],
    watchlist: Dict[str, Any],
    run_meta: Optional[Dict[str, Any]] = None,
    low_zone: Optional[Dict[str, Any]] = None,
    buy_list: Optional[List[Dict[str, Any]]] = None,
    sell_list: Optional[List[Dict[str, Any]]] = None,
    ma_xinfa: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Assemble the canonical JSON payload embedded into the static Cloud Cockpit HTML."""
    """Assemble the canonical JSON payload embedded into the static Cloud Cockpit HTML."""
    meta = dict(run_meta or {})
    now_iso = datetime.now(_TAIPEI_TZ).isoformat(timespec="seconds")
    trade_date = str(
        meta.get("trade_date")
        or (comparison.get("active_snapshot") or {}).get("trade_date")
        or now_iso[:10]
    )[:10]

    cmp_summary = dict(comparison.get("summary") or {})
    wl_summary = dict(watchlist.get("summary") or {})
    top35 = list(comparison.get("top35") or [])
    top100 = list(comparison.get("top100") or top35)
    all_items = list(comparison.get("all_items") or [])
    wl_items = list(watchlist.get("items") or [])

    # Sort Watchlist items by Top Buy Recommendation (buy -> hold -> sell -> pending, then score desc)
    action_rank = {"buy": 3, "hold": 2, "sell": 1}
    wl_items_sorted = sorted(
        wl_items,
        key=lambda x: (
            action_rank.get(str(x.get("action") or "").lower(), 0),
            x.get("sentiment_score") if x.get("sentiment_score") is not None else -1,
            x.get("change_pct") if x.get("change_pct") is not None else -999.0,
        ),
        reverse=True,
    )

    # Combined pool (all_items + watchlist_items, deduped by stock code):
    # the single pool number every KPI card, bucket list and buy/sell
    # subtitle must agree on. pool_no_data counts items with no DayTrader
    # verdict that are not disposal — the 缺資料 KPI cell.
    _pool: Dict[str, Dict[str, Any]] = {}
    for _it in all_items + wl_items:
        _code = str(_it.get("stock_code") or "").upper()
        if _code and _code not in _pool:
            _pool[_code] = _it
    _pool_items = list(_pool.values())
    _pool_pass = sum(1 for _it in _pool_items if _it.get("dt_risk_verdict") == "PASS" and not _it.get("is_disposal"))
    _pool_warn = sum(1 for _it in _pool_items if _it.get("dt_risk_verdict") == "WARN" and not _it.get("is_disposal"))
    _pool_block = sum(1 for _it in _pool_items if _it.get("dt_risk_verdict") == "BLOCK" or _it.get("is_disposal"))
    _pool_no_data = sum(1 for _it in _pool_items if not _it.get("dt_risk_verdict") and not _it.get("is_disposal"))
    _pool_triggered = sum(1 for _it in _pool_items if _it.get("dt_entry_status") == "triggered")
    _pool_covered = sum(1 for _it in _pool_items if _it.get("dt_final_score") is not None)
    cmp_summary = dict(cmp_summary)
    if _pool_items:
        cmp_summary.update({
            "dt_pool_total": len(_pool_items),
            "dt_no_data_count": _pool_no_data,
            "dt_covered_count": _pool_covered,
            "dt_pass_count": _pool_pass,
            "dt_warn_count": _pool_warn,
            "dt_block_count": _pool_block,
            "dt_triggered_count": _pool_triggered,
        })

    return {
        "schema_version": "dsa_cloud_cockpit.v1",
        "generated_at": str(meta.get("generated_at") or now_iso),
        "trade_date": trade_date,
        "run_label": str(meta.get("run_label") or "雲端排程更新"),
        "ai_mode_label": str(meta.get("ai_mode_label") or "Groq 主力 + Gemini 備援"),
        "ai_engine_detail": str(meta.get("ai_engine_detail") or ""),
        "radar_source_url": str(meta.get("radar_source_url") or "https://changhus.github.io/tw-stock-radar/"),
        "radar_trade_date": str(
            meta.get("radar_trade_date")
            or (comparison.get("active_snapshot") or {}).get("trade_date")
            or trade_date
        )[:10],
        "radar_stale": bool(meta.get("radar_stale", False)),
        "radar_stale_reason": str(meta.get("radar_stale_reason") or ""),
        "radar_sync_failed": bool(meta.get("radar_sync_failed", False)),
        "anti_trap_status": str(meta.get("anti_trap_status") or comparison.get("anti_trap_status") or "ok"),
        "anti_trap_source_status": dict(meta.get("anti_trap_source_status") or comparison.get("anti_trap_source_status") or {}),
        "pages_url": str(meta.get("pages_url") or ""),
        "analyzed_count": int(meta.get("analyzed_count") or 0),
        "pool_total": len(_pool_items),
        "pool_no_data": sum(
            1 for _it in _pool_items if not _it.get("dt_risk_verdict") and not _it.get("is_disposal")
        ),
        "available_industries": list(comparison.get("available_industries") or []),
        "industry_top_picks": comparison.get("industry_top_picks") or {},
        "active_snapshot": comparison.get("active_snapshot"),
        "comparison_summary": cmp_summary,
        "watchlist_summary": wl_summary,
        "watchlist_groups": list(watchlist.get("watchlist_groups") or []),
        "top35": top35,
        "top100": top100,
        "all_items": all_items,
        "watchlist_items": wl_items_sorted,
        # Low zone (TAIFEX PCR + VIX) and one-click buy/sell lists.
        # low_zone is {} when the evaluation could not run; the page
        # renders "資料不足" instead of failing.
        "low_zone": dict(low_zone) if isinstance(low_zone, dict) else {},
        "buy_list": list(buy_list or []),
        "sell_list": list(sell_list or []),
        # Ma Xinfa (馬克羊心法): MaTuiTui monitor card + TWSE margin gate
        # + BoBoCao eligible count. ma_xinfa is {} when the evaluation
        # could not run; the page renders "資料不足" instead of failing.
        # Per-stock BoBoCao flags ride on the items (it.bo_bo_cao).
        "ma_xinfa": dict(ma_xinfa) if isinstance(ma_xinfa, dict) else {},
    }


def render_cloud_cockpit_html(
    *,
    comparison: Dict[str, Any],
    watchlist: Dict[str, Any],
    run_meta: Optional[Dict[str, Any]] = None,
    low_zone: Optional[Dict[str, Any]] = None,
    buy_list: Optional[List[Dict[str, Any]]] = None,
    sell_list: Optional[List[Dict[str, Any]]] = None,
    ma_xinfa: Optional[Dict[str, Any]] = None,
) -> str:
    """Render a self-contained static HTML dashboard for GitHub Pages."""
    bundle = build_cloud_cockpit_bundle(
        comparison=comparison,
        watchlist=watchlist,
        run_meta=run_meta,
        low_zone=low_zone,
        buy_list=buy_list,
        sell_list=sell_list,
        ma_xinfa=ma_xinfa,
    )
    payload_json = _js_safe_json(bundle)
    title_date = _esc(bundle["trade_date"])
    run_label = _esc(bundle["run_label"])
    ai_mode = _esc(bundle["ai_mode_label"])
    radar_url = _esc(bundle["radar_source_url"])
    generated_at = _esc(bundle["generated_at"].replace("T", " ")[:19])

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-Hant" data-display-mode="1080p" data-display-pref="auto">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>台股 DSA 雲端戰情室 × 雙引擎超精選 Top 35 ({title_date})</title>
<style>
  /* Light is the :root default (what a light OS/browser sees with no
     saved theme). Dark comes from an explicit data-theme="dark" choice,
     or — when no theme is saved — from the prefers-color-scheme media
     query below, which follows the OS/browser setting. */
  :root {{
    --bg: #f1f5f9;
    --bg-grad: radial-gradient(circle at 12% 0%, rgba(14, 165, 233, 0.08), transparent 36%),
               radial-gradient(circle at 88% 0%, rgba(249, 115, 22, 0.07), transparent 32%),
               #f1f5f9;
    --surface: rgba(255, 255, 255, 0.94);
    --surface-solid: #ffffff;
    --surface-2: #f8fafc;
    --border: rgba(15, 23, 42, 0.11);
    --border-strong: rgba(15, 23, 42, 0.22);
    --text: #0f172a;
    --text-2: #334155;
    --muted: #64748b;
    --accent: #0284c7;
    --accent-soft: rgba(2, 132, 199, 0.11);
    --tw-up: #ef4444;
    --tw-up-soft: rgba(239, 68, 68, 0.15);
    --tw-up-text: #dc2626;
    --tw-down: #22c55e;
    --tw-down-soft: rgba(34, 197, 94, 0.14);
    --tw-down-text: #16a34a;
    --orange: #f97316;
    --orange-soft: rgba(249, 115, 22, 0.16);
    --orange-glow: 0 0 0 1.5px rgba(249, 115, 22, 0.72), 0 8px 22px rgba(249, 115, 22, 0.16);
    --amber: #f59e0b;
    --purple: #a78bfa;
    --shadow: 0 8px 24px rgba(15, 23, 42, 0.08);

    /* Display mode adaptive tokens (1080p default) */
    --page-max-w: 1720px;
    --base-font: 17px;
    --page-px: 20px;
    --card-gap: 14px;
    --card-pad: 14px;
    --grid-cols: 4;
    --kpi-cols: 6;
    --radius: 14px;
    /* Unified 5-tier quant type scale (shared with tw-stock-radar) */
    --fs-name: 16px; --fs-kpi: 15px; --fs-num: 14px; --fs-th: 13.5px; --fs-badge: 12.5px;
  }}

  html[data-theme="dark"] {{
    --bg: #0b1120;
    --bg-grad: radial-gradient(circle at 12% 0%, rgba(56, 189, 248, 0.11), transparent 36%),
               radial-gradient(circle at 88% 0%, rgba(249, 115, 22, 0.09), transparent 32%),
               #0b1120;
    --surface: rgba(15, 23, 42, 0.88);
    --surface-solid: #111b30;
    --surface-2: #17233b;
    --border: rgba(148, 163, 184, 0.18);
    --border-strong: rgba(148, 163, 184, 0.34);
    --text: #f1f5f9;
    --text-2: #cbd5e1;
    --muted: #94a3b8;
    --accent: #38bdf8;
    --accent-soft: rgba(56, 189, 248, 0.14);
    --tw-up-text: #f87171;
    --tw-down-text: #4ade80;
    --shadow: 0 10px 30px rgba(2, 6, 23, 0.38);
    --orange-glow: 0 0 0 1px rgba(249, 115, 22, 0.55), 0 8px 26px rgba(249, 115, 22, 0.22);
  }}

  html[data-theme="light"] {{
    --bg: #f1f5f9;
    --bg-grad: radial-gradient(circle at 12% 0%, rgba(14, 165, 233, 0.08), transparent 36%),
               radial-gradient(circle at 88% 0%, rgba(249, 115, 22, 0.07), transparent 32%),
               #f1f5f9;
    --surface: rgba(255, 255, 255, 0.94);
    --surface-solid: #ffffff;
    --surface-2: #f8fafc;
    --border: rgba(15, 23, 42, 0.11);
    --border-strong: rgba(15, 23, 42, 0.22);
    --text: #0f172a;
    --text-2: #334155;
    --muted: #64748b;
    --accent: #0284c7;
    --accent-soft: rgba(2, 132, 199, 0.11);
    --tw-up-text: #dc2626;
    --tw-down-text: #16a34a;
    --shadow: 0 8px 24px rgba(15, 23, 42, 0.08);
    --orange-glow: 0 0 0 1.5px rgba(249, 115, 22, 0.72), 0 8px 22px rgba(249, 115, 22, 0.16);
  }}

  /* 1366 Laptop Mode: compact density, 3 cards max, zero horizontal clipping */
  html[data-display-mode="1366"] {{
    --page-max-w: 1324px;
    --base-font: 16px;
    --page-px: 12px;
    --card-gap: 10px;
    --card-pad: 11px;
    --grid-cols: 3;
    --kpi-cols: 6;
    --radius: 12px;
  }}

  /* 1080P Desktop Mode: balanced 4-column desktop cockpit */
  html[data-display-mode="1080p"] {{
    --page-max-w: 1760px;
    --base-font: 17px;
    --page-px: 20px;
    --card-gap: 14px;
    --card-pad: 14px;
    --grid-cols: 4;
    --kpi-cols: 6;
    --radius: 14px;
    /* Unified 5-tier quant type scale (shared with tw-stock-radar) */
    --fs-name: 16px; --fs-kpi: 15px; --fs-num: 14px; --fs-th: 13.5px; --fs-badge: 12.5px;
  }}

  /* 4K Ultra-Wide / High-Res Mode: expansive 5-column command wall with scaled typography */
  html[data-display-mode="4k"] {{
    --page-max-w: 2520px;
    --base-font: 19px;
    --page-px: 30px;
    --card-gap: 18px;
    --card-pad: 18px;
    --grid-cols: 5;
    --kpi-cols: 6;
    --radius: 16px;
  }}

  * {{ box-sizing: border-box; }}
  html {{ font-size: var(--base-font); scroll-behavior: smooth; }}
  body {{
    margin: 0;
    background: var(--bg-grad);
    background-attachment: fixed;
    color: var(--text);
    font-family: "Inter", "Microsoft JhengHei", "PingFang TC", "Segoe UI", system-ui, sans-serif;
    line-height: 1.48;
    min-height: 100vh;
    overflow-x: hidden;
  }}
  .mono {{ font-family: "JetBrains Mono", "Cascadia Code", Consolas, monospace; font-variant-numeric: tabular-nums; }}
  a {{ color: var(--accent); text-decoration: none; }}
  a:hover {{ text-decoration: underline; }}

  /* Sticky Top Command Bar (zero overlap with content) */
  .topbar {{
    position: sticky;
    top: 0;
    z-index: 50;
    backdrop-filter: blur(14px);
    background: color-mix(in srgb, var(--bg) 82%, transparent);
    border-bottom: 1px solid var(--border);
  }}
  .topbar-inner {{
    max-width: var(--page-max-w);
    margin: 0 auto;
    padding: 10px var(--page-px);
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
  }}
  .brand {{
    display: flex;
    align-items: center;
    gap: 10px;
    min-width: 0;
  }}
  .brand-badge {{
    width: 34px;
    height: 34px;
    border-radius: 10px;
    background: linear-gradient(135deg, #0ea5e9, #f97316);
    display: grid;
    place-items: center;
    font-weight: 800;
    color: #fff;
    font-size: 0.92rem;
    flex-shrink: 0;
    box-shadow: 0 4px 14px rgba(14, 165, 233, 0.35);
  }}
  .brand-title {{ font-size: 1.08rem; font-weight: 800; letter-spacing: 0.01em; margin: 0; }}
  .brand-sub {{ font-size: 0.78rem; color: var(--muted); display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
  .pill-meta {{
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 2px 8px;
    border-radius: 999px;
    background: var(--surface-2);
    border: 1px solid var(--border);
    font-size: 0.75rem;
    color: var(--text-2);
    white-space: nowrap;
  }}

  .topbar-controls {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
  }}
  .segmented {{
    display: inline-flex;
    align-items: center;
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 2px;
    gap: 2px;
  }}
  .seg-btn {{
    border: 0;
    background: transparent;
    color: var(--muted);
    font-size: 0.76rem;
    font-weight: 600;
    padding: 5px 9px;
    border-radius: 7px;
    cursor: pointer;
    transition: all 0.15s ease;
    white-space: nowrap;
  }}
  .seg-btn:hover {{ color: var(--text); }}
  .seg-btn.active {{
    background: var(--accent);
    color: #04131f;
    box-shadow: 0 2px 8px rgba(56, 189, 248, 0.35);
  }}
  .btn {{
    display: inline-flex;
    align-items: center;
    gap: 5px;
    border: 1px solid var(--border-strong);
    background: var(--surface-2);
    color: var(--text);
    padding: 6px 11px;
    border-radius: 9px;
    font-size: 0.78rem;
    font-weight: 600;
    cursor: pointer;
    transition: all 0.15s ease;
    white-space: nowrap;
  }}
  .btn:hover {{ border-color: var(--accent); color: var(--accent); }}
  .btn:disabled {{ opacity: 0.6; cursor: wait; }}
  .btn-live-dot {{
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: #22c55e;
    box-shadow: 0 0 8px #22c55e;
  }}

  /* Main container */
  .container {{
    max-width: var(--page-max-w);
    margin: 0 auto;
    padding: 16px var(--page-px) 44px;
  }}

  /* Primary Navigation Tabs */
  .tabs-bar {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    margin-bottom: 14px;
  }}
  .tab-list {{
    display: inline-flex;
    flex-wrap: wrap;
    gap: 6px;
    background: var(--surface);
    border: 1px solid var(--border);
    padding: 4px;
    border-radius: 12px;
  }}
  .tab-btn {{
    border: 0;
    background: transparent;
    color: var(--text-2);
    font-size: 0.88rem;
    font-weight: 700;
    padding: 7px 14px;
    border-radius: 9px;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    gap: 6px;
    transition: all 0.15s ease;
  }}
  .tab-btn:hover {{ background: var(--surface-2); color: var(--text); }}
  .tab-btn.active {{
    background: linear-gradient(135deg, rgba(56, 189, 248, 0.22), rgba(14, 165, 233, 0.12));
    color: var(--accent);
    box-shadow: inset 0 0 0 1px rgba(56, 189, 248, 0.42);
  }}
  .tab-badge {{
    font-size: 0.72rem;
    padding: 1px 6px;
    border-radius: 999px;
    background: var(--surface-2);
    color: var(--text-2);
  }}

  /* KPI Strip: compact 5x2 balanced grid (10 KPI cards, zero orphan row) */
  .kpi-grid {{
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    gap: 8px;
    margin-bottom: 8px;
  }}
  @media (max-width: 1120px) {{ .kpi-grid {{ grid-template-columns: repeat(5, minmax(0, 1fr)); }} }}
  @media (max-width: 780px) {{ .kpi-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)) !important; }} }}
  .kpi-card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 8px 10px;
    box-shadow: var(--shadow);
    min-width: 0;
  }}
  .kpi-card .kpi-label {{ font-size: 0.74rem; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .kpi-card .kpi-val {{ font-size: 1.25rem; font-weight: 800; line-height: 1.2; margin: 2px 0; }}
  .kpi-card .kpi-sub {{ font-size: 0.72rem; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .kpi-card.orange {{ border-color: rgba(249, 115, 22, 0.55); background: linear-gradient(160deg, var(--orange-soft), var(--surface)); }}
  .kpi-card.kpi-clickable {{ cursor: pointer; }}
  .kpi-card.kpi-clickable:hover {{ border-color: var(--accent); }}
  .pool-footnote {{
    font-size: 0.78rem;
    color: var(--muted);
    margin: -6px 2px 14px;
  }}
  .pool-footnote:empty {{ display: none; }}
  .industry-tag-row {{ width: 100%; display: flex; flex-direction: column; gap: 6px; }}
  .industry-tag-copy {{ font-size: var(--fs-th); color: var(--muted); line-height: 1.4; }}
  .industry-tag-row .chip-group {{ display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }}
  .industry-tag-row .chip {{ font-size: var(--fs-badge); padding: 4px 10px; white-space: nowrap; flex-shrink: 0; }}

  /* Ma Xinfa (馬克羊心法) compact 1-line bar -> click opens floating modal */
  #ma-xinfa-strip {{ margin-bottom: 8px; }}
  .ma-xinfa-bar {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 7px 12px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
    cursor: pointer;
    transition: border-color 0.15s, background 0.15s;
    font-size: 0.8rem;
  }}
  .ma-xinfa-bar:hover {{ border-color: var(--accent); background: var(--surface-2); }}
  .ma-xinfa-card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 11px 13px;
    box-shadow: var(--shadow);
  }}
  .ma-xinfa-head {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }}
  .ma-xinfa-title {{ font-size: 0.86rem; font-weight: 700; }}
  .ma-xinfa-body {{ font-size: 0.78rem; color: var(--text-2); line-height: 1.6; margin-top: 6px; }}
  .ma-xinfa-body .ma-line {{ margin-top: 2px; }}
  .ma-xinfa-risk {{ font-size: 0.74rem; color: var(--muted); line-height: 1.6; margin-top: 6px; border-top: 1px dashed var(--border); padding-top: 6px; }}
  .kpi-label {{ font-size: 0.75rem; color: var(--muted); font-weight: 600; }}
  .kpi-val {{ font-size: 1.42rem; font-weight: 800; margin-top: 3px; line-height: 1.15; }}
  .kpi-sub {{ font-size: 0.72rem; color: var(--muted); margin-top: 3px; }}

  /* One-click buy / sell lists */
  .action-lists {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: var(--card-gap);
    margin-bottom: 14px;
  }}
  .action-grid {{ display: flex; flex-direction: column; gap: 6px; }}
  .action-chip {{
    display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 10px;
    border: 1px solid var(--border); border-radius: 8px; padding: 7px 9px;
    font-size: 0.82rem; background: var(--surface-2);
  }}
  .action-sub {{ color: var(--muted); font-size: 0.76rem; }}
  /* One-line one-click buy/sell entry: counts only; opens the split-pane workbench. */
  .action-bar {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 14px; }}

  /* Filter Toolbar */
  .toolbar {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 10px 12px;
    margin-bottom: 14px;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
  }}
  .chip-group {{ display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }}
  .chip {{
    border: 1px solid var(--border);
    background: var(--surface-2);
    color: var(--text-2);
    padding: 5px 10px;
    border-radius: 999px;
    font-size: 0.77rem;
    font-weight: 600;
    cursor: pointer;
    transition: all 0.14s ease;
    white-space: nowrap;
  }}
  .chip:hover {{ border-color: var(--accent); color: var(--text); }}
  .chip.active {{ background: var(--accent-soft); border-color: var(--accent); color: var(--accent); }}
  .chip.orange-chip.active {{ background: var(--orange-soft); border-color: var(--orange); color: #fb923c; }}

  .toolbar-right {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
  .input, .select {{
    background: var(--surface-2);
    border: 1px solid var(--border);
    color: var(--text);
    border-radius: 9px;
    padding: 6px 10px;
    font-size: 0.8rem;
    outline: none;
  }}
  .input:focus, .select:focus {{ border-color: var(--accent); }}

  /* Card Grid */
  .card-grid {{
    display: grid;
    grid-template-columns: repeat(var(--grid-cols), minmax(0, 1fr));
    gap: var(--card-gap);
  }}
  .stock-card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: var(--card-pad);
    box-shadow: var(--shadow);
    display: flex;
    flex-direction: column;
    gap: 9px;
    transition: transform 0.14s ease, border-color 0.14s ease;
    min-width: 0;
  }}
  .stock-card:hover {{ transform: translateY(-2px); border-color: var(--border-strong); }}
  .stock-card.orange-card {{
    border: 2px solid var(--orange);
    box-shadow: var(--orange-glow);
    background: linear-gradient(175deg, rgba(249, 115, 22, 0.11), var(--surface) 44%);
  }}
  .stock-card.disposal-card {{
    border: 1.5px solid rgba(239, 68, 68, 0.55);
    opacity: 0.92;
  }}

  .card-head {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; }}
  .card-title-row {{ display: flex; align-items: baseline; gap: 6px; flex-wrap: wrap; min-width: 0; }}
  .rank-pill {{
    font-size: 0.72rem;
    font-weight: 800;
    padding: 2px 6px;
    border-radius: 6px;
    background: var(--accent-soft);
    color: var(--accent);
  }}
  .stock-name {{ font-size: 1.02rem; font-weight: 800; color: var(--text); }}
  .stock-code {{ font-size: 0.8rem; color: var(--muted); font-weight: 600; }}
  .price-box {{ text-align: right; flex-shrink: 0; }}
  .price-val {{ font-size: 1.15rem; font-weight: 800; line-height: 1.1; }}
  .chg-val {{ font-size: 0.79rem; font-weight: 700; margin-top: 2px; }}

  .tw-up {{ color: var(--tw-up-text); }}
  .tw-down {{ color: var(--tw-down-text); }}
  .tw-flat {{ color: var(--muted); }}

  .badges-row {{ display: flex; flex-wrap: wrap; gap: 4px; align-items: center; }}
  .name-badges {{ display: flex; flex-wrap: wrap; gap: 3px; margin-top: 4px; align-items: center; }}
  .badge {{
    display: inline-flex;
    align-items: center;
    gap: 3px;
    font-size: 0.72rem;
    font-weight: 700;
    line-height: 1.2;
    padding: 2px 6px;
    border-radius: 999px;
    border: 1px solid transparent;
    white-space: nowrap;
  }}
  .sdl-dots {{ display: inline-flex; align-items: center; gap: 2px; margin-right: 2px; }}
  .sdl-dot {{ width: 5px; height: 5px; border-radius: 50%; display: inline-block; flex-shrink: 0; }}
  .b-muted {{ background: var(--surface-2); color: var(--text-2); border-color: var(--border); }}
  /* Badge base rules are the LIGHT values; dark values live under
     html[data-theme="dark"] below and in the prefers-color-scheme media
     query (same values, same order as the light overrides). */
  .b-orange {{ background: rgba(234, 88, 12, 0.12); color: #c2410c; border-color: rgba(234, 88, 12, 0.40); }}
  .b-accent {{ background: rgba(2, 132, 199, 0.11); color: #0369a1; border-color: rgba(2, 132, 199, 0.34); }}
  .b-amber {{ background: rgba(217, 119, 6, 0.12); color: #b45309; border-color: rgba(217, 119, 6, 0.36); }}
  .b-purple {{ background: rgba(124, 58, 237, 0.11); color: #6d28d9; border-color: rgba(124, 58, 237, 0.34); }}
  .b-pass {{ background: rgba(16, 185, 129, 0.14); color: #047857; border-color: rgba(16, 185, 129, 0.45); }}
  .b-block {{ background: rgba(225, 29, 72, 0.11); color: #be123c; border-color: rgba(225, 29, 72, 0.38); }}
  .b-trap-block {{ background: #991b1b; color: #ffffff; border-color: #ef4444; font-weight: 800; }}
  .b-trap-warn {{ background: rgba(217, 119, 6, 0.18); color: #b45309; border-color: rgba(217, 119, 6, 0.55); font-weight: 700; }}
  .anti-trap-detail {{ margin-top: 8px; padding: 8px 10px; border-radius: 8px; border: 1px solid var(--border); background: var(--surface-2); font-size: 0.78rem; }}
  .anti-trap-detail.block {{ border-color: rgba(239, 68, 68, 0.55); border-left: 3.5px solid #dc2626; background: rgba(220, 38, 38, 0.08); }}
  .anti-trap-detail.warn {{ border-color: rgba(245, 158, 11, 0.55); border-left: 3.5px solid #d97706; background: rgba(245, 158, 11, 0.08); }}
  html[data-theme="dark"] .b-trap-warn {{ background: rgba(245, 158, 11, 0.22); color: #fde68a; border-color: rgba(245, 158, 11, 0.6); }}
  .b-up {{ background: rgba(220, 38, 38, 0.10); color: #b91c1c; border-color: rgba(220, 38, 38, 0.32); }}
  .b-down {{ background: rgba(22, 163, 74, 0.11); color: #15803d; border-color: rgba(22, 163, 74, 0.34); }}
  html[data-theme="dark"] .b-pass {{ background: rgba(16, 185, 129, 0.18); color: #34d399; border-color: rgba(16, 185, 129, 0.45); }}
  html[data-theme="dark"] .b-block {{ background: rgba(244, 63, 94, 0.16); color: #fda4af; border-color: rgba(244, 63, 94, 0.45); }}
  html[data-theme="dark"] .b-up {{ background: var(--tw-up-soft); color: var(--tw-up-text); border-color: rgba(239, 68, 68, 0.35); }}
  html[data-theme="dark"] .b-down {{ background: var(--tw-down-soft); color: var(--tw-down-text); border-color: rgba(34, 197, 94, 0.35); }}
  html[data-theme="dark"] .b-amber {{ background: rgba(245, 158, 11, 0.16); color: #fbbf24; border-color: rgba(245, 158, 11, 0.4); }}
  html[data-theme="dark"] .b-orange {{ background: var(--orange-soft); color: #fb923c; border-color: rgba(249, 115, 22, 0.55); }}
  html[data-theme="dark"] .b-purple {{ background: rgba(167, 139, 250, 0.16); color: #c4b5fd; border-color: rgba(167, 139, 250, 0.38); }}
  html[data-theme="dark"] .b-accent {{ background: var(--accent-soft); color: var(--accent); border-color: rgba(56, 189, 248, 0.35); }}
  html[data-theme="light"] .b-pass {{ background: rgba(16, 185, 129, 0.14); color: #047857; border-color: rgba(16, 185, 129, 0.45); }}
  html[data-theme="light"] .b-block {{ background: rgba(225, 29, 72, 0.11); color: #be123c; border-color: rgba(225, 29, 72, 0.38); }}
  html[data-theme="light"] .b-up {{ background: rgba(220, 38, 38, 0.10); color: #b91c1c; border-color: rgba(220, 38, 38, 0.32); }}
  html[data-theme="light"] .b-down {{ background: rgba(22, 163, 74, 0.11); color: #15803d; border-color: rgba(22, 163, 74, 0.34); }}
  html[data-theme="light"] .b-amber {{ background: rgba(217, 119, 6, 0.12); color: #b45309; border-color: rgba(217, 119, 6, 0.36); }}
  html[data-theme="light"] .b-orange {{ background: rgba(234, 88, 12, 0.12); color: #c2410c; border-color: rgba(234, 88, 12, 0.40); }}
  html[data-theme="light"] .b-purple {{ background: rgba(124, 58, 237, 0.11); color: #6d28d9; border-color: rgba(124, 58, 237, 0.34); }}
  html[data-theme="light"] .b-accent {{ background: rgba(2, 132, 199, 0.11); color: #0369a1; border-color: rgba(2, 132, 199, 0.34); }}
  .stock-card.pass-card {{ border-color: rgba(56, 189, 248, 0.48); }}
  .stock-card.block-card {{ opacity: 0.90; border-color: rgba(148, 163, 184, 0.25); }}

  /* Time Machine 10,000-Replay Block */
  .tm-box {{
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 8px 10px;
    display: flex;
    flex-direction: column;
    gap: 6px;
  }}
  .tm-head {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 6px;
    font-size: 0.72rem;
    font-weight: 700;
  }}
  .tm-prob-bar {{
    display: flex;
    height: 7px;
    border-radius: 999px;
    overflow: hidden;
    background: rgba(148, 163, 184, 0.2);
  }}
  .tm-seg-target {{ background: var(--tw-up); }}
  .tm-seg-neither {{ background: #64748b; }}
  .tm-seg-stop {{ background: var(--tw-down); }}
  .tm-grid {{
    display: grid;
    grid-template-columns: 1fr auto;
    gap: 8px;
    align-items: center;
  }}
  .tm-stats {{
    display: flex;
    flex-wrap: wrap;
    gap: 4px 10px;
    font-size: 0.72rem;
    color: var(--text-2);
  }}
  .tm-fan {{
    flex-shrink: 0;
    background: #ffffff;
    border: 1px solid var(--border);
    border-radius: 7px;
    padding: 2px;
  }}
  html[data-theme="dark"] .tm-fan {{ background: rgba(15, 23, 42, 0.35); }}
  html[data-theme="light"] .tm-fan {{ background: #ffffff; }}
  .tm-verdict {{
    font-size: 0.72rem;
    color: var(--muted);
    line-height: 1.38;
  }}
  .risk-alert {{
    background: rgba(244, 63, 94, 0.10);
    border: 1px solid rgba(244, 63, 94, 0.32);
    color: var(--text-2);
    border-radius: 8px;
    padding: 5px 8px;
    font-size: 0.72rem;
    line-height: 1.4;
  }}
  .risk-alert.warn {{
    background: rgba(245, 158, 11, 0.10);
    border-color: rgba(245, 158, 11, 0.35);
  }}
  .aux-box {{
    background: rgba(148, 163, 184, 0.06);
    border: 1px dashed var(--border);
    border-radius: 8px;
    padding: 6px 8px;
    font-size: 0.72rem;
    color: var(--muted);
    display: flex;
    flex-direction: column;
    gap: 3px;
  }}
  .aux-head {{
    display: flex;
    justify-content: space-between;
    gap: 6px;
    flex-wrap: wrap;
    font-weight: 700;
    color: var(--text-2);
  }}
  .budget-bar {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    width: 100%;
    padding: 6px 0 4px;
    border-top: 1px dashed var(--border);
    font-size: 0.76rem;
    color: var(--text-2);
  }}
  .budget-inp {{
    width: 112px;
    background: var(--surface-2);
    border: 1px solid var(--border);
    color: var(--text);
    border-radius: 8px;
    padding: 4px 8px;
    font-size: 0.78rem;
    font-weight: 700;
  }}
  .sniper-row-4 {{
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 5px;
    background: var(--surface-2);
    border-radius: 9px;
    padding: 6px 8px;
    font-size: 0.72rem;
  }}

  /* Score bar block */
  .scores-box {{
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 8px 10px;
    display: grid;
    grid-template-columns: 1fr auto;
    gap: 8px;
    align-items: center;
  }}
  .bar-row {{ display: flex; align-items: center; gap: 6px; font-size: 0.74rem; margin-bottom: 4px; }}
  .bar-row:last-child {{ margin-bottom: 0; }}
  .bar-lbl {{ width: 42px; color: var(--muted); flex-shrink: 0; }}
  .bar-track {{ flex: 1; height: 6px; border-radius: 999px; background: rgba(148, 163, 184, 0.18); overflow: hidden; }}
  .bar-fill-radar {{ height: 100%; background: linear-gradient(90deg, #0ea5e9, #38bdf8); border-radius: 999px; }}
  .bar-fill-dsa {{ height: 100%; background: linear-gradient(90deg, #f97316, #ef4444); border-radius: 999px; }}
  .bar-num {{ width: 32px; text-align: right; font-weight: 700; color: var(--text); }}
  .consensus-box {{
    text-align: center;
    padding-left: 10px;
    border-left: 1px solid var(--border);
    min-width: 58px;
  }}
  .consensus-num {{ font-size: 1.25rem; font-weight: 900; line-height: 1.05; }}
  .consensus-lbl {{ font-size: 0.85rem; color: var(--muted); margin-top: 2px; }}

  /* Compact Metric Grid */
  .metrics-grid {{
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 6px 10px;
    font-size: 0.76rem;
  }}
  .m-item {{ display: flex; justify-content: space-between; gap: 6px; border-bottom: 1px dashed var(--border); padding-bottom: 3px; }}
  .m-k {{ color: var(--muted); white-space: nowrap; }}
  .m-v {{ font-weight: 700; text-align: right; white-space: nowrap; }}

  /* Sniper Prices */
  .sniper-row {{
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 6px;
    background: var(--surface-2);
    border-radius: 9px;
    padding: 6px 8px;
    font-size: 0.73rem;
  }}
  .sniper-cell {{ text-align: center; }}
  .sniper-lbl {{ color: var(--muted); font-size: 0.85rem; }}
  .sniper-val {{ font-weight: 800; margin-top: 1px; }}

  .summary-text {{
    font-size: 0.77rem;
    color: var(--text-2);
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
    line-height: 1.45;
  }}

  .card-foot {{
    margin-top: auto;
    padding-top: 6px;
    border-top: 1px solid var(--border);
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 6px;
    font-size: 0.72rem;
  }}
  .ext-links {{ display: inline-flex; gap: 8px; align-items: center; }}
  .ext-links a {{ color: var(--muted); font-weight: 600; }}
  .ext-links a:hover {{ color: var(--accent); }}
  .mini-btn {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 2px;
    border: 1px solid var(--border);
    background: var(--surface-2);
    color: var(--text-2);
    border-radius: 6px;
    padding: 3px 7px;
    font-size: 0.73rem;
    font-weight: 600;
    line-height: 1.2;
    cursor: pointer;
    transition: all 0.14s ease;
    white-space: nowrap;
  }}
  .mini-btn:hover {{ border-color: var(--accent); color: var(--accent); }}
  .mini-btn.starred {{ background: rgba(167, 139, 250, 0.18); border-color: rgba(167, 139, 250, 0.5); color: #c4b5fd; }}
  .mini-btn.danger:hover {{ border-color: var(--tw-up); color: var(--tw-up-text); }}
  .wl-add-bar {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    width: 100%;
    padding-top: 8px;
    margin-top: 2px;
    border-top: 1px dashed var(--border);
  }}
  .toast-msg {{
    position: fixed;
    right: 18px;
    bottom: 18px;
    z-index: 90;
    background: var(--surface-solid);
    border: 1px solid var(--accent);
    color: var(--text);
    padding: 9px 14px;
    border-radius: 10px;
    font-size: 0.8rem;
    font-weight: 600;
    box-shadow: var(--shadow);
    opacity: 0;
    pointer-events: none;
    transform: translateY(8px);
    transition: all 0.18s ease;
  }}
  .toast-msg.show {{ opacity: 1; transform: translateY(0); }}

  /* Horizontal Quant Comparison Table + Timeframe Bar + Pin Lock + Detail Modal */
  .tf-bar {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    width: 100%;
    padding: 6px 0 4px;
    border-top: 1px dashed var(--border);
  }}
  .tf-group {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 4px;
  }}
  .tf-lbl {{
    font-size: 0.76rem;
    font-weight: 700;
    color: var(--muted);
    margin-right: 4px;
  }}
  .tf-btn {{
    border: 1px solid var(--border);
    background: var(--surface-2);
    color: var(--text-2);
    border-radius: 6px;
    padding: 3px 7px;
    font-size: 0.72rem;
    font-weight: 700;
    cursor: pointer;
    transition: all 0.14s ease;
    white-space: nowrap;
  }}
  .tf-sep {{
    width: 1px;
    height: 15px;
    background: var(--border-strong);
    margin: 0 3px;
    display: inline-block;
  }}
  .tf-btn:hover {{ border-color: var(--accent); color: var(--text); }}
  .tf-btn.active {{
    background: #2563eb;
    border-color: #3b82f6;
    color: #ffffff;
    box-shadow: 0 2px 8px rgba(37, 99, 235, 0.35);
  }}
  .pin-btn {{
    width: 20px;
    height: 20px;
    border-radius: 50%;
    border: 1.5px solid var(--border-strong);
    background: transparent;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    cursor: pointer;
    padding: 0;
    transition: all 0.15s ease;
    vertical-align: middle;
  }}
  .pin-btn:hover {{ border-color: var(--orange); transform: scale(1.08); }}
  .pin-btn.pinned {{
    border-color: var(--orange);
    background: rgba(249, 115, 22, 0.22);
    box-shadow: 0 0 0 2px rgba(249, 115, 22, 0.25);
  }}
  .pin-btn {{
    width: 14px;
    height: 14px;
    padding: 0;
    border-radius: 50%;
    border: 1.5px solid var(--border-strong);
    background: transparent;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    cursor: pointer;
    vertical-align: middle;
  }}
  .pin-btn .pin-dot {{
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: transparent;
    transition: background 0.15s ease;
  }}
  .pin-btn.pinned .pin-dot {{ background: var(--orange); }}
  tr.pinned-row {{
    background: rgba(249, 115, 22, 0.11);
    box-shadow: inset 3.5px 0 0 var(--orange);
  }}
  .row-clickable {{ cursor: pointer; }}
  tr.row-clickable {{ cursor: pointer; }}
  tr.row-clickable:hover td {{ background: rgba(56, 189, 248, 0.08); }}
  tr.pinned-row:hover td {{ background: rgba(249, 115, 22, 0.16); }}
  th.sortable {{
    cursor: pointer;
    user-select: none;
    transition: color 0.14s ease;
  }}
  th.sortable:hover {{ color: var(--accent); }}
  th.sortable.sorted {{ color: var(--accent); }}
  .sort-arrow {{ font-size: 0.86rem; opacity: 0.65; margin-left: 3px; }}
  th.sortable.sorted .sort-arrow {{ opacity: 1; }}
  .cell-stack {{ display: flex; flex-direction: column; gap: 2px; line-height: 1.25; }}
  .cell-sub {{ font-size: 0.94rem; color: var(--muted); }}
  .vol-mini {{
    display: inline-flex;
    align-items: center;
    gap: 5px;
    font-size: 0.94rem;
    color: var(--muted);
  }}
  .vol-bar-track {{
    width: 34px;
    height: 5px;
    border-radius: 999px;
    background: rgba(148, 163, 184, 0.2);
    overflow: hidden;
    display: inline-block;
  }}
  .vol-bar-fill {{
    height: 100%;
    background: linear-gradient(90deg, #10b981, #38bdf8);
    border-radius: 999px;
  }}
  .tm-mini-bar {{
    width: 64px;
    height: 6px;
    border-radius: 999px;
    overflow: hidden;
    display: flex;
    background: rgba(148, 163, 184, 0.2);
    margin: 2px 0 2px auto;
  }}
  .sig-wrap {{ display: flex; flex-wrap: wrap; gap: 3px; max-width: 172px; white-space: normal; }}
  .sig-danger {{ background: rgba(220, 38, 38, 0.85); color: #fff; border-color: rgba(248, 113, 113, 0.6); }}

  /* Split-pane: stock list (left) + live detail (right). Clicking a stock
     in any list swaps the right pane in place — no modal, no page jump. */
  .split-wrap {{
    display: grid;
    grid-template-columns: minmax(0, 1fr) 480px;
    gap: var(--card-gap);
    align-items: start;
  }}
  #detail-pane {{
    position: sticky;
    top: 12px;
    max-height: calc(100vh - 24px);
    overflow-y: auto;
    min-width: 0;
  }}
  #detail-pane .detail-grid {{ grid-template-columns: 1fr; }}
  .detail-modal {{
    background: var(--surface-solid);
    border: 1px solid var(--border-strong);
    border-radius: 16px;
    box-shadow: 0 24px 64px rgba(0, 0, 0, 0.55);
    padding: 18px 20px;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }}
  .detail-placeholder {{
    background: var(--surface);
    border: 1px dashed var(--border-strong);
    border-radius: var(--radius);
    padding: 28px 18px;
    text-align: center;
    color: var(--muted);
    font-size: 0.86rem;
    line-height: 1.7;
    box-shadow: var(--shadow);
  }}
  .detail-selected {{ outline: 2px solid var(--accent) !important; outline-offset: -2px; }}
  @media (max-width: 1100px) {{
    .split-wrap {{ grid-template-columns: 1fr; }}
    #detail-pane {{ position: static; max-height: none; overflow-y: visible; }}
  }}
  /* Room mode (radar-style workbench): narrow compact list rail on the
     left, fluid wide detail on the right. The left list scrolls on its
     own; the right pane flows with the page like radar's .split-right.
     Only applies when the view-mode switcher is on "room" and the tab
     is not the divergence board (which keeps the full-width layout). */
  .split-wrap.room {{
    grid-template-columns: 320px minmax(0, 1fr);
  }}
  .split-wrap.room #detail-pane {{
    position: static;
    max-height: none;
    overflow-y: visible;
  }}
  .split-wrap.room #detail-pane .detail-grid {{ grid-template-columns: 1.25fr 1fr; align-items: start; }}
  .detail-col-stack {{ display: flex; flex-direction: column; gap: 10px; min-width: 0; }}
  .chips-scroll {{ max-height: 265px; overflow-y: auto; border-top: 1px solid var(--border); margin-top: 8px; scrollbar-width: thin; }}
  .chips-tbl {{ width: 100%; border-collapse: collapse; font-size: 0.80rem; }}
  .chips-tbl th, .chips-tbl td {{ padding: 6px 8px; border-bottom: 1px solid var(--border); text-align: right; white-space: nowrap; }}
  .chips-tbl th:first-child, .chips-tbl td:first-child {{ text-align: left; font-weight: 600; }}
  .chips-tbl thead th {{ position: sticky; top: 0; background: var(--surface); z-index: 1; font-weight: 600; color: var(--muted); border-bottom: 1px solid var(--border-strong); }}
  .chips-tbl tbody tr:hover {{ background: var(--surface-2); }}
  .wl-dialog-overlay {{ display: none; position: fixed; inset: 0; background: rgba(15,23,42,0.58); z-index: 9990; align-items: center; justify-content: center; padding: 16px; }}
  .wl-dialog-overlay.open {{ display: flex; }}
  .wl-modal-box {{ background: var(--surface); border: 1px solid var(--border-strong); border-radius: 12px; max-width: 560px; width: 100%; max-height: 86vh; overflow-y: auto; padding: 16px 18px; box-shadow: 0 20px 45px rgba(0,0,0,0.35); }}
  .wl-modal-head {{ display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 12px; padding-bottom: 8px; border-bottom: 1px solid var(--border); }}
  .wl-modal-head h3 {{ margin: 0; font-size: 1.02rem; font-weight: 800; }}
  .wl-grp-pills {{ display: flex; flex-wrap: wrap; gap: 6px; margin: 6px 0 12px; }}
  .grp-check-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(120px, 1fr)); gap: 6px; margin: 6px 0 12px; }}
  .grp-check-item {{ display: flex; align-items: center; gap: 6px; padding: 6px 9px; border: 1px solid var(--border); border-radius: 8px; background: var(--surface-2); font-size: 0.84rem; cursor: pointer; }}
  .wl-mgr-row {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; padding: 7px 9px; border-bottom: 1px solid var(--border); font-size: 0.84rem; }}
  .wl-mgr-row:last-child {{ border-bottom: none; }}
  .wl-grp-mgr-grid {{ display: flex; flex-direction: column; gap: 5px; margin-bottom: 12px; max-height: 185px; overflow-y: auto; border: 1px solid var(--border); border-radius: 8px; padding: 6px; background: var(--surface-2); }}
  .wl-grp-order-row {{ display: flex; justify-content: space-between; align-items: center; gap: 6px; padding: 5px 8px; background: var(--surface); border: 1px solid var(--border); border-radius: 7px; font-size: 0.82rem; }}
  .chips-full-panel {{ margin-top: 12px; }}
  .chips-bar-grid {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; margin-top: 8px; }}
  @media (max-width: 1100px) {{ .chips-bar-grid {{ grid-template-columns: 1fr; }} }}
  .chips-bar-card {{ background: var(--surface-2); border: 1px solid var(--border); border-radius: 8px; padding: 7px 9px; }}
  .chips-bar-card svg {{ width: 100%; height: 64px; display: block; margin-top: 4px; }}
  .chips-split-2col {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-top: 12px; align-items: stretch; }}
  @media (max-width: 1020px) {{ .chips-split-2col {{ grid-template-columns: 1fr; }} }}
  .intraday-stage svg {{ width: 100%; height: auto; max-height: 225px; display: block; }}
  .wl-grp-chip-wrap {{ display: inline-flex; align-items: center; gap: 3px; }}
  .wl-grp-pen {{ border: none; background: transparent; color: var(--muted); cursor: pointer; padding: 0 2px; font-size: 0.76rem; line-height: 1; opacity: 0.75; }}
  .wl-grp-pen:hover {{ opacity: 1; color: var(--accent); }}
  .wl-top-actions {{ display: inline-flex; align-items: center; gap: 6px; flex-wrap: wrap; }}
  .wl-batch-drawer {{ width: 100%; display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 8px 10px; margin-top: 6px; background: var(--surface-2); border: 1px dashed var(--accent); border-radius: 9px; }}
  .room-row-ops {{ display: flex; gap: 3px; margin-top: 4px; justify-content: flex-end; }}
  .layout-studio-sec {{ border: 1px solid var(--border); border-radius: 9px; padding: 10px 12px; margin-bottom: 10px; background: var(--surface-2); }}
  .layout-studio-sec h4 {{ margin: 0 0 8px; font-size: 0.84rem; font-weight: 800; }}
  .layout-chk-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(128px, 1fr)); gap: 6px; }}
  .layout-chk-item {{ display: flex; align-items: center; gap: 6px; padding: 5px 8px; border: 1px solid var(--border); border-radius: 7px; background: var(--surface); font-size: 0.78rem; cursor: pointer; }}
  .layout-slider-row {{ display: flex; align-items: center; gap: 10px; margin-bottom: 6px; font-size: 0.8rem; }}
  .layout-slider-row input[type="range"] {{ flex: 1; accent-color: var(--accent); }}
  .detail-blocks-stack {{ display: flex; flex-direction: column; gap: 10px; }}
  body.hide-kpi #kpi-strip, body.hide-kpi #pool-footnote {{ display: none !important; }}
  body.hide-ma #ma-xinfa-strip {{ display: none !important; }}
  body.hide-tfbar .tf-bar {{ display: none !important; }}
  body.hide-budget .budget-bar {{ display: none !important; }}
  body.density-compact {{ font-size: 13px; }}
  body.density-relaxed {{ font-size: 15.5px; }}
  .chips-pill-row {{ display: flex; flex-wrap: wrap; gap: 5px; margin-top: 4px; }}
  .chips-pill {{ font-size: 0.72rem; padding: 3px 6px; border-radius: 6px; background: var(--surface-2); border: 1px solid var(--border); }}
  .groq-points {{ display: flex; flex-direction: column; gap: 4px; font-size: 0.78rem; color: var(--text-2); line-height: 1.5; }}
  .groq-pt {{ padding: 4px 7px; border-radius: 6px; background: var(--surface-2); border-left: 3px solid var(--accent); }}
  .wall-ohlc {{ white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-size: 0.72rem; }}
  @media (min-width: 1600px) {{
    .split-wrap.room {{ grid-template-columns: 360px minmax(0, 1fr); }}
  }}
  @media (min-width: 2240px) {{
    .split-wrap.room {{ grid-template-columns: 400px minmax(0, 1fr); }}
  }}
  @media (max-width: 980px) {{
    .split-wrap.room {{ grid-template-columns: 1fr; }}
  }}
  .view-mode-switch {{ display: flex; gap: 6px; align-items: center; }}
  .view-mode-btn {{
    border: 1px solid var(--border);
    background: var(--surface-2);
    color: var(--text);
    border-radius: 999px;
    padding: 6px 12px;
    font-size: 0.84rem;
    font-weight: 700;
    cursor: pointer;
  }}
  .view-mode-btn.active {{ background: var(--accent); border-color: var(--accent); color: #fff; }}
  .room-list-head {{
    padding: 9px 12px;
    border: 1px solid var(--border);
    border-bottom: none;
    border-radius: var(--radius) var(--radius) 0 0;
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-weight: 700;
    font-size: 0.86rem;
    background: var(--surface);
  }}
  .room-list {{
    max-height: 760px;
    overflow-y: auto;
    scrollbar-width: thin;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 0 0 var(--radius) var(--radius);
    box-shadow: var(--shadow);
  }}
  .room-row {{
    padding: 9px 12px;
    border-bottom: 1px solid var(--border);
    cursor: pointer;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    transition: background 0.12s;
  }}
  .room-row:last-child {{ border-bottom: none; }}
  .room-row:hover {{ background: var(--surface-2); }}
  .room-row.detail-selected {{
    background: var(--accent-soft);
    border-left: 3px solid var(--accent);
    outline: none !important;
  }}
  .room-row-l {{ display: flex; flex-direction: column; gap: 2px; min-width: 0; }}
  .room-row-r {{ text-align: right; flex-shrink: 0; }}
  .room-row-name {{ font-weight: 800; font-size: 0.88rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .room-row-sub {{ display: flex; gap: 6px; align-items: center; flex-wrap: wrap; font-size: 0.76rem; color: var(--muted); }}
  .room-row-price {{ font-size: 0.92rem; font-weight: 800; }}
  /* Wall mode (🧩 一鍵多圖走勢牆, mirrors radar's renderWallGrid): the
     wall takes the full content width; the right detail pane hides until
     a card is clicked, which switches back to room mode with that stock. */
  .split-wrap.wall {{
    grid-template-columns: 1fr;
  }}
  .split-wrap.wall #detail-pane {{ display: none; }}
  /* Table mode (量化表): the horizontal table takes the full content
     width; the right detail pane hides. The default .split-wrap reserves
     a fixed 480px detail column even when it shows only the empty
     placeholder — at ~1543px that left ~1009px for a 14-column table
     whose intrinsic width is ~1200px, so the last columns scrolled off
     inside .table-wrap (PE/外投 clipped mid-value). Clicking a row
     switches to room mode with that stock's detail (same as wall cards).
     Card mode keeps the split pane (cards left, detail right), so this
     applies only when the rendered list is a horizontal table. The
     divergence board is deliberately excluded: its items open their
     detail in the right pane, and hiding the pane there would break
     click-to-detail with no room mode to fall back to. */
  .split-wrap.table {{ grid-template-columns: 1fr; }}
  .split-wrap.table #detail-pane {{ display: none; }}
  .risk-alert {{ font-size: var(--fs-name); }}
  /* Single-source quant table (5-tier tokens + colgroup + h-scroll w/ sticky stock col) */
  .table-wrap table.quant-table {{ border-collapse: separate; border-spacing: 0; table-layout: fixed; width: 100%; min-width: 1360px; font-size: var(--fs-num); }}
  .table-wrap col.c-pin {{ width: 52px; }} .table-wrap col.c-stock {{ width: 186px; }} .table-wrap col.c-price {{ width: 88px; }} .table-wrap col.c-ret {{ width: 78px; }}
  .table-wrap col.c-kline {{ width: 64px; }} .table-wrap col.c-macd {{ width: 78px; }} .table-wrap col.c-score {{ width: 90px; }} .table-wrap col.c-tm {{ width: 96px; }}
  .table-wrap col.c-bias {{ width: 76px; }} .table-wrap col.c-trap {{ width: 66px; }} .table-wrap col.c-pe {{ width: 112px; }} .table-wrap col.c-risk {{ width: 172px; }}
  .table-wrap col.c-rr {{ width: 92px; }} .table-wrap col.c-ops {{ width: 110px; }}
  .table-wrap thead tr.th-grp-row th {{ padding: 4px 6px; font-size: var(--fs-badge); font-weight: 600; color: var(--muted); background: var(--surface-2); border-bottom: 1px solid var(--border); text-align: center; white-space: nowrap; position: static; }}
  .table-wrap thead tr.th-grp-row th.l {{ text-align: left; }}
  .table-wrap table.quant-table th {{ padding: 6px 5px; font-size: var(--fs-th); font-weight: 700; line-height: 1.28; white-space: normal; word-break: keep-all; overflow-wrap: normal; vertical-align: middle; background: var(--surface-2); }}
  .table-wrap table.quant-table td {{ padding: 7px 5px; font-size: var(--fs-num); line-height: 1.3; vertical-align: middle; background: var(--surface-solid); white-space: normal; word-break: keep-all; overflow-wrap: normal; }}
  .table-wrap table.quant-table th.col-stock, .table-wrap table.quant-table td.col-stock, .table-wrap thead tr.th-grp-row th.th-grp-sticky {{ position: sticky; left: 0; z-index: 2; box-shadow: 2px 0 6px -2px rgba(15,23,42,0.12); }}
  .table-wrap table.quant-table thead th.col-stock, .table-wrap thead tr.th-grp-row th.th-grp-sticky {{ z-index: 4; }}
  .table-wrap .tbl-stock-name {{ font-size: var(--fs-name); font-weight: 700; color: var(--accent); line-height: 1.28; }}
  .table-wrap .stock-code, .table-wrap .rank-idx {{ font-size: var(--fs-badge); color: var(--muted); }}
  .table-wrap td[data-col="price"] strong, .table-wrap .tbl-score-main {{ font-size: var(--fs-kpi); font-weight: 700; }}
  .table-wrap .cell-sub {{ font-size: var(--fs-badge); color: var(--muted); white-space: nowrap; }}
  .table-wrap td.num, .table-wrap td .mono {{ white-space: nowrap; }}
  .table-wrap .badge {{ display: inline-flex; align-items: center; padding: 1.5px 6px; font-size: var(--fs-badge); line-height: 1.3; white-space: nowrap; max-width: none; }}
  .table-wrap .sig-wrap, .table-wrap .vol-mini {{ display: flex; flex-wrap: wrap; align-items: center; gap: 4px; }}
  .table-wrap .mini-btn {{ font-size: var(--fs-badge); padding: 2px 7px; white-space: nowrap; }}
  .table-wrap td[data-col="kline"] svg {{ width: 28px; height: 38px; }} .table-wrap td[data-col="macd"] svg {{ width: 34px; height: 38px; }}
  @media (max-width: 768px) {{ .table-wrap col.c-stock {{ width: 146px; }} .table-wrap .tbl-stock-name {{ font-size: 15px; }} .industry-tag-row .chip {{ font-size: 12px; padding: 3px 8px; }} }}
  .wall-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(275px, 1fr)); gap: 12px; }}
  .wall-card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px 14px;
    cursor: pointer;
    transition: border-color 0.14s, transform 0.14s;
    box-shadow: var(--shadow);
  }}
  .wall-card:hover {{ border-color: var(--accent); transform: translateY(-1px); }}
  .wall-card-top {{ display: flex; justify-content: space-between; align-items: baseline; gap: 6px; }}
  .wall-price {{ font-size: 22px; font-weight: 700; margin: 2px 0 6px; }}
  .wall-svg-box {{ background: var(--surface-2); border: 1px solid var(--border); border-radius: 7px; padding: 4px; margin-bottom: 6px; }}
  .wall-svg-box svg {{ width: 100%; height: 64px; display: block; }}
  #view-switcher-slot {{ margin: 2px 0 10px; }}
  @media (min-width: 1600px) {{
    .wall-grid {{ grid-template-columns: repeat(auto-fill, minmax(310px, 1fr)); gap: 14px; }}
  }}
  /* Detail-pane tabs (room mode and table mode alike): one panel visible
     at a time, so the long stacked detail no longer needs one long scroll. */
  .detail-tabs {{
    display: flex;
    gap: 6px;
    flex-wrap: wrap;
    margin: 8px 0 4px;
  }}
  .detail-tab-btn {{
    border: 1px solid var(--border);
    background: var(--surface-2);
    color: var(--text);
    border-radius: 999px;
    padding: 5px 12px;
    font-size: 0.82rem;
    font-weight: 700;
    cursor: pointer;
  }}
  .detail-tab-btn.active {{ background: var(--accent); border-color: var(--accent); color: #fff; }}
  .detail-tab-panel {{ display: none; margin-top: 10px; }}
  .detail-tab-panel.active {{ display: block; }}
  /* OHLC stats strip under the detail head (radar-style). */
  .ohlc-strip {{
    display: flex;
    flex-wrap: wrap;
    gap: 4px 16px;
    margin-top: 8px;
    font-size: 0.82rem;
    color: var(--text-2);
  }}
  .ohlc-strip .mono {{ font-weight: 700; }}
  .detail-head {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: flex-start;
    gap: 12px;
    padding-bottom: 12px;
    border-bottom: 1px solid var(--border);
  }}
  .detail-grid {{
    display: grid;
    grid-template-columns: 1.35fr 1fr;
    gap: 14px;
  }}
  .detail-panel {{
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 12px 14px;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }}
  .detail-panel-title {{
    font-size: 0.82rem;
    font-weight: 800;
    color: var(--text);
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 6px;
  }}
  .detail-tf-table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 0.75rem;
  }}
  .detail-tf-table th, .detail-tf-table td {{
    padding: 5px 7px;
    border-bottom: 1px solid var(--border);
    text-align: right;
  }}
  .detail-tf-table th:first-child, .detail-tf-table td:first-child {{ text-align: left; }}
  .detail-tf-table tr.active-tf-row {{ background: var(--accent-soft); font-weight: 700; }}
  @media (max-width: 900px) {{
    .detail-grid {{ grid-template-columns: 1fr; }}
  }}

  /* Table view */
  .table-wrap {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    overflow-x: auto;
    box-shadow: var(--shadow);
  }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.76rem; }}
  th, td {{ padding: 7px 6px; border-bottom: 1px solid var(--border); text-align: left; white-space: nowrap; }}
  html[data-display-mode="1366"] th, html[data-display-mode="1366"] td {{ padding: 6px 4px; font-size: 0.73rem; }}
  th {{
    background: var(--surface-2);
    color: var(--muted);
    font-size: 0.73rem;
    font-weight: 700;
    position: sticky;
    top: 0;
  }}
  tr.orange-row {{ background: rgba(249, 115, 22, 0.11); box-shadow: inset 3px 0 0 var(--orange); }}
  tr:hover td {{ background: rgba(56, 189, 248, 0.06); }}
  .num {{ text-align: right; }}

  /* Divergence 4-column board */
  .bucket-grid {{
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: var(--card-gap);
  }}
  .bucket-col {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 12px;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }}
  .bucket-head {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding-bottom: 8px;
    border-bottom: 1px solid var(--border);
    font-weight: 800;
    font-size: 0.9rem;
  }}
  .bucket-item {{
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 9px 10px;
    font-size: 0.78rem;
  }}
  .bucket-item.orange-card {{ border: 1.5px solid var(--orange); }}

  .empty-state {{
    background: var(--surface);
    border: 1px dashed var(--border-strong);
    border-radius: var(--radius);
    padding: 36px 20px;
    text-align: center;
    color: var(--muted);
  }}

  .footer {{
    margin-top: 26px;
    padding-top: 14px;
    border-top: 1px solid var(--border);
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 8px;
    font-size: 0.75rem;
    color: var(--muted);
  }}

  /* Responsive fallbacks inside any display mode */
  @media (max-width: 1480px) {{
    html[data-display-mode="1080p"] {{ --grid-cols: 3; }}
  }}
  @media (max-width: 1120px) {{
    .card-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)) !important; }}
    .kpi-grid {{ grid-template-columns: repeat(3, minmax(0, 1fr)) !important; }}
    .bucket-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)) !important; }}
    .action-lists {{ grid-template-columns: 1fr !important; }}
  }}
  @media (max-width: 680px) {{
    .card-grid {{ grid-template-columns: 1fr !important; }}
    .kpi-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)) !important; }}
    .bucket-grid {{ grid-template-columns: 1fr !important; }}
  }}

  /* Follow the OS/browser color scheme when no explicit theme is saved.
     This block sits last in the stylesheet on purpose: its plain class
     rules must come AFTER the light base badge rules to win when the
     media matches. The :root light palette above is the default; dark
     systems get the dark palette (same values as
     html[data-theme="dark"]). An explicit data-theme="light" still wins
     over this block (higher specificity), and an explicit
     data-theme="dark" renders identically. */
  @media (prefers-color-scheme: dark) {{
    :root {{
      --bg: #0b1120;
      --bg-grad: radial-gradient(circle at 12% 0%, rgba(56, 189, 248, 0.11), transparent 36%),
                 radial-gradient(circle at 88% 0%, rgba(249, 115, 22, 0.09), transparent 32%),
                 #0b1120;
      --surface: rgba(15, 23, 42, 0.88);
      --surface-solid: #111b30;
      --surface-2: #17233b;
      --border: rgba(148, 163, 184, 0.18);
      --border-strong: rgba(148, 163, 184, 0.34);
      --text: #f1f5f9;
      --text-2: #cbd5e1;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --accent-soft: rgba(56, 189, 248, 0.14);
      --tw-up-text: #f87171;
      --tw-down-text: #4ade80;
      --shadow: 0 10px 30px rgba(2, 6, 23, 0.38);
      --orange-glow: 0 0 0 1px rgba(249, 115, 22, 0.55), 0 8px 26px rgba(249, 115, 22, 0.22);
    }}
    /* Hard-coded badge colors are light by default (base rules above);
       dark systems need the dark badge values. These plain class rules
       lose to an explicit html[data-theme="light"] override. */
    .b-pass {{ background: rgba(16, 185, 129, 0.18); color: #34d399; border-color: rgba(16, 185, 129, 0.45); }}
    .b-block {{ background: rgba(244, 63, 94, 0.16); color: #fda4af; border-color: rgba(244, 63, 94, 0.45); }}
    .b-up {{ background: var(--tw-up-soft); color: var(--tw-up-text); border-color: rgba(239, 68, 68, 0.35); }}
    .b-down {{ background: var(--tw-down-soft); color: var(--tw-down-text); border-color: rgba(34, 197, 94, 0.35); }}
    .b-amber {{ background: rgba(245, 158, 11, 0.16); color: #fbbf24; border-color: rgba(245, 158, 11, 0.4); }}
    .b-orange {{ background: var(--orange-soft); color: #fb923c; border-color: rgba(249, 115, 22, 0.55); }}
    .b-purple {{ background: rgba(167, 139, 250, 0.16); color: #c4b5fd; border-color: rgba(167, 139, 250, 0.38); }}
    .b-accent {{ background: var(--accent-soft); color: var(--accent); border-color: rgba(56, 189, 248, 0.35); }}
    .tm-fan {{ background: rgba(15, 23, 42, 0.35); }}
  }}
</style><style id="stock-focus-css">{STOCK_FOCUS_CSS}</style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <div class="brand">
        <div class="brand-badge">DT</div>
        <div>
          <h1 class="brand-title">台股 DayTrader 主引擎戰情室 × 時光機 10,000 次回測</h1>
          <div class="brand-sub">
            <span class="pill-meta">📅 {title_date} · {run_label}</span>
            <span class="pill-meta">🎯 {ai_mode}</span>
            <span class="pill-meta" id="live-status-pill">🕒 報表產出 {generated_at}</span>
            <a class="pill-meta" href="{radar_url}" target="_blank" rel="noopener noreferrer">📡 前往 Radar 全市場雷達 ↗</a>
          </div>
          {('<div class="pill-meta" data-radar-stale="true" style="margin-top:6px;background:rgba(245,158,11,0.16);color:#b45309;border:1px solid rgba(245,158,11,0.45);font-weight:700;">⚠️ ' + _esc(bundle["radar_stale_reason"] or "Radar 快照非最新交易日，請留意風控時效") + '</div>') if bundle.get("radar_stale") else ""}
          {('<div class="pill-meta" data-anti-trap-status="' + _esc(bundle["anti_trap_status"]) + '" style="margin-top:6px;background:rgba(239,68,68,0.14);color:#b91c1c;border:1px solid rgba(239,68,68,0.45);font-weight:700;">🛡️ 反養套殺風控狀態：' + _esc(bundle["anti_trap_status"].upper()) + '（部分或關鍵風控資料不足，請勿視為無風險）</div>') if bundle.get("anti_trap_status") not in (None, "", "ok") else ""}
        </div>
      </div>

      <div class="topbar-controls">
        <div class="segmented" id="display-mode-group" role="group" aria-label="螢幕解析度自適應模式">
          <button type="button" class="seg-btn active" data-pref="auto" id="btn-mode-auto">自動</button>
          <button type="button" class="seg-btn" data-pref="1366">1366</button>
          <button type="button" class="seg-btn" data-pref="1080p">1080P</button>
          <button type="button" class="seg-btn" data-pref="4k">4K</button>
        </div>
        <button type="button" class="btn" id="btn-live-refresh" title="透過 CNYES CORS API 立即同步台股即時報價">
          <span class="btn-live-dot"></span>
          <span>即時報價刷新</span>
        </button>
        <button type="button" class="btn" id="btn-layout-studio" title="即時自訂首屏區塊、量化表欄位、詳情頁順序與圖表比例">🎛️ 版面預排</button>
        <button type="button" class="btn" id="btn-theme-toggle">☀️ 亮色</button>
      </div>
    </div>
  </header>

  <main class="container">
    <div class="tabs-bar">
      <div class="tab-list" role="tablist">
        <button type="button" class="tab-btn active" data-tab="dual" role="tab">
          🎯 DayTrader 主引擎精選 <span class="tab-badge mono" id="tab-cnt-dual">0</span>
        </button>
        <button type="button" class="tab-btn" data-tab="watchlist" role="tab">
          📊 自選群組計畫 (自選1~5) <span class="tab-badge mono" id="tab-cnt-wl">0</span>
        </button>
        <button type="button" class="tab-btn" data-tab="divergence" role="tab">
          ⏳ 時光機回測 &amp; 風控排雷 <span class="tab-badge mono" id="tab-cnt-div">0</span>
        </button>
      </div>
      <div class="pill-meta" id="viewport-indicator">螢幕偵測中…</div>
    </div>

    <section id="kpi-strip" class="kpi-grid"></section>
    <div id="pool-footnote" class="pool-footnote"></div>
    <section id="ma-xinfa-strip"></section>
    <section id="toolbar-area" class="toolbar"></section>
    <!-- View switcher sits directly above the table / list it switches
         (not in the distant tabs-bar): 量化表 / 左右分欄看盤室 / 走勢牆. -->
    <div class="view-mode-switch" id="view-switcher-slot" role="group" aria-label="看盤模式">
      <button type="button" class="view-mode-btn" data-view-mode="table">📊 量化表</button>
      <button type="button" class="view-mode-btn active" data-view-mode="room">🖥️ 左右分欄看盤室</button>
      <button type="button" class="view-mode-btn" data-view-mode="wall">🧩 一鍵多圖走勢牆</button>
    </div>
    <div class="split-wrap">
      <section id="content-area"></section>
      <aside id="detail-pane" aria-label="個股詳細資料"></aside>
    </div>

    <footer class="footer">
      <div>主引擎：Day-Trader-Skill 台股版（型態掃描 · 進出場計畫 · 10,000 次時光機蒙地卡羅回測 · 紀律風控閘門）｜輔助：DSA Groq AI &amp; tw_stock_radar 體質籌碼</div>
      <div>台股紅漲綠跌視覺標準 · 停損與回測僅供歷史統計與風控試算參考，不構成投資建議</div>
    </footer>
  </main>
  <div id="cloud-toast" class="toast-msg" role="status" aria-live="polite"></div>

  <!-- Interactive UI Layout Studio Modal -->
  <div id="layout-studio-modal" class="wl-dialog-overlay" role="dialog" aria-modal="true" aria-label="UI 版面預排與欄位自訂">
    <div class="wl-modal-box" style="max-width:740px;">
      <div class="wl-modal-head">
        <h3>🎛️ UI 版面預排與欄位自訂（即時預覽）</h3>
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          <button type="button" class="btn" id="ls-preset-compact">⚡ 極速看盤</button>
          <button type="button" class="btn" id="ls-preset-full">📊 完整研究</button>
          <button type="button" class="btn" id="ls-copy-json">📋 複製設定 JSON</button>
          <button type="button" class="btn" id="ls-reset-btn">↺ 還原預設</button>
          <button type="button" class="btn" id="close-layout-studio-btn">✕ 關閉</button>
        </div>
      </div>
      <div class="layout-studio-sec">
        <h4>1. 首屏區塊顯示與比例拉桿</h4>
        <div class="layout-chk-grid" id="ls-top-toggles" style="margin-bottom:10px;"></div>
        <div class="layout-slider-row">
          <span style="min-width:110px;">KPI 每列欄數</span>
          <select class="select" id="ls-kpi-cols">
            <option value="5">5 欄（2 排緊湊）</option>
            <option value="4">4 欄</option>
            <option value="3">3 欄</option>
          </select>
          <span style="min-width:75px;text-align:right;">字體密度</span>
          <select class="select" id="ls-density">
            <option value="compact">緊湊</option>
            <option value="normal">標準</option>
            <option value="relaxed">寬鬆</option>
          </select>
        </div>
        <div class="layout-slider-row">
          <span style="min-width:110px;">左清單寬度</span>
          <input type="range" id="ls-left-width" min="250" max="440" step="10" />
          <span class="mono" id="ls-left-width-val" style="min-width:54px;">320px</span>
        </div>
        <div class="layout-slider-row">
          <span style="min-width:110px;">詳情 K 線縮放</span>
          <input type="range" id="ls-kline-scale" min="50" max="120" step="5" />
          <span class="mono" id="ls-kline-scale-val" style="min-width:54px;">100%</span>
        </div>
      </div>
      <div class="layout-studio-sec">
        <h4>2. 量化表顯示欄位（勾選即時顯示／隱藏）</h4>
        <div class="layout-chk-grid" id="ls-table-cols"></div>
      </div>
      <div class="layout-studio-sec">
        <h4>3. 右側詳情頁區塊順序與開關（▲▼ 自由預排）</h4>
        <div id="ls-detail-blocks" class="wl-grp-mgr-grid" style="max-height:220px;"></div>
      </div>
    </div>
  </div>

  <!-- Floating MaTuiTui & BoBoCao Monitor Modal (click-to-expand, zero top-screen clutter) -->
  <div id="ma-xinfa-modal" class="wl-dialog-overlay" role="dialog" aria-modal="true" aria-label="馬推推與波波操監控詳情">
    <div class="wl-modal-box" style="max-width:660px;">
      <div class="wl-modal-head">
        <h3>🐑 馬推推 · 事件套利監控 ＆ 🌊 波波操市場閘門</h3>
        <button type="button" class="btn" id="close-ma-xinfa-btn">✕ 關閉</button>
      </div>
      <div id="ma-xinfa-modal-body"></div>
    </div>
  </div>

  <!-- Radar-style Watchlist Group Edit Modal (single stock) -->
  <div id="wl-grp-modal" class="wl-dialog-overlay" role="dialog" aria-modal="true" aria-label="編輯自選股分組">
    <div class="wl-modal-box">
      <div class="wl-modal-head">
        <h3 id="wl-grp-modal-title">🏷️ 編輯自選股分組</h3>
        <button type="button" class="btn" id="close-wl-grp-btn">✕ 關閉</button>
      </div>
      <div class="muted" style="font-size:0.78rem;">快速移動至單一分組（點一下立即套用）：</div>
      <div id="wl-grp-quick-pills" class="wl-grp-pills"></div>
      <div class="muted" style="font-size:0.78rem;">或複選多個分組：</div>
      <div id="wl-grp-check-grid" class="grp-check-grid"></div>
      <div style="display:flex;gap:6px;margin-bottom:12px;">
        <input type="text" class="input" id="wl-grp-new-input" style="flex:1;" placeholder="輸入新分組名稱（例如：AI伺服器）…" />
        <button type="button" class="btn" id="wl-grp-add-custom-btn">＋ 新增分組並加入</button>
      </div>
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding-top:10px;border-top:1px solid var(--border);">
        <button type="button" class="btn" id="wl-grp-remove-stock-btn" style="color:var(--tw-up-text);border-color:var(--tw-up);">🗑️ 從自選股移除</button>
        <button type="button" class="btn" id="wl-grp-save-btn" style="background:var(--accent);color:#fff;border-color:var(--accent);">💾 套用分組設定</button>
      </div>
    </div>
  </div>

  <!-- Radar-style Watchlist Manager Modal (full list + group order/rename/delete + Radar sync) -->
  <div id="wl-mgr-modal" class="wl-dialog-overlay" role="dialog" aria-modal="true" aria-label="編輯自選股清單與分組">
    <div class="wl-modal-box" style="max-width:700px;">
      <div class="wl-modal-head">
        <h3>✏️ 編輯自選股與分組管理（比照 Radar）</h3>
        <div style="display:flex;gap:6px;">
          <button type="button" class="btn" id="wl-mgr-sync-radar-btn" title="即時從 Radar 同步最新自選股清單與分組">🔄 從 Radar 同步</button>
          <button type="button" class="btn" id="close-wl-mgr-btn">✕ 關閉</button>
        </div>
      </div>
      <div style="font-size:0.8rem;font-weight:700;margin-bottom:5px;">📂 分組管理（新增／重新命名／刪除／調整順序）</div>
      <div style="display:flex;gap:6px;margin-bottom:8px;flex-wrap:wrap;">
        <input type="text" class="input" id="wl-mgr-new-grp-input" style="flex:1;min-width:180px;" placeholder="新增自選分組名稱（如：半導體核心）…" />
        <button type="button" class="btn" id="wl-mgr-add-grp-btn">＋ 新增分組</button>
        <button type="button" class="btn" id="wl-mgr-copy-yaml-btn" title="複製成 Radar config/watchlist.yaml 格式">📋 複製 watchlist.yaml</button>
      </div>
      <details style="margin-bottom:10px;border:1px dashed var(--border-strong);border-radius:8px;padding:6px 10px;background:var(--surface-2);">
        <summary style="cursor:pointer;font-size:0.8rem;font-weight:700;">📥 匯入 Radar 清單（貼上 Radar 匯出的 watchlist.yaml 或 JSON，跨裝置／本機預覽皆可用）</summary>
        <textarea id="wl-mgr-import-text" rows="4" class="input mono" style="width:100%;margin-top:6px;font-size:0.76rem;" placeholder="貼上 Radar 的 watchlist.yaml（含 code / name / market / groups）或 JSON…"></textarea>
        <div style="display:flex;justify-content:flex-end;margin-top:6px;">
          <button type="button" class="btn" id="wl-mgr-import-btn" style="background:var(--accent);color:#fff;border-color:var(--accent);">📥 立即匯入並套用分組</button>
        </div>
      </details>
      <div id="wl-mgr-grp-order" class="wl-grp-mgr-grid"></div>
      <div style="font-size:0.8rem;font-weight:700;margin-bottom:5px;">📋 分組內自選股清單</div>
      <div id="wl-mgr-grp-filter" class="wl-grp-pills"></div>
      <div id="wl-mgr-list" style="max-height:290px;overflow-y:auto;border:1px solid var(--border);border-radius:8px;"></div>
    </div>
  </div>

<script>
(function() {{
  var DATA = window.__DSA_DATA__ = {payload_json};
  var LS_DISPLAY_KEY = "dsa_cloud_display_mode_v1", LS_THEME_KEY = "dsa_cloud_theme_v1", LS_WL_ADDED_KEY = "dsa_cloud_wl_added_v1";
  var LS_WL_REMOVED_KEY = "dsa_cloud_wl_removed_v1", LS_WL_GROUPS_KEY = "dsa_cloud_wl_groups_v1", LS_WL_CUSTOM_GROUPS_KEY = "dsa_cloud_wl_custom_groups_v1";
  var LS_WL_GROUP_ORDER_KEY = "dsa_cloud_wl_group_order_v1", LS_UI_LAYOUT_KEY = "dsa_cloud_ui_layout_v1", LS_BUDGET_KEY = "dsa_cloud_dt_budget_v1";
  var LS_MAXLOSS_KEY = "dsa_cloud_dt_maxloss_v1", LS_PINNED_KEY = "dsa_cloud_pinned_v1", LS_VIEW_KEY = "dsa_cloud_view_mode_v2";
  var LIVE_QUOTE_API_BASE = "https://ws.api.cnyes.com/ws/api/v1/quote/quotes/";
  var LIVE_HISTORY_API_BASE = "https://ws.api.cnyes.com/ws/api/v1/charting/history";
  var INITIAL_CLOUD_WL = Array.isArray(DATA.watchlist_items) ? DATA.watchlist_items.slice() : [];
  var DEFAULT_UI_LAYOUT = {{
    showKpi: true, showMa: true, showTfBar: true, showBudget: true, kpiCols: 5, density: "normal", leftWidth: 320, klineScale: 100,
    tableCols: {{ price: true, ret: true, kline: true, macd: true, score: true, tm: true, bias: true, trapped: true, pe: true, risk: true, rr: true, ops: true }},
    detailOrder: ["kline_plan", "groq_fund", "chips_bars", "intraday_chips", "sandaoliu"],
    detailShow: {{ kline_plan: true, groq_fund: true, chips_bars: true, intraday_chips: true, sandaoliu: true }}
  }};
  var DETAIL_BLOCK_LABELS = {{
    kline_plan: "📈 K線（連動期間）＋ 交易計畫 ＋ 風控閘門", groq_fund: "🤖 Groq AI 輔助 ＋ 📊 基本面與技術體質",
    chips_bars: "📊 近60日三大法人＋自營 每日柱狀圖", intraday_chips: "⏱️ 當日5分K分時走勢 ｜ 🏛️ 60日法人逐日明細",
    sandaoliu: "⚔️ 60分K 三刀流（張飛20 / 關羽60 / 劉備240）"
  }};
  var TABLE_COL_LABELS = [
    ["price", "現價 / 今漲跌"], ["ret", "週期漲跌"], ["kline", "週期 K 線"], ["macd", "週期 MACD"],
    ["score", "主評分"], ["tm", "時光機 10K"], ["bias", "乖離率"], ["trapped", "套牢 %"],
    ["pe", "PE / 外投"], ["risk", "風控 / 訊號"], ["rr", "風報比 / 部位"], ["ops", "操作按鈕"]
  ];
  var uiLayout = JSON.parse(JSON.stringify(DEFAULT_UI_LAYOUT));

  function loadUiLayout() {{
    try {{
      var raw = JSON.parse(localStorage.getItem(LS_UI_LAYOUT_KEY) || "null");
      if (raw && typeof raw === "object") {{
        uiLayout = Object.assign(JSON.parse(JSON.stringify(DEFAULT_UI_LAYOUT)), raw);
        uiLayout.tableCols = Object.assign(JSON.parse(JSON.stringify(DEFAULT_UI_LAYOUT.tableCols)), raw.tableCols || {{}});
        uiLayout.detailShow = Object.assign(JSON.parse(JSON.stringify(DEFAULT_UI_LAYOUT.detailShow)), raw.detailShow || {{}});
        if (!Array.isArray(uiLayout.detailOrder) || !uiLayout.detailOrder.length) {{
          uiLayout.detailOrder = DEFAULT_UI_LAYOUT.detailOrder.slice();
        }}
      }}
    }} catch (e) {{ uiLayout = JSON.parse(JSON.stringify(DEFAULT_UI_LAYOUT)); }}
  }}

  function saveAndApplyUiLayout() {{
    try {{ localStorage.setItem(LS_UI_LAYOUT_KEY, JSON.stringify(uiLayout)); }} catch (e) {{}}
    document.body.classList.toggle("hide-kpi", !uiLayout.showKpi);
    document.body.classList.toggle("hide-ma", !uiLayout.showMa);
    document.body.classList.toggle("hide-tfbar", !uiLayout.showTfBar);
    document.body.classList.toggle("hide-budget", !uiLayout.showBudget);
    document.body.classList.toggle("density-compact", uiLayout.density === "compact");
    document.body.classList.toggle("density-relaxed", uiLayout.density === "relaxed");
    var styleId = "dsa-dynamic-layout-style";
    var st = document.getElementById(styleId);
    if (!st) {{ st = document.createElement("style"); st.id = styleId; document.head.appendChild(st); }}
    var colHideCss = TABLE_COL_LABELS.filter(function(pair) {{ return uiLayout.tableCols[pair[0]] === false; }}).map(function(pair) {{
      return 'th[data-col="' + pair[0] + '"], td[data-col="' + pair[0] + '"] {{ display: none !important; }}';
    }}).join("\\n");
    var kH = Math.round(205 * (Number(uiLayout.klineScale || 100) / 100));
    st.textContent =
      ".kpi-grid {{ grid-template-columns: repeat(" + Number(uiLayout.kpiCols || 5) + ", minmax(0, 1fr)) !important; }}\\n" +
      ".split-wrap.room {{ grid-template-columns: " + Number(uiLayout.leftWidth || 320) + "px minmax(0, 1fr) !important; }}\\n" +
      "#detail-pane .detail-kline-svg {{ max-height: " + kH + "px; width: 100%; height: auto; }}\\n" +
      colHideCss;
  }}

  function renderLayoutStudioBody() {{
    var topEl = document.getElementById("ls-top-toggles");
    if (topEl) {{
      var topDefs = [
        ["showKpi", "📊 KPI 總覽卡"], ["showMa", "🐑 馬推推／波波操條"],
        ["showTfBar", "⏱️ 營業日趨勢列"], ["showBudget", "💰 部位風控試算條"]
      ];
      topEl.innerHTML = topDefs.map(function(d) {{
        return '<label class="layout-chk-item"><input type="checkbox" data-ls-top="' + d[0] + '"' + (uiLayout[d[0]] ? ' checked' : '') + '><span>' + d[1] + '</span></label>';
      }}).join("");
    }}
    var kc = document.getElementById("ls-kpi-cols"); if (kc) kc.value = String(uiLayout.kpiCols || 5);
    var dn = document.getElementById("ls-density"); if (dn) dn.value = String(uiLayout.density || "normal");
    var lw = document.getElementById("ls-left-width"); if (lw) lw.value = String(uiLayout.leftWidth || 320);
    var lwv = document.getElementById("ls-left-width-val"); if (lwv) lwv.textContent = (uiLayout.leftWidth || 320) + "px";
    var ks = document.getElementById("ls-kline-scale"); if (ks) ks.value = String(uiLayout.klineScale || 100);
    var ksv = document.getElementById("ls-kline-scale-val"); if (ksv) ksv.textContent = (uiLayout.klineScale || 100) + "%";

    var tcEl = document.getElementById("ls-table-cols");
    if (tcEl) {{
      tcEl.innerHTML = TABLE_COL_LABELS.map(function(pair) {{
        var k = pair[0], lbl = pair[1];
        return '<label class="layout-chk-item"><input type="checkbox" data-ls-col="' + k + '"' + (uiLayout.tableCols[k] !== false ? ' checked' : '') + '><span>' + escHtml(lbl) + '</span></label>';
      }}).join("");
    }}
    var dbEl = document.getElementById("ls-detail-blocks");
    if (dbEl) {{
      dbEl.innerHTML = uiLayout.detailOrder.map(function(bk, idx) {{
        var checked = uiLayout.detailShow[bk] !== false;
        return '<div class="wl-grp-order-row">' +
          '<label style="display:flex;align-items:center;gap:6px;cursor:pointer;"><input type="checkbox" data-ls-dshow="' + bk + '"' + (checked ? ' checked' : '') + '><strong>' + escHtml(DETAIL_BLOCK_LABELS[bk] || bk) + '</strong></label>' +
          '<div style="display:flex;gap:4px;">' +
            '<button type="button" class="mini-btn" data-ls-dup="' + bk + '"' + (idx === 0 ? ' disabled' : '') + '>▲</button>' +
            '<button type="button" class="mini-btn" data-ls-ddn="' + bk + '"' + (idx === uiLayout.detailOrder.length - 1 ? ' disabled' : '') + '>▼</button>' +
          '</div>' +
        '</div>';
      }}).join("");
    }}
  }}

  function openLayoutStudioModal() {{
    var m = document.getElementById("layout-studio-modal");
    if (!m) return;
    renderLayoutStudioBody();
    m.classList.add("open");
  }}

  var localWlAdded = [];
  var localWlRemoved = [];
  var localWlGroups = {{}};
  var localWlCustomGroups = [];
  var localWlGroupOrder = [];
  var INITIAL_CLOUD_GROUPS = Array.isArray(DATA.watchlist_groups) ? DATA.watchlist_groups.slice() : [];
  var wlGrpEditCode = null;
  var wlMgrFilterGrp = "all";
  var pinnedCodes = [];

  var TF_OPTIONS = [
    {{ key: "1d", label: "1日", days: 1 }}, {{ key: "2d", label: "2日", days: 2 }}, {{ key: "3d", label: "3日", days: 3 }}, {{ key: "4d", label: "4日", days: 4 }},
    {{ key: "5d", label: "5日", days: 5 }}, {{ key: "7d", label: "7日", days: 7 }}, {{ key: "10d", label: "10日", days: 10, sepAfter: true }}, {{ key: "11d", label: "11日", days: 11 }},
    {{ key: "12d", label: "12日", days: 12 }}, {{ key: "13d", label: "13日", days: 13 }}, {{ key: "14d", label: "14日", days: 14 }}, {{ key: "15d", label: "15日", days: 15 }},
    {{ key: "16d", label: "16日", days: 16 }}, {{ key: "18d", label: "18日", days: 18 }}, {{ key: "1m", label: "1月", days: 20 }}, {{ key: "21d", label: "21日", days: 21 }},
    {{ key: "23d", label: "23日", days: 23 }}, {{ key: "24d", label: "24日", days: 24, sepAfter: true }}, {{ key: "1.5m", label: "1.5月", days: 30 }}, {{ key: "2m", label: "2月", days: 40 }},
    {{ key: "2.5m", label: "2.5月", days: 50 }}, {{ key: "3m", label: "3月", days: 60 }}, {{ key: "4m", label: "4月", days: 80 }}, {{ key: "6m", label: "6月", days: 120 }}
  ];
  var TF_LABEL_MAP = {{}};
  var TF_DAYS_MAP = {{}};
  TF_OPTIONS.forEach(function(o) {{ TF_LABEL_MAP[o.key] = o.label; TF_DAYS_MAP[o.key] = o.days; }});

  var savedBudget = 500000;
  var savedMaxLoss = 5000;
  var savedTf = "7d";
  var savedViewMode = "room";
  try {{
    var sb = Number(localStorage.getItem(LS_BUDGET_KEY));
    if (Number.isFinite(sb) && sb >= 10000) savedBudget = sb;
    var sm = Number(localStorage.getItem(LS_MAXLOSS_KEY));
    if (Number.isFinite(sm) && sm >= 500) savedMaxLoss = sm;
    var svm = localStorage.getItem(LS_VIEW_KEY);
    if (svm === "table" || svm === "room" || svm === "wall") savedViewMode = svm;
    var sp = JSON.parse(localStorage.getItem(LS_PINNED_KEY) || "[]");
    if (Array.isArray(sp)) pinnedCodes = sp.map(function(x) {{ return String(x || "").trim().toUpperCase(); }}).filter(Boolean);
  }} catch (e) {{}}

  var state = {{
    tab: "dual",
    dualScope: "top35",
    dualFilter: "all",
    dualIndustry: "all",
    dualIndustryTag: "all",
    indExpanded: false,
    dualSort: "daytrader",
    dualSearch: "",
    dualView: "table",
    wlGroup: "all",
    wlBatchOpen: false,
    wlFilter: "all",
    wlSearch: "",
    wlView: "table",
    tfKey: savedTf,
    pinnedOnly: false,
    sortCol: "score",
    sortDir: "desc",
    detailCode: null,
    detailRenderedCode: null,
    detailTab: "overview",
    viewMode: savedViewMode,
    workbench: null,
    budgetTwd: savedBudget,
    maxLossTwd: savedMaxLoss,
    liveBusy: false,
    liveCount: 0,
    liveUpdatedAt: ""
  }};

  function escHtml(v) {{
    return String(v === null || v === undefined ? "" : v)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }}

  function num(v) {{
    if (v === null || v === undefined || v === "") return null;
    var n = Number(v);
    return Number.isFinite(n) ? n : null;
  }}

  function fmtPrice(v) {{
    var n = num(v);
    return n === null ? "--" : n.toFixed(n >= 1000 ? 0 : 2);
  }}

  function fmtPct(v, showPlus) {{
    var n = num(v);
    if (n === null) return "--";
    var sign = (showPlus !== false && n > 0) ? "+" : "";
    return sign + n.toFixed(2) + "%";
  }}

  function fmtLots(v) {{
    var n = num(v);
    if (n === null) return "--";
    var r = Math.round(n);
    return (r > 0 ? "+" : "") + r.toLocaleString("en-US");
  }}

  function clsSign(v) {{
    var n = num(v);
    if (n === null || n === 0) return "tw-flat";
    return n > 0 ? "tw-up" : "tw-down";
  }}

  function sparklineSvg(arr, changePct) {{
    if (!Array.isArray(arr) || arr.length < 2) return "";
    var nums = arr.map(Number).filter(Number.isFinite);
    if (nums.length < 2) return "";
    var minV = Math.min.apply(null, nums);
    var maxV = Math.max.apply(null, nums);
    var span = (maxV - minV) || 1;
    var w = 68, h = 22;
    var pts = nums.map(function(val, i) {{
      var x = (i / (nums.length - 1)) * w;
      var y = h - 2 - ((val - minV) / span) * (h - 4);
      return x.toFixed(1) + "," + y.toFixed(1);
    }}).join(" ");
    var stroke = (num(changePct) || 0) > 0 ? "#ef4444" : ((num(changePct) || 0) < 0 ? "#22c55e" : "#94a3b8");
    return '<svg width="68" height="22" viewBox="0 0 68 22" style="display:block;flex-shrink:0;" aria-hidden="true">' +
      '<polyline fill="none" stroke="' + stroke + '" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" points="' + pts + '"/>' +
      '</svg>';
  }}

  /* === 1366 / 1080P / 4K Auto-Adaptive Display Mode === */
  function detectViewportMode() {{
    var w = window.innerWidth || document.documentElement.clientWidth || 1920;
    if (w <= 1440) return "1366";
    if (w >= 2201) return "4k";
    return "1080p";
  }}

  function labelForMode(m) {{
    if (m === "1366") return "1366";
    if (m === "4k") return "4K";
    return "1080P";
  }}

  function applyDisplayMode(pref) {{
    var cleanPref = (pref === "1366" || pref === "1080p" || pref === "4k") ? pref : "auto";
    var effective = cleanPref === "auto" ? detectViewportMode() : cleanPref;
    document.documentElement.setAttribute("data-display-pref", cleanPref);
    document.documentElement.setAttribute("data-display-mode", effective);
    try {{ localStorage.setItem(LS_DISPLAY_KEY, cleanPref); }} catch (e) {{}}

    var btns = document.querySelectorAll("#display-mode-group .seg-btn");
    btns.forEach(function(b) {{
      b.classList.toggle("active", b.getAttribute("data-pref") === cleanPref);
    }});
    var autoBtn = document.getElementById("btn-mode-auto");
    if (autoBtn) {{
      autoBtn.textContent = cleanPref === "auto" ? ("自動·" + labelForMode(effective)) : "自動";
    }}
    var vp = document.getElementById("viewport-indicator");
    if (vp) {{
      vp.textContent = "🖥️ " + window.innerWidth + "×" + window.innerHeight + " → " + labelForMode(effective) + (cleanPref === "auto" ? " (自動)" : " (鎖定)");
    }}
  }}

  /* Effective theme: an explicit saved data-theme wins; with no saved
     choice the page follows the OS/browser prefers-color-scheme (light
     :root default, dark via the media query). */
  function effectiveTheme() {{
    var t = document.documentElement.getAttribute("data-theme");
    if (t === "light" || t === "dark") return t;
    return (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) ? "dark" : "light";
  }}

  function initDisplayAndTheme() {{
    var savedPref = "auto";
    try {{ savedPref = localStorage.getItem(LS_DISPLAY_KEY) || "auto"; }} catch (e) {{}}
    applyDisplayMode(savedPref);

    var savedTheme = null;
    try {{ savedTheme = localStorage.getItem(LS_THEME_KEY) || null; }} catch (e) {{}}
    if (savedTheme === "light" || savedTheme === "dark") {{
      document.documentElement.setAttribute("data-theme", savedTheme);
    }} else {{
      /* No saved choice: leave data-theme unset so the page follows the
         OS/browser color scheme instead of forcing dark. */
      document.documentElement.removeAttribute("data-theme");
    }}
    syncThemeBtn();

    document.querySelectorAll("#display-mode-group .seg-btn").forEach(function(btn) {{
      btn.addEventListener("click", function() {{
        applyDisplayMode(btn.getAttribute("data-pref"));
      }});
    }});

    window.addEventListener("resize", function() {{
      var pref = document.documentElement.getAttribute("data-display-pref") || "auto";
      applyDisplayMode(pref);
    }});

    var themeBtn = document.getElementById("btn-theme-toggle");
    if (themeBtn) {{
      themeBtn.addEventListener("click", function() {{
        var cur = effectiveTheme() === "light" ? "dark" : "light";
        document.documentElement.setAttribute("data-theme", cur);
        try {{ localStorage.setItem(LS_THEME_KEY, cur); }} catch (e) {{}}
        syncThemeBtn();
      }});
    }}
  }}

  function syncThemeBtn() {{
    var btn = document.getElementById("btn-theme-toggle");
    if (!btn) return;
    btn.textContent = effectiveTheme() === "light" ? "🌙 暗色" : "☀️ 亮色";
  }}

  /* === In-Page Watchlist Add / Remove (persisted in localStorage) === */
  function showToast(msg) {{
    var t = document.getElementById("cloud-toast");
    if (!t) return;
    t.textContent = msg;
    t.classList.add("show");
    clearTimeout(t._timer);
    t._timer = setTimeout(function() {{ t.classList.remove("show"); }}, 2800);
  }}

  function normBaseCode(raw) {{
    return String(raw || "").trim().toUpperCase().replace(/\\.(TWO|TW)$/i, "");
  }}

  function normFullTwCode(raw) {{
    var s = String(raw || "").trim().toUpperCase();
    if (!s) return "";
    if (/\\.(TW|TWO)$/.test(s)) return s;
    return s + ".TW";
  }}

  function saveLocalWatchlistState() {{
    try {{ localStorage.setItem(LS_WL_ADDED_KEY, JSON.stringify(localWlAdded)); }} catch (e) {{}}
    try {{ localStorage.setItem(LS_WL_REMOVED_KEY, JSON.stringify(localWlRemoved)); }} catch (e) {{}}
    try {{ localStorage.setItem(LS_WL_GROUPS_KEY, JSON.stringify(localWlGroups)); }} catch (e) {{}}
    try {{ localStorage.setItem(LS_WL_CUSTOM_GROUPS_KEY, JSON.stringify(localWlCustomGroups)); }} catch (e) {{}}
    try {{ localStorage.setItem(LS_WL_GROUP_ORDER_KEY, JSON.stringify(localWlGroupOrder)); }} catch (e) {{}}
  }}

  function loadLocalWatchlistState() {{
    try {{
      var a = JSON.parse(localStorage.getItem(LS_WL_ADDED_KEY) || "[]");
      localWlAdded = Array.isArray(a) ? a.filter(function(x) {{ return x && x.stock_code; }}) : [];
    }} catch (e) {{ localWlAdded = []; }}
    try {{
      var r = JSON.parse(localStorage.getItem(LS_WL_REMOVED_KEY) || "[]");
      localWlRemoved = Array.isArray(r) ? r.map(normBaseCode).filter(Boolean) : [];
    }} catch (e) {{ localWlRemoved = []; }}
    try {{
      var g = JSON.parse(localStorage.getItem(LS_WL_GROUPS_KEY) || "{{}}");
      localWlGroups = (g && typeof g === "object" && !Array.isArray(g)) ? g : {{}};
    }} catch (e) {{ localWlGroups = {{}}; }}
    try {{
      var cg = JSON.parse(localStorage.getItem(LS_WL_CUSTOM_GROUPS_KEY) || "[]");
      localWlCustomGroups = Array.isArray(cg) ? dedupeStrings(cg) : [];
    }} catch (e) {{ localWlCustomGroups = []; }}
    try {{
      var go = JSON.parse(localStorage.getItem(LS_WL_GROUP_ORDER_KEY) || "[]");
      localWlGroupOrder = Array.isArray(go) ? dedupeStrings(go) : [];
    }} catch (e) {{ localWlGroupOrder = []; }}
  }}

  function getAllWatchlistGroups() {{
    if (localWlGroupOrder.length) {{
      var extras = localWlCustomGroups.slice();
      Object.keys(localWlGroups).forEach(function(k) {{
        if (Array.isArray(localWlGroups[k])) extras = extras.concat(localWlGroups[k]);
      }});
      return dedupeStrings(localWlGroupOrder.concat(extras));
    }}
    var base = INITIAL_CLOUD_GROUPS.slice();
    if (!base.length) base = ["自選股1", "自選股2", "自選股3", "自選股4", "自選股5"];
    var extra = localWlCustomGroups.slice();
    Object.keys(localWlGroups).forEach(function(k) {{
      if (Array.isArray(localWlGroups[k])) extra = extra.concat(localWlGroups[k]);
    }});
    return dedupeStrings(base.concat(extra));
  }}

  function ensureExplicitGroupOrder() {{
    if (!localWlGroupOrder.length) localWlGroupOrder = getAllWatchlistGroups();
  }}

  function moveWatchlistGroup(name, delta) {{
    ensureExplicitGroupOrder();
    var idx = localWlGroupOrder.indexOf(name);
    if (idx < 0) return;
    var next = idx + delta;
    if (next < 0 || next >= localWlGroupOrder.length) return;
    var tmp = localWlGroupOrder[idx];
    localWlGroupOrder[idx] = localWlGroupOrder[next];
    localWlGroupOrder[next] = tmp;
    DATA.watchlist_groups = getAllWatchlistGroups();
    saveLocalWatchlistState();
    renderToolbar();
    renderWlMgrModalBody();
  }}

  function renameWatchlistGroup(oldName) {{
    var newName = window.prompt("將分組「" + oldName + "」重新命名為：", oldName);
    if (!newName) return;
    newName = String(newName).trim();
    if (!newName || newName === oldName) return;
    ensureExplicitGroupOrder();
    var oi = localWlGroupOrder.indexOf(oldName);
    if (oi >= 0) localWlGroupOrder[oi] = newName;
    localWlGroupOrder = dedupeStrings(localWlGroupOrder);
    localWlCustomGroups = dedupeStrings(localWlCustomGroups.map(function(g) {{ return g === oldName ? newName : g; }}));
    (Array.isArray(DATA.watchlist_items) ? DATA.watchlist_items : []).forEach(function(it) {{
      var b = normBaseCode(it.base_code || it.stock_code);
      var grps = dedupeStrings(Array.isArray(localWlGroups[b]) ? localWlGroups[b] : (it.radar_groups || []));
      if (grps.indexOf(oldName) >= 0) {{
        localWlGroups[b] = dedupeStrings(grps.map(function(g) {{ return g === oldName ? newName : g; }}));
      }}
    }});
    localWlAdded.forEach(function(rec) {{
      if (Array.isArray(rec.radar_groups)) {{
        rec.radar_groups = dedupeStrings(rec.radar_groups.map(function(g) {{ return g === oldName ? newName : g; }}));
      }}
    }});
    if (state.wlGroup === oldName) state.wlGroup = newName;
    if (wlMgrFilterGrp === oldName) wlMgrFilterGrp = newName;
    DATA.watchlist_groups = getAllWatchlistGroups();
    saveLocalWatchlistState();
    rebuildWatchlistAndFlags();
    renderAll();
    renderWlMgrModalBody();
    showToast("✓ 已將分組「" + oldName + "」更名為「" + newName + "」");
  }}

  function deleteWatchlistGroup(name) {{
    if (!window.confirm("確定要刪除分組「" + name + "」嗎？（不會刪除自選股本身，只會移除該分組標籤）")) return;
    ensureExplicitGroupOrder();
    localWlGroupOrder = localWlGroupOrder.filter(function(g) {{ return g !== name; }});
    localWlCustomGroups = localWlCustomGroups.filter(function(g) {{ return g !== name; }});
    (Array.isArray(DATA.watchlist_items) ? DATA.watchlist_items : []).forEach(function(it) {{
      var b = normBaseCode(it.base_code || it.stock_code);
      var grps = dedupeStrings(Array.isArray(localWlGroups[b]) ? localWlGroups[b] : (it.radar_groups || []));
      if (grps.indexOf(name) >= 0) {{
        localWlGroups[b] = grps.filter(function(g) {{ return g !== name; }});
      }}
    }});
    localWlAdded.forEach(function(rec) {{
      if (Array.isArray(rec.radar_groups)) {{
        rec.radar_groups = rec.radar_groups.filter(function(g) {{ return g !== name; }});
      }}
    }});
    if (state.wlGroup === name) state.wlGroup = "all";
    if (wlMgrFilterGrp === name) wlMgrFilterGrp = "all";
    DATA.watchlist_groups = getAllWatchlistGroups();
    saveLocalWatchlistState();
    rebuildWatchlistAndFlags();
    renderAll();
    renderWlMgrModalBody();
    showToast("✓ 已刪除分組「" + name + "」");
  }}

  function readRadarSameOriginLocalStorage() {{
    var out = {{ hasData: false, owners: [], groupsMap: {{}}, added: [], removed: [] }};
    try {{
      var rawOwners = localStorage.getItem("tw_stock_radar_owners_v1");
      var rawGrps = localStorage.getItem("tw_stock_radar_wl_groups_v1");
      var rawAdded = localStorage.getItem("tw_stock_radar_wl_added_v1");
      var rawRem = localStorage.getItem("tw_stock_radar_wl_removed_v1");
      if (rawOwners) {{
        var po = JSON.parse(rawOwners);
        if (Array.isArray(po) && po.length) {{ out.owners = dedupeStrings(po); out.hasData = true; }}
      }}
      if (rawGrps) {{
        var pg = JSON.parse(rawGrps);
        if (pg && typeof pg === "object" && !Array.isArray(pg)) {{ out.groupsMap = pg; out.hasData = true; }}
      }}
      if (rawAdded) {{
        var pa = JSON.parse(rawAdded);
        if (Array.isArray(pa) && pa.length) {{ out.added = pa; out.hasData = true; }}
      }}
      if (rawRem) {{
        var pr = JSON.parse(rawRem);
        if (Array.isArray(pr) && pr.length) {{ out.removed = pr.map(normBaseCode).filter(Boolean); out.hasData = true; }}
      }}
    }} catch (e) {{}}
    return out;
  }}

  function applyRadarSyncedWatchlist(baseEntries, radarLs, sourceLabel) {{
    var remSet = {{}};
    (radarLs && Array.isArray(radarLs.removed) ? radarLs.removed : []).forEach(function(b) {{ remSet[normBaseCode(b)] = true; }});
    var byBase = {{}};
    var orderBases = [];
    var groupsOrder = [];
    function pushGroup(g) {{
      var t = String(g || "").trim();
      if (t && groupsOrder.indexOf(t) < 0) groupsOrder.push(t);
    }}
    if (radarLs && Array.isArray(radarLs.owners)) radarLs.owners.forEach(pushGroup);

    (Array.isArray(baseEntries) ? baseEntries : []).forEach(function(entry) {{
      var base = normBaseCode(entry.code || entry.stock_code);
      if (!base || remSet[base]) return;
      var mkt = String(entry.market || (String(entry.stock_code || "").toUpperCase().endsWith(".TWO") ? "TWO" : "TW")).toUpperCase() === "TWO" ? "TWO" : "TW";
      var grps = dedupeStrings(Array.isArray(entry.groups) ? entry.groups : (entry.group ? [entry.group] : ["自選股1"]));
      byBase[base] = {{ stock_code: base + "." + mkt, base_code: base, stock_name: String(entry.name || entry.stock_name || base), radar_groups: grps }};
      if (orderBases.indexOf(base) < 0) orderBases.push(base);
    }});

    if (radarLs && Array.isArray(radarLs.added)) {{
      radarLs.added.forEach(function(entry) {{
        var base = normBaseCode(entry.code || entry.stock_code);
        if (!base || remSet[base]) return;
        var mkt = String(entry.market || "TW").toUpperCase() === "TWO" ? "TWO" : "TW";
        var grps = dedupeStrings(Array.isArray(entry.groups) ? entry.groups : (entry.group ? [entry.group] : ["自選股1"]));
        byBase[base] = {{ stock_code: base + "." + mkt, base_code: base, stock_name: String(entry.name || entry.stock_name || base), radar_groups: grps }};
        if (orderBases.indexOf(base) < 0) orderBases.push(base);
      }});
    }}

    if (radarLs && radarLs.groupsMap) {{
      Object.keys(radarLs.groupsMap).forEach(function(rawK) {{
        var base = normBaseCode(rawK);
        var ov = radarLs.groupsMap[rawK];
        if (byBase[base] && Array.isArray(ov)) {{
          byBase[base].radar_groups = dedupeStrings(ov);
        }}
      }});
    }}

    var existingInit = {{}};
    INITIAL_CLOUD_WL.forEach(function(x) {{ existingInit[normBaseCode(x.base_code || x.stock_code)] = true; }});
    var newGroupsMap = {{}};
    var newAdded = [];
    orderBases.forEach(function(base) {{
      var rec = byBase[base];
      if (!rec) return;
      rec.radar_groups.forEach(pushGroup);
      newGroupsMap[base] = rec.radar_groups.slice();
      if (!existingInit[base]) newAdded.push(rec);
    }});
    var newRemoved = Object.keys(existingInit).filter(function(b) {{ return !byBase[b]; }});

    localWlRemoved = newRemoved;
    localWlAdded = newAdded;
    localWlGroups = newGroupsMap;
    localWlGroupOrder = groupsOrder.slice();
    localWlCustomGroups = groupsOrder.slice();
    DATA.watchlist_groups = getAllWatchlistGroups();
    saveLocalWatchlistState();
    rebuildWatchlistAndFlags();
    renderAll();
    var mgrEl = document.getElementById("wl-mgr-modal");
    if (mgrEl && mgrEl.classList.contains("open")) renderWlMgrModalBody();
    showToast("✓ 已從 " + sourceLabel + " 同步 " + orderBases.length + " 檔自選股（" + groupsOrder.length + " 個分組）");
  }}

  function importRadarWatchlistText(rawText) {{
    var txt = String(rawText || "").trim();
    if (!txt) {{ showToast("請先貼上 Radar 的 watchlist.yaml 或 JSON 內容"); return; }}
    var entries = [];
    if (txt.charAt(0) === "{{" || txt.charAt(0) === "[") {{
      try {{
        var parsed = JSON.parse(txt);
        entries = Array.isArray(parsed) ? parsed : (Array.isArray(parsed.watchlist) ? parsed.watchlist : []);
      }} catch (e) {{ showToast("JSON 格式解析失敗"); return; }}
    }} else {{
      var cur = null;
      txt.split(/\\r?\\n/).forEach(function(line) {{
        var mCode = line.match(/^\\s*-\\s*code:\\s*["']?([^"'\\s]+)["']?/i);
        if (mCode) {{
          if (cur) entries.push(cur);
          cur = {{ code: mCode[1].trim(), name: mCode[1].trim(), market: "TW", groups: ["自選股1"] }};
          return;
        }}
        if (!cur) return;
        var mName = line.match(/^\\s*name:\\s*["']?(.+?)["']?\\s*$/i);
        if (mName) cur.name = mName[1].trim();
        var mMkt = line.match(/^\\s*market:\\s*["']?(TW|TWO)["']?\\s*$/i);
        if (mMkt) cur.market = mMkt[1].toUpperCase();
        var mGrp = line.match(/^\\s*groups:\\s*\\[(.*)\\]\\s*$/i);
        if (mGrp) {{
          cur.groups = mGrp[1].split(",").map(function(s) {{ return s.replace(/^\\s*["']?|["']?\\s*$/g, "").trim(); }}).filter(Boolean);
        }}
      }});
      if (cur) entries.push(cur);
    }}
    if (!entries.length) {{ showToast("未解析到任何標的，請確認格式含 code / groups"); return; }}
    applyRadarSyncedWatchlist(entries, null, "匯入清單");
  }}

  function syncWatchlistFromRadar() {{
    var radarLs = readRadarSameOriginLocalStorage();
    var baseUrl = String(DATA.radar_source_url || "https://changhus.github.io/tw-stock-radar/").replace(/\\/+$/, "");
    var bridgeUrl = baseUrl + "/radar_screener_latest.json?t=" + Date.now();
    showToast("🔄 正在從 Radar 同步自選股與分組…");
    fetch(bridgeUrl, {{ cache: "no-store" }})
      .then(function(r) {{ if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); }})
      .then(function(payload) {{
        var wl = Array.isArray(payload && payload.watchlist) ? payload.watchlist : [];
        if (!wl.length && !radarLs.hasData) throw new Error("Radar watchlist 為空");
        var lbl = radarLs.hasData ? "Radar（雲端＋本機自訂分組）" : "Radar 雲端";
        applyRadarSyncedWatchlist(wl, radarLs, lbl);
      }})
      .catch(function() {{
        if (radarLs.hasData) {{
          applyRadarSyncedWatchlist(INITIAL_CLOUD_WL, radarLs, "Radar 本機自訂分組");
        }} else {{
          applyRadarSyncedWatchlist(INITIAL_CLOUD_WL, null, "雲端預設快照");
        }}
      }});
  }}

  function applyGroupsForCode(rawCode, groupsArr, toastMsg) {{
    var base = normBaseCode(rawCode);
    if (!base) return;
    var clean = dedupeStrings(groupsArr || []);
    localWlGroups[base] = clean;
    clean.forEach(function(g) {{
      if (INITIAL_CLOUD_GROUPS.indexOf(g) < 0 && localWlCustomGroups.indexOf(g) < 0) {{
        localWlCustomGroups.push(g);
      }}
    }});
    localWlAdded.forEach(function(rec) {{
      if (normBaseCode(rec.stock_code) === base) rec.radar_groups = clean.slice();
    }});
    DATA.watchlist_groups = getAllWatchlistGroups();
    saveLocalWatchlistState();
    rebuildWatchlistAndFlags();
    renderAll();
    if (state.detailCode && normBaseCode(state.detailCode) === base) renderDetailPane(true);
    if (toastMsg) showToast(toastMsg);
  }}

  function openGroupEditModal(rawCode) {{
    var modal = document.getElementById("wl-grp-modal");
    if (!modal) return;
    var base = normBaseCode(rawCode);
    if (!base) return;
    wlGrpEditCode = base;
    var it = findStockByCode(rawCode) || {{ stock_code: normFullTwCode(base), stock_name: base, radar_groups: [] }};
    var curGrps = dedupeStrings(Array.isArray(localWlGroups[base]) ? localWlGroups[base] : (it.radar_groups || []));
    var owners = getAllWatchlistGroups();
    var titleEl = document.getElementById("wl-grp-modal-title");
    if (titleEl) titleEl.textContent = "🏷️ 編輯自選股分組 — " + (it.stock_name || base) + " " + (it.stock_code || base);
    var pillsEl = document.getElementById("wl-grp-quick-pills");
    if (pillsEl) {{
      pillsEl.innerHTML = owners.map(function(o) {{
        var isOnly = (curGrps.length === 1 && curGrps[0] === o);
        return '<button type="button" class="btn" style="' + (isOnly ? 'background:var(--accent);color:#fff;border-color:var(--accent);' : '') + '" data-quick-move-grp="' + escHtml(o) + '">🏷️ 移至 ' + escHtml(o) + '</button>';
      }}).join("");
    }}
    var chkEl = document.getElementById("wl-grp-check-grid");
    if (chkEl) {{
      chkEl.innerHTML = owners.map(function(o) {{
        var ck = curGrps.indexOf(o) >= 0 ? " checked" : "";
        return '<label class="grp-check-item"><input type="checkbox" value="' + escHtml(o) + '"' + ck + '><span>' + escHtml(o) + '</span></label>';
      }}).join("");
    }}
    var inp = document.getElementById("wl-grp-new-input");
    if (inp) inp.value = "";
    modal.classList.add("open");
  }}

  function renderWlMgrModalBody() {{
    var owners = getAllWatchlistGroups();
    var allWl = Array.isArray(DATA.watchlist_items) ? DATA.watchlist_items : [];
    var ordEl = document.getElementById("wl-mgr-grp-order");
    if (ordEl) {{
      ordEl.innerHTML = owners.map(function(o, idx) {{
        var cnt = allWl.filter(function(x) {{ return Array.isArray(x.radar_groups) && x.radar_groups.indexOf(o) >= 0; }}).length;
        return '<div class="wl-grp-order-row">' +
          '<div><strong>📁 ' + escHtml(o) + '</strong> <span class="muted mono">(' + cnt + ' 檔)</span></div>' +
          '<div style="display:flex;gap:4px;">' +
            '<button type="button" class="mini-btn" data-grp-up="' + escHtml(o) + '"' + (idx === 0 ? ' disabled' : '') + ' title="上移">▲</button>' +
            '<button type="button" class="mini-btn" data-grp-dn="' + escHtml(o) + '"' + (idx === owners.length - 1 ? ' disabled' : '') + ' title="下移">▼</button>' +
            '<button type="button" class="mini-btn" data-grp-ren="' + escHtml(o) + '" title="重新命名">✏️ 改名</button>' +
            '<button type="button" class="mini-btn danger" data-grp-del="' + escHtml(o) + '" title="刪除分組">🗑️</button>' +
          '</div>' +
        '</div>';
      }}).join("");
    }}
    var fEl = document.getElementById("wl-mgr-grp-filter");
    if (fEl) {{
      fEl.innerHTML = '<button type="button" class="chip' + (wlMgrFilterGrp === "all" ? ' active' : '') + '" data-mgr-grp="all">📂 全部 (' + allWl.length + ')</button>' +
        owners.map(function(o) {{
          var cnt = allWl.filter(function(x) {{ return Array.isArray(x.radar_groups) && x.radar_groups.indexOf(o) >= 0; }}).length;
          return '<button type="button" class="chip' + (wlMgrFilterGrp === o ? ' active' : '') + '" data-mgr-grp="' + escHtml(o) + '">📁 ' + escHtml(o) + ' (' + cnt + ')</button>';
        }}).join("");
    }}
    var listEl = document.getElementById("wl-mgr-list");
    if (listEl) {{
      var rows = wlMgrFilterGrp === "all"
        ? allWl
        : allWl.filter(function(x) {{ return Array.isArray(x.radar_groups) && x.radar_groups.indexOf(wlMgrFilterGrp) >= 0; }});
      if (!rows.length) {{
        listEl.innerHTML = '<div class="muted" style="padding:16px;text-align:center;">此分組目前無自選股，可關閉視窗後直接輸入代號加入，或從其他標的「✏️ 編輯分組」移入。</div>';
      }} else {{
        listEl.innerHTML = rows.map(function(it) {{
          var grps = Array.isArray(it.radar_groups) && it.radar_groups.length ? it.radar_groups.join("、") : "未分組";
          return '<div class="wl-mgr-row">' +
            '<div><strong>' + escHtml(it.stock_name || it.base_code) + '</strong> <span class="mono muted">' + escHtml(it.stock_code) + '</span> <span class="badge b-muted" style="font-size:0.7rem;">' + escHtml(grps) + '</span></div>' +
            '<div style="display:flex;gap:5px;flex-shrink:0;">' +
              '<button type="button" class="btn" style="padding:3px 8px;font-size:0.76rem;" data-edit-wl-grp="' + escHtml(it.stock_code) + '">✏️ 編輯分組</button>' +
              '<button type="button" class="btn" style="padding:3px 8px;font-size:0.76rem;color:var(--tw-up-text);" data-mgr-del="' + escHtml(it.stock_code) + '">移除</button>' +
            '</div>' +
          '</div>';
        }}).join("");
      }}
    }}
  }}

  function openWatchlistManagerModal() {{
    var modal = document.getElementById("wl-mgr-modal");
    if (!modal) return;
    wlMgrFilterGrp = (state.wlGroup && state.wlGroup !== "all") ? state.wlGroup : "all";
    renderWlMgrModalBody();
    modal.classList.add("open");
  }}

  function copyWatchlistYaml() {{
    var allWl = Array.isArray(DATA.watchlist_items) ? DATA.watchlist_items : [];
    var lines = ["watchlist:"];
    allWl.forEach(function(it) {{
      var sc = String(it.stock_code || "").toUpperCase();
      var base = normBaseCode(sc);
      var mkt = sc.endsWith(".TWO") ? "TWO" : "TW";
      var grps = Array.isArray(it.radar_groups) && it.radar_groups.length ? it.radar_groups : ["自選股1"];
      lines.push('  - code: "' + base + '"');
      lines.push('    name: "' + String(it.stock_name || base).replace(/"/g, "") + '"');
      lines.push('    market: "' + mkt + '"');
      lines.push('    groups: [' + grps.map(function(g) {{ return '"' + String(g).replace(/"/g, "") + '"'; }}).join(", ") + ']');
    }});
    var txt = lines.join("\\n") + "\\n";
    if (navigator.clipboard && navigator.clipboard.writeText) {{
      navigator.clipboard.writeText(txt).then(function() {{ showToast("✓ 已複製 watchlist.yaml（共 " + allWl.length + " 檔）"); }}).catch(function() {{ showToast("複製失敗，請手動選取"); }});
    }} else {{
      showToast("瀏覽器不支援自動複製");
    }}
  }}

  function dedupeStrings(arr) {{
    var out = [], seen = {{}};
    (Array.isArray(arr) ? arr : []).forEach(function(s) {{
      var t = String(s || "").trim();
      if (t && !seen[t]) {{ seen[t] = true; out.push(t); }}
    }});
    return out;
  }}

  function resolveTokenToCode(rawTok) {{
    var tok = String(rawTok || "").trim();
    if (!tok) return "";
    var upper = tok.toUpperCase();
    var base = normBaseCode(upper);
    if (/^[0-9A-Z]{{4,6}}$/.test(base) && /^[0-9]/.test(base)) return normFullTwCode(upper);
    // Allow Chinese stock name lookup across all loaded stocks
    var pool = (Array.isArray(DATA.all_items) ? DATA.all_items : []).concat(INITIAL_CLOUD_WL);
    for (var i = 0; i < pool.length; i++) {{
      if (pool[i] && String(pool[i].stock_name || "").trim() === tok) {{
        return pool[i].stock_code || normFullTwCode(pool[i].base_code);
      }}
    }}
    return "";
  }}

  function findDualItemByBase(base) {{
    var b = normBaseCode(base);
    var all = Array.isArray(DATA.all_items) ? DATA.all_items : [];
    for (var i = 0; i < all.length; i++) {{
      if (normBaseCode(all[i].base_code || all[i].stock_code) === b) return all[i];
    }}
    return null;
  }}

  function buildWatchlistEntryFromCode(rawCode, nameHint) {{
    var full = normFullTwCode(rawCode);
    var base = normBaseCode(full);
    var dual = findDualItemByBase(base);
    if (dual) {{
      var cloned = Object.assign({{}}, dual);
      cloned.stock_code = dual.stock_code;
      cloned.base_code = dual.base_code || base;
      cloned.stock_name = dual.stock_name || nameHint || base;
      cloned.market_badge = dual.market_badge || (full.endsWith(".TWO") ? "上櫃" : "上市");
      cloned.pe_ratio = dual.radar_pe != null ? dual.radar_pe : dual.pe_ratio;
      cloned.dividend_yield = dual.radar_yield != null ? dual.radar_yield : dual.dividend_yield;
      cloned.foreign_net_lots = dual.radar_foreign_5d != null ? Math.round(dual.radar_foreign_5d / 5) : null;
      cloned.trust_net_lots = dual.radar_trust_5d != null ? Math.round(dual.radar_trust_5d / 5) : null;
      cloned.inst_total_lots = (dual.radar_foreign_5d != null || dual.radar_trust_5d != null)
        ? Math.round(((dual.radar_foreign_5d || 0) + (dual.radar_trust_5d || 0)) / 5) : null;
      cloned.bias_ma5 = dual.dsa_bias_ma5;
      cloned.sentiment_score = dual.dt_final_score != null ? dual.dt_final_score : dual.dsa_score;
      cloned.action = dual.dt_action || dual.dsa_action;
      cloned.action_label = dual.dt_action_label || dual.dsa_action_label;
      cloned.ideal_buy = dual.dsa_ideal_buy;
      cloned.stop_loss = dual.dsa_stop_loss;
      cloned.take_profit = dual.dsa_take_profit;
      cloned.one_sentence = dual.dsa_aux_summary || dual.dsa_one_sentence || "已帶入 DayTrader 主引擎數據。";
      cloned.is_local_added = true;
      return cloned;
    }}
    return {{
      stock_code: full,
      base_code: base,
      stock_name: nameHint || base,
      market_badge: full.endsWith(".TWO") ? "上櫃" : "上市",
      price: null,
      change_pct: null,
      sparkline: [],
      pe_ratio: null,
      dividend_yield: null,
      foreign_net_lots: null,
      trust_net_lots: null,
      inst_total_lots: null,
      bias_ma5: null,
      sentiment_score: null,
      action: null,
      action_label: "即時追蹤",
      trend_prediction: "網頁新增自選",
      confidence_level: "--",
      ideal_buy: null,
      stop_loss: null,
      take_profit: null,
      one_sentence: "網頁即時新增追蹤；點上方「複製 STOCK_LIST」可同步到雲端 AI 排程。",
      mops_count: 0,
      mops_latest_title: null,
      model_used: "網頁自選(CNYES即時)",
      yahoo_url: "https://tw.stock.yahoo.com/quote/" + full,
      twse_url: "https://mis.twse.com.tw/",
      mops_url: "https://mops.twse.com.tw/",
      is_local_added: true
    }};
  }}

  function rebuildWatchlistAndFlags() {{
    var removedSet = {{}};
    localWlRemoved.forEach(function(b) {{ removedSet[b] = true; }});
    var merged = [];
    var seen = {{}};

    INITIAL_CLOUD_WL.forEach(function(it) {{
      var b = normBaseCode(it.base_code || it.stock_code);
      if (!b || removedSet[b] || seen[b]) return;
      seen[b] = true;
      var clone = Object.assign({{}}, it);
      if (Array.isArray(localWlGroups[b])) {{
        clone.radar_groups = dedupeStrings(localWlGroups[b]);
      }} else {{
        clone.radar_groups = dedupeStrings(it.radar_groups || []);
      }}
      merged.push(clone);
    }});

    localWlAdded.forEach(function(rec) {{
      var b = normBaseCode(rec.base_code || rec.stock_code);
      if (!b || removedSet[b] || seen[b]) return;
      seen[b] = true;
      var entry = buildWatchlistEntryFromCode(rec.stock_code, rec.stock_name);
      if (rec.price != null) entry.price = rec.price;
      if (rec.change_pct != null) entry.change_pct = rec.change_pct;
      if (rec.stock_name && entry.stock_name === b) entry.stock_name = rec.stock_name;
      if (rec.dt_hydrated && typeof rec.dt_hydrated === "object") {{
        Object.assign(entry, rec.dt_hydrated);
      }}
      entry.radar_groups = dedupeStrings(Array.isArray(localWlGroups[b]) ? localWlGroups[b] : (rec.radar_groups || []));
      merged.push(entry);
    }});

    DATA.watchlist_groups = getAllWatchlistGroups();
    DATA.watchlist_items = merged;
    DATA.watchlist_summary = {{
      analyzed_today: merged.filter(function(x) {{ return x.sentiment_score != null; }}).length,
      buy_count: merged.filter(function(x) {{ return x.action === "buy"; }}).length,
      hold_count: merged.filter(function(x) {{ return x.action === "hold"; }}).length,
      sell_count: merged.filter(function(x) {{ return x.action === "sell"; }}).length,
      rising_count: merged.filter(function(x) {{ return (num(x.change_pct) || 0) > 0; }}).length,
      falling_count: merged.filter(function(x) {{ return (num(x.change_pct) || 0) < 0; }}).length
    }};

    function syncFlag(arr) {{
      if (!Array.isArray(arr)) return;
      arr.forEach(function(it) {{
        var b = normBaseCode(it.base_code || it.stock_code);
        it.in_personal_watchlist = !!seen[b];
      }});
    }}
    syncFlag(DATA.top35);
    syncFlag(DATA.top100);
    syncFlag(DATA.all_items);
  }}

  function addWatchlistCodesFromInput(rawInput) {{
    var tokens = String(rawInput || "").split(/[,;\\s、]+/).map(function(s) {{ return s.trim(); }}).filter(Boolean);
    if (!tokens.length) {{
      showToast("請輸入台股代號或股名（例如 2330 或 00878）");
      return;
    }}
    var targetGroup = (state.tab === "watchlist" && state.wlGroup && state.wlGroup !== "all") ? state.wlGroup : "";
    var addedNow = [];
    var needHydrate = [];
    tokens.forEach(function(tok) {{
      var full = resolveTokenToCode(tok);
      var base = normBaseCode(full);
      if (!base) return;
      localWlRemoved = localWlRemoved.filter(function(x) {{ return x !== base; }});
      var cloudItem = INITIAL_CLOUD_WL.find(function(x) {{ return normBaseCode(x.base_code || x.stock_code) === base; }});
      var addedItem = localWlAdded.find(function(x) {{ return normBaseCode(x.base_code || x.stock_code) === base; }});
      var dual = findDualItemByBase(base);

      // Update group membership (keep existing groups + append active group if any)
      var curGroups = Array.isArray(localWlGroups[base])
        ? localWlGroups[base].slice()
        : dedupeStrings((cloudItem && cloudItem.radar_groups) || (addedItem && addedItem.radar_groups) || []);
      if (targetGroup && curGroups.indexOf(targetGroup) < 0) {{
        curGroups.push(targetGroup);
      }}
      if (curGroups.length) localWlGroups[base] = dedupeStrings(curGroups);

      if (!cloudItem && !addedItem) {{
        localWlAdded.push({{
          stock_code: dual ? dual.stock_code : full,
          base_code: base,
          stock_name: dual ? dual.stock_name : base,
          radar_groups: curGroups
        }});
        if (!dual || !Array.isArray(dual.dt_chart_bars) || dual.dt_chart_bars.length < 20) {{
          needHydrate.push(base);
        }}
      }} else if (addedItem) {{
        addedItem.radar_groups = curGroups;
        if (!addedItem.dt_hydrated) needHydrate.push(base);
      }}
      addedNow.push(base);
    }});
    if (!addedNow.length) {{
      showToast("未辨識到有效台股代號（請輸入 4~6 碼代號，例如 2330、00878）");
      return;
    }}
    saveLocalWatchlistState();
    rebuildWatchlistAndFlags();
    if (state.tab === "watchlist") {{
      state.wlFilter = "all";
      state.wlSearch = "";
      state.pinnedOnly = false;
    }}
    renderAll();
    var grpMsg = targetGroup ? ("「" + targetGroup + "」") : "自選清單";
    showToast("✓ 已加入" + grpMsg + "：" + addedNow.join(", ") + "，正在即時抓取 K 線與 DayTrader 分析…");
    refreshLiveQuotes(true);
    if (needHydrate.length) {{
      hydrateLocalStocksFromCnyes(needHydrate);
    }}
  }}

  function removeWatchlistCode(rawCode) {{
    var base = normBaseCode(rawCode);
    if (!base) return;
    var activeGroup = (state.tab === "watchlist" && state.wlGroup && state.wlGroup !== "all") ? state.wlGroup : "";
    if (activeGroup) {{
      var curItem = (DATA.watchlist_items || []).find(function(x) {{ return normBaseCode(x.base_code || x.stock_code) === base; }});
      var curGrps = dedupeStrings((curItem && curItem.radar_groups) || localWlGroups[base] || []);
      var nextGrps = curGrps.filter(function(g) {{ return g !== activeGroup; }});
      if (nextGrps.length > 0) {{
        localWlGroups[base] = nextGrps;
        localWlAdded.forEach(function(r) {{ if (normBaseCode(r.base_code || r.stock_code) === base) r.radar_groups = nextGrps; }});
        saveLocalWatchlistState();
        rebuildWatchlistAndFlags();
        renderAll();
        showToast("已將 " + base + " 移出「" + activeGroup + "」");
        return;
      }}
    }}
    delete localWlGroups[base];
    localWlAdded = localWlAdded.filter(function(x) {{ return normBaseCode(x.base_code || x.stock_code) !== base; }});
    var inCloud = INITIAL_CLOUD_WL.some(function(x) {{ return normBaseCode(x.base_code || x.stock_code) === base; }});
    if (inCloud && localWlRemoved.indexOf(base) < 0) {{
      localWlRemoved.push(base);
    }}
    saveLocalWatchlistState();
    rebuildWatchlistAndFlags();
    renderAll();
    showToast("已從網頁自選移除 " + base);
  }}

  /* === Client-Side DayTrader Analysis for Newly Added Watchlist Stocks (via CNYES CORS History) === */
  function jsEma(vals, period) {{
    if (!vals.length) return [];
    var k = 2 / (period + 1);
    var out = [vals[0]];
    for (var i = 1; i < vals.length; i++) out.push(vals[i] * k + out[i - 1] * (1 - k));
    return out;
  }}

  function computeTfFromChartBars(bars, nDays, label) {{
    if (!Array.isArray(bars) || bars.length < 2) return null;
    var closes = bars.map(function(b) {{ return Number(b[4]); }});
    var lastC = closes[closes.length - 1];
    if (!(lastC > 0)) return null;
    var winLen = Math.min(nDays, bars.length);
    var win = bars.slice(bars.length - winLen);
    var refC = bars.length > nDays ? Number(bars[bars.length - nDays - 1][4]) : (Number(win[0][1]) || Number(win[0][4]));
    var ret = refC > 0 ? Number((((lastC / refC) - 1) * 100).toFixed(2)) : 0;
    var aggO = Number(win[0][1]);
    var aggH = Math.max.apply(null, win.map(function(b) {{ return Number(b[2]); }}));
    var aggL = Math.min.apply(null, win.map(function(b) {{ return Number(b[3]); }}));
    var bias = null;
    if (nDays >= 2 && closes.length >= nDays) {{
      var sumN = 0;
      for (var i = closes.length - nDays; i < closes.length; i++) sumN += closes[i];
      var maN = sumN / nDays;
      if (maN > 0) bias = Number((((lastC - maN) / maN) * 100).toFixed(2));
    }} else if (nDays === 1 && closes.length >= 5) {{
      var s5 = 0;
      for (var j = closes.length - 5; j < closes.length; j++) s5 += closes[j];
      var ma5 = s5 / 5;
      if (ma5 > 0) bias = Number((((lastC - ma5) / ma5) * 100).toFixed(2));
    }}
    var ema12 = jsEma(closes, 12), ema26 = jsEma(closes, 26);
    var dif = ema12.map(function(v, i) {{ return v - ema26[i]; }});
    var dea = jsEma(dif, 9);
    var hist = dif.map(function(v, i) {{ return v - dea[i]; }});
    var hNow = hist[hist.length - 1], hPrev = hist.length >= 2 ? hist[hist.length - 2] : hNow;
    if (nDays > 5) {{
      var sub = Math.max(2, Math.min(hist.length, Math.floor(nDays / 4)));
      var sNow = 0, sPrev = 0, prevCnt = 0;
      for (var a = hist.length - sub; a < hist.length; a++) sNow += hist[a];
      hNow = sNow / sub;
      for (var b = Math.max(0, hist.length - 2 * sub); b < hist.length - sub; b++) {{ sPrev += hist[b]; prevCnt++; }}
      hPrev = prevCnt ? (sPrev / prevCnt) : hNow;
    }}
    var macdNorm = Number(((hNow / lastC) * 100).toFixed(3));
    var trapWin = bars.slice(Math.max(0, bars.length - Math.max(nDays, 20)));
    var totV = 0, abvV = 0;
    trapWin.forEach(function(b) {{
      var typ = (Number(b[2]) + Number(b[3]) + Number(b[4])) / 3;
      var w = Math.max(1, Number(b[5]) || 1);
      totV += w;
      if (typ > lastC * 1.003) abvV += w;
    }});
    var trapped = totV > 0 ? Math.round((abvV / totV) * 100) : 0;
    var sumV = 0;
    win.forEach(function(b) {{ sumV += Number(b[5]) || 0; }});
    return {{
      label: label,
      days: nDays,
      ret: ret,
      o: Number(aggO.toFixed(2)),
      h: Number(aggH.toFixed(2)),
      l: Number(aggL.toFixed(2)),
      c: Number(lastC.toFixed(2)),
      bias: bias,
      macd: macdNorm,
      macd_up: hNow >= hPrev,
      trapped: trapped,
      vol_lots: Math.round(sumV / win.length)
    }};
  }}

  function analyzeChartBarsClientSide(bars) {{
    if (!Array.isArray(bars) || bars.length < 15) return null;
    var closes = bars.map(function(b) {{ return Number(b[4]); }});
    var lastC = closes[closes.length - 1];
    var prevC = closes[closes.length - 2];
    var chg = prevC > 0 ? Number((((lastC / prevC) - 1) * 100).toFixed(2)) : 0;
    var ma5 = closes.slice(-5).reduce(function(a, b) {{ return a + b; }}, 0) / 5;
    var ma20 = closes.length >= 20 ? (closes.slice(-20).reduce(function(a, b) {{ return a + b; }}, 0) / 20) : ma5;
    var bias5 = ma5 > 0 ? Number((((lastC - ma5) / ma5) * 100).toFixed(2)) : 0;

    var upStreak = 0, downStreak = 0;
    for (var i = closes.length - 1; i > 0; i--) {{
      if (closes[i] > closes[i - 1]) {{ if (downStreak) break; upStreak++; }}
      else if (closes[i] < closes[i - 1]) {{ if (upStreak) break; downStreak++; }}
      else break;
    }}
    var ret5 = closes.length >= 6 ? Number((((lastC / closes[closes.length - 6]) - 1) * 100).toFixed(2)) : 0;

    // Wilder RSI14
    var gains = 0, losses = 0;
    for (var r = 1; r <= 14; r++) {{
      var d = closes[r] - closes[r - 1];
      if (d > 0) gains += d; else losses -= d;
    }}
    var ag = gains / 14, al = losses / 14;
    for (var r2 = 15; r2 < closes.length; r2++) {{
      var d2 = closes[r2] - closes[r2 - 1];
      ag = (ag * 13 + Math.max(0, d2)) / 14;
      al = (al * 13 + Math.max(0, -d2)) / 14;
    }}
    var rsi14 = al <= 1e-9 ? 100 : Number((100 - 100 / (1 + ag / al)).toFixed(1));

    // ATR14
    var trs = [];
    for (var k = Math.max(1, bars.length - 25); k < bars.length; k++) {{
      var pc = Number(bars[k - 1][4]), h = Number(bars[k][2]), l = Number(bars[k][3]);
      trs.push(Math.max(h - l, Math.abs(h - pc), Math.abs(l - pc)));
    }}
    var atr14 = trs.length ? trs.reduce(function(a, b) {{ return a + b; }}, 0) / trs.length : lastC * 0.02;
    var atrPct = Number(((atr14 / lastC) * 100).toFixed(2));

    var setups = [], setupLabels = [];
    if (closes.length >= 21) {{
      var hi20 = Math.max.apply(null, closes.slice(-21, -1));
      if (lastC > hi20) {{ setups.push("breakout_20d"); setupLabels.push("20日新高突破"); }}
      var ma20p = closes.slice(-21, -1).reduce(function(a, b) {{ return a + b; }}, 0) / 20;
      if (prevC < ma20p && lastC > ma20) {{ setups.push("reclaim_ma20"); setupLabels.push("站回月線 MA20"); }}
    }}
    var regime = (lastC > ma5 && ma5 > ma20 && downStreak === 0) ? "strong_bull"
      : (lastC > ma20 && downStreak < 2) ? "bull"
      : (lastC < ma5 && lastC < ma20 && (downStreak >= 2 || ret5 <= -3)) ? "downtrend"
      : (lastC < ma5 || lastC < ma20) ? "weak" : "range";

    var swingLow5 = Math.min.apply(null, bars.slice(-5).map(function(b) {{ return Number(b[3]); }}));
    var rawStop = Math.max(lastC - 1.5 * atr14, swingLow5 * 0.995);
    var stopPx = Number(Math.min(lastC * 0.98, Math.max(lastC * 0.925, rawStop)).toFixed(2));
    var risk = Math.max(0.05, lastC - stopPx);
    var riskPct = Number(((risk / lastC) * 100).toFixed(2));
    var targetPx = Number((lastC + 1.5 * risk).toFixed(2));
    var targetR = Number(((targetPx - lastC) / risk).toFixed(2));

    // Deterministic seeded 1,500-replay 10-day Time Machine right in browser
    var ratios = [];
    var recBars = bars.slice(-90);
    for (var m = 1; m < recBars.length; m++) {{
      var bpc = Number(recBars[m - 1][4]);
      if (bpc > 0) {{
        var tup = [Number(recBars[m][2]) / bpc, Number(recBars[m][3]) / bpc, Number(recBars[m][4]) / bpc];
        ratios.push(tup);
        if (m >= recBars.length - 25) ratios.push(tup);
      }}
    }}
    var seed = 19;
    function nextRand() {{ seed = (seed * 1664525 + 1013904223) % 4294967296; return seed / 4294967296; }}
    var REPLAYS = 1500, nT = 0, nS = 0, nG = 0, rSum = 0, endC = [];
    var bandCols = [];
    for (var dIdx = 0; dIdx <= 10; dIdx++) bandCols.push([]);
    for (var rep = 0; rep < REPLAYS; rep++) {{
      var px = lastC, oc = null;
      if (rep < 400) bandCols[0].push(px);
      for (var step = 1; step <= 10; step++) {{
        var rBar = ratios[Math.floor(nextRand() * ratios.length)];
        if (!oc) {{
          if (px * rBar[1] <= stopPx) oc = "stop";
          else if (px * rBar[0] >= targetPx) oc = "target";
        }}
        px = px * rBar[2];
        if (rep < 400) bandCols[step].push(px);
      }}
      endC.push(px);
      if (oc === "target") {{ nT++; nG++; rSum += targetR; }}
      else if (oc === "stop") {{ nS++; rSum -= 1; }}
      else {{ if (px > lastC) nG++; rSum += (px - lastC) / risk; }}
    }}
    endC.sort(function(a, b) {{ return a - b; }});
    var pT = Number((nT / REPLAYS).toFixed(4)), pS = Number((nS / REPLAYS).toFixed(4));
    var pN = Math.max(0, Number((1 - pT - pS).toFixed(4))), pG = Number((nG / REPLAYS).toFixed(4));
    var avgR = Number((rSum / REPLAYS).toFixed(3));
    var decided = pT + pS;
    var be = 1 / (1 + targetR);
    var share = decided > 0 ? pT / decided : be;
    var edgePct = Number(((share - be) * 100).toFixed(1));
    var vTier = Math.abs(share - be) < 0.05 ? "coin_flip" : (share - be >= 0.15 ? "strong_target" : (share - be > 0 ? "lean_target" : (share - be <= -0.15 ? "strong_stop" : "lean_stop")));
    var vLbl = {{ strong_target: "強勢偏目標", lean_target: "偏多目標", coin_flip: "接近損益兩平", lean_stop: "偏空停損", strong_stop: "高風險停損" }}[vTier];
    var bands = bandCols.map(function(col) {{
      col.sort(function(a, b) {{ return a - b; }});
      return [0.05, 0.25, 0.5, 0.75, 0.95].map(function(q) {{ return Number(col[Math.min(col.length - 1, Math.floor(q * col.length))].toFixed(2)); }});
    }});

    var blocks = [], warns = [];
    if (regime === "downtrend") blocks.push("跌破 MA5 與 MA20 呈弱勢空頭，禁止逆勢接刀");
    else if (downStreak >= 3) blocks.push("日線已連跌 " + downStreak + " 日尚未止穩");
    if (ret5 <= -6) blocks.push("近 5 日跌幅達 " + ret5.toFixed(1) + "%，短線動能疲弱");
    if (vTier === "strong_stop" || avgR <= -0.15) blocks.push("時光機回測負期望值（均R " + avgR.toFixed(2) + "）");
    else if (vTier === "lean_stop" || avgR < -0.02) warns.push("時光機模擬略偏停損（均R " + avgR.toFixed(2) + "）");
    if (bias5 > 8) warns.push("MA5 正乖離過熱（+" + bias5.toFixed(1) + "%）");

    var verdict = blocks.length ? "BLOCK" : (warns.length ? "WARN" : "PASS");
    var entryStatus = blocks.length ? "avoid" : (setups.length ? "triggered" : "waiting");
    var entryLabel = blocks.length ? "轉弱迴避" : (setups.length ? "已觸發進場" : "等待確認");
    var score = Math.round(Math.max(8, Math.min(92, (verdict === "PASS" ? 66 : (verdict === "WARN" ? 54 : 28)) + avgR * 20 + (setups.length ? 8 : 0))));
    if (verdict === "BLOCK") score = Math.min(score, 44);

    var tfs = {{}};
    TF_OPTIONS.forEach(function(o) {{
      var tf = computeTfFromChartBars(bars, o.days, o.label);
      if (tf) tfs[o.key] = tf;
    }});

    return {{
      price: Number(lastC.toFixed(2)),
      change_pct: chg,
      bias_ma5: bias5,
      sparkline: closes.slice(-10).map(function(v) {{ return Number(v.toFixed(2)); }}),
      dt_chart_bars: bars.slice(-155),
      dt_timeframes: tfs,
      dt_rsi14: rsi14,
      dt_atr14: Number(atr14.toFixed(2)),
      dt_atr_pct: atrPct,
      dt_down_streak: downStreak,
      dt_up_streak: upStreak,
      dt_ret_5d_pct: ret5,
      dt_trend_regime: regime,
      dt_setups: setups,
      dt_setup_labels: setupLabels,
      dt_entry_status: entryStatus,
      dt_entry_label: entryLabel,
      dt_entry_reason: setups.length ? ("觸發型態：" + setupLabels.join(" + ")) : (blocks.length ? blocks[0] : "即時 CNYES 歷史 K 線分析完成"),
      dt_risk_verdict: verdict,
      dt_risk_label: verdict === "PASS" ? "✅ 風控通過" : (verdict === "WARN" ? "⚠️ 警示觀察" : "⛔ 風控擋下"),
      dt_block_reasons: blocks,
      dt_warn_reasons: warns,
      dt_plan: {{ valid: true, horizon: "swing_10d", entry: Number(lastC.toFixed(2)), stop: stopPx, target: targetPx, risk_per_share: Number(risk.toFixed(2)), risk_pct: riskPct, target_r: targetR, flat_by: "10交易日波段" }},
      dt_tm: {{
        mode: "swing_daily",
        mode_label: "波段10日時光機 (即時1,500次)",
        replays: REPLAYS,
        horizon_label: "未來 10 交易日",
        p_target: pT,
        p_stop: pS,
        p_neither: pN,
        p_green: pG,
        avg_R: avgR,
        r_at_target: targetR,
        edge_pct: edgePct,
        verdict_tier: vTier,
        verdict_label: vLbl,
        verdict_text: vLbl + "：即時 1,500 次模擬先達標 " + (pT * 100).toFixed(1) + "% vs 先停損 " + (pS * 100).toFixed(1) + "%（均R " + (avgR > 0 ? "+" : "") + avgR.toFixed(2) + "）",
        median_close: Number(endC[Math.floor(endC.length * 0.5)].toFixed(2)),
        p5_close: Number(endC[Math.floor(endC.length * 0.05)].toFixed(2)),
        p95_close: Number(endC[Math.floor(endC.length * 0.95)].toFixed(2)),
        bands: bands,
        history: {{}}
      }},
      dt_primary_score: score,
      dt_final_score: score,
      sentiment_score: score,
      action: verdict === "BLOCK" ? "sell" : (score >= 66 ? "buy" : "hold"),
      action_label: verdict === "BLOCK" ? "風控迴避" : (score >= 66 ? "偏多布局" : "觀察等待"),
      ideal_buy: Number(lastC.toFixed(2)),
      stop_loss: stopPx,
      take_profit: targetPx,
      risk_reward_ratio: targetR,
      one_sentence: "網頁即時補齊 CNYES 160日 K 線與 DayTrader 時光機分析；點「複製 STOCK_LIST」可納入雲端排程。",
      model_used: "網頁即時 DayTrader"
    }};
  }}

  async function hydrateLocalStocksFromCnyes(bases) {{
    if (!Array.isArray(bases) || !bases.length) return;
    var nowSec = Math.floor(Date.now() / 1000);
    var oldSec = nowSec - 260 * 86400;
    var doneNames = [];
    for (var i = 0; i < bases.length; i++) {{
      var b = normBaseCode(bases[i]);
      if (!b) continue;
      try {{
        var url = LIVE_HISTORY_API_BASE + "?symbol=" + encodeURIComponent("TWS:" + b + ":STOCK") + "&resolution=D&from=" + nowSec + "&to=" + oldSec;
        var resp = await fetch(url);
        if (!resp.ok) continue;
        var payload = await resp.json();
        var d = payload && payload.data;
        if (!d || !Array.isArray(d.t) || d.t.length < 15) continue;
        // CNYES returns newest first -> reverse to chronological order
        var bars = [];
        for (var idx = d.t.length - 1; idx >= 0; idx--) {{
          var c = Number(d.c[idx]);
          if (!(c > 0)) continue;
          var dt = new Date(Number(d.t[idx]) * 1000 + 8 * 3600 * 1000);
          var mmdd = String(dt.getUTCMonth() + 1).padStart(2, "0") + "-" + String(dt.getUTCDate()).padStart(2, "0");
          bars.push([
            mmdd,
            Number((Number(d.o[idx]) || c).toFixed(2)),
            Number((Number(d.h[idx]) || c).toFixed(2)),
            Number((Number(d.l[idx]) || c).toFixed(2)),
            Number(c.toFixed(2)),
            Math.round((Number(d.v[idx]) || 0) / 1000)
          ]);
        }}
        var analyzed = analyzeChartBarsClientSide(bars);
        if (!analyzed) continue;
        localWlAdded.forEach(function(rec) {{
          if (normBaseCode(rec.base_code || rec.stock_code) === b) {{
            rec.price = analyzed.price;
            rec.change_pct = analyzed.change_pct;
            rec.dt_hydrated = analyzed;
            doneNames.push((rec.stock_name && rec.stock_name !== b ? (rec.stock_name + " ") : "") + b);
          }}
        }});
      }} catch (e) {{}}
    }}
    if (doneNames.length) {{
      saveLocalWatchlistState();
      rebuildWatchlistAndFlags();
      renderAll();
      showToast("✅ 已完成即時 K 線與時光機分析：" + doneNames.join(", "));
    }}
  }}

  function toggleWatchlistCode(rawCode) {{
    var base = normBaseCode(rawCode);
    var exists = (DATA.watchlist_items || []).some(function(x) {{ return normBaseCode(x.base_code || x.stock_code) === base; }});
    if (exists) {{
      removeWatchlistCode(rawCode);
    }} else {{
      addWatchlistCodesFromInput(rawCode);
    }}
  }}

  function copyWatchlistStockList() {{
    var codes = (DATA.watchlist_items || []).map(function(x) {{ return x.stock_code; }}).filter(Boolean);
    var text = codes.join(",");
    if (navigator.clipboard && navigator.clipboard.writeText) {{
      navigator.clipboard.writeText(text).then(function() {{
        showToast("📋 已複製 " + codes.length + " 檔 STOCK_LIST，可直接貼到 GitHub Variables！");
      }}).catch(function() {{
        window.prompt("請複製以下 STOCK_LIST：", text);
      }});
    }} else {{
      window.prompt("請複製以下 STOCK_LIST：", text);
    }}
  }}

  /* === Filtering & Sorting === */
  /* Industry tag subset: that industry's Top 35初篩名單 rows that DSA
     actually analyzed (present in all_items), matched by base code so a
     stale .TW/.TWO twin can never slip in. Returns all_items objects so
     every filter/sort field is available. */
  function industryTagSubset(tag) {{
    var rows = (DATA.industry_top_picks && DATA.industry_top_picks[tag]) || [];
    var byBase = {{}};
    (Array.isArray(DATA.all_items) ? DATA.all_items : []).forEach(function(it) {{
      var b = normBaseCode(it.base_code || it.stock_code);
      if (b && !byBase[b]) byBase[b] = it;
    }});
    var out = [];
    rows.forEach(function(r) {{
      var b = normBaseCode(r.base_code || r.code || r.stock_code);
      if (b && byBase[b]) out.push(byBase[b]);
    }});
    return out;
  }}

  function getDualBaseList() {{
    /* An active industry tag replaces the base list with that industry's
       Top 35 DSA-analyzed subset; the scope selector then narrows within
       the subset (scope "all" keeps the whole subset). */
    if (state.dualIndustryTag && state.dualIndustryTag !== "all") {{
      var sub = industryTagSubset(state.dualIndustryTag);
      if (state.dualScope === "top35") {{
        var t35 = {{}};
        (DATA.top35 || []).forEach(function(it) {{ t35[normBaseCode(it.base_code || it.stock_code)] = true; }});
        return sub.filter(function(it) {{ return !!t35[normBaseCode(it.base_code || it.stock_code)]; }});
      }}
      if (state.dualScope === "top100") {{
        var t100 = {{}};
        (DATA.top100 || []).forEach(function(it) {{ t100[normBaseCode(it.base_code || it.stock_code)] = true; }});
        return sub.filter(function(it) {{ return !!t100[normBaseCode(it.base_code || it.stock_code)]; }});
      }}
      if (state.dualScope === "radar100") {{
        return sub.filter(function(it) {{ return !!it.in_radar; }});
      }}
      return sub;
    }}
    if (state.dualScope === "top35") return Array.isArray(DATA.top35) ? DATA.top35 : [];
    if (state.dualScope === "top100") return Array.isArray(DATA.top100) ? DATA.top100 : [];
    if (state.dualScope === "radar100") return (Array.isArray(DATA.all_items) ? DATA.all_items : []).filter(function(it) {{ return !!it.in_radar; }});
    return combinedItems();
  }}

  function isPinnedCode(rawCode) {{
    var b = normBaseCode(rawCode);
    return !!b && pinnedCodes.indexOf(b) >= 0;
  }}

  function savePinnedCodes() {{
    try {{ localStorage.setItem(LS_PINNED_KEY, JSON.stringify(pinnedCodes)); }} catch (e) {{}}
  }}

  function togglePinCode(rawCode) {{
    var b = normBaseCode(rawCode);
    if (!b) return;
    var idx = pinnedCodes.indexOf(b);
    if (idx >= 0) {{
      pinnedCodes.splice(idx, 1);
      showToast("已解除鎖定 " + b);
    }} else {{
      pinnedCodes.unshift(b);
      showToast("📌 已鎖定置頂 " + b + "（共 " + pinnedCodes.length + " 檔排列比較）");
    }}
    savePinnedCodes();
    renderToolbar();
    renderContent();
    if (state.detailCode && normBaseCode(state.detailCode) === b) {{
      renderDetailPane(true);
    }}
  }}

  function getTfObj(it, tfKey) {{
    var key = tfKey || state.tfKey || "7d";
    var tfs = it && it.dt_timeframes;
    if (tfs && tfs[key]) return tfs[key];
    // Dynamically compute exact trading-day horizon from dt_chart_bars if available
    if (it && Array.isArray(it.dt_chart_bars) && it.dt_chart_bars.length >= 2 && TF_DAYS_MAP[key]) {{
      var dyn = computeTfFromChartBars(it.dt_chart_bars, TF_DAYS_MAP[key], TF_LABEL_MAP[key] || key);
      if (dyn) {{
        if (!it.dt_timeframes) it.dt_timeframes = {{}};
        it.dt_timeframes[key] = dyn;
        return dyn;
      }}
    }}
    // Graceful fallback if timeframe missing on locally added stock
    var chg = num(it && it.change_pct);
    var bias = num(it && (it.bias_ma5 != null ? it.bias_ma5 : it.dsa_bias_ma5));
    return {{
      label: TF_LABEL_MAP[key] || key,
      ret: chg,
      o: num(it && it.price),
      h: num(it && it.price),
      l: num(it && it.price),
      c: num(it && it.price),
      bias: bias,
      macd: null,
      macd_up: false,
      trapped: null,
      vol_lots: num(it && it.volume_lots)
    }};
  }}

  function getSortMetricValue(it, col) {{
    var tf = getTfObj(it, state.tfKey);
    var tm = it.dt_tm || {{}};
    var plan = it.dt_plan || {{}};
    if (col === "code") return String(it.base_code || it.stock_code || "");
    if (col === "price") return num(it.price);
    if (col === "tf_ret") return num(tf.ret);
    if (col === "tf_macd") return num(tf.macd);
    if (col === "tf_bias") return num(tf.bias);
    if (col === "trapped") return num(tf.trapped);
    if (col === "pe") return num(it.pe_ratio != null ? it.pe_ratio : it.radar_pe);
    if (col === "inst") {{
      var f = num(it.radar_foreign_5d != null ? it.radar_foreign_5d : it.foreign_net_lots);
      var t = num(it.radar_trust_5d != null ? it.radar_trust_5d : it.trust_net_lots);
      return (f === null && t === null) ? null : ((f || 0) + (t || 0));
    }}
    if (col === "tm_ev") return num(tm.avg_R);
    if (col === "tm_win") return num(tm.p_target);
    if (col === "rr") return num(plan.target_r != null ? plan.target_r : it.risk_reward_ratio);
    if (col === "radar") return num(it.radar_score);
    if (col === "dsa") return num(it.dsa_aux_score != null ? it.dsa_aux_score : (it.dsa_score != null ? it.dsa_score : it.sentiment_score));
    if (col === "chg") return num(it.change_pct);
    return num(it.dt_final_score != null ? it.dt_final_score : (it.consensus_score != null ? it.consensus_score : it.sentiment_score));
  }}

  function sortItemsWithPins(list, sortCol, sortDir) {{
    var col = sortCol || state.sortCol || "score";
    var dir = sortDir === "asc" ? 1 : -1;
    var vRank = {{ PASS: 3, WARN: 2, BLOCK: 1 }};
    return list.slice().sort(function(a, b) {{
      var pa = isPinnedCode(a.base_code || a.stock_code) ? 1 : 0;
      var pb = isPinnedCode(b.base_code || b.stock_code) ? 1 : 0;
      if (pb !== pa) return pb - pa;
      if (col === "code") {{
        return dir * String(a.base_code || "").localeCompare(String(b.base_code || ""));
      }}
      if (col === "score" && dir === -1) {{
        var va = vRank[a.dt_risk_verdict] || 0, vb = vRank[b.dt_risk_verdict] || 0;
        if (vb !== va) return vb - va;
      }}
      var ma = getSortMetricValue(a, col);
      var mb = getSortMetricValue(b, col);
      if (ma === null && mb === null) return 0;
      if (ma === null) return 1;
      if (mb === null) return -1;
      if (ma !== mb) return dir * (ma - mb);
      return (num(b.dt_final_score) || -1) - (num(a.dt_final_score) || -1);
    }});
  }}

  function getFilteredDualItems() {{
    var list = getDualBaseList().slice();
    if (state.pinnedOnly) {{
      list = list.filter(function(it) {{ return isPinnedCode(it.base_code || it.stock_code); }});
    }}
    var q = state.dualSearch.trim().toLowerCase();
    if (q) {{
      list = list.filter(function(it) {{
        return String(it.stock_code || "").toLowerCase().indexOf(q) >= 0 ||
          String(it.stock_name || "").toLowerCase().indexOf(q) >= 0 ||
          String(it.radar_industry || "").toLowerCase().indexOf(q) >= 0;
      }});
    }}
    if (state.dualIndustry !== "all") {{
      list = list.filter(function(it) {{ return (it.radar_industry || "") === state.dualIndustry; }});
    }}
    if (state.dualFilter === "pass") list = list.filter(function(it) {{ return it.dt_risk_verdict === "PASS" && !it.is_disposal; }});
    else if (state.dualFilter === "triggered") list = list.filter(function(it) {{ return it.dt_entry_status === "triggered"; }});
    else if (state.dualFilter === "has_setup") list = list.filter(function(it) {{ return Array.isArray(it.dt_setups) && it.dt_setups.length > 0; }});
    else if (state.dualFilter === "pos_ev") list = list.filter(function(it) {{ return it.dt_tm && num(it.dt_tm.avg_R) !== null && num(it.dt_tm.avg_R) > 0; }});
    else if (state.dualFilter === "tm_edge") list = list.filter(function(it) {{ return it.dt_tm && num(it.dt_tm.edge_pct) !== null && num(it.dt_tm.edge_pct) >= 5; }});
    else if (state.dualFilter === "warn") list = list.filter(function(it) {{ return it.dt_risk_verdict === "WARN" && !it.is_disposal; }});
    else if (state.dualFilter === "block") list = list.filter(function(it) {{ return it.dt_risk_verdict === "BLOCK" || it.is_disposal; }});
    else if (state.dualFilter === "nodata") list = list.filter(function(it) {{ return !it.dt_risk_verdict && !it.is_disposal; }});
    else if (state.dualFilter === "sdl_bull") list = list.filter(function(it) {{ return it.san_dao_liu && it.san_dao_liu.formation === "bull"; }});
    else if (state.dualFilter === "sdl_bear") list = list.filter(function(it) {{ return it.san_dao_liu && it.san_dao_liu.formation === "bear"; }});
    else if (state.dualFilter === "sdl_tangled") list = list.filter(function(it) {{ return it.san_dao_liu && it.san_dao_liu.formation === "tangled"; }});
    else if (state.dualFilter === "sdl_insufficient") list = list.filter(function(it) {{ return !it.san_dao_liu || !it.san_dao_liu.formation || it.san_dao_liu.formation === "insufficient"; }});
    else if (state.dualFilter === "bobo") list = list.filter(function(it) {{ return it.bo_bo_cao && it.bo_bo_cao.eligible === true; }});
    else if (state.dualFilter === "orange") list = list.filter(function(it) {{ return !!it.orange_highlight; }});
    else if (state.dualFilter === "near_orange") list = list.filter(function(it) {{ return Number(it.orange_score || 0) >= 4; }});
    else if (state.dualFilter === "s_consensus") list = list.filter(function(it) {{ return it.consensus_tier === "s_consensus"; }});
    else if (state.dualFilter === "inst_buy") list = list.filter(function(it) {{ return Number(it.inst_streak_days || 0) >= 2; }});
    else if (state.dualFilter === "inst_sell") list = list.filter(function(it) {{ return Number(it.inst_streak_days || 0) <= -2; }});
    else if (state.dualFilter === "rr1") list = list.filter(function(it) {{ return num(it.risk_reward_ratio) !== null && num(it.risk_reward_ratio) > 1.0; }});
    else if (state.dualFilter === "watchlist") list = list.filter(function(it) {{ return !!it.in_personal_watchlist; }});

    var mappedCol = state.sortCol;
    if (state.dualSort !== "daytrader" && mappedCol === "score") {{
      mappedCol = state.dualSort;
    }}
    return sortItemsWithPins(list, mappedCol, state.sortDir);
  }}

  function getWatchlistByActiveGroup() {{
    var list = (Array.isArray(DATA.watchlist_items) ? DATA.watchlist_items : []).slice();
    if (state.wlGroup && state.wlGroup !== "all") {{
      list = list.filter(function(it) {{
        return Array.isArray(it.radar_groups) && it.radar_groups.indexOf(state.wlGroup) >= 0;
      }});
    }}
    return list;
  }}

  function getFilteredWatchlistItems() {{
    var list = getWatchlistByActiveGroup();
    if (state.pinnedOnly) {{
      list = list.filter(function(it) {{ return isPinnedCode(it.base_code || it.stock_code); }});
    }}
    var q = state.wlSearch.trim().toLowerCase();
    if (q) {{
      list = list.filter(function(it) {{
        return String(it.stock_code || "").toLowerCase().indexOf(q) >= 0 ||
          String(it.stock_name || "").toLowerCase().indexOf(q) >= 0;
      }});
    }}
    if (state.wlFilter === "pass") list = list.filter(function(it) {{ return it.dt_risk_verdict === "PASS"; }});
    else if (state.wlFilter === "triggered") list = list.filter(function(it) {{ return it.dt_entry_status === "triggered"; }});
    else if (state.wlFilter === "warn") list = list.filter(function(it) {{ return it.dt_risk_verdict === "WARN"; }});
    else if (state.wlFilter === "block") list = list.filter(function(it) {{ return it.dt_risk_verdict === "BLOCK"; }});
    else if (state.wlFilter === "pos_ev") list = list.filter(function(it) {{ return it.dt_tm && num(it.dt_tm.avg_R) !== null && num(it.dt_tm.avg_R) > 0; }});
    else if (state.wlFilter === "buy") list = list.filter(function(it) {{ return it.action === "buy"; }});
    else if (state.wlFilter === "hold") list = list.filter(function(it) {{ return it.action === "hold"; }});
    else if (state.wlFilter === "sell") list = list.filter(function(it) {{ return it.action === "sell"; }});
    else if (state.wlFilter === "up") list = list.filter(function(it) {{ return (num(it.change_pct) || 0) > 0; }});
    else if (state.wlFilter === "down") list = list.filter(function(it) {{ return (num(it.change_pct) || 0) < 0; }});
    else if (state.wlFilter === "mops") list = list.filter(function(it) {{ return Number(it.mops_count || 0) > 0; }});
    return sortItemsWithPins(list, state.sortCol, state.sortDir);
  }}

  /* === Low Zone (TAIFEX PCR + VIX) + SanDaoLiu (60m) + Action Lists === */
  /* 三刀流 colors are fixed by the framework: 張飛 20MA blue, 關羽 60MA green, 劉備 240MA orange.
     TW session: 240MA on 60m bars ≈ 53-60 trading days ≈ 季線. */
  function lowZoneKpiCards() {{
    var lz = DATA.low_zone || {{}};
    var status = lz.status || "insufficient_data";
    var label = lz.status_label || "資料不足";
    var ma5 = num(lz.pcr_5d_ma);
    var day = num(lz.pcr_day);
    var vix = num(lz.vix);
    var sub = "TAIFEX PCR 5日均 " + (ma5 !== null ? ma5.toFixed(2) : "--") +
      " / 單日 " + (day !== null ? day.toFixed(2) : "--") +
      " · VIX " + (vix !== null ? vix.toFixed(1) : "缺資料");
    if (lz.thresholds_provisional) sub += " · 門檻暫定，待校準";
    if (lz.not_validated) sub += " · 尚未驗證，不得單獨作為買進依據";
    var valCls = "";
    var isOrange = false;
    if (status === "capitulation_day") valCls = "tw-up";
    else if (status === "panic_zone") isOrange = true;
    /* MaTuiTui KPI: no live futures/TXO feed exists, so the value is
       always 待即時報價; a limit-down day (if any) is noted in the sub. */
    var mtt = (DATA.ma_xinfa && DATA.ma_xinfa.ma_tui_tui) || {{}};
    var mxSub = "招式 A 價差 · 招式 B 跌停 Put";
    if (mtt.limit_down_day) mxSub += " · " + (mtt.limit_down_date || "") + " 出現過跌停日";
    return kpiCard("📉 低位區", label, sub, valCls, isOrange) +
      kpiCard("🛒 一鍵選 / 一鍵賣", (DATA.buy_list || []).length + " / " + (DATA.sell_list || []).length,
        "全池 " + combinedItems().length + " 檔 · 買進須三層全過 · 賣出任一觸發即入選，非 verdict 加總", "", false) +
      kpiCard("🐑 馬推推", mtt.status || "待即時報價", mxSub, "", false);
  }}

  /* === Ma Xinfa (馬克羊心法) market strip: MaTuiTui monitor card + BoBoCao gate === */
  function renderMaXinfa() {{
    var el = document.getElementById("ma-xinfa-strip");
    if (!el) return;
    var mx = DATA.ma_xinfa || {{}};
    var mtt = mx.ma_tui_tui || {{}};
    var mg = mx.margin || {{}};
    var head = '<div class="ma-xinfa-head"><span class="ma-xinfa-title">🐑 馬推推 · 事件套利監控</span>' +
      '<span class="badge b-muted">' + escHtml(mtt.status || "待即時報價") + '</span></div>';
    var body = '<div class="ma-xinfa-body">' +
      '<div class="ma-line">' + escHtml(mtt.trigger_a || "招式 A｜價差套利：大台／小台／微台同標的，正常價差極小；某規格貴出 50～60 點等不合理價差時，等量反向、沖銷釋放保證金、可重複循環。") + '</div>' +
      '<div class="ma-line">' + escHtml(mtt.trigger_b || "招式 B｜跌停 Put：台指期跌停／接近跌停時，履約價低於次日跌停價的 Put 規則上必歸零；造市商定價失靈時報價可達 10 點／500 元至 800 元以上，賣出賺權利金。") + '</div>' +
      '<div class="ma-line">' + escHtml(mtt.feed_note || "待即時報價：期貨各規格買賣價、TXO 各履約價報價尚未接入，本卡不顯示即時觸發訊號。") + '</div>' +
      '<div class="ma-line">' + escHtml(mtt.limit_down_line || "大盤日資料不足，無法判定是否出現過跌停日。") + '</div>';
    var ratio = num(mg.maintenance_ratio);
    var chg = num(mg.margin_5d_change_pct);
    var gateLine;
    if (ratio !== null && chg !== null) {{
      gateLine = "🌊 波波操市場閘門：大盤融資維持率 " + ratio.toFixed(2) + "%（＜130%為通過）" +
        " · 融資餘額 5 日 " + (chg >= 0 ? "+" : "") + chg.toFixed(1) + "%（減少 ≥5%為通過）" +
        " · 資料日 " + escHtml(mg.maintenance_ratio_date || mg.margin_date || "--") +
        " · 波波操符合 " + (mx.bo_bo_cao_count || 0) + " 檔";
    }} else {{
      gateLine = "🌊 波波操市場閘門：資料不足（TWSE 融資資料未取回） · 波波操符合 " + (mx.bo_bo_cao_count || 0) + " 檔";
    }}
    body += '<div class="ma-line">' + gateLine + '</div></div>';
    var risks = Array.isArray(mtt.risk_notes) && mtt.risk_notes.length ? mtt.risk_notes : [
      "招式 A 風險：交易所可能認定錯誤交易而取消；兩腿不一定同時成交。",
      "招式 B 風險：「必歸零」只對快到期 Put 成立；長到期 Put 之後幾天連續跌停仍可進價內。大量賣出有尾部風險。",
      "招式 A 在官方修復後短期難再出現。",
      "「穩賺不賠」只是暱稱，不保證獲利。"];
    var riskHtml = '<div class="ma-xinfa-risk">⚠️ ' + risks.map(function(r) {{ return escHtml(r); }}).join("<br>") +
      "<br>" + escHtml(mx.warning || "季節性與籌碼訊號是歷史傾向，不是保證。") + "</div>";
    var fullCardHtml = '<div class="ma-xinfa-card">' + head + body + riskHtml + "</div>";
    var modalBody = document.getElementById("ma-xinfa-modal-body");
    if (modalBody) modalBody.innerHTML = fullCardHtml;
    var shortGate = (ratio !== null && chg !== null)
      ? ("🌊 波波操閘門：維持率 " + ratio.toFixed(1) + "% · 5日 " + (chg >= 0 ? "+" : "") + chg.toFixed(1) + "% · 符合 " + (mx.bo_bo_cao_count || 0) + " 檔")
      : ("🌊 波波操閘門：資料不足 · 符合 " + (mx.bo_bo_cao_count || 0) + " 檔");
    el.innerHTML = '<div class="ma-xinfa-bar" data-open-ma-modal title="點擊浮動展開馬推推招式 A/B 說明、波波操條件與風險提醒">' +
      '<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">' +
        '<strong>🐑 馬推推</strong>' +
        '<span class="badge b-muted">' + escHtml(mtt.status || "待即時報價") + '</span>' +
        '<span class="muted">｜</span>' +
        '<span class="mono" style="font-size:0.78rem;">' + shortGate + '</span>' +
      '</div>' +
      '<button type="button" class="mini-btn" data-open-ma-modal>📋 展開詳情 ▾</button>' +
    '</div>';
  }}

  function openMaXinfaModal() {{
    var m = document.getElementById("ma-xinfa-modal");
    if (m) m.classList.add("open");
  }}

  function sanDaoLiuDots() {{
    return '<span class="sdl-dots"><span class="sdl-dot" style="background:#3b82f6"></span><span class="sdl-dot" style="background:#22c55e"></span><span class="sdl-dot" style="background:#f59e0b"></span></span>';
  }}

  function boBoCaoBadge(it) {{
    var b = it.bo_bo_cao || null;
    if (!b || !b.eligible) return "";
    var title = b.title || "波波操：三層閘門全過（融資維持率＜130% 且融資餘額 5 日減少 ≥5%、12 月、低估值強剛需電子鏈，本益比與營收成長為 forward PE 代理指標）。季節性與籌碼訊號是歷史傾向，不是保證。";
    return '<span class="badge b-accent" title="' + escHtml(title) + '">🌊 波波操</span>';
  }}

  function sanDaoLiuBadge(it) {{
    var s = it.san_dao_liu || null;
    if (!s || !s.formation || s.formation === "insufficient") return "";
    // 台股慣例：多頭紅、空頭綠（與通用 pass 綠 / block 紅相反；三條均線顏色不動）。
    var badgeCls = s.formation === "bull" ? "b-up" : (s.formation === "bear" ? "b-down" : "b-muted");
    return '<span class="badge ' + badgeCls + '" title="三刀流 60m：張飛20MA 藍 / 關羽60MA 綠 / 劉備240MA 橘（台股 240MA ≈ 季線）">' +
      sanDaoLiuDots() + escHtml(s.formation_label || s.formation) + '</span>';
  }}

  /* Badges that live in the stock-name column: 三刀流, streak, entry, setup,
     plus downtrend warnings. The right side keeps only the verdict badge. */
  function nameBadgesInner(it) {{
    var parts = [];
    var sdl = sanDaoLiuBadge(it);
    if (sdl) parts.push(sdl);
    var bb = boBoCaoBadge(it);
    if (bb) parts.push(bb);
    if (Number(it.inst_streak_days || 0) <= -3) {{
      parts.push('<span class="badge sig-danger">三逃</span>');
    }} else {{
      var sb = renderStreakBadge(it);
      if (sb) parts.push(sb);
    }}
    var eb = renderEntryBadge(it);
    if (eb) parts.push(eb);
    if (Array.isArray(it.dt_setup_labels) && it.dt_setup_labels.length) {{
      parts.push('<span class="badge b-accent">' + escHtml(it.dt_setup_labels[0]) + '</span>');
    }}
    if (it.dt_trend_regime === "downtrend" || Number(it.dt_down_streak || 0) >= 3) {{
      parts.push('<span class="badge sig-danger">🔪 接刀警</span>');
    }}
    return parts.join("");
  }}

  function nameBadgesHtml(it) {{
    var inner = nameBadgesInner(it);
    return inner ? '<div class="name-badges">' + inner + '</div>' : "";
  }}

  /* Full SanDaoLiu block for the stock detail modal. Reuses it.san_dao_liu;
     never labels daily MA20/MA60 as 三刀流 (三刀流 is 60-minute K only). */
  function sanDaoLiuDetailHtml(it) {{
    var s = it.san_dao_liu || null;
    if (!s || !s.formation || s.formation === "insufficient") {{
      return '<div class="aux-box"><div class="aux-head"><span>⚔️ 三刀流（60分K）</span><span>資料不足</span></div>' +
        '<div style="font-size:0.78rem;color:var(--text-2);line-height:1.5;">60分K樣本不足，無法判斷三刀流陣型。</div></div>';
    }}
    var interp = "";
    if (s.formation === "bull") interp = "多頭排列：股價＞20MA＞60MA＞240MA，可做多（仍需符合風控與買進條件）。";
    else if (s.formation === "bear") interp = "空頭排列：股價＜20MA＜60MA＜240MA，不做多。";
    else if (s.formation === "tangled") interp = "糾結觀望：三條線糾纏，陣型未明，收兵等待。";
    var maLine = "張飛 20MA " + (s.ma20 != null ? Number(s.ma20).toFixed(2) : "--") +
      " · 關羽 60MA " + (s.ma60 != null ? Number(s.ma60).toFixed(2) : "--") +
      " · 劉備 240MA " + (s.ma240 != null ? Number(s.ma240).toFixed(2) : "--") +
      "（60分K " + (s.bars || 0) + " 根" + (s.last_bar_date ? "，截至 " + escHtml(s.last_bar_date) : "") + "）";
    return '<div class="aux-box"><div class="aux-head"><span>⚔️ 三刀流（60分K）</span><span>' + sanDaoLiuBadge(it) + '</span></div>' +
      '<div style="font-size:0.78rem;color:var(--text-2);line-height:1.5;">' + escHtml(maLine) + '<br>' + escHtml(interp) + '</div>' +
      '<div class="muted" style="font-size:0.72rem;margin-top:4px;">三刀流只在 60 分鐘 K 線上；日線 MA20／MA60 不是三刀流。</div></div>';
  }}

  /* One-click buy/sell chips for the workbench list. Look each entry up in
     the pool to reuse its san_dao_liu; chips open the right detail pane. */
  function actionListChips(list, kind) {{
    var byCode = {{}};
    (Array.isArray(DATA.all_items) ? DATA.all_items : []).concat(Array.isArray(DATA.watchlist_items) ? DATA.watchlist_items : []).forEach(function(it) {{
      var c = String(it.stock_code || "").toUpperCase();
      if (c && !byCode[c]) byCode[c] = it;
    }});
    return list.map(function(e) {{
      var detail = kind === "buy"
        ? escHtml((e.reasons || []).join("；"))
        : escHtml((e.triggers || []).join("；"));
      var sub = kind === "buy"
        ? ("停損 " + (e.stop_loss != null ? Number(e.stop_loss).toFixed(2) : "--") + " · 目標 " + (e.target != null ? Number(e.target).toFixed(2) : "--") + " · 風報比 " + (e.risk_reward != null ? Number(e.risk_reward).toFixed(2) + "x" : "--"))
        : (e.holdings_note ? escHtml(e.holdings_note) : "");
      var src = byCode[String(e.stock_code || "").toUpperCase()];
      var sdl = src ? sanDaoLiuBadge(src) : "";
      return '<div class="action-chip row-clickable" data-open-detail="' + escHtml(e.stock_code) + '" title="' + detail + '">' +
        '<strong>' + escHtml(e.stock_name) + ' <span class="mono">' + escHtml(e.base_code || e.stock_code) + '</span></strong>' +
        '<span class="mono">' + (e.price != null ? Number(e.price).toFixed(2) : "--") + '</span>' +
        (sdl ? '<span>' + sdl + '</span>' : '<span class="muted" style="font-size:0.76rem;">三刀流：資料不足</span>') +
        '<span class="action-sub">' + detail + '</span>' +
        (sub ? '<span class="action-sub">' + sub + '</span>' : '') +
      '</div>';
    }}).join("");
  }}

  /* One-line one-click entry: two buttons with counts; clicking one opens
     the split-pane workbench (left = that list, right = detail). */
  function renderActionListsHtml() {{
    var buy = DATA.buy_list || [];
    var sell = DATA.sell_list || [];
    var lzWarn = (DATA.low_zone && DATA.low_zone.not_validated)
      ? '<span class="muted" style="font-size:0.82rem;">⚠️ 低位區訊號尚未驗證為台股底部指標，不得單獨作為買進依據。</span>' : '';
    return '<div class="action-bar">' +
      '<button type="button" class="btn action-btn" data-action-list="buy">🛒 一鍵買（全池）' + buy.length + ' 檔</button>' +
      '<button type="button" class="btn action-btn" data-action-list="sell">🚪 一鍵賣（全池）' + sell.length + ' 檔</button>' +
      lzWarn +
    '</div>';
  }}

  /* 左右分欄・專業工作台 for one-click lists: the list on the left, the
     detail pane on the right. Rendered into #content-area by renderContent. */
  function renderActionWorkbenchHtml(kind) {{
    var isBuy = kind === "buy";
    var list = isBuy ? (DATA.buy_list || []) : (DATA.sell_list || []);
    var title = isBuy ? "🛒 一鍵買（全池 · 市場＋個股＋風險三層全過）" : "🚪 一鍵賣（全池 · 任一觸發）";
    var emptyText = isBuy ? "目前無符合三層條件的買進候選（需先出現恐慌區或投降日）。" : "目前無觸發賣出條件。";
    var lzWarn = (isBuy && DATA.low_zone && DATA.low_zone.not_validated)
      ? '<div class="muted" style="font-size:0.82rem;margin-bottom:8px;">⚠️ 低位區訊號尚未驗證為台股底部指標，不得單獨作為買進依據。</div>' : '';
    return '<div style="margin-bottom:10px;display:flex;gap:8px;align-items:center;flex-wrap:wrap;">' +
      '<button type="button" class="btn" data-action-list="">← 返回列表</button>' +
      '<strong>左右分欄・專業工作台 — ' + title + ' <span class="mono">' + list.length + ' 檔</span></strong>' +
    '</div>' + lzWarn +
    (list.length ? '<div class="action-grid">' + actionListChips(list, kind) + '</div>' : '<div class="empty-state">' + emptyText + '</div>');
  }}

  /* === Render KPI Strip === */
  function renderKpis() {{
    var el = document.getElementById("kpi-strip");
    var cs = DATA.comparison_summary || {{}};
    if (state.tab === "watchlist") {{
      var grpList = getWatchlistByActiveGroup();
      var grpLabel = (state.wlGroup && state.wlGroup !== "all") ? ("（" + state.wlGroup + "）") : "";
      var gPass = grpList.filter(function(x) {{ return x.dt_risk_verdict === "PASS"; }}).length;
      var gTrig = grpList.filter(function(x) {{ return x.dt_entry_status === "triggered"; }}).length;
      var gWarn = grpList.filter(function(x) {{ return x.dt_risk_verdict === "WARN"; }}).length;
      var gBlock = grpList.filter(function(x) {{ return x.dt_risk_verdict === "BLOCK"; }}).length;
      var gPosEv = grpList.filter(function(x) {{ return x.dt_tm && num(x.dt_tm.avg_R) !== null && num(x.dt_tm.avg_R) > 0; }}).length;
      el.innerHTML =
        kpiCard("自選追蹤總數" + grpLabel, grpList.length, "已連動 Radar 群組") +
        kpiCard("✅ PASS 風控通過", gPass, "符合進場與風險紀律", "tw-up") +
        kpiCard("⚡ 已觸發型態", gTrig, "突破/旗形/ORB/站月線", "", true) +
        kpiCard("⏳ 時光機正期望", gPosEv, "10,000次模擬 均R > 0", "tw-up") +
        kpiCard("⚠️ WARN 觀察", gWarn, "需等待訊號確認") +
        kpiCard("⛔ BLOCK 攔截", gBlock, "轉弱/連跌/處置迴避", "tw-down") +
        lowZoneKpiCards();
      return;
    }}
    /* KPI numbers come from the same combinedItems()/bucketLists() the four
       bucket columns use, so every KPI equals its list length. "全池" is the
       combined universe (watchlist + all_items, deduped by stock code);
       "回測池" is the dt_covered subset with DayTrader scores. Buckets are
       a disjoint partition with disposal taking precedence (see
       bucketLists), so PASS + WARN + BLOCK + 缺資料 === 全池. */
    var combined = combinedItems();
    var bl = bucketLists(combined);
    var trigBySetup = {{}};
    bl.triggered.forEach(function(x) {{
      var s = x.dt_primary_setup || "other";
      trigBySetup[s] = (trigBySetup[s] || 0) + 1;
    }});
    var setupLabels = {{ orb: "ORB", reclaim_ma20: "收復 MA20", breakout_20d: "突破 20 日", oversold_bounce: "超跌反彈", other: "其他型態" }};
    var setupParts = Object.keys(trigBySetup).map(function(k) {{ return (setupLabels[k] || k) + " " + trigBySetup[k]; }});
    var orbAll = combined.filter(function(x) {{ return x.dt_orb && x.dt_orb.triggered; }}).length;
    var trigSub = bl.triggered.length
      ? ("全池 " + combined.length + " 檔 · " + setupParts.join(" · ") + " · 盤中 ORB 觸發共 " + orbAll + " 檔")
      : ("全池 " + combined.length + " 檔 · 目前無已觸發進場");
    /* 正期望 counts the FULL pool (same pool as its card), computed here
       from combinedItems() — never the all_items-only server count. */
    var posEv = combined.filter(function(x) {{ return x.dt_tm && num(x.dt_tm.avg_R) !== null && num(x.dt_tm.avg_R) > 0; }}).length;
    el.innerHTML =
      kpiCard("DayTrader 精選名單", (DATA.top35 || []).length, "全池 " + combined.length + " 檔 · 依風控／觸發／評分排序取前 35（非處置）· 回測池 " + (cs.dt_covered_count || (DATA.all_items || []).length) + " 檔（有 DayTrader 分數）", "", false, "top35") +
      kpiCard("✅ PASS 風控通過", bl.pass.length, "全池 " + combined.length + " 檔 · 符合風報比與趨勢紀律 · 處置股計入 BLOCK", "tw-up", false, "pass") +
      kpiCard("⚡ 已觸發進場", bl.triggered.length, trigSub, "", true, "triggered") +
      kpiCard("⏳ 時光機高勝率優勢", bl.tmEdge.length, "全池 " + combined.length + " 檔 · 勝率優勢 edge ≥ 5pp（10,000次模擬）· 全池正期望 " + posEv + " 檔", "tw-up", false, "tm_edge") +
      kpiCard("⚠️ WARN 觀察等待", bl.warn.length, "全池 " + combined.length + " 檔 · 🔥 橘框輔助 " + (cs.orange_highlight_count || 0) + " 檔 · 處置股計入 BLOCK", "", false, "warn") +
      kpiCard("⛔ BLOCK 風控攔截", bl.block.length, "全池 " + combined.length + " 檔 · 破線轉弱/處置自動擋下", "tw-down", false, "block") +
      kpiCard("📭 缺資料", bl.nodata.length, "Radar 選入，本次無回測分數", "", false, "nodata") +
      lowZoneKpiCards();
    /* Pool footnote (main tab only): how the single pool number is built. */
    var footnoteEl = document.getElementById("pool-footnote");
    if (footnoteEl) {{
      if (state.tab === "dual") {{
        var wlBases = {{}};
        (Array.isArray(DATA.watchlist_items) ? DATA.watchlist_items : []).forEach(function(x) {{ var b = normBaseCode(x.base_code || x.stock_code); if (b) wlBases[b] = true; }});
        var radarBases = {{}}, dsaOnlyBases = {{}};
        (Array.isArray(DATA.all_items) ? DATA.all_items : []).forEach(function(x) {{
          var b = normBaseCode(x.base_code || x.stock_code);
          if (!b) return;
          if (x.in_radar) radarBases[b] = true; else dsaOnlyBases[b] = true;
        }});
        footnoteEl.textContent = "全池＝自選 " + Object.keys(wlBases).length + "＋Radar 精選 " + Object.keys(radarBases).length + "＋DSA 另 " + Object.keys(dsaOnlyBases).length + "，去重後 " + combined.length;
      }} else {{
        footnoteEl.textContent = "";
      }}
    }}
    /* Clickable KPI cards: clicking one filters the dual list below to
       that exact set (scope "all" so the bucket is not scope-limited;
       the 精選名單 card switches to the Top 35 scope instead). */
    el.querySelectorAll("[data-kpi]").forEach(function(card) {{
      card.addEventListener("click", function() {{
        var key = card.getAttribute("data-kpi");
        state.tab = "dual";
        state.dualIndustryTag = "all";
        if (key === "top35") {{
          state.dualScope = "top35";
          state.dualFilter = "all";
        }} else {{
          state.dualScope = "all";
          state.dualFilter = key;
        }}
        renderAll();
      }});
    }});
  }}

  function kpiCard(label, val, sub, valCls, isOrange, kpiKey) {{
    var isMa = (label.indexOf("馬推推") >= 0);
    var extraAttr = kpiKey ? (' data-kpi="' + kpiKey + '"') : (isMa ? ' data-open-ma-modal' : '');
    var clickCls = (kpiKey || isMa) ? ' kpi-clickable' : '';
    return '<div class="kpi-card' + (isOrange ? ' orange' : '') + clickCls + '"' + extraAttr + ' title="' + escHtml(label + '：' + sub) + '">' +
      '<div class="kpi-label">' + escHtml(label) + '</div>' +
      '<div class="kpi-val mono ' + (valCls || '') + '">' + escHtml(val) + '</div>' +
      '<div class="kpi-sub">' + escHtml(sub) + '</div>' +
      '</div>';
  }}

  /* Industry tag row (mirrors Radar): official industry Top 35初篩名單.
     Compact by default (top 7 active industries + toggle button) so the
     first screen shows stocks immediately without scrolling. */
  function renderIndustryTagRow() {{
    var itp = (DATA && DATA.industry_top_picks) || {{}};
    var tags = Object.keys(itp).sort(function(a, b) {{
      var diff = industryTagSubset(b).length - industryTagSubset(a).length;
      return diff !== 0 ? diff : a.localeCompare(b);
    }});
    if (!tags.length) return "";
    var radar100n = (Array.isArray(DATA.all_items) ? DATA.all_items : []).filter(function(it) {{ return !!it.in_radar; }}).length;
    var limit = 7;
    var visibleTags = state.indExpanded ? tags : tags.slice(0, limit);
    if (!state.indExpanded && state.dualIndustryTag !== "all" && visibleTags.indexOf(state.dualIndustryTag) < 0 && itp[state.dualIndustryTag]) {{
      visibleTags = visibleTags.concat([state.dualIndustryTag]);
    }}
    var btns = '<button type="button" class="chip' + (state.dualIndustryTag === "all" ? ' active' : '') + '" data-ind-tag="all">🌐 全部精選 (' + radar100n + ')</button>' +
      visibleTags.map(function(tag) {{
        var rows = itp[tag] || [];
        var sub = industryTagSubset(tag);
        return '<button type="button" class="chip' + (state.dualIndustryTag === tag ? ' active' : '') + '" data-ind-tag="' + escHtml(tag) + '">🏷️ ' + escHtml(tag) + ' (' + sub.length + '/' + rows.length + ')</button>';
      }}).join("") +
      (tags.length > limit
        ? '<button type="button" class="chip" id="btn-toggle-ind-tags" style="border-style:dashed;">' + (state.indExpanded ? '▴ 收合產業' : ('📂 展開全部產業 (' + tags.length + ') ▾')) + '</button>'
        : '');
    return '<div class="industry-tag-row">' +
      '<div class="industry-tag-copy">全市場精選最高 100 檔，點選或展開下方官方產業標籤可切換各產業 Top 35 初篩名單</div>' +
      '<div class="chip-group">' + btns + '</div></div>';
  }}

  /* === Render Filter Toolbar === */
  function renderToolbar() {{
    var el = document.getElementById("toolbar-area");
    if (state.tab === "divergence") {{
      el.style.display = "none";
      return;
    }}
    el.style.display = "flex";
    if (state.tab === "dual") {{
      var inds = Array.isArray(DATA.available_industries) ? DATA.available_industries : [];
      var indOpts = '<option value="all">全部產業</option>' + inds.map(function(ind) {{
        return '<option value="' + escHtml(ind) + '"' + (state.dualIndustry === ind ? ' selected' : '') + '>' + escHtml(ind) + '</option>';
      }}).join("");
      el.innerHTML =
        '<div class="chip-group">' +
          '<div class="segmented">' +
            '<button type="button" class="seg-btn' + (state.dualScope === "radar100" ? ' active' : '') + '" data-scope="radar100">精選100檔</button>' +
            '<button type="button" class="seg-btn' + (state.dualScope === "top35" ? ' active' : '') + '" data-scope="top35">Top 35</button>' +
            '<button type="button" class="seg-btn' + (state.dualScope === "top100" ? ' active' : '') + '" data-scope="top100">Top 100（DSA）</button>' +
            '<button type="button" class="seg-btn' + (state.dualScope === "all" ? ' active' : '') + '" data-scope="all">全部名單</button>' +
          '</div>' +
          chipBtn("dualFilter", "all", "全部") +
          chipBtn("dualFilter", "pass", "✅ PASS 通過") +
          chipBtn("dualFilter", "warn", "⚠️ WARN 觀察") +
          chipBtn("dualFilter", "triggered", "⚡ 已觸發進場", "orange-chip") +
          chipBtn("dualFilter", "has_setup", "📈 有技術型態") +
          chipBtn("dualFilter", "pos_ev", "⏳ 時光機正期望") +
          chipBtn("dualFilter", "orange", "🔥 橘框輔助") +
          chipBtn("dualFilter", "watchlist", "⭐ 自選重疊") +
          chipBtn("dualFilter", "block", "⛔ 風控攔截") +
          chipBtn("dualFilter", "sdl_bull", "⚔️ 三刀流・多頭排列") +
          chipBtn("dualFilter", "sdl_bear", "⚔️ 三刀流・空頭排列") +
          chipBtn("dualFilter", "sdl_tangled", "⚔️ 三刀流・糾結觀望") +
          chipBtn("dualFilter", "sdl_insufficient", "⚔️ 三刀流・資料不足") +
          chipBtn("dualFilter", "bobo", "🌊 波波操") +
        '</div>' +
        renderIndustryTagRow() +
        '<div class="toolbar-right">' +
          '<select class="select" id="sel-dual-ind">' + indOpts + '</select>' +
          '<select class="select" id="sel-dual-sort">' +
            opt("daytrader", "排序：DayTrader 主評分", state.dualSort) +
            opt("tm_ev", "排序：時光機期望值 (均R)", state.dualSort) +
            opt("tm_win", "排序：先達標機率 %", state.dualSort) +
            opt("rr", "排序：風報比 R/R", state.dualSort) +
            opt("dsa", "排序：DSA AI 輔助分", state.dualSort) +
            opt("radar", "排序：Radar 體質輔助", state.dualSort) +
            opt("chg", "排序：今日漲跌幅", state.dualSort) +
          '</select>' +
          '<input type="search" class="input" id="inp-dual-search" placeholder="搜尋代號 / 股名 / 產業…" value="' + escHtml(state.dualSearch) + '" />' +
          (isRoomMode() || isWallMode() ? '' :
          '<div class="segmented">' +
            '<button type="button" class="seg-btn' + (state.dualView === "table" ? ' active' : '') + '" data-dview="table">橫式表</button>' +
            '<button type="button" class="seg-btn' + (state.dualView === "cards" ? ' active' : '') + '" data-dview="cards">卡片</button>' +
          '</div>') +
        '</div>' +
        renderTimeframeBarHtml() +
        renderBudgetBarHtml();
      bindDualToolbar();
      bindTimeframeBar();
      bindBudgetBar();
      return;
    }}
    var hasLocalDiff = localWlAdded.length > 0 || localWlRemoved.length > 0 || Object.keys(localWlGroups).length > 0;
    var wlGroups = Array.isArray(DATA.watchlist_groups) ? DATA.watchlist_groups : [];
    var allWl = Array.isArray(DATA.watchlist_items) ? DATA.watchlist_items : [];
    var addPlaceholder = (state.wlGroup && state.wlGroup !== "all")
      ? ("輸入台股代號或股名加入「" + state.wlGroup + "」（如 2330, 00878, 3231）")
      : "輸入台股代號或股名直接新增自選（如 2330, 00878, 3231）";
    var addBtnLabel = (state.wlGroup && state.wlGroup !== "all")
      ? ("＋ 加入 " + state.wlGroup)
      : "＋ 加入自選";
    var gChips = '<button type="button" class="chip' + (state.wlGroup === "all" ? ' active' : '') + '" data-wl-group="all">📋 全部 (' + allWl.length + ')</button>' +
      wlGroups.map(function(g) {{
        var cnt = allWl.filter(function(x) {{ return Array.isArray(x.radar_groups) && x.radar_groups.indexOf(g) >= 0; }}).length;
        return '<span class="wl-grp-chip-wrap">' +
          '<button type="button" class="chip' + (state.wlGroup === g ? ' active' : '') + '" data-wl-group="' + escHtml(g) + '">🏷️ ' + escHtml(g) + ' (' + cnt + ') ' +
            '<span class="wl-grp-pen" data-inline-ren-grp="' + escHtml(g) + '" title="點擊重新命名「' + escHtml(g) + '」">✏️</span>' +
          '</button>' +
        '</span>';
      }}).join("") +
      '<span class="wl-top-actions">' +
        '<button type="button" class="chip" id="btn-wl-quick-new-grp" style="border-style:dashed;">＋ 新增分組</button>' +
        '<button type="button" class="btn" id="btn-wl-toggle-batch" style="' + (state.wlBatchOpen ? 'background:var(--accent);color:#fff;border-color:var(--accent);' : 'background:var(--accent-soft);color:var(--accent);border-color:var(--accent);') + '">⚡ 批次加入／分組</button>' +
        '<button type="button" class="btn" id="btn-wl-edit-mgr" title="管理自選分組順序、改名、刪除、匯入匯出">⚙️ 管理自選股</button>' +
        '<button type="button" class="btn" id="btn-wl-sync-radar" title="同步 Radar 雲端與瀏覽器自訂分組（同源自動讀取資安概念、Chus等自訂分組）">🔄 從 Radar 同步</button>' +
        (hasLocalDiff ? '<button type="button" class="btn" id="btn-wl-reset">↺ 還原預設</button>' : '') +
      '</span>';
    var batchDrawerHtml = state.wlBatchOpen
      ? '<div class="wl-batch-drawer">' +
          '<input type="text" class="input" id="inp-wl-add" style="min-width:260px;flex:1;max-width:440px;" placeholder="' + escHtml(addPlaceholder) + '" />' +
          '<button type="button" class="btn" id="btn-wl-add" style="background:var(--accent);color:#fff;border-color:var(--accent);">' + escHtml(addBtnLabel) + '</button>' +
          '<button type="button" class="btn" id="btn-wl-copy" title="複製目前自選清單，貼到 GitHub Variables STOCK_LIST">📋 複製 STOCK_LIST</button>' +
        '</div>'
      : '';
    var groupRowHtml = '<div class="chip-group" style="width:100%;padding-bottom:6px;border-bottom:1px dashed var(--border);">' + gChips + batchDrawerHtml + '</div>';
    el.innerHTML =
      groupRowHtml +
      '<div class="chip-group">' +
        chipBtn("wlFilter", "all", "全部自選") +
        chipBtn("wlFilter", "pass", "✅ PASS 通過") +
        chipBtn("wlFilter", "triggered", "⚡ 已觸發") +
        chipBtn("wlFilter", "pos_ev", "⏳ 時光機正期望") +
        chipBtn("wlFilter", "warn", "⚠️ WARN 觀察") +
        chipBtn("wlFilter", "block", "⛔ BLOCK 攔截") +
        chipBtn("wlFilter", "mops", "📢 有重訊") +
      '</div>' +
      '<div class="toolbar-right">' +
        '<input type="search" class="input" id="inp-wl-search" placeholder="搜尋自選代號或股名…" value="' + escHtml(state.wlSearch) + '" />' +
        (isRoomMode() || isWallMode() ? '' :
        '<div class="segmented">' +
          '<button type="button" class="seg-btn' + (state.wlView === "table" ? ' active' : '') + '" data-wview="table">橫式表</button>' +
          '<button type="button" class="seg-btn' + (state.wlView === "cards" ? ' active' : '') + '" data-wview="cards">卡片</button>' +
        '</div>') +
      '</div>' +
      renderTimeframeBarHtml() +
      renderBudgetBarHtml();
    bindWatchlistToolbar();
    bindTimeframeBar();
    bindBudgetBar();
  }}

  function renderTimeframeBarHtml() {{
    var tfBtns = TF_OPTIONS.map(function(o) {{
      return '<button type="button" class="tf-btn' + (state.tfKey === o.key ? ' active' : '') + '" data-tf="' + o.key + '" title="' + o.days + ' 個營業日">' + escHtml(o.label) + '</button>' +
        (o.sepAfter ? '<span class="tf-sep" aria-hidden="true"></span>' : '');
    }}).join("");
    var pinCnt = pinnedCodes.length;
    return '<div class="tf-bar">' +
      '<div class="tf-group">' +
        '<span class="tf-lbl">⏱️ 營業日趨勢：</span>' + tfBtns +
      '</div>' +
      '<div class="tf-group">' +
        '<button type="button" class="chip' + (state.pinnedOnly ? ' active' : '') + '" id="btn-pinned-only" title="僅顯示已鎖定置頂的標的進行排列比較">📌 鎖定比較 (' + pinCnt + ')</button>' +
        (pinCnt > 0 ? '<button type="button" class="mini-btn" id="btn-clear-pins" title="清除全部鎖定">✕ 清除鎖定</button>' : '') +
      '</div>' +
    '</div>';
  }}

  function bindTimeframeBar() {{
    document.querySelectorAll("[data-tf]").forEach(function(b) {{
      b.addEventListener("click", function() {{
        state.tfKey = b.getAttribute("data-tf") || "7d";
        renderToolbar();
        renderContent();
        renderDetailPane(true);
      }});
    }});
    var poBtn = document.getElementById("btn-pinned-only");
    if (poBtn) poBtn.addEventListener("click", function() {{
      state.pinnedOnly = !state.pinnedOnly;
      renderToolbar();
      renderContent();
    }});
    var cpBtn = document.getElementById("btn-clear-pins");
    if (cpBtn) cpBtn.addEventListener("click", function() {{
      pinnedCodes = [];
      state.pinnedOnly = false;
      savePinnedCodes();
      renderToolbar();
      renderContent();
      showToast("已清除全部鎖定標的");
    }});
  }}

  function renderBudgetBarHtml() {{
    return '<div class="budget-bar">' +
      '<span>💰 <strong>部位風控試算</strong>（DayTrader Budget）：</span>' +
      '<label>總資金 NT$ <input type="number" class="budget-inp mono" id="inp-dt-budget" min="10000" step="50000" value="' + Math.round(state.budgetTwd) + '" /></label>' +
      '<label>單筆停損上限 NT$ <input type="number" class="budget-inp mono" id="inp-dt-maxloss" min="500" step="500" value="' + Math.round(state.maxLossTwd) + '" /></label>' +
      '<span class="muted">（單檔上限 35% · 保留 10% 現金緩衝，自動換算台股張數／零股）</span>' +
    '</div>';
  }}

  function bindBudgetBar() {{
    var bEl = document.getElementById("inp-dt-budget");
    var mEl = document.getElementById("inp-dt-maxloss");
    function onChange() {{
      var b = Number(bEl && bEl.value);
      var m = Number(mEl && mEl.value);
      if (Number.isFinite(b) && b >= 10000) {{
        state.budgetTwd = b;
        try {{ localStorage.setItem(LS_BUDGET_KEY, String(b)); }} catch (e) {{}}
      }}
      if (Number.isFinite(m) && m >= 500) {{
        state.maxLossTwd = m;
        try {{ localStorage.setItem(LS_MAXLOSS_KEY, String(m)); }} catch (e) {{}}
      }}
      renderContent();
    }}
    if (bEl) bEl.addEventListener("change", onChange);
    if (mEl) mEl.addEventListener("change", onChange);
  }}

  function calcLivePositionSize(entry, stop) {{
    var e = num(entry), s = num(stop);
    if (e === null || s === null || e <= 0 || s <= 0 || s >= e) return null;
    var risk = e - s;
    var byLoss = Math.floor(state.maxLossTwd / risk);
    var byPos = Math.floor((state.budgetTwd * 0.35) / e);
    var byCash = Math.floor((state.budgetTwd * 0.90) / e);
    var shares = Math.max(0, Math.min(byLoss, byPos, byCash));
    var lots = Math.floor(shares / 1000);
    var odd = shares % 1000;
    var lbl = lots > 0 ? (lots + "張" + (odd > 0 ? ("+" + odd + "股") : "")) : (shares + "股");
    return {{ shares: shares, label: lbl, notional: Math.round(shares * e), maxLoss: Math.round(shares * risk) }};
  }}

  /* Baked-in SVG label colors, resolved from the effective theme at
     render time. Candle red/green (#ef4444/#22c55e) and the 三刀流 MA
     colors stay fixed (TW convention, readable on both themes); only the
     light-on-dark text/label tones need darker variants on light. */
  function svgThemeColors() {{
    if (effectiveTheme() === "dark") return {{ upText: "#f87171", downText: "#4ade80", accent: "#38bdf8", muted: "#94a3b8" }};
    return {{ upText: "#dc2626", downText: "#16a34a", accent: "#0284c7", muted: "#64748b" }};
  }}

  function renderFanChartSvg(tm, plan) {{
    if (!tm || !Array.isArray(tm.bands) || tm.bands.length < 2) return "";
    var bands = tm.bands;
    var allVals = [];
    bands.forEach(function(row) {{ row.forEach(function(v) {{ if (Number.isFinite(Number(v))) allVals.push(Number(v)); }}); }});
    if (plan && num(plan.stop)) allVals.push(num(plan.stop));
    if (plan && num(plan.target)) allVals.push(num(plan.target));
    if (!allVals.length) return "";
    var minV = Math.min.apply(null, allVals);
    var maxV = Math.max.apply(null, allVals);
    var span = (maxV - minV) || 1;
    var w = 104, h = 44;
    function xOf(i) {{ return (i / (bands.length - 1)) * w; }}
    function yOf(v) {{ return h - 3 - ((v - minV) / span) * (h - 6); }}
    var p95 = bands.map(function(r, i) {{ return xOf(i).toFixed(1) + "," + yOf(r[4]).toFixed(1); }});
    var p05 = bands.map(function(r, i) {{ return xOf(i).toFixed(1) + "," + yOf(r[0]).toFixed(1); }}).reverse();
    var p75 = bands.map(function(r, i) {{ return xOf(i).toFixed(1) + "," + yOf(r[3]).toFixed(1); }});
    var p25 = bands.map(function(r, i) {{ return xOf(i).toFixed(1) + "," + yOf(r[1]).toFixed(1); }}).reverse();
    var p50 = bands.map(function(r, i) {{ return xOf(i).toFixed(1) + "," + yOf(r[2]).toFixed(1); }}).join(" ");
    var tLine = (plan && num(plan.target)) ? '<line x1="0" x2="' + w + '" y1="' + yOf(num(plan.target)).toFixed(1) + '" y2="' + yOf(num(plan.target)).toFixed(1) + '" stroke="#ef4444" stroke-width="1" stroke-dasharray="2,2" opacity="0.8"/>' : "";
    var sLine = (plan && num(plan.stop)) ? '<line x1="0" x2="' + w + '" y1="' + yOf(num(plan.stop)).toFixed(1) + '" y2="' + yOf(num(plan.stop)).toFixed(1) + '" stroke="#22c55e" stroke-width="1" stroke-dasharray="2,2" opacity="0.8"/>' : "";
    var svgC = svgThemeColors();
    return '<div class="tm-fan" title="時光機 10,000 次模擬扇形區間 (5%-95% / 25%-75% / 中位數)">' +
      '<svg width="' + w + '" height="' + h + '" viewBox="0 0 ' + w + ' ' + h + '" style="display:block;">' +
        '<polygon points="' + p95.concat(p05).join(" ") + '" fill="rgba(56,189,248,0.16)"/>' +
        '<polygon points="' + p75.concat(p25).join(" ") + '" fill="rgba(56,189,248,0.28)"/>' +
        tLine + sLine +
        '<polyline fill="none" stroke="' + svgC.accent + '" stroke-width="1.6" points="' + p50 + '"/>' +
      '</svg></div>';
  }}

  function renderRiskBadge(it) {{
    var v = it.dt_risk_verdict;
    if (v === "PASS") return '<span class="badge b-pass">✅ PASS</span>';
    if (v === "BLOCK") return '<span class="badge b-block">⛔ BLOCK</span>';
    if (v === "WARN") return '<span class="badge b-amber">⚠️ WARN</span>';
    return "";
  }}

  function renderEntryBadge(it) {{
    var st = it.dt_entry_status;
    var lbl = it.dt_entry_label;
    if (!lbl) return "";
    var cls = st === "triggered" ? "b-orange" : (st === "avoid" ? "b-down" : (st === "expired" ? "b-amber" : "b-accent"));
    return '<span class="badge ' + cls + '">' + (st === "triggered" ? "⚡ " : "") + escHtml(lbl) + '</span>';
  }}

  function renderTimeMachineBlock(it) {{
    var tm = it.dt_tm;
    if (!tm) return "";
    var pt = (num(tm.p_target) || 0) * 100;
    var ps = (num(tm.p_stop) || 0) * 100;
    var pn = Math.max(0, 100 - pt - ps);
    var avgR = num(tm.avg_R);
    var vTier = tm.verdict_tier || "";
    var vCls = (vTier === "strong_target" || vTier === "lean_target") ? "b-up" : ((vTier === "strong_stop" || vTier === "lean_stop") ? "b-down" : "b-muted");
    var hist = tm.history || {{}};
    /* History accounting: target + stop + close == triggered, and
       sessions - triggered == never triggered. Show every bucket so the
       numbers always sum to the session count. */
    var histSessions = hist.sessions != null ? hist.sessions : hist.triggered;
    var histTriggered = hist.triggered != null ? hist.triggered : 0;
    var histTarget = hist.target != null ? hist.target : 0;
    var histStop = hist.stop != null ? hist.stop : 0;
    var histClose = hist.close != null ? hist.close : Math.max(0, histTriggered - histTarget - histStop);
    var histUntriggered = Math.max(0, (histSessions || 0) - histTriggered);
    var histText = histTriggered ? ("歷史實測 " + histSessions + "次：勝" + histTarget + "／敗" + histStop + "／平倉" + histClose + (histUntriggered ? (" · 未觸發" + histUntriggered) : "") + (hist.avg_R != null ? (" · 均R " + (hist.avg_R > 0 ? "+" : "") + Number(hist.avg_R).toFixed(2)) : "")) : "";
    var intra = it.dt_tm_intraday;
    var intraPill = (intra && intra.verdict_label) ? ('<span class="badge b-muted" title="60日盤中5分K時光機">5分K: ' + escHtml(intra.verdict_label) + '</span>') : "";
    return '<div class="tm-box">' +
      '<div class="tm-head">' +
        '<span>⏳ ' + escHtml(tm.mode_label || "時光機 10,000次回測") + '</span>' +
        '<span style="display:flex;gap:4px;align-items:center;">' + intraPill + '<span class="badge ' + vCls + '">' + escHtml(tm.verdict_label || "") + '</span></span>' +
      '</div>' +
      '<div class="tm-prob-bar" title="紅: 先達目標 / 灰: 到期結算 / 綠: 先觸停損">' +
        '<div class="tm-seg-target" style="width:' + pt.toFixed(1) + '%"></div>' +
        '<div class="tm-seg-neither" style="width:' + pn.toFixed(1) + '%"></div>' +
        '<div class="tm-seg-stop" style="width:' + ps.toFixed(1) + '%"></div>' +
      '</div>' +
      '<div class="tm-grid">' +
        '<div class="tm-stats mono">' +
          '<span class="tw-up">先達標 <strong>' + pt.toFixed(1) + '%</strong></span>' +
          '<span class="tw-down">先停損 <strong>' + ps.toFixed(1) + '%</strong></span>' +
          '<span class="' + clsSign(avgR) + '">均R <strong>' + (avgR !== null ? ((avgR > 0 ? "+" : "") + avgR.toFixed(2) + "R") : "--") + '</strong></span>' +
          '<span>正報酬 <strong>' + ((num(tm.p_green) || 0) * 100).toFixed(0) + '%</strong></span>' +
          (histText ? '<div style="width:100%;font-size:0.94rem;color:var(--muted);">' + escHtml(histText) + '</div>' : '') +
        '</div>' +
        renderFanChartSvg(tm, it.dt_plan) +
      '</div>' +
    '</div>';
  }}

  function renderPlanAndSizeRow(it, entryPx, stopPx, targetPx) {{
    var plan = it.dt_plan || {{}};
    var e = num(plan.entry) !== null ? num(plan.entry) : num(entryPx);
    var s = num(plan.stop) !== null ? num(plan.stop) : num(stopPx);
    var t = num(plan.target) !== null ? num(plan.target) : num(targetPx);
    var sz = calcLivePositionSize(e, s);
    var riskPct = num(plan.risk_pct);
    var targetR = num(plan.target_r);
    return '<div class="sniper-row-4 mono">' +
      '<div class="sniper-cell"><div class="sniper-lbl">進場參考</div><div class="sniper-val">' + fmtPrice(e) + '</div></div>' +
      '<div class="sniper-cell"><div class="sniper-lbl">結構停損' + (riskPct !== null ? (' (-' + riskPct.toFixed(1) + '%)') : '') + '</div><div class="sniper-val tw-down">' + fmtPrice(s) + '</div></div>' +
      '<div class="sniper-cell"><div class="sniper-lbl">目標價' + (targetR !== null ? (' (' + targetR.toFixed(1) + 'R)') : '') + '</div><div class="sniper-val tw-up">' + fmtPrice(t) + '</div></div>' +
      '<div class="sniper-cell" title="' + (sz ? ('投入約 NT$' + sz.notional.toLocaleString() + '，觸損約 NT$' + sz.maxLoss.toLocaleString()) : '請設定有效停損') + '"><div class="sniper-lbl">建議部位</div><div class="sniper-val" style="color:var(--accent);">' + (sz ? escHtml(sz.label) : '--') + '</div></div>' +
    '</div>';
  }}

  /* === Spec §5.1 State Separation: Immutable Post-Close Static Risk Dictionary === */
  var STATIC_RISK_BY_CODE = {{}};
  function initStaticRiskStore() {{
    var pools = [
      (DATA && Array.isArray(DATA.all_items)) ? DATA.all_items : [],
      (DATA && Array.isArray(DATA.top35)) ? DATA.top35 : [],
      (DATA && Array.isArray(DATA.watchlist_items)) ? DATA.watchlist_items : []
    ];
    pools.forEach(function(list) {{
      list.forEach(function(it) {{
        if (!it) return;
        var at = (it.anti_trap && typeof it.anti_trap === "object") ? it.anti_trap : null;
        var badges = Array.isArray(it.anti_trap_badges) && it.anti_trap_badges.length
          ? it.anti_trap_badges
          : (at && Array.isArray(at.badges) ? at.badges : []);
        var flags = Array.isArray(it.anti_trap_flags) && it.anti_trap_flags.length
          ? it.anti_trap_flags
          : (at && Array.isArray(at.risk_tags || at.flags) ? (at.risk_tags || at.flags) : []);
        if (!at && !badges.length && !flags.length) return;
        var snap = {{
          anti_trap: at ? JSON.parse(JSON.stringify(at)) : null,
          anti_trap_badges: JSON.parse(JSON.stringify(badges)),
          anti_trap_flags: JSON.parse(JSON.stringify(flags)),
          anti_trap_severity: String(it.anti_trap_severity || (at && at.severity) || "none").toLowerCase(),
          anti_trap_reasons: JSON.parse(JSON.stringify(Array.isArray(it.anti_trap_reasons) ? it.anti_trap_reasons : (at && Array.isArray(at.reasons) ? at.reasons : [])))
        }};
        var sc = String(it.stock_code || "").toUpperCase();
        var bc = String(it.base_code || sc.replace(/\\.TWO$|\\.TW$/i, "")).toUpperCase();
        if (sc) STATIC_RISK_BY_CODE[sc] = snap;
        if (bc) STATIC_RISK_BY_CODE[bc] = snap;
      }});
    }});
  }}
  function getStaticRiskSnap(it) {{
    if (!it) return null;
    var sc = String(it.stock_code || "").toUpperCase();
    var bc = String(it.base_code || sc.replace(/\\.TWO$|\\.TW$/i, "")).toUpperCase();
    return STATIC_RISK_BY_CODE[sc] || STATIC_RISK_BY_CODE[bc] || null;
  }}

  function renderAntiTrapBadges(it, maxCount) {{
    var lim = maxCount || 6;
    var st = getStaticRiskSnap(it);
    var at = (st && st.anti_trap) || ((it && typeof it.anti_trap === "object" && it.anti_trap) ? it.anti_trap : null);
    var badges = (st && Array.isArray(st.anti_trap_badges) && st.anti_trap_badges.length)
      ? st.anti_trap_badges
      : (Array.isArray(it && it.anti_trap_badges) && it.anti_trap_badges.length ? it.anti_trap_badges : (at && Array.isArray(at.badges) ? at.badges : []));
    if (!badges.length) return "";
    var df = (at && typeof at.data_freshness === "object" && at.data_freshness) ? at.data_freshness : {{}};
    var pledgeM = String(df.pledge_month || (at && (at.pledge_month || at.pledge_data_date || at.pledge_data_month)) || "").trim();
    var code = escHtml((it && (it.base_code || it.stock_code)) || "");
    var inner = badges.slice(0, lim).map(function(b) {{
      var cls = (b && b.tone === "block") ? "b-trap-block" : "b-trap-warn";
      var lbl = String((b && (b.label || b.short)) || "⚠️籌碼警");
      if (pledgeM && (lbl.indexOf("質押") >= 0) && lbl.indexOf(pledgeM) < 0) {{
        lbl = lbl + "(" + pledgeM + ")";
      }}
      var tip = (b && (b.tip || b.reason)) || lbl;
      return '<span class="badge ' + cls + '" title="' + escHtml(tip) + '">' + escHtml(lbl) + '</span>';
    }}).join("");
    return '<span class="risk-badge-container" data-code="' + code + '">' + inner + '</span>';
  }}

  function renderMustbuyAlertBadges(it) {{
    var mb = (it && typeof it.mustbuy_alert === "object" && it.mustbuy_alert) ? it.mustbuy_alert : null;
    if (!mb || !Array.isArray(mb.display) || !mb.display.length) return "";
    return mb.display.map(function(d) {{
      var confirmed = d && d.level === "confirmed";
      var cls = confirmed ? "b-pass" : "b-amber";
      var style = (d && d.greyed_out) ? ' style="opacity:0.45;filter:grayscale(1);"' : "";
      var lbl = "⚡" + String((d && d.type) || "") + "型 " + (confirmed ? "確認" : "觀察") + " " + String(mb.label || "強勢警示（未回測）");
      return '<span class="badge ' + cls + '"' + style + ' title="' + escHtml((d && d.text) || lbl) + '">' + escHtml(lbl) + '</span>';
    }}).join("");
  }}

  function renderAntiTrapDetailBox(it) {{
    var st = getStaticRiskSnap(it);
    var at = (st && st.anti_trap) || ((it && typeof it.anti_trap === "object" && it.anti_trap) ? it.anti_trap : null);
    var sev = String((st && st.anti_trap_severity) || (it && it.anti_trap_severity) || (at && at.severity) || "none").toLowerCase();
    var flags = (st && Array.isArray(st.anti_trap_flags) && st.anti_trap_flags.length)
      ? st.anti_trap_flags
      : (Array.isArray(it && it.anti_trap_flags) ? it.anti_trap_flags : (at && Array.isArray(at.risk_tags || at.flags) ? (at.risk_tags || at.flags) : []));
    var reasons = (st && Array.isArray(st.anti_trap_reasons) && st.anti_trap_reasons.length)
      ? st.anti_trap_reasons
      : (Array.isArray(it && it.anti_trap_reasons) ? it.anti_trap_reasons : (at && Array.isArray(at.reasons) ? at.reasons : []));
    if (!at && !flags.length && sev === "none") return "";
    var apd = (it && it.anti_pump_dump) || (at && at.anti_pump_dump) || {{}};
    var df = (at && typeof at.data_freshness === "object" && at.data_freshness) ? at.data_freshness : ((apd && typeof apd.data_freshness === "object" && apd.data_freshness) ? apd.data_freshness : {{}});
    var traces = Array.isArray(apd.broker_traces) ? apd.broker_traces : (at && Array.isArray(at.blacklist_broker_traces) ? at.blacklist_broker_traces : []);
    var cls = sev === "block" ? "anti-trap-detail block" : (sev === "warn" ? "anti-trap-detail warn" : "anti-trap-detail");
    var pill = sev === "block"
      ? '<span class="badge b-trap-block">⛔ 注意／處置一票否決 (BLOCK)</span>'
      : (sev === "warn" ? '<span class="badge b-trap-warn">⚠️ 籌碼風控警示 (WARN)</span>' : '<span class="badge b-pass">✅ 反養套殺通過</span>');
    // v2.0 decimal 0.0-1.0 primary (*100 for display); legacy _pct fallback
    var mUtilVal = (at && at.margin_utilization_rate != null)
      ? (Number(at.margin_utilization_rate) * 100)
      : ((at && at.margin_utilization_rate_pct != null) ? Number(at.margin_utilization_rate_pct) : (at && at.margin_util_pct != null ? Number(at.margin_util_pct) : null));
    var mUtil = (mUtilVal != null) ? mUtilVal.toFixed(2) + "%" : "無資料";
    var m5dVal = (at && at.margin_5d_change != null)
      ? (Number(at.margin_5d_change) * 100)
      : ((at && at.margin_5d_change_pct != null) ? Number(at.margin_5d_change_pct) : (at && at.margin_5d_chg_pct != null ? Number(at.margin_5d_chg_pct) : null));
    var m5d = (m5dVal != null) ? (" (5日 " + (m5dVal >= 0 ? "+" : "") + m5dVal.toFixed(1) + "%)") : "";
    var dirPct = (at && at.director_pledge_ratio != null) ? (Number(at.director_pledge_ratio) * 100).toFixed(1) + "%" : ((at && at.director_pledge_pct != null) ? Number(at.director_pledge_pct).toFixed(1) + "%" : "無資料");
    var relNum = null;
    if (at && at.related_pledge_ratio != null) relNum = Number(at.related_pledge_ratio);
    if (at && at.chairman_related_pledge_ratio != null) relNum = (relNum == null) ? Number(at.chairman_related_pledge_ratio) : Math.max(relNum, Number(at.chairman_related_pledge_ratio));
    var relPct = (relNum != null) ? (" / 關係人 " + (relNum * 100).toFixed(1) + "%") : "";
    var dtRatioTxt = (at && at.daytrade_ratio != null) ? (" ｜ 當沖 " + (Number(at.daytrade_ratio) * 100).toFixed(1) + "%") : "";
    var riskDt = String((at && at.risk_data_date) || df.margin_date || df.notice_date || "").trim();
    var pledgeDt = String(df.pledge_month || (at && (at.pledge_month || at.pledge_data_date || at.pledge_data_month)) || "").trim();
    var dateMeta = "資料日期：" + (riskDt || "--") + (pledgeDt ? ("（質押：" + pledgeDt + "）") : "");
    var n5 = (at && at.notice_count_5d != null) ? Number(at.notice_count_5d) : Number((it && it.notice_count_5d) || 0);
    var n10 = (at && at.notice_count_10d != null) ? Number(at.notice_count_10d) : Math.max(n5, Number((it && it.notice_count_10d) || 0));
    var dispTxt = (it && it.is_disposal) || (at && at.is_disposal) ? "處置中" : (n5 + "/" + n10 + "次");
    var traceHtml = "";
    if (traces.length) {{
      traceHtml = '<div style="display:flex;gap:4px;flex-wrap:wrap;margin-top:4px;">' + traces.slice(0, 3).map(function(tr) {{
        var ds = String(tr.date || "").slice(5, 10);
        var lots = Number(tr.net_buy_lots || 0);
        var vr = (tr.vol_ratio_pct != null) ? (" (" + Number(tr.vol_ratio_pct).toFixed(1) + "%)") : "";
        return '<span class="badge b-trap-warn">🕵️ ' + escHtml(ds) + ' ' + escHtml(tr.broker || "") + ' 第' + (tr.rank || "?") + '名 +' + lots.toLocaleString() + '張' + vr + '</span>';
      }}).join("") + '</div>';
    }}
    var advice = "";
    if (sev === "block") {{
      advice = '<div style="margin-top:4px;color:var(--tw-up-text);font-weight:600;">💡 專業建議：已觸發監管一票否決（處置／注意股警戒），自動剔除買進清單；若已持股請嚴守停損與減碼紀律。</div>';
    }} else if (sev === "warn") {{
      advice = '<div style="margin-top:4px;opacity:0.9;">💡 專業建議：籌碼結構出現警戒訊號，進場前務必縮小部位、核對質押／融資資料日期並避開追高。</div>';
    }}
    return '<div class="' + cls + '">' +
      '<div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;"><strong>🛡️ 反養套殺籌碼風控（Radar → DSA 聯防）</strong>' + pill + '</div>' +
      '<div class="mono muted" style="font-size:0.72rem;margin-top:3px;">處置/注意(5/10日) ' + escHtml(dispTxt) + ' ｜ 融資 ' + escHtml(mUtil + m5d) + ' ｜ 董監質押 ' + escHtml(dirPct + relPct + (pledgeDt ? (" (" + pledgeDt + ")") : "")) + escHtml(dtRatioTxt) + ' ｜ ' + escHtml(dateMeta) + '</div>' +
      traceHtml +
      (reasons.length ? ('<div style="margin-top:4px;line-height:1.45;">' + reasons.map(escHtml).join("<br>") + '</div>') : '') +
      advice +
    '</div>';
  }}

  function renderRiskNotice(it) {{
    var blocks = Array.isArray(it.dt_block_reasons) ? it.dt_block_reasons : [];
    var warns = Array.isArray(it.dt_warn_reasons) ? it.dt_warn_reasons : [];
    if (blocks.length) {{
      return '<div class="risk-alert">⛔ <strong>風控攔截：</strong>' + escHtml(blocks.slice(0, 2).join("；")) + '</div>';
    }}
    if (warns.length) {{
      return '<div class="risk-alert warn">⚠️ <strong>風控提醒：</strong>' + escHtml(warns.slice(0, 2).join("；")) + '</div>';
    }}
    return "";
  }}

  function chipBtn(stateKey, val, label, extraCls) {{
    var active = state[stateKey] === val ? " active" : "";
    return '<button type="button" class="chip ' + (extraCls || "") + active + '" data-ckey="' + stateKey + '" data-cval="' + val + '">' + escHtml(label) + '</button>';
  }}

  function opt(val, label, cur) {{
    return '<option value="' + val + '"' + (cur === val ? ' selected' : '') + '>' + escHtml(label) + '</option>';
  }}

  function bindDualToolbar() {{
    document.querySelectorAll("[data-scope]").forEach(function(b) {{
      b.addEventListener("click", function() {{ state.dualScope = b.getAttribute("data-scope"); renderAll(); }});
    }});
    document.querySelectorAll("[data-ind-tag]").forEach(function(b) {{
      b.addEventListener("click", function() {{
        var tag = b.getAttribute("data-ind-tag");
        state.dualIndustryTag = tag;
        /* Tag click starts from the full set it names: the whole industry
           subset for a tag, the full Radar 100 for 全部精選. */
        state.dualScope = (tag === "all") ? "radar100" : "all";
        renderAll();
      }});
    }});
    var toggleIndBtn = document.getElementById("btn-toggle-ind-tags");
    if (toggleIndBtn) {{
      toggleIndBtn.addEventListener("click", function() {{
        state.indExpanded = !state.indExpanded;
        renderToolbar();
      }});
    }}
    document.querySelectorAll('[data-ckey="dualFilter"]').forEach(function(b) {{
      b.addEventListener("click", function() {{ state.dualFilter = b.getAttribute("data-cval"); renderAll(); }});
    }});
    document.querySelectorAll("[data-dview]").forEach(function(b) {{
      b.addEventListener("click", function() {{ state.dualView = b.getAttribute("data-dview"); applyViewMode(); renderContent(); renderToolbar(); }});
    }});
    var indEl = document.getElementById("sel-dual-ind");
    if (indEl) indEl.addEventListener("change", function() {{ state.dualIndustry = indEl.value; renderContent(); }});
    var sortEl = document.getElementById("sel-dual-sort");
    if (sortEl) sortEl.addEventListener("change", function() {{
      state.dualSort = sortEl.value;
      state.sortCol = sortEl.value === "daytrader" ? "score" : sortEl.value;
      state.sortDir = "desc";
      renderContent();
    }});
    var srchEl = document.getElementById("inp-dual-search");
    if (srchEl) srchEl.addEventListener("input", function() {{ state.dualSearch = srchEl.value; renderContent(); }});
  }}

  function bindWatchlistToolbar() {{
    document.querySelectorAll("[data-wl-group]").forEach(function(b) {{
      b.addEventListener("click", function() {{ state.wlGroup = b.getAttribute("data-wl-group"); renderAll(); }});
    }});
    document.querySelectorAll('[data-ckey="wlFilter"]').forEach(function(b) {{
      b.addEventListener("click", function() {{ state.wlFilter = b.getAttribute("data-cval"); renderAll(); }});
    }});
    document.querySelectorAll("[data-wview]").forEach(function(b) {{
      b.addEventListener("click", function() {{ state.wlView = b.getAttribute("data-wview"); applyViewMode(); renderContent(); renderToolbar(); }});
    }});
    var srchEl = document.getElementById("inp-wl-search");
    if (srchEl) srchEl.addEventListener("input", function() {{ state.wlSearch = srchEl.value; renderContent(); }});
    var addInp = document.getElementById("inp-wl-add");
    var addBtn = document.getElementById("btn-wl-add");
    if (addBtn && addInp) {{
      addBtn.addEventListener("click", function() {{
        addWatchlistCodesFromInput(addInp.value);
        addInp.value = "";
      }});
      addInp.addEventListener("keydown", function(ev) {{
        if (ev.key === "Enter") {{
          ev.preventDefault();
          addWatchlistCodesFromInput(addInp.value);
          addInp.value = "";
        }}
      }});
    }}
    var copyBtn = document.getElementById("btn-wl-copy");
    if (copyBtn) copyBtn.addEventListener("click", copyWatchlistStockList);
    var editMgrBtn = document.getElementById("btn-wl-edit-mgr");
    if (editMgrBtn) editMgrBtn.addEventListener("click", openWatchlistManagerModal);
    var syncRadarBtn = document.getElementById("btn-wl-sync-radar");
    if (syncRadarBtn) syncRadarBtn.addEventListener("click", syncWatchlistFromRadar);
    var toggleBatchBtn = document.getElementById("btn-wl-toggle-batch");
    if (toggleBatchBtn) toggleBatchBtn.addEventListener("click", function() {{
      state.wlBatchOpen = !state.wlBatchOpen;
      renderToolbar();
      if (state.wlBatchOpen) {{
        var aInp = document.getElementById("inp-wl-add");
        if (aInp) aInp.focus();
      }}
    }});
    var quickNewGrpBtn = document.getElementById("btn-wl-quick-new-grp");
    if (quickNewGrpBtn) quickNewGrpBtn.addEventListener("click", function() {{
      var nm = window.prompt("輸入新自選分組名稱（例如：資安概念、Chus）：", "");
      if (!nm) return;
      nm = String(nm).trim();
      if (!nm) return;
      ensureExplicitGroupOrder();
      if (localWlGroupOrder.indexOf(nm) < 0) localWlGroupOrder.push(nm);
      if (localWlCustomGroups.indexOf(nm) < 0) localWlCustomGroups.push(nm);
      DATA.watchlist_groups = getAllWatchlistGroups();
      state.wlGroup = nm;
      saveLocalWatchlistState();
      renderAll();
      showToast("✓ 已新增分組「" + nm + "」");
    }});
    document.querySelectorAll("[data-inline-ren-grp]").forEach(function(pen) {{
      pen.addEventListener("click", function(ev) {{
        ev.stopPropagation();
        renameWatchlistGroup(pen.getAttribute("data-inline-ren-grp"));
      }});
    }});
    var resetBtn = document.getElementById("btn-wl-reset");
    if (resetBtn) resetBtn.addEventListener("click", function() {{
      localWlAdded = [];
      localWlRemoved = [];
      localWlGroups = {{}};
      saveLocalWatchlistState();
      rebuildWatchlistAndFlags();
      renderAll();
      showToast("已還原為雲端預設自選股清單");
    }});
  }}

  /* === Render Cards & Tables === */
  function renderStreakBadge(it) {{
    var lbl = it.inst_streak_label;
    if (!lbl) return "";
    var isBuy = String(lbl).indexOf("連") === 0;
    return '<span class="badge ' + (isBuy ? 'b-up' : 'b-down') + '">' + escHtml(lbl) + '</span>';
  }}

  function renderActionBadge(action, label) {{
    var txt = label || (action === "buy" ? "買進" : (action === "sell" ? "賣出" : (action === "hold" ? "觀望" : "待分析")));
    var cls = action === "buy" ? "b-up" : (action === "sell" ? "b-down" : (action === "hold" ? "b-amber" : "b-muted"));
    return '<span class="badge ' + cls + '">' + escHtml(txt) + '</span>';
  }}

  function renderDualCard(it, idx) {{
    var isOrange = !!it.orange_highlight;
    var isDisp = !!it.is_disposal;
    var verdict = it.dt_risk_verdict || "";
    var cardCls = "stock-card" +
      (isOrange ? " orange-card" : (verdict === "PASS" ? " pass-card" : (verdict === "BLOCK" ? " block-card" : ""))) +
      (isDisp ? " disposal-card" : "");
    var dtScore = num(it.dt_final_score != null ? it.dt_final_score : it.consensus_score);
    var dtRaw = num(it.dt_primary_score != null ? it.dt_primary_score : dtScore);
    var rScore = num(it.radar_score);
    var dScore = num(it.dsa_aux_score != null ? it.dsa_aux_score : it.dsa_score);
    var f5 = num(it.radar_foreign_5d);
    var t5 = num(it.radar_trust_5d);

    var badges = [];
    var rb = renderRiskBadge(it);
    if (rb) badges.push(rb);
    if (it.in_personal_watchlist) badges.push('<span class="badge b-purple">⭐ 自選</span>');
    if (isOrange) badges.push('<span class="badge b-orange">🔥 橘框5/5</span>');
    if (isDisp) badges.push('<span class="badge b-block">⛔ 官方處置</span>');
    else if (it.is_notice) badges.push('<span class="badge b-amber">⚠️ 注意股</span>');
    var atBadges = renderAntiTrapBadges(it, 3);
    if (atBadges) badges.push(atBadges);
    var mbBadges = renderMustbuyAlertBadges(it);
    if (mbBadges) badges.push(mbBadges);

    var instHtml = '<span class="' + clsSign(f5) + '">' + fmtLots(f5) + '</span>/<span class="' + clsSign(t5) + '">' + fmtLots(t5) + '</span>';
    var dsaComment = it.dsa_aux_summary || it.dsa_one_sentence || (Array.isArray(it.radar_reasons) && it.radar_reasons.length ? it.radar_reasons.slice(0, 2).join("；") : "");

    return '<article class="' + cardCls + '" data-code="' + escHtml(it.stock_code) + '">' +
      '<div class="card-head">' +
        '<div>' +
          '<div class="card-title-row">' +
            '<span class="rank-pill mono">#' + (idx + 1) + '</span>' +
            '<span class="stock-name">' + escHtml(it.stock_name) + '</span>' +
            '<span class="stock-code mono">' + escHtml(it.base_code || it.stock_code) + '</span>' +
            (it.radar_industry ? '<span class="badge b-muted">' + escHtml(it.radar_industry) + '</span>' : '') +
          '</div>' +
          nameBadgesHtml(it) +
        '</div>' +
        '<div style="display:flex;align-items:center;gap:8px;">' +
          sparklineSvg(it.sparkline, it.change_pct) +
          '<div class="price-box">' +
            '<div class="price-val mono ' + clsSign(it.change_pct) + '" data-live-price="' + escHtml(it.stock_code) + '">' + fmtPrice(it.price) + '</div>' +
            '<div class="chg-val mono ' + clsSign(it.change_pct) + '" data-live-chg="' + escHtml(it.stock_code) + '">' + fmtPct(it.change_pct) + '</div>' +
          '</div>' +
        '</div>' +
      '</div>' +

      '<div class="badges-row">' + badges.join("") + '</div>' +

      '<div class="scores-box">' +
        '<div>' +
          '<div class="bar-row"><span class="bar-lbl">主引擎</span><div class="bar-track"><div class="bar-fill-radar" style="width:' + Math.min(100, Math.max(0, dtRaw || 0)) + '%"></div></div><span class="bar-num mono">' + (dtRaw !== null ? dtRaw.toFixed(0) : "--") + '</span></div>' +
          '<div class="bar-row"><span class="bar-lbl">DSA輔</span><div class="bar-track"><div class="bar-fill-dsa" style="width:' + Math.min(100, Math.max(0, dScore || 0)) + '%"></div></div><span class="bar-num mono">' + (dScore !== null ? dScore.toFixed(0) : "--") + '</span></div>' +
        '</div>' +
        '<div class="consensus-box">' +
          '<div class="consensus-num mono ' + (verdict === "PASS" ? 'tw-up' : (verdict === "BLOCK" ? 'tw-down' : '')) + '">' + (dtScore !== null ? dtScore.toFixed(1) : "--") + '</div>' +
          '<div class="consensus-lbl">' + escHtml(it.dt_action_label || it.dsa_action_label || "主評分") + '</div>' +
        '</div>' +
      '</div>' +

      renderTimeMachineBlock(it) +
      renderPlanAndSizeRow(it, it.dsa_ideal_buy, it.dsa_stop_loss, it.dsa_take_profit) +
      renderRiskNotice(it) +

      '<div class="metrics-grid">' +
        '<div class="m-item"><span class="m-k">RSI14 / ATR%</span><span class="m-v mono">' + (num(it.dt_rsi14) !== null ? num(it.dt_rsi14).toFixed(1) : "--") + ' / ' + (num(it.dt_atr_pct) !== null ? num(it.dt_atr_pct).toFixed(1) + '%' : '--') + '</span></div>' +
        '<div class="m-item"><span class="m-k">MA5 乖離 / 5日</span><span class="m-v mono"><span class="' + clsSign(it.dsa_bias_ma5) + '">' + fmtPct(it.dsa_bias_ma5) + '</span> / <span class="' + clsSign(it.dt_ret_5d_pct) + '">' + fmtPct(it.dt_ret_5d_pct) + '</span></span></div>' +
        '<div class="m-item"><span class="m-k">Radar 體質 / 營收</span><span class="m-v mono">' + (rScore !== null ? rScore.toFixed(0) : "--") + ' / <span class="' + clsSign(it.radar_rev_yoy) + '">' + fmtPct(it.radar_rev_yoy) + '</span></span></div>' +
        '<div class="m-item"><span class="m-k">5日外/投(張)</span><span class="m-v mono">' + instHtml + '</span></div>' +
      '</div>' +

      '<div class="aux-box">' +
        '<div class="aux-head"><span>🤖 DSA AI &amp; Radar 輔助</span><span>' + escHtml(it.dt_entry_reason || "") + '</span></div>' +
        (dsaComment ? '<div class="summary-text" style="font-size:0.72rem;">' + escHtml(dsaComment) + '</div>' : '') +
      '</div>' +

      '<div class="card-foot">' +
        '<span class="muted">' + escHtml(it.dt_plan && it.dt_plan.flat_by ? ("週期：" + it.dt_plan.flat_by) : (it.consensus_label || "")) + '</span>' +
        '<span class="ext-links">' +
          '<button type="button" class="mini-btn' + (it.in_personal_watchlist ? ' starred' : '') + '" data-toggle-wl="' + escHtml(it.stock_code) + '">' +
            (it.in_personal_watchlist ? '⭐ 已自選' : '☆ 加自選') +
          '</button>' +
          (it.in_personal_watchlist ? '<button type="button" class="mini-btn" data-edit-wl-grp="' + escHtml(it.stock_code) + '" title="編輯自選分組">✏️編輯</button>' : '') +
          '<a href="' + escHtml(it.yahoo_url || "#") + '" target="_blank" rel="noopener">Yahoo</a>' +
          '<a href="' + escHtml(it.twse_url || "#") + '" target="_blank" rel="noopener">證交所</a>' +
          '<a href="' + escHtml(it.mops_url || "#") + '" target="_blank" rel="noopener">重訊</a>' +
        '</span>' +
      '</div>' +
    '</article>';
  }}

  function fmtVolLots(lots) {{
    var n = num(lots);
    if (n === null || n <= 0) return "--";
    if (n >= 10000) return (n / 10000).toFixed(1) + "萬張";
    return Math.round(n).toLocaleString("en-US") + "張";
  }}

  function renderMiniCandleSvg(tf) {{
    var o = num(tf && tf.o), h = num(tf && tf.h), l = num(tf && tf.l), c = num(tf && tf.c);
    if (o === null || h === null || l === null || c === null || h <= 0) return '<span class="muted">-</span>';
    var up = c >= o;
    var color = c > o ? "#ef4444" : (c < o ? "#22c55e" : "#94a3b8");
    var span = (h - l) || Math.max(c * 0.005, 0.01);
    var H = 26, W = 18;
    function yOf(v) {{ return 2 + ((h - v) / span) * (H - 4); }}
    var yH = yOf(h), yL = yOf(l), yTop = yOf(Math.max(o, c)), yBot = yOf(Math.min(o, c));
    var bodyH = Math.max(2, yBot - yTop);
    return '<svg width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + ' ' + H + '" style="display:block;margin:0 auto;" aria-hidden="true">' +
      '<line x1="9" x2="9" y1="' + yH.toFixed(1) + '" y2="' + yL.toFixed(1) + '" stroke="' + color + '" stroke-width="1.4"/>' +
      '<rect x="4" y="' + yTop.toFixed(1) + '" width="10" height="' + bodyH.toFixed(1) + '" fill="' + (up && c > o ? "none" : color) + '" stroke="' + color + '" stroke-width="1.4" rx="1"/>' +
    '</svg>';
  }}

  function renderMiniMacdSvg(tf) {{
    var m = num(tf && tf.macd);
    if (m === null) return '<span class="muted">-</span>';
    var up = m >= 0;
    var color = m > 0 ? "#ef4444" : (m < 0 ? "#22c55e" : "#94a3b8");
    var dotColor = tf.macd_up ? "#f59e0b" : "#38bdf8";
    var barH = Math.max(2.5, Math.min(9, Math.abs(m) * 4.2));
    var y = up ? (13 - barH) : 13;
    return '<svg width="24" height="26" viewBox="0 0 24 26" style="display:block;margin:0 auto;" title="MACD動能 ' + (m > 0 ? '+' : '') + m.toFixed(2) + '%">' +
      '<line x1="3" x2="21" y1="13" y2="13" stroke="rgba(148,163,184,0.35)" stroke-width="1"/>' +
      '<rect x="7" y="' + y.toFixed(1) + '" width="10" height="' + barH.toFixed(1) + '" fill="' + color + '" rx="1"/>' +
      '<circle cx="12" cy="' + (up ? 21 : 5) + '" r="2" fill="' + dotColor + '"/>' +
    '</svg>';
  }}

  function renderHorizontalTable(items, mode) {{
    var tfLbl = TF_LABEL_MAP[state.tfKey] || "1日";
    var maxVol = 1;
    items.forEach(function(it) {{
      var tf = getTfObj(it, state.tfKey);
      var vl = num(tf.vol_lots) || 0;
      if (vl > maxVol) maxVol = vl;
    }});

    function thSort(col, label, extraCls) {{
      var isSorted = state.sortCol === col;
      var arrow = isSorted ? (state.sortDir === "asc" ? "↑" : "↓") : "⇅";
      return '<th class="sortable ' + (extraCls || "") + (isSorted ? " sorted" : "") + '" data-sort-col="' + col + '">' +
        escHtml(label) + '<span class="sort-arrow">' + arrow + '</span></th>';
    }}

    var rows = items.map(function(it, idx) {{
      var code = it.stock_code || "";
      var base = it.base_code || normBaseCode(code);
      var pinned = isPinnedCode(base);
      var tf = getTfObj(it, state.tfKey);
      var tm = it.dt_tm || {{}};
      var plan = it.dt_plan || {{}};
      var ePx = plan.entry != null ? plan.entry : (mode === "watchlist" ? it.ideal_buy : it.dsa_ideal_buy);
      var sPx = plan.stop != null ? plan.stop : (mode === "watchlist" ? it.stop_loss : it.dsa_stop_loss);
      var rr = num(plan.target_r != null ? plan.target_r : it.risk_reward_ratio);
      var sz = calcLivePositionSize(ePx, sPx);
      var dtScore = num(it.dt_final_score != null ? it.dt_final_score : (mode === "watchlist" ? it.sentiment_score : it.consensus_score));
      var dsaAux = num(it.dsa_aux_score != null ? it.dsa_aux_score : (mode === "watchlist" ? it.sentiment_score : it.dsa_score));
      var rScore = num(it.radar_score);
      var avgR = num(tm.avg_R);
      var pt = num(tm.p_target), ps = num(tm.p_stop);
      var ptPct = pt !== null ? pt * 100 : 0;
      var psPct = ps !== null ? ps * 100 : 0;
      var pnPct = Math.max(0, 100 - ptPct - psPct);
      var pe = num(it.pe_ratio != null ? it.pe_ratio : it.radar_pe);
      var f5 = num(it.radar_foreign_5d != null ? it.radar_foreign_5d : it.foreign_net_lots);
      var t5 = num(it.radar_trust_5d != null ? it.radar_trust_5d : it.trust_net_lots);
      var volLots = num(tf.vol_lots);
      var volPct = volLots ? Math.max(8, Math.min(100, Math.round((Math.log(volLots + 1) / Math.log(maxVol + 1)) * 100))) : 0;
      var trap = num(tf.trapped);

      var sigs = [];
      var rb = renderRiskBadge(it);
      if (rb) sigs.push(rb);
      if (it.orange_highlight) sigs.push('<span class="badge b-orange">🔥橘框</span>');

      var indTag = it.radar_industry || (/^00/.test(base) ? "ETF" : (it.market_badge || "上市"));
      var showGrpBadge = (mode !== "watchlist" || state.wlGroup === "all") && Array.isArray(it.radar_groups) && it.radar_groups.length > 0;
      var grpBadgeHtml = showGrpBadge ? (' <span class="badge b-muted">' + escHtml(it.radar_groups[0]) + '</span>') : '';
      var rowCls = "row-clickable" + (pinned ? " pinned-row" : (it.orange_highlight ? " orange-row" : ""));
      var wlActionBtn = mode === "watchlist"
        ? '<button type="button" class="mini-btn" data-edit-wl-grp="' + escHtml(code) + '" title="編輯或移動所屬自選分組">✏️編輯</button><button type="button" class="mini-btn danger" data-remove-wl="' + escHtml(code) + '" title="' + (state.wlGroup !== "all" ? ('移出 ' + state.wlGroup) : '移除自選') + '">移除</button>'
        : '<button type="button" class="mini-btn' + (it.in_personal_watchlist ? ' starred' : '') + '" data-toggle-wl="' + escHtml(code) + '" title="加入或移除自選">' + (it.in_personal_watchlist ? '⭐' : '☆') + '</button>';

      return '<tr class="' + rowCls + '" data-open-detail="' + escHtml(code) + '">' +
        '<td style="text-align:center;">' +
          '<button type="button" class="pin-btn' + (pinned ? ' pinned' : '') + '" data-pin-code="' + escHtml(code) + '" title="' + (pinned ? '解除鎖定置頂' : '鎖定置頂以排列比較') + '"><span class="pin-dot"></span></button>' +
          ' <span class="mono rank-idx">' + (idx + 1) + '</span>' +
        '</td>' +
        '<td class="col-stock">' +
          '<div class="cell-stack">' +
            '<div><strong class="tbl-stock-name">' + escHtml(it.stock_name) + '</strong> <span class="stock-code mono">' + escHtml(base) + '</span>' + grpBadgeHtml + '</div>' +
            '<div class="vol-mini"><span class="badge b-muted">' + escHtml(indTag) + '</span>' +
              (volLots ? ('<span class="vol-bar-track"><span class="vol-bar-fill" style="width:' + volPct + '%"></span></span><span class="mono cell-sub">' + fmtVolLots(volLots) + '</span>') : '') +
            '</div>' +
            nameBadgesHtml(it) +
          '</div>' +
        '</td>' +
        '<td data-col="price" class="num mono">' +
          '<div class="cell-stack">' +
            '<strong data-live-price="' + escHtml(code) + '">' + fmtPrice(it.price) + '</strong>' +
            '<span class="cell-sub ' + clsSign(it.change_pct) + '" data-live-chg="' + escHtml(code) + '">今 ' + fmtPct(it.change_pct) + '</span>' +
          '</div>' +
        '</td>' +
        '<td data-col="ret" class="num mono ' + clsSign(tf.ret) + '"><strong>' + fmtPct(tf.ret) + '</strong></td>' +
        '<td data-col="kline" style="text-align:center;">' + renderMiniCandleSvg(tf) + '</td>' +
        '<td data-col="macd" style="text-align:center;">' + renderMiniMacdSvg(tf) + '</td>' +
        '<td data-col="score" class="num mono">' +
          '<div class="cell-stack">' +
            '<strong class="tbl-score-main ' + (it.dt_risk_verdict === "PASS" ? 'tw-up' : (it.dt_risk_verdict === "BLOCK" ? 'tw-down' : '')) + '">' + (dtScore !== null ? dtScore.toFixed(1) : "--") + '</strong>' +
            '<span class="cell-sub">D:' + (dsaAux !== null ? dsaAux.toFixed(0) : '-') + ' R:' + (rScore !== null ? rScore.toFixed(0) : '-') + '</span>' +
          '</div>' +
        '</td>' +
        '<td data-col="tm" class="num mono">' +
          (tm.p_target != null ? (
            '<div class="cell-stack">' +
              '<span class="' + clsSign(avgR) + '"><strong>' + (avgR !== null ? ((avgR > 0 ? '+' : '') + avgR.toFixed(2) + 'R') : '--') + '</strong></span>' +
              '<div class="tm-mini-bar" title="先達標 ' + ptPct.toFixed(0) + '% vs 先停損 ' + psPct.toFixed(0) + '%">' +
                '<div class="tm-seg-target" style="width:' + ptPct.toFixed(1) + '%"></div>' +
                '<div class="tm-seg-neither" style="width:' + pnPct.toFixed(1) + '%"></div>' +
                '<div class="tm-seg-stop" style="width:' + psPct.toFixed(1) + '%"></div>' +
              '</div>' +
              '<span class="cell-sub"><span class="tw-up">' + ptPct.toFixed(0) + '%</span>/<span class="tw-down">' + psPct.toFixed(0) + '%</span></span>' +
            '</div>'
          ) : '<span class="muted">--</span>') +
        '</td>' +
        '<td data-col="bias" class="num mono ' + clsSign(tf.bias) + '">' + fmtPct(tf.bias) + '</td>' +
        '<td data-col="trapped" class="num mono ' + (trap !== null && trap >= 65 ? 'tw-down' : (trap !== null && trap <= 20 ? 'tw-up' : '')) + '">' + (trap !== null ? trap.toFixed(0) + '%' : '--') + '</td>' +
        '<td data-col="pe" class="num mono">' +
          '<div class="cell-stack">' +
            '<span>' + (pe !== null ? pe.toFixed(1) : '--') + '</span>' +
            '<span class="cell-sub"><span class="' + clsSign(f5) + '">' + fmtLots(f5) + '</span>/<span class="' + clsSign(t5) + '">' + fmtLots(t5) + '</span></span>' +
          '</div>' +
        '</td>' +
        '<td data-col="risk"><div class="sig-wrap">' + sigs.join("") + '</div></td>' +
        '<td data-col="rr" class="num mono">' +
          '<div class="cell-stack">' +
            '<strong class="' + (rr !== null && rr >= 1.5 ? 'tw-up' : '') + '">' + (rr !== null ? rr.toFixed(2) + 'x' : '--') + '</strong>' +
            '<span class="cell-sub" style="color:var(--accent);">' + (sz ? escHtml(sz.label) : '--') + '</span>' +
          '</div>' +
        '</td>' +
        '<td data-col="ops">' +
          '<div style="display:flex;gap:4px;align-items:center;">' +
            '<button type="button" class="mini-btn" data-open-detail="' + escHtml(code) + '">詳情</button>' +
            wlActionBtn +
          '</div>' +
        '</td>' +
      '</tr>';
    }}).join("");

    return '<div class="table-wrap"><table class="quant-table">' +
      '<colgroup><col class="c-pin"><col class="c-stock"><col class="c-price"><col class="c-ret"><col class="c-kline"><col class="c-macd">' +
      '<col class="c-score"><col class="c-tm"><col class="c-bias"><col class="c-trap"><col class="c-pe"><col class="c-risk"><col class="c-rr"><col class="c-ops"></colgroup>' +
      '<thead><tr class="th-grp-row"><th colspan="2" class="l th-grp-sticky">標的資訊</th><th colspan="4">量價與週期技術</th><th colspan="5">評分、回測與籌碼體質</th><th colspan="3">風控與操作</th></tr><tr>' +
      '<th style="text-align:center;" title="點前端圓點鎖定置頂排列比較">📌 #</th>' +
      thSort("code", "標的 / 類股量能", "col-stock") +
      thSort("price", "現價", "num").replace("<th", '<th data-col="price"') +
      thSort("tf_ret", tfLbl + "漲跌", "num").replace("<th", '<th data-col="ret"') +
      '<th data-col="kline" style="text-align:center;">' + escHtml(tfLbl) + 'K線</th>' +
      thSort("tf_macd", tfLbl + "MACD", "num").replace("<th", '<th data-col="macd"') +
      thSort("score", "主評分", "num").replace("<th", '<th data-col="score"') +
      thSort("tm_ev", "時光機 10K", "num").replace("<th", '<th data-col="tm"') +
      thSort("tf_bias", tfLbl + "乖離", "num").replace("<th", '<th data-col="bias"') +
      thSort("trapped", "套牢%", "num").replace("<th", '<th data-col="trapped"') +
      thSort("pe", "PE / 外投", "num").replace("<th", '<th data-col="pe"') +
      '<th data-col="risk">風控 / 建議 / 訊號</th>' +
      thSort("rr", "風報比 / 部位", "num").replace("<th", '<th data-col="rr"') +
      '<th data-col="ops">操作</th>' +
    '</tr></thead><tbody>' + rows + '</tbody></table></div>';
  }}

  function renderDualTable(items) {{
    return renderHorizontalTable(items, "dual");
  }}

  function renderWatchlistCard(it, idx) {{
    var verdict = it.dt_risk_verdict || "";
    var cardCls = "stock-card" + (verdict === "PASS" ? " pass-card" : (verdict === "BLOCK" ? " block-card" : ""));
    var dtScore = num(it.dt_final_score != null ? it.dt_final_score : it.sentiment_score);
    var dsaAux = num(it.dsa_aux_score != null ? it.dsa_aux_score : it.sentiment_score);
    var instNet = num(it.inst_total_lots);
    var dsaComment = it.dsa_aux_summary || it.one_sentence || "尚無 DSA AI 輔助點評";
    return '<article class="' + cardCls + '" data-code="' + escHtml(it.stock_code) + '">' +
      '<div class="card-head">' +
        '<div>' +
          '<div class="card-title-row">' +
            '<span class="rank-pill mono">#' + (idx + 1) + '</span>' +
            '<span class="stock-name">' + escHtml(it.stock_name) + '</span>' +
            '<span class="stock-code mono">' + escHtml(it.base_code || it.stock_code) + '</span>' +
          '</div>' +
          '<div class="badges-row" style="margin-top:5px;">' +
            renderRiskBadge(it) +
            nameBadgesInner(it) +
            (Array.isArray(it.radar_groups) ? it.radar_groups.slice(0, 3).map(function(g) {{ return '<span class="badge b-accent">📁 ' + escHtml(g) + '</span>'; }}).join("") : '') +
            (it.is_local_added ? '<span class="badge b-purple">📌 網頁新增</span>' : '') +
            (it.mops_count > 0 ? '<span class="badge b-amber">📢 重訊 ' + it.mops_count + '</span>' : '') +
            renderAntiTrapBadges(it, 2) +
            renderMustbuyAlertBadges(it) +
          '</div>' +
        '</div>' +
        '<div style="display:flex;align-items:center;gap:8px;">' +
          sparklineSvg(it.sparkline, it.change_pct) +
          '<div class="price-box">' +
            '<div class="price-val mono ' + clsSign(it.change_pct) + '" data-live-price="' + escHtml(it.stock_code) + '">' + fmtPrice(it.price) + '</div>' +
            '<div class="chg-val mono ' + clsSign(it.change_pct) + '" data-live-chg="' + escHtml(it.stock_code) + '">' + fmtPct(it.change_pct) + '</div>' +
          '</div>' +
        '</div>' +
      '</div>' +

      '<div class="scores-box">' +
        '<div>' +
          '<div class="bar-row"><span class="bar-lbl">主引擎</span><div class="bar-track"><div class="bar-fill-radar" style="width:' + Math.min(100, Math.max(0, num(it.dt_primary_score != null ? it.dt_primary_score : dtScore) || 0)) + '%"></div></div><span class="bar-num mono">' + (num(it.dt_primary_score != null ? it.dt_primary_score : dtScore) !== null ? num(it.dt_primary_score != null ? it.dt_primary_score : dtScore).toFixed(0) : "--") + '</span></div>' +
          '<div class="bar-row"><span class="bar-lbl">DSA輔</span><div class="bar-track"><div class="bar-fill-dsa" style="width:' + Math.min(100, Math.max(0, dsaAux || 0)) + '%"></div></div><span class="bar-num mono">' + (dsaAux !== null ? dsaAux.toFixed(0) : "--") + '</span></div>' +
        '</div>' +
        '<div class="consensus-box">' +
          '<div class="consensus-num mono ' + (verdict === "PASS" ? 'tw-up' : (verdict === "BLOCK" ? 'tw-down' : '')) + '">' + (dtScore !== null ? dtScore.toFixed(1) : "--") + '</div>' +
          '<div class="consensus-lbl">' + escHtml(it.dt_action_label || it.action_label || "主評分") + '</div>' +
        '</div>' +
      '</div>' +

      renderTimeMachineBlock(it) +
      renderPlanAndSizeRow(it, it.ideal_buy, it.stop_loss, it.take_profit) +
      renderRiskNotice(it) +

      '<div class="metrics-grid">' +
        '<div class="m-item"><span class="m-k">RSI14 / 5日漲跌</span><span class="m-v mono">' + (num(it.dt_rsi14) !== null ? num(it.dt_rsi14).toFixed(1) : "--") + ' / <span class="' + clsSign(it.dt_ret_5d_pct) + '">' + fmtPct(it.dt_ret_5d_pct) + '</span></span></div>' +
        '<div class="m-item"><span class="m-k">MA5 乖離</span><span class="m-v mono ' + clsSign(it.bias_ma5) + '">' + fmtPct(it.bias_ma5) + '</span></div>' +
        '<div class="m-item"><span class="m-k">三大法人(張)</span><span class="m-v mono ' + clsSign(instNet) + '">' + fmtLots(instNet) + '</span></div>' +
        '<div class="m-item"><span class="m-k">外資 / 投信</span><span class="m-v mono"><span class="' + clsSign(it.foreign_net_lots) + '">' + fmtLots(it.foreign_net_lots) + '</span>/<span class="' + clsSign(it.trust_net_lots) + '">' + fmtLots(it.trust_net_lots) + '</span></span></div>' +
      '</div>' +

      '<div class="aux-box">' +
        '<div class="aux-head"><span>🤖 DSA AI 輔助點評</span><span>' + escHtml(it.dt_entry_reason || "") + '</span></div>' +
        '<div class="summary-text" style="font-size:0.72rem;">' + escHtml(dsaComment) + '</div>' +
      '</div>' +
      (it.mops_latest_title ? '<div style="font-size:0.72rem;color:#fbbf24;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">📢 ' + escHtml(it.mops_latest_title) + '</div>' : '') +

      '<div class="card-foot">' +
        '<span class="muted">' + escHtml(it.dt_plan && it.dt_plan.flat_by ? ("週期：" + it.dt_plan.flat_by) : (it.model_used || "DayTrader 主引擎")) + '</span>' +
        '<span class="ext-links">' +
          '<button type="button" class="mini-btn danger" data-remove-wl="' + escHtml(it.stock_code) + '" title="從網頁自選移除">✕ 移除</button>' +
          '<a href="' + escHtml(it.yahoo_url || "#") + '" target="_blank" rel="noopener">Yahoo</a>' +
          '<a href="' + escHtml(it.twse_url || "#") + '" target="_blank" rel="noopener">證交所</a>' +
          '<a href="' + escHtml(it.mops_url || "#") + '" target="_blank" rel="noopener">重訊</a>' +
        '</span>' +
      '</div>' +
    '</article>';
  }}

  function renderWatchlistTable(items) {{
    return renderHorizontalTable(items, "watchlist");
  }}

  /* === Interactive Stock Detail Modal (60d Candlestick + 1d~6m Multi-TF + Time Machine) === */
  function findStockByCode(rawCode) {{
    var b = normBaseCode(rawCode);
    var lists = [DATA.watchlist_items, DATA.all_items, DATA.top100, DATA.top35];
    var best = null;
    for (var i = 0; i < lists.length; i++) {{
      var arr = lists[i];
      if (!Array.isArray(arr)) continue;
      for (var j = 0; j < arr.length; j++) {{
        if (normBaseCode(arr[j].base_code || arr[j].stock_code) === b) {{
          if (!best) best = Object.assign({{}}, arr[j]);
          else {{
            Object.keys(arr[j]).forEach(function(k) {{
              if (best[k] == null && arr[j][k] != null) best[k] = arr[j][k];
            }});
          }}
          break;
        }}
      }}
    }}
    return best;
  }}

  /* K-line window follows state.tfKey: day keys show latest N bars; month
     keys back off by calendar months (MM-DD year inferred from trade_date). */
  function tfWindow(raw) {{
    var key = state.tfKey || "7d", opt = null;
    TF_OPTIONS.forEach(function(o) {{ if (o.key === key) opt = o; }});
    if (!opt || !raw.length) return {{ bars: raw, start: 0, label: "7日" }};
    var start;
    if (key.slice(-1) === "m") {{
      var months = parseFloat(key), y = parseInt(String(DATA.trade_date || "").slice(0, 4), 10) || new Date().getFullYear(), dates = [], prevM = null;
      for (var i = raw.length - 1; i >= 0; i--) {{ var m = parseInt(String(raw[i][0]).slice(0, 2), 10); if (prevM !== null && m > prevM) y--; prevM = m; dates[i] = new Date(y, m - 1, parseInt(String(raw[i][0]).slice(3, 5), 10)); }}
      var cut = new Date(dates[raw.length - 1]), tm = cut.getMonth() - Math.floor(months);
      cut.setDate(Math.min(cut.getDate(), new Date(cut.getFullYear(), tm + 1, 0).getDate())); cut.setMonth(tm); cut.setDate(cut.getDate() - Math.round((months % 1) * 30));
      start = raw.length - 1; while (start > 0 && dates[start - 1] > cut) start--;
    }} else start = Math.max(0, raw.length - opt.days);
    return {{ bars: raw.slice(start), start: start, label: opt.label }};
  }}

  function renderDetailKlineSvg(it) {{
    var rawBars = Array.isArray(it.dt_chart_bars) ? it.dt_chart_bars : [];
    var win = tfWindow(rawBars), bars = win.bars;
    if (bars.length < 1) return '<div class="empty-state" style="padding:20px;">尚無 ' + win.label + ' K 線走勢資料</div>';
    var W = 560, H = 210, padL = 8, padR = 52, padT = 10, padB = 38;
    var plotW = W - padL - padR, plotH = H - padT - padB;
    var plan = it.dt_plan || {{}};
    var hi = -Infinity, lo = Infinity, maxV = 1;
    bars.forEach(function(b) {{
      if (b[2] > hi) hi = b[2];
      if (b[3] < lo) lo = b[3];
      if (b[5] > maxV) maxV = b[5];
    }});
    [5, 20].forEach(function(period) {{ for (var i = Math.max(win.start, period - 1); i < rawBars.length; i++) {{ var ms = 0; for (var j = i - period + 1; j <= i; j++) ms += rawBars[j][4]; var mv = ms / period; if (mv > hi) hi = mv; if (mv < lo) lo = mv; }} }});
    if (plan.target && plan.target > hi) hi = plan.target;
    if (plan.stop && plan.stop < lo) lo = plan.stop;
    var span = (hi - lo) || 1;
    function xOf(i) {{ return padL + (i + 0.5) * (plotW / bars.length); }}
    function yOf(v) {{ return padT + ((hi - v) / span) * plotH; }}

    var cw = Math.max(2.5, Math.min(28, (plotW / bars.length) * 0.65));
    var candles = bars.map(function(b, i) {{
      var x = xOf(i), o = b[1], h = b[2], l = b[3], c = b[4], v = b[5];
      var col = c >= o ? "#ef4444" : "#22c55e";
      var yTop = yOf(Math.max(o, c)), yBot = yOf(Math.min(o, c));
      var bh = Math.max(1.5, yBot - yTop);
      var vh = Math.max(1, (v / maxV) * 24);
      return '<rect x="' + (x - cw / 2).toFixed(1) + '" y="' + (H - 12 - vh).toFixed(1) + '" width="' + cw.toFixed(1) + '" height="' + vh.toFixed(1) + '" fill="' + col + '" opacity="0.25"/>' +
        '<line x1="' + x.toFixed(1) + '" x2="' + x.toFixed(1) + '" y1="' + yOf(h).toFixed(1) + '" y2="' + yOf(l).toFixed(1) + '" stroke="' + col + '" stroke-width="1"/>' +
        '<rect x="' + (x - cw / 2).toFixed(1) + '" y="' + yTop.toFixed(1) + '" width="' + cw.toFixed(1) + '" height="' + bh.toFixed(1) + '" fill="' + col + '"/>';
    }}).join("");

    function maPolyline(period, color) {{
      /* MA over full history, clipped to the visible window. */
      var pts = [];
      for (var i = Math.max(win.start, period - 1); i < rawBars.length; i++) {{
        var s = 0;
        for (var j = i - period + 1; j <= i; j++) s += rawBars[j][4];
        pts.push([xOf(i - win.start), yOf(s / period)]);
      }}
      if (pts.length === 1) return '<circle cx="' + pts[0][0].toFixed(1) + '" cy="' + pts[0][1].toFixed(1) + '" r="2.2" fill="' + color + '"/>';
      return pts.length >= 2 ? '<polyline fill="none" stroke="' + color + '" stroke-width="1.3" points="' + pts.map(function(q) {{ return q[0].toFixed(1) + "," + q[1].toFixed(1); }}).join(" ") + '"/>' : "";
    }}

    var svgC = svgThemeColors();
    var levels = "";
    if (plan.target) {{
      var yt = yOf(plan.target);
      levels += '<line x1="' + padL + '" x2="' + (W - padR) + '" y1="' + yt.toFixed(1) + '" y2="' + yt.toFixed(1) + '" stroke="#ef4444" stroke-dasharray="4,3" stroke-width="1.1"/>' +
        '<text x="' + (W - padR + 4) + '" y="' + (yt + 3).toFixed(1) + '" fill="' + svgC.upText + '" font-size="9">目標 ' + fmtPrice(plan.target) + '</text>';
    }}
    if (plan.stop) {{
      var ys = yOf(plan.stop);
      levels += '<line x1="' + padL + '" x2="' + (W - padR) + '" y1="' + ys.toFixed(1) + '" y2="' + ys.toFixed(1) + '" stroke="#22c55e" stroke-dasharray="4,3" stroke-width="1.1"/>' +
        '<text x="' + (W - padR + 4) + '" y="' + (ys + 3).toFixed(1) + '" fill="' + svgC.downText + '" font-size="9">停損 ' + fmtPrice(plan.stop) + '</text>';
    }}
    var lastB = bars[bars.length - 1];
    var yLast = yOf(lastB[4]);
    levels += '<text x="' + (W - padR + 4) + '" y="' + (yLast + 3).toFixed(1) + '" fill="' + svgC.accent + '" font-size="9" font-weight="700">' + fmtPrice(lastB[4]) + '</text>';

    var dStart = bars[0][0], dMid = bars.length >= 3 ? bars[Math.floor(bars.length / 2)][0] : "", dEnd = bars.length >= 2 ? lastB[0] : "";
    return '<svg viewBox="0 0 ' + W + ' ' + H + '" style="width:100%;height:auto;display:block;">' +
      candles +
      maPolyline(5, "#f59e0b") +
      maPolyline(20, svgC.accent) +
      levels +
      '<text x="' + padL + '" y="' + (H - 1) + '" fill="' + svgC.muted + '" font-size="9">' + escHtml(dStart) + '</text>' +
      '<text x="' + (W / 2 - 20) + '" y="' + (H - 1) + '" fill="' + svgC.muted + '" font-size="9">' + escHtml(dMid) + '</text>' +
      '<text x="' + (W - padR - 28) + '" y="' + (H - 1) + '" fill="' + svgC.muted + '" font-size="9">' + escHtml(dEnd) + '</text>' +
    '</svg>';
  }}

  /* Detail content for the right split-pane. Returns the HTML string;
     renderDetailPane() places it in #detail-pane. Reuses it.san_dao_liu. */
  /* OHLC stats strip under the detail head (radar-style): open/high/low/
     amplitude/volume/PE from the latest daily bar in dt_chart_bars. */
  function ohlcStripHtml(it) {{
    var bars = Array.isArray(it.dt_chart_bars) ? it.dt_chart_bars : [];
    if (!bars.length) return "";
    var lastB = bars[bars.length - 1];
    var prevClose = bars.length > 1 ? bars[bars.length - 2][4] : lastB[4];
    var amp = prevClose ? ((lastB[2] - lastB[3]) / prevClose * 100) : null;
    var pe = num(it.pe_ratio != null ? it.pe_ratio : it.radar_pe);
    return '<div class="ohlc-strip mono">' +
      '<span>開 ' + fmtPrice(lastB[1]) + '</span>' +
      '<span>高 ' + fmtPrice(lastB[2]) + '</span>' +
      '<span>低 ' + fmtPrice(lastB[3]) + '</span>' +
      '<span>振幅 ' + (amp !== null ? amp.toFixed(2) + '%' : '--') + '</span>' +
      '<span>量 ' + fmtVolLots(lastB[5]) + '</span>' +
      '<span>PE ' + (pe !== null ? pe.toFixed(1) : '--') + '</span>' +
    '</div>';
  }}

  function fmtSignedLotsHtml(v) {{
    var n = num(v);
    if (n === null) return '<span class="muted">--</span>';
    var cls = n > 0 ? "tw-up" : (n < 0 ? "tw-down" : "muted");
    return '<span class="' + cls + '">' + (n > 0 ? "+" : "") + Math.round(n).toLocaleString() + '</span>';
  }}

  function renderGroqPointsHtml(comment, it) {{
    var txt = String(comment || "").trim();
    var parts = txt ? txt.split(/[｜|]/).map(function(s) {{ return s.trim(); }}).filter(Boolean) : [];
    var body = parts.length > 1
      ? '<div class="groq-points">' + parts.map(function(p) {{ return '<div class="groq-pt">' + escHtml(p) + '</div>'; }}).join("") + '</div>'
      : '<div style="font-size:0.78rem;color:var(--text-2);line-height:1.5;">' + escHtml(txt || "尚無 DSA AI 輔助點評") + '</div>';
    var reasons = Array.isArray(it.radar_reasons) ? it.radar_reasons.slice(0, 4) : [];
    var reasonHtml = reasons.length
      ? '<div style="display:flex;flex-wrap:wrap;gap:4px;margin-top:6px;">' + reasons.map(function(r) {{ return '<span class="badge b-muted" style="font-size:0.7rem;">' + escHtml(r) + '</span>'; }}).join("") + '</div>'
      : '';
    return body + reasonHtml;
  }}

  function renderIntraday5mSvg(it) {{
    var bars = Array.isArray(it.intraday_5m) ? it.intraday_5m : [];
    if (bars.length < 2) {{
      return '<div class="muted" style="padding:36px 12px;text-align:center;font-size:0.82rem;">尚無當日 5 分 K 分時走勢資料</div>';
    }}
    var prevC = num(it.prev_close);
    var prices = bars.map(function(b) {{ return Number(b[1]); }}).filter(Number.isFinite);
    if (!prices.length) return '<div class="muted" style="padding:24px;text-align:center;">分時資料不足</div>';
    var hi = Math.max.apply(null, prices);
    var lo = Math.min.apply(null, prices);
    if (prevC !== null) {{ hi = Math.max(hi, prevC); lo = Math.min(lo, prevC); }}
    var pad = Math.max((hi - lo) * 0.08, hi * 0.002);
    hi += pad; lo -= pad;
    var span = Math.max(hi - lo, 0.01);
    var W = 440, H = 195, padL = 8, padR = 54, padT = 14, padB = 22;
    var plotW = W - padL - padR, plotH = H - padT - padB;
    var xOf = function(i) {{ return padL + (i / Math.max(bars.length - 1, 1)) * plotW; }};
    var yOf = function(v) {{ return padT + (1 - (v - lo) / span) * plotH; }};
    var lastP = prices[prices.length - 1];
    var isUp = prevC !== null ? (lastP >= prevC) : (lastP >= prices[0]);
    var strokeCol = isUp ? "#ef4444" : "#22c55e";
    var fillCol = isUp ? "rgba(239,68,68,0.14)" : "rgba(34,197,94,0.14)";
    var pts = bars.map(function(b, i) {{ return xOf(i).toFixed(1) + "," + yOf(Number(b[1])).toFixed(1); }});
    var baseY = prevC !== null ? yOf(prevC) : (H - padB);
    var polyPts = xOf(0).toFixed(1) + "," + baseY.toFixed(1) + " " + pts.join(" ") + " " + xOf(bars.length - 1).toFixed(1) + "," + baseY.toFixed(1);
    var svgC = svgThemeColors();
    var refLine = prevC !== null
      ? '<line x1="' + padL + '" x2="' + (padL + plotW) + '" y1="' + baseY.toFixed(1) + '" y2="' + baseY.toFixed(1) + '" stroke="' + svgC.muted + '" stroke-dasharray="4,3" stroke-width="1.1"/>' +
        '<text x="' + (padL + plotW + 4) + '" y="' + (baseY + 4).toFixed(1) + '" fill="' + strokeCol + '" font-size="11" font-family="monospace">' + prevC.toFixed(2) + '</text>'
      : '';
    var loTxt = '<text x="' + (padL + plotW + 4) + '" y="' + (H - padB) + '" fill="' + svgC.downText + '" font-size="11" font-family="monospace">' + Math.min.apply(null, prices).toFixed(2) + '</text>';
    var t0 = String(bars[0][0] || "09:00");
    var tMid = String(bars[Math.floor(bars.length / 2)][0] || "11:15");
    var tEnd = String(bars[bars.length - 1][0] || "13:30");
    return '<div class="intraday-stage"><svg viewBox="0 0 ' + W + ' ' + H + '" aria-label="當日5分K分時走勢">' +
      '<polygon points="' + polyPts + '" fill="' + fillCol + '"/>' +
      refLine +
      '<polyline fill="none" stroke="' + strokeCol + '" stroke-width="1.8" points="' + pts.join(" ") + '"/>' +
      loTxt +
      '<text x="' + padL + '" y="' + (H - 5) + '" fill="' + svgC.muted + '" font-size="10.5" font-family="monospace">' + escHtml(t0) + '</text>' +
      '<text x="' + (padL + plotW / 2 - 14).toFixed(1) + '" y="' + (H - 5) + '" fill="' + svgC.muted + '" font-size="10.5" font-family="monospace">' + escHtml(tMid) + '</text>' +
      '<text x="' + (padL + plotW - 30).toFixed(1) + '" y="' + (H - 5) + '" fill="' + svgC.muted + '" font-size="10.5" font-family="monospace">' + escHtml(tEnd) + '</text>' +
    '</svg></div>';
  }}

  function renderChipBarSvg(daily, colIdx, title) {{
    var vals = daily.map(function(r) {{ return Number(r[colIdx] || 0); }});
    var sumV = vals.reduce(function(a, b) {{ return a + b; }}, 0);
    var maxA = Math.max.apply(null, vals.map(Math.abs)) || 1;
    var W = 320, H = 64, padX = 4, padY = 6;
    var midY = H / 2, halfH = (H / 2) - padY;
    var step = (W - padX * 2) / Math.max(vals.length, 1);
    var bw = Math.max(2, Math.min(12, step * 0.68));
    var shapes = ['<line x1="' + padX + '" x2="' + (W - padX) + '" y1="' + midY.toFixed(1) + '" y2="' + midY.toFixed(1) + '" stroke="rgba(148,163,184,0.35)" stroke-width="1"/>'];
    for (var i = 0; i < vals.length; i++) {{
      var v = vals[i];
      if (!v) continue;
      var cx = padX + (i + 0.5) * step;
      var bh = Math.max(1.5, (Math.abs(v) / maxA) * halfH);
      var yT = v >= 0 ? (midY - bh) : midY;
      shapes.push('<rect x="' + (cx - bw / 2).toFixed(1) + '" y="' + yT.toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + bh.toFixed(1) + '" fill="' + (v >= 0 ? "#ef4444" : "#22c55e") + '" fill-opacity="0.85" rx="0.8"/>');
    }}
    return '<div class="chips-bar-card">' +
      '<div style="display:flex;justify-content:space-between;align-items:baseline;font-size:0.78rem;">' +
        '<strong>' + escHtml(title) + '</strong>' +
        '<span class="mono">累計 ' + fmtSignedLotsHtml(sumV) + ' 張</span>' +
      '</div>' +
      '<svg viewBox="0 0 ' + W + ' ' + H + '">' + shapes.join("") + '</svg>' +
    '</div>';
  }}

  function renderChips60dFullBlocks(it) {{
    var daily = Array.isArray(it.chips_daily_60d) ? it.chips_daily_60d : [];
    var wins = (it.chips_windows && typeof it.chips_windows === "object") ? it.chips_windows : {{}};
    var latestDt = String(it.chips_latest_date || (daily.length ? daily[daily.length - 1][0] : "") || "");
    var nowTpe = new Date(Date.now() + 8 * 3600 * 1000);
    var tpeYmd = nowTpe.toISOString().slice(0, 10);
    var isIntradayTpe = (nowTpe.getUTCDay() >= 1 && nowTpe.getUTCDay() <= 5) && (nowTpe.getUTCHours() * 60 + nowTpe.getUTCMinutes() < 15 * 60 + 30);
    var statusTxt = "";
    if (latestDt && latestDt === tpeYmd) {{
      statusTxt = '✅ 當日盤後官方公告（' + escHtml(latestDt) + ' · TWSE／TPEx 三大法人＋自營）';
    }} else if (isIntradayTpe) {{
      statusTxt = '⏱️ 盤中無官方即時法人流（約 15:30 公告）；下方為最新公告日 <b>' + escHtml(latestDt || "--") + '</b> 官方籌碼，盤中請搭配左下即時 5 分 K 走勢。';
    }} else {{
      statusTxt = '🏛️ 最新官方公告日：<b>' + escHtml(latestDt || "--") + '</b>（共 ' + (daily.length || it.chips_days || 0) + ' 交易日）';
    }}

    var pills = [];
    var winKeys = [["1", "最新1日"], ["5", "近5日"], ["20", "近20日"], ["60", "近60日"]];
    winKeys.forEach(function(pair) {{
      var wk = pair[0], lbl = pair[1];
      var arr = wins[wk];
      if (Array.isArray(arr) && arr.length >= 2) {{
        var f = arr[0], t = arr[1], d = arr.length >= 4 ? arr[3] : null, tot = arr.length >= 5 ? arr[4] : (f + t + (d || 0));
        pills.push('<div class="chips-pill mono"><b>' + lbl + '</b> 外' + fmtSignedLotsHtml(f) + ' 投' + fmtSignedLotsHtml(t) + (d !== null ? (' 自' + fmtSignedLotsHtml(d)) : '') + ' 合<b>' + fmtSignedLotsHtml(tot) + '</b></div>');
      }}
    }});
    if (!pills.length) {{
      var f5 = num(it.radar_foreign_5d), t5 = num(it.radar_trust_5d), d5 = num(it.radar_dealer_5d);
      if (f5 !== null || t5 !== null || d5 !== null) {{
        var tot5 = (f5 || 0) + (t5 || 0) + (d5 || 0);
        pills.push('<div class="chips-pill mono"><b>近5日</b> 外' + fmtSignedLotsHtml(f5) + ' 投' + fmtSignedLotsHtml(t5) + (d5 !== null ? (' 自' + fmtSignedLotsHtml(d5)) : '') + ' 合<b>' + fmtSignedLotsHtml(tot5) + '</b></div>');
      }}
    }}

    var barChartsHtml = daily.length
      ? '<div class="chips-bar-grid">' +
          renderChipBarSvg(daily, 1, "外資每日買賣超") +
          renderChipBarSvg(daily, 2, "投信每日買賣超") +
          renderChipBarSvg(daily, 3, "自營商每日買賣超") +
        '</div>'
      : '<div class="muted" style="font-size:0.78rem;margin-top:8px;">尚無近 60 日逐日柱狀圖資料。</div>';

    var tableHtml = daily.length
      ? '<div class="chips-scroll"><table class="chips-tbl"><thead><tr><th>日期</th><th>外資</th><th>投信</th><th>自營</th><th>合計</th></tr></thead><tbody>' +
          daily.slice(-60).reverse().map(function(r) {{
            return '<tr><td class="mono">' + escHtml(r[0]) + '</td>' +
              '<td class="mono">' + fmtSignedLotsHtml(r[1]) + '</td>' +
              '<td class="mono">' + fmtSignedLotsHtml(r[2]) + '</td>' +
              '<td class="mono">' + fmtSignedLotsHtml(r[3]) + '</td>' +
              '<td class="mono"><b>' + fmtSignedLotsHtml(r[4]) + '</b></td></tr>';
          }}).join("") +
        '</tbody></table></div>'
      : '<div class="muted" style="padding:24px;text-align:center;font-size:0.8rem;">尚無近 60 日逐日三大法人明細</div>';

    return '<div class="detail-panel chips-full-panel">' +
      '<div class="detail-panel-title"><span>📊 近 60 日三大法人＋自營商買賣超（張 · 紅買綠賣）</span><span class="muted" style="font-size:0.76rem;">' + (daily.length ? '近 ' + daily.length + ' 交易日' : '5日摘要') + '</span></div>' +
      '<div class="muted" style="font-size:0.76rem;line-height:1.45;">' + statusTxt + '</div>' +
      (pills.length ? '<div class="chips-pill-row">' + pills.join("") + '</div>' : '') +
      barChartsHtml +
    '</div>' +
    '<div class="chips-split-2col">' +
      '<div class="detail-panel">' +
        '<div class="detail-panel-title"><span>⏱️ 當日 09:00–13:30 分時走勢（5分K ＋ 昨收基準）</span></div>' +
        renderIntraday5mSvg(it) +
      '</div>' +
      '<div class="detail-panel">' +
        '<div class="detail-panel-title"><span>🏛️ 近 ' + (daily.length || 60) + ' 日三大法人逐日買賣超明細（張）</span></div>' +
        tableHtml +
      '</div>' +
    '</div>';
  }}

  function renderFundamentalsAndTechPanel(it) {{
    var pe = num(it.pe_ratio != null ? it.pe_ratio : it.radar_pe);
    var dy = num(it.dividend_yield != null ? it.dividend_yield : it.radar_dividend_yield);
    var yoy = num(it.radar_rev_yoy);
    var cumYoy = num(it.radar_rev_cum_yoy);
    var ma5 = num(it.dt_ma5);
    var ma20 = num(it.dt_ma20);
    var ma60 = num(it.dt_ma60);
    var bias5 = num(it.bias_ma5);
    var tm = num(it.radar_turnover_m);
    return '<div class="detail-panel">' +
      '<div class="detail-panel-title"><span>📊 基本面與技術體質（對齊 Radar）</span><span class="muted" style="font-size:0.72rem;">' + escHtml(it.radar_industry || "") + '</span></div>' +
      '<div class="metrics-grid">' +
        '<div class="m-item"><span class="m-k">本益比 PE</span><span class="m-v mono">' + (pe !== null ? pe.toFixed(1) : '--') + '</span></div>' +
        '<div class="m-item"><span class="m-k">殖利率</span><span class="m-v mono">' + (dy !== null ? dy.toFixed(2) + '%' : '--') + '</span></div>' +
        '<div class="m-item"><span class="m-k">月營收 YoY</span><span class="m-v mono ' + clsSign(yoy) + '">' + (yoy !== null ? (yoy > 0 ? '+' : '') + yoy.toFixed(1) + '%' : '--') + '</span></div>' +
        '<div class="m-item"><span class="m-k">累計營收 YoY</span><span class="m-v mono ' + clsSign(cumYoy) + '">' + (cumYoy !== null ? (cumYoy > 0 ? '+' : '') + cumYoy.toFixed(1) + '%' : '--') + '</span></div>' +
        '<div class="m-item"><span class="m-k">MA5 / MA20</span><span class="m-v mono">' + (ma5 !== null ? ma5.toFixed(1) : '--') + ' / ' + (ma20 !== null ? ma20.toFixed(1) : '--') + '</span></div>' +
        '<div class="m-item"><span class="m-k">MA60 / MA5乖離</span><span class="m-v mono">' + (ma60 !== null ? ma60.toFixed(1) : '--') + ' / ' + (bias5 !== null ? (bias5 > 0 ? '+' : '') + bias5.toFixed(1) + '%' : '--') + '</span></div>' +
        '<div class="m-item"><span class="m-k">日成交額</span><span class="m-v mono">' + (tm !== null ? (tm / 100).toFixed(2) + '億' : '--') + '</span></div>' +
        '<div class="m-item"><span class="m-k">Radar 評分</span><span class="m-v mono">' + (num(it.radar_score) !== null ? num(it.radar_score).toFixed(1) : '--') + '</span></div>' +
      '</div>' +
    '</div>';
  }}

  function stockDetailHtml(it) {{
    var base = it.base_code || normBaseCode(it.stock_code);
    var pinned = isPinnedCode(base);
    var tm = it.dt_tm || {{}};
    var intra = it.dt_tm_intraday || {{}};
    var plan = it.dt_plan || {{}};
    var ePx = plan.entry != null ? plan.entry : (it.ideal_buy != null ? it.ideal_buy : it.dsa_ideal_buy);
    var sPx = plan.stop != null ? plan.stop : (it.stop_loss != null ? it.stop_loss : it.dsa_stop_loss);
    var tPx = plan.target != null ? plan.target : (it.take_profit != null ? it.take_profit : it.dsa_take_profit);
    var dsaComment = it.dsa_aux_summary || it.one_sentence || it.dsa_one_sentence || "尚無 DSA AI 輔助點評";

    var tfRows = TF_OPTIONS.map(function(o) {{
      var tf = getTfObj(it, o.key);
      var activeCls = state.tfKey === o.key ? "active-tf-row" : "";
      return '<tr class="' + activeCls + '">' +
        '<td><strong>' + escHtml(o.label) + '</strong></td>' +
        '<td class="mono ' + clsSign(tf.ret) + '">' + fmtPct(tf.ret) + '</td>' +
        '<td style="text-align:center;">' + renderMiniCandleSvg(tf) + '</td>' +
        '<td style="text-align:center;">' + renderMiniMacdSvg(tf) + '</td>' +
        '<td class="mono ' + clsSign(tf.bias) + '">' + fmtPct(tf.bias) + '</td>' +
        '<td class="mono">' + (num(tf.trapped) !== null ? num(tf.trapped).toFixed(0) + '%' : '--') + '</td>' +
        '<td class="mono">' + fmtVolLots(tf.vol_lots) + '</td>' +
      '</tr>';
    }}).join("");

    var blocks = Array.isArray(it.dt_block_reasons) ? it.dt_block_reasons : [];
    var warns = Array.isArray(it.dt_warn_reasons) ? it.dt_warn_reasons : [];
    var riskListHtml = "";
    if (blocks.length) {{
      riskListHtml += '<div class="risk-alert"><strong>⛔ 風控攔截原因：</strong><br>' + blocks.map(escHtml).join("<br>") + '</div>';
    }}
    if (warns.length) {{
      riskListHtml += '<div class="risk-alert warn" style="margin-top:6px;"><strong>⚠️ 風控提醒：</strong><br>' + warns.map(escHtml).join("<br>") + '</div>';
    }}
    if (!blocks.length && !warns.length) {{
      riskListHtml = '<div class="badge b-pass" style="padding:6px 10px;">✅ 全數通過 DayTrader 紀律風控檢核</div>';
    }}

    var klinePanelHtml = '<div class="detail-panel">' +
      '<div class="detail-panel-title"><span>📈 ' + escHtml(TF_LABEL_MAP[state.tfKey] || "7日") + ' K 線走勢（黃 MA5 · 藍 MA20 · 紅目標 · 綠停損）</span><span class="muted" style="font-size:0.72rem;">' + escHtml(it.dt_entry_reason || "") + '</span></div>' +
      renderDetailKlineSvg(it).replace("<svg ", '<svg class="detail-kline-svg" ') +
      renderPlanAndSizeRow(it, ePx, sPx, tPx) +
      riskListHtml +
      renderAntiTrapDetailBox(it) +
    '</div>';
    var groqFundHtml = '<div class="detail-col-stack">' +
      '<div class="detail-panel">' +
        '<div class="detail-panel-title"><span>🤖 DSA Groq AI &amp; Radar 輔助分析</span><span>DSA:' + (num(it.dsa_aux_score != null ? it.dsa_aux_score : it.dsa_score) !== null ? num(it.dsa_aux_score != null ? it.dsa_aux_score : it.dsa_score).toFixed(0) : '--') + ' · Radar:' + (num(it.radar_score) !== null ? num(it.radar_score).toFixed(0) : '--') + '</span></div>' +
        renderGroqPointsHtml(dsaComment, it) +
      '</div>' +
      renderFundamentalsAndTechPanel(it) +
    '</div>';
    var chipsSplitParts = renderChips60dFullBlocks(it).split('<div class="chips-split-2col">');
    var chipsBarsHtml = chipsSplitParts[0] || "";
    var intradayChipsHtml = chipsSplitParts.length > 1 ? ('<div class="chips-split-2col">' + chipsSplitParts[1]) : "";
    var detailBlocksMap = {{
      kline_plan: klinePanelHtml,
      groq_fund: groqFundHtml,
      chips_bars: chipsBarsHtml,
      intraday_chips: intradayChipsHtml,
      sandaoliu: sanDaoLiuDetailHtml(it)
    }};
    var orderedOverviewHtml = (function() {{
      var order = uiLayout.detailOrder || DEFAULT_UI_LAYOUT.detailOrder;
      var show = uiLayout.detailShow || DEFAULT_UI_LAYOUT.detailShow;
      var out = [];
      for (var i = 0; i < order.length; i++) {{
        var k = order[i];
        if (show[k] === false) continue;
        // Keep side-by-side 2-col layout when kline_plan & groq_fund are adjacent
        if ((k === "kline_plan" && order[i + 1] === "groq_fund" && show.groq_fund !== false) ||
            (k === "groq_fund" && order[i + 1] === "kline_plan" && show.kline_plan !== false)) {{
          out.push('<div class="detail-grid">' + detailBlocksMap[k] + detailBlocksMap[order[i + 1]] + '</div>');
          i++;
        }} else {{
          out.push(detailBlocksMap[k] || "");
        }}
      }}
      return '<div class="detail-blocks-stack">' + out.join("") + '</div>';
    }})();

    return '<div class="detail-modal">' +
        '<div class="detail-head">' +
          '<div>' +
            '<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">' +
              '<span style="font-size:1.25rem;font-weight:900;">' + escHtml(it.stock_name) + '</span>' +
              '<span class="stock-code mono" style="font-size:0.95rem;">' + escHtml(it.stock_code) + '</span>' +
              renderRiskBadge(it) + renderEntryBadge(it) +
              (it.radar_industry ? '<span class="badge b-muted">' + escHtml(it.radar_industry) + '</span>' : '') +
              (Array.isArray(it.radar_groups) ? it.radar_groups.map(function(g) {{ return '<span class="badge b-accent">📁 ' + escHtml(g) + '</span>'; }}).join("") : '') +
            '</div>' +
            '<div style="margin-top:6px;display:flex;gap:12px;align-items:baseline;flex-wrap:wrap;" class="mono">' +
              '<span style="font-size:1.3rem;font-weight:900;" class="' + clsSign(it.change_pct) + '">' + fmtPrice(it.price) + '</span>' +
              '<span style="font-weight:800;" class="' + clsSign(it.change_pct) + '">' + fmtPct(it.change_pct) + '</span>' +
              '<span class="muted" style="font-size:0.78rem;">DayTrader 主評分 <strong>' + (num(it.dt_final_score) !== null ? num(it.dt_final_score).toFixed(1) : "--") + '</strong> · RSI14 ' + (num(it.dt_rsi14) !== null ? num(it.dt_rsi14).toFixed(1) : "--") + ' · ATR% ' + (num(it.dt_atr_pct) !== null ? num(it.dt_atr_pct).toFixed(1) + '%' : '--') + '</span>' +
            '</div>' +
          '</div>' +
          '<div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">' +
            '<button type="button" class="btn" data-pin-code="' + escHtml(it.stock_code) + '">' + (pinned ? '📌 已鎖定置頂' : '○ 鎖定比較') + '</button>' +
            '<button type="button" class="btn" data-toggle-wl="' + escHtml(it.stock_code) + '">' + (it.in_personal_watchlist ? '⭐ 已自選' : '☆ 加自選') + '</button>' +
            (it.in_personal_watchlist ? '<button type="button" class="btn" data-edit-wl-grp="' + escHtml(it.stock_code) + '" title="編輯或移動所屬自選分組">✏️ 編輯分組</button>' : '') +
            '<a class="btn" href="' + escHtml(it.yahoo_url || "#") + '" target="_blank" rel="noopener">Yahoo ↗</a>' +
            '<a class="btn" href="' + escHtml(it.mops_url || "#") + '" target="_blank" rel="noopener">重訊 ↗</a>' +
            '<button type="button" class="btn" data-clear-detail>✕ 清除</button>' +
          '</div>' +
        '</div>' +
        ohlcStripHtml(it) +
        '<div class="detail-tabs" role="tablist">' +
          '<button type="button" class="detail-tab-btn' + (state.detailTab === "overview" ? " active" : "") + '" data-detail-tab="overview">📊 綜合看盤</button>' +
          '<button type="button" class="detail-tab-btn' + (state.detailTab === "timemachine" ? " active" : "") + '" data-detail-tab="timemachine">⏳ 時光機 10,000次</button>' +
          '<button type="button" class="detail-tab-btn' + (state.detailTab === "tfmatrix" ? " active" : "") + '" data-detail-tab="tfmatrix">⏱️ 多週期矩陣</button>' +
        '</div>' +

        '<div class="detail-tab-panel' + (state.detailTab === "overview" ? " active" : "") + '" data-detail-panel="overview">' +
          orderedOverviewHtml +
        '</div>' +

        '<div class="detail-tab-panel' + (state.detailTab === "timemachine" ? " active" : "") + '" data-detail-panel="timemachine">' +
          '<div class="detail-panel">' +
            '<div class="detail-panel-title"><span>⏳ 時光機 10,000 次蒙地卡羅回測</span><span class="badge b-muted">' + escHtml(tm.horizon_label || "10交易日") + '</span></div>' +
            (tm.p_target != null ? (
              renderTimeMachineBlock(it) +
              '<div style="font-size:0.74rem;color:var(--text-2);line-height:1.45;">' + escHtml(tm.verdict_text || "") + '</div>' +
              '<div class="metrics-grid" style="margin-top:4px;">' +
                '<div class="m-item"><span class="m-k">模擬中位數價</span><span class="m-v mono">' + fmtPrice(tm.median_close) + '</span></div>' +
                '<div class="m-item"><span class="m-k">5% ~ 95% 區間</span><span class="m-v mono">' + fmtPrice(tm.p5_close) + ' ~ ' + fmtPrice(tm.p95_close) + '</span></div>' +
                (intra.verdict_label ? '<div class="m-item"><span class="m-k">盤中5分K時光機</span><span class="m-v">' + escHtml(intra.verdict_label) + '</span></div>' : '') +
                (intra.avg_R != null ? '<div class="m-item"><span class="m-k">盤中5分K均R</span><span class="m-v mono ' + clsSign(intra.avg_R) + '">' + (intra.avg_R > 0 ? '+' : '') + Number(intra.avg_R).toFixed(2) + 'R</span></div>' : '') +
              '</div>'
            ) : '<div class="muted">尚無時光機回測數據</div>') +
          '</div>' +
        '</div>' +

        '<div class="detail-tab-panel' + (state.detailTab === "tfmatrix" ? " active" : "") + '" data-detail-panel="tfmatrix">' +
          '<div class="detail-panel">' +
            '<div class="detail-panel-title"><span>⏱️ 1日 ～ 6個月 多週期分析矩陣</span><span class="muted" style="font-size:0.94rem;">目前檢視：' + escHtml(TF_LABEL_MAP[state.tfKey] || "1日") + '</span></div>' +
            '<table class="detail-tf-table"><thead><tr><th>週期</th><th>漲跌</th><th style="text-align:center;">K線</th><th style="text-align:center;">MACD</th><th>乖離</th><th>套牢</th><th>均量</th></tr></thead><tbody>' + tfRows + '</tbody></table>' +
          '</div>' +
        '</div>' +
        /* 三刀流 is now rendered inside orderedOverviewHtml (customizable order). */
      '</div>';
  }}

  /* Right split-pane: shows the selected stock's detail in place.
     Clicking another stock swaps the pane; the selection persists across
     tab switches and filters. Skips re-rendering when the same stock is
     already shown (keeps the pane's scroll position). */
  function renderDetailPane(force) {{
    var pane = document.getElementById("detail-pane");
    if (!pane) return;
    if (!state.detailCode) {{
      if (state.detailRenderedCode !== null || !pane.innerHTML) {{
        pane.innerHTML = '<div class="detail-placeholder">👈 點選左側任一股票，<br>右欄即時顯示該股詳細資料。</div>';
        state.detailRenderedCode = null;
      }}
      markSelectedStock(null);
      return;
    }}
    if (!force && state.detailRenderedCode === state.detailCode) {{
      markSelectedStock(state.detailCode);
      return;
    }}
    var it = findStockByCode(state.detailCode);
    if (!it) {{
      pane.innerHTML = '<div class="detail-placeholder">找不到 ' + escHtml(state.detailCode) + ' 的資料。</div>';
      state.detailRenderedCode = null;
      markSelectedStock(null);
      return;
    }}
    state.detailCode = it.stock_code;
    pane.innerHTML = stockDetailHtml(it);
    state.detailRenderedCode = it.stock_code;
    markSelectedStock(it.stock_code);
  }}

  function markSelectedStock(code) {{
    document.querySelectorAll(".detail-selected").forEach(function(el) {{ el.classList.remove("detail-selected"); }});
    if (!code) return;
    var b = normBaseCode(code);
    document.querySelectorAll("[data-open-detail], article.stock-card[data-code]").forEach(function(el) {{
      var c = el.getAttribute("data-open-detail") || el.getAttribute("data-code");
      if (c && normBaseCode(c) === b) el.classList.add("detail-selected");
    }});
  }}

  function selectStock(rawCode) {{
    var it = findStockByCode(rawCode);
    if (!it) return;
    state.detailCode = it.stock_code;
    renderDetailPane();
  }}

  function clearDetailPane() {{
    state.detailCode = null;
    renderDetailPane();
  }}

  /* Open the split-pane workbench for a one-click list: the list on the
     left (#content-area), the first item's detail on the right. */
  function openActionWorkbench(kind) {{
    state.workbench = kind || null;
    renderContent();
    if (state.workbench) {{
      var list = state.workbench === "buy" ? (DATA.buy_list || []) : (DATA.sell_list || []);
      if (list.length) selectStock(list[0].stock_code);
      else clearDetailPane();
    }}
  }}

  /* Combined universe: watchlist + all_items deduped by stock code
     (upper-cased full code, mirroring candidateCount() and the server
     _combined_pool_counts()). renderKpis() and renderDivergenceBoard()
     must both use these helpers, so every KPI number equals its
     bucket-list length. */
  function combinedItems() {{
    var poolMap = {{}};
    var combined = [];
    (Array.isArray(DATA.watchlist_items) ? DATA.watchlist_items : []).concat(Array.isArray(DATA.all_items) ? DATA.all_items : []).forEach(function(it) {{
      var c = String(it.stock_code || "").toUpperCase();
      if (!c || poolMap[c]) return;
      poolMap[c] = true;
      combined.push(it);
    }});
    return combined;
  }}

  /* Disjoint partition — disposal takes precedence: a disposal stock
     counts in BLOCK even when its verdict is PASS/WARN, so
     pass + warn + block + nodata === pool exactly. */
  function bucketLists(items) {{
    return {{
      pass: items.filter(function(x) {{ return x.dt_risk_verdict === "PASS" && !x.is_disposal; }}),
      tmEdge: items.filter(function(x) {{ return x.dt_tm && num(x.dt_tm.edge_pct) !== null && num(x.dt_tm.edge_pct) >= 5; }}),
      warn: items.filter(function(x) {{ return x.dt_risk_verdict === "WARN" && !x.is_disposal; }}),
      block: items.filter(function(x) {{ return x.dt_risk_verdict === "BLOCK" || x.is_disposal; }}),
      triggered: items.filter(function(x) {{ return x.dt_entry_status === "triggered"; }}),
      nodata: items.filter(function(x) {{ return !x.dt_risk_verdict && !x.is_disposal; }})
    }};
  }}

  /* Buy/sell candidate pool size (dedup by stock code, mirrors the server
     build_sell_list / build_buy_list candidate set). */
  function candidateCount() {{
    var seen = {{}};
    var n = 0;
    (Array.isArray(DATA.all_items) ? DATA.all_items : []).concat(Array.isArray(DATA.watchlist_items) ? DATA.watchlist_items : []).forEach(function(it) {{
      var c = String(it.stock_code || "").toUpperCase();
      if (c && !seen[c]) {{ seen[c] = true; n += 1; }}
    }});
    return n;
  }}

  function renderDivergenceBoard() {{
    var combined = combinedItems();
    var bl = bucketLists(combined);
    var buckets = [
      {{ key: "pass", title: "✅ PASS 可執行計畫", cls: "tw-up", list: bl.pass }},
      {{ key: "tm_edge", title: "⏳ 時光機高勝率優勢", cls: "tw-up", list: bl.tmEdge }},
      {{ key: "warn", title: "⚠️ WARN 等待確認", cls: "", list: bl.warn }},
      {{ key: "block", title: "⛔ BLOCK 風控攔截／排雷", cls: "tw-down", list: bl.block }}
    ];
    return '<div class="bucket-grid">' + buckets.map(function(b) {{
      var body = b.list.length ? b.list.slice(0, 30).map(function(it) {{
        var tm = it.dt_tm || {{}};
        var avgR = num(tm.avg_R);
        var reason = (Array.isArray(it.dt_block_reasons) && it.dt_block_reasons.length)
          ? it.dt_block_reasons[0]
          : ((Array.isArray(it.dt_warn_reasons) && it.dt_warn_reasons.length) ? it.dt_warn_reasons[0] : (tm.verdict_label || it.dt_entry_reason || ""));
        var nbInner = nameBadgesInner(it);
        var hasSdl = !!(it.san_dao_liu && it.san_dao_liu.formation && it.san_dao_liu.formation !== "insufficient");
        var nbLine = nbInner
          ? '<div class="name-badges" style="margin-top:4px;">' + nbInner + (hasSdl ? '' : '<span class="muted" style="font-size:0.94rem;">三刀流：資料不足</span>') + '</div>'
          : '<div style="margin-top:4px;font-size:0.94rem;"><span class="muted">三刀流：資料不足</span></div>';
        return '<div class="bucket-item row-clickable' + (it.orange_highlight ? ' orange-card' : '') + '" data-open-detail="' + escHtml(it.stock_code) + '">' +
          '<div style="display:flex;justify-content:space-between;gap:6px;">' +
            '<span><strong>' + escHtml(it.stock_name) + '</strong> <span class="stock-code mono">' + escHtml(it.base_code) + '</span></span>' +
            '<span class="mono ' + clsSign(it.change_pct) + '">' + fmtPrice(it.price) + ' (' + fmtPct(it.change_pct) + ')</span>' +
          '</div>' +
          nbLine +
          '<div style="display:flex;justify-content:space-between;margin-top:4px;font-size:0.94rem;color:var(--muted);">' +
            '<span>主評分 <strong class="mono">' + (num(it.dt_final_score != null ? it.dt_final_score : it.consensus_score) !== null ? num(it.dt_final_score != null ? it.dt_final_score : it.consensus_score).toFixed(1) : "--") + '</strong></span>' +
            '<span class="mono ' + clsSign(avgR) + '">時光機均R ' + (avgR !== null ? ((avgR > 0 ? "+" : "") + avgR.toFixed(2)) : "--") + '</span>' +
          '</div>' +
          (reason ? '<div style="margin-top:3px;font-size:0.94rem;color:var(--text-2);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">' + escHtml(reason) + '</div>' : '') +
        '</div>';
      }}).join("") : '<div class="empty-state" style="padding:18px 10px;">目前無符合條件個股</div>';
      return '<div class="bucket-col">' +
        '<div class="bucket-head"><span class="' + b.cls + '">' + escHtml(b.title) + '</span><span class="tab-badge mono">' + b.list.length + '</span></div>' +
        body +
      '</div>';
    }}).join("") + '</div>';
  }}

  /* Compact radar-style left list for room mode: two-line rows
     (name+code / verdict+score+三刀流 | price+change). Reuses the same
     filtered items, sorting and click-to-detail as the table. */
  function renderRoomList(items, title) {{
    var head = '<div class="room-list-head"><span>' + escHtml(title) + '（點選同步右側詳細資料）</span><span class="mono">' + items.length + ' 檔</span></div>';
    if (!items.length) return head + '<div class="empty-state">查無符合目前篩選條件的個股。</div>';
    var rows = items.map(function(it) {{
      var code = it.stock_code || "";
      var base = it.base_code || normBaseCode(code);
      var dtScore = num(it.dt_final_score != null ? it.dt_final_score : it.consensus_score);
      var pinned = isPinnedCode(base);
      var alerts = "";
      if (it.is_disposal) alerts += '<span class="badge b-block">處置</span>';
      else if (it.is_notice) alerts += '<span class="badge b-amber">注意</span>';
      alerts += renderAntiTrapBadges(it, 2);
      alerts += renderMustbuyAlertBadges(it);
      return '<div class="room-row row-clickable" data-open-detail="' + escHtml(code) + '">' +
        '<div class="room-row-l">' +
          '<div class="room-row-name">' + (pinned ? '📌 ' : '') + escHtml(it.stock_name) + ' <span class="stock-code mono">' + escHtml(base) + '</span>' + alerts + '</div>' +
          '<div class="room-row-sub">' + renderRiskBadge(it) + '<span class="mono">分 ' + (dtScore !== null ? dtScore.toFixed(1) : '--') + '</span>' + sanDaoLiuBadge(it) + '</div>' +
        '</div>' +
        '<div class="room-row-r">' +
          '<div class="room-row-price mono ' + clsSign(it.change_pct) + '">' + fmtPrice(it.price) + '</div>' +
          '<div class="mono ' + clsSign(it.change_pct) + '" style="font-size:0.78rem;">' + fmtPct(it.change_pct) + '</div>' +
          (state.tab === "watchlist" ? '<div class="room-row-ops"><button type="button" class="mini-btn" style="padding:1px 5px;font-size:0.7rem;" data-edit-wl-grp="' + escHtml(code) + '" title="編輯自選分組">✏️編輯</button><button type="button" class="mini-btn danger" style="padding:1px 5px;font-size:0.7rem;" data-remove-wl="' + escHtml(code) + '" title="從自選股移除">移除</button></div>' : '') +
        '</div>' +
      '</div>';
    }}).join("");
    return head + '<div class="room-list">' + rows + '</div>';
  }}

  /* Multi-chart wall (🧩 一鍵多圖走勢牆, mirrors radar's renderWallGrid):
     one card per stock in the CURRENT filtered list (same items, sorting
     and filters as the room list; uncapped like radar — the toolbar
     filter already narrows the list). Each card: name/code, risk badge,
     price+change, last-20-day mini K-line, OHLC+volume,法人 chips+score.
     No intraday toggle: the static payload has no 5-min price series
     (dt_tm_intraday is a Time Machine simulation, not price bars), so
     the wall always shows the 20-day K-line. Click a card → room mode
     with that stock's detail (handled in the content click delegate). */
  function renderWallMiniKlineSvg(it) {{
    var bars = tfWindow(Array.isArray(it.dt_chart_bars) ? it.dt_chart_bars : []).bars;
    if (bars.length < 1) return '<span class="dim">–</span>';
    var W = 120, H = 36, pad = 2;
    var hi = -Infinity, lo = Infinity;
    bars.forEach(function(b) {{
      if (b[2] > hi) hi = b[2];
      if (b[3] < lo) lo = b[3];
    }});
    var span = Math.max(hi - lo, Math.abs(hi) * 0.005, 1e-6);
    var step = (W - pad * 2) / bars.length;
    var bw = Math.max(1.8, Math.min(18, step * 0.65));
    function yOf(v) {{ return pad + ((hi - v) / span) * (H - pad * 2); }}
    var out = bars.map(function(b, i) {{
      var x = pad + (i + 0.5) * step;
      var o = b[1], h = b[2], l = b[3], c = b[4];
      var col = c >= o ? "#ef4444" : "#22c55e";
      var yTop = yOf(Math.max(o, c)), yBot = yOf(Math.min(o, c));
      return '<line x1="' + x.toFixed(1) + '" x2="' + x.toFixed(1) + '" y1="' + yOf(h).toFixed(1) + '" y2="' + yOf(l).toFixed(1) + '" stroke="' + col + '" stroke-width="1"/>' +
        '<rect x="' + (x - bw / 2).toFixed(1) + '" y="' + yTop.toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + Math.max(1.5, yBot - yTop).toFixed(1) + '" fill="' + col + '" rx="0.6"/>';
    }}).join("");
    return '<svg viewBox="0 0 ' + W + ' ' + H + '" aria-label="Mini K-Line">' + out + '</svg>';
  }}

  function renderWallCard(it) {{
    var code = it.stock_code || "";
    var base = it.base_code || normBaseCode(code);
    var dtScore = num(it.dt_final_score != null ? it.dt_final_score : it.consensus_score);
    var bars = Array.isArray(it.dt_chart_bars) ? it.dt_chart_bars : [];
    var lastB = bars.length ? bars[bars.length - 1] : null;
    var ohlcLine = lastB
      ? '開 ' + fmtPrice(lastB[1]) + ' · 高 ' + fmtPrice(lastB[2]) + ' · 低 ' + fmtPrice(lastB[3]) + ' · 量 ' + fmtVolLots(lastB[5])
      : '開 – · 高 – · 低 – · 量 –';
    /* 法人 chips mirror radar's 5-day foreign/trust logic. */
    var f5 = num(it.radar_foreign_5d), t5 = num(it.radar_trust_5d);
    var chipTag = "";
    if (f5 !== null && t5 !== null) {{
      if (f5 > 0 && t5 > 0) chipTag = '<span class="badge b-pass">土洋同買</span>';
      else if (t5 > 0) chipTag = '<span class="badge b-accent">投信買超</span>';
      else if (f5 > 0) chipTag = '<span class="badge b-amber">外資買超</span>';
      else chipTag = '<span class="badge b-muted">法人觀望/賣超</span>';
    }}
    return '<div class="wall-card row-clickable" data-open-detail="' + escHtml(code) + '">' +
      '<div class="wall-card-top"><div><b>' + escHtml(it.stock_name) + '</b> <span class="mono dim small">' + escHtml(base) + '</span></div>' + renderRiskBadge(it) + '</div>' +
      '<div class="wall-price mono ' + clsSign(it.change_pct) + '">' + fmtPrice(it.price) + ' <span style="font-size:15px;">' + fmtPct(it.change_pct) + '</span></div>' +
      '<div class="wall-svg-box">' + renderWallMiniKlineSvg(it) + '</div>' +
      '<div class="small mono dim wall-ohlc" title="' + escHtml(ohlcLine) + '">' + escHtml(ohlcLine) + '</div>' +
      '<div style="margin-top:6px;display:flex;gap:5px;flex-wrap:wrap;">' + chipTag + ' <span class="badge">主評分 ' + (dtScore !== null ? dtScore.toFixed(1) : '--') + '</span>' + sanDaoLiuBadge(it) + '</div>' +
    '</div>';
  }}

  function renderWallGrid(items, title) {{
    var head = '<div class="wall-toolbar small dim" style="margin-bottom:10px;display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;">' +
      '<span>點擊任一張個股卡片，立即開啟該股左右分欄詳細資料（大 K 線）</span>' +
      '<span class="mono">' + escHtml(title) + ' · 共 ' + items.length + ' 檔</span></div>';
    if (!items.length) return head + '<div class="empty-state">查無符合目前篩選條件的個股。</div>';
    return head + '<div class="wall-grid">' + items.map(renderWallCard).join("") + '</div>';
  }}

  function renderContent() {{
    var el = document.getElementById("content-area");
    if (state.workbench) {{
      el.innerHTML = renderActionWorkbenchHtml(state.workbench);
      return;
    }}
    var actionHtml = renderActionListsHtml();
    if (state.tab === "dual") {{
      var items = getFilteredDualItems();
      if (!items.length) {{
        el.innerHTML = '<div class="empty-state">查無符合目前篩選條件的雙引擎個股，請放寬篩選或切換「全部名單」。</div>';
        return;
      }}
      el.innerHTML = actionHtml + (isRoomMode()
        ? renderRoomList(items, "DayTrader 主引擎精選")
        : isWallMode()
          ? renderWallGrid(items, "DayTrader 主引擎精選")
          : (state.dualView === "table"
            ? renderDualTable(items)
            : '<div class="card-grid">' + items.map(renderDualCard).join("") + '</div>'));
      return;
    }}
    if (state.tab === "watchlist") {{
      var wl = getFilteredWatchlistItems();
      if (!wl.length) {{
        var qRaw = state.wlSearch.trim();
        var qBase = normBaseCode(qRaw);
        var quickBtns = [];
        if (state.wlFilter !== "all") {{
          quickBtns.push('<button type="button" class="btn" id="btn-wl-clear-filter">↺ 顯示全部自選</button>');
        }}
        if (/^[0-9A-Z]{{4,6}}$/.test(qBase)) {{
          quickBtns.push('<button type="button" class="btn" data-quick-add-wl="' + escHtml(qRaw) + '">＋ 立即將「' + escHtml(qBase) + '」加入自選</button>');
        }}
        var extraHtml = quickBtns.length
          ? '<div style="margin-top:12px;display:flex;justify-content:center;gap:8px;flex-wrap:wrap;">' + quickBtns.join("") + '</div>'
          : '';
        el.innerHTML = '<div class="empty-state"><div>查無符合條件的自選股。</div>' + extraHtml + '</div>';
        return;
      }}
      el.innerHTML = actionHtml + (isRoomMode()
        ? renderRoomList(wl, "自選群組計畫")
        : isWallMode()
          ? renderWallGrid(wl, "自選群組計畫")
          : (state.wlView === "table"
            ? renderWatchlistTable(wl)
            : '<div class="card-grid">' + wl.map(renderWatchlistCard).join("") + '</div>'));
      return;
    }}
    el.innerHTML = renderDivergenceBoard();
  }}

  /* Room mode (radar-style workbench) applies to the dual and watchlist
     tabs; the divergence board keeps the full-width layout. The wall
     likewise applies to the dual/watchlist lists, full-width. */
  function isRoomMode() {{
    return state.viewMode === "room" && state.tab !== "divergence";
  }}
  function isWallMode() {{
    return state.viewMode === "wall" && state.tab !== "divergence";
  }}
  /* Table mode renders a horizontal table (not cards): the table needs
     the full content width, so the detail pane hides (see .split-wrap.table).
     Card mode keeps the split pane, and the divergence board / workbench
     keep their current layout (their items open detail in the right pane). */
  function isTableMode() {{
    if (state.workbench) return false;
    if (state.tab === "divergence") return false;
    if (state.tab === "watchlist") return state.viewMode === "table" && state.wlView === "table";
    return state.viewMode === "table" && state.dualView === "table";
  }}
  function applyViewMode() {{
    var wrap = document.querySelector(".split-wrap");
    if (wrap) {{
      wrap.classList.toggle("room", isRoomMode());
      wrap.classList.toggle("wall", isWallMode());
      wrap.classList.toggle("table", isTableMode());
    }}
    /* The switcher sits directly above the list it switches; it has
       nothing to switch on the divergence board or the one-click
       workbench, so it hides there (like the toolbar does). */
    var slot = document.getElementById("view-switcher-slot");
    if (slot) slot.style.display = (state.tab === "divergence" || state.workbench) ? "none" : "flex";
    document.querySelectorAll("[data-view-mode]").forEach(function(b) {{
      b.classList.toggle("active", b.getAttribute("data-view-mode") === state.viewMode);
    }});
    try {{ localStorage.setItem(LS_VIEW_KEY, state.viewMode); }} catch (e) {{}}
  }}

  function renderAll() {{
    document.getElementById("tab-cnt-dual").textContent = String((DATA.top35 || []).length);
    document.getElementById("tab-cnt-wl").textContent = String((DATA.watchlist_items || []).length);
    var divCount = (DATA.all_items || []).filter(function(x) {{
      return x.consensus_tier === "s_consensus" || x.consensus_tier === "radar_strong_overheated" || x.consensus_tier === "dsa_strong_only" || x.is_disposal;
    }}).length;
    document.getElementById("tab-cnt-div").textContent = String(divCount);
    renderKpis();
    renderMaXinfa();
    renderToolbar();
    applyViewMode();
    renderContent();
    renderDetailPane();
  }}

  /* === Client-Side Live CNYES CORS Quote Sync === */
  function isTaipeiTradingHours() {{
    var d = new Date(Date.now() + 8 * 3600 * 1000);
    var wd = d.getUTCDay();
    var mins = (d.getUTCHours() - 9) * 60 + d.getUTCMinutes();
    return wd >= 1 && wd <= 5 && mins >= -2 && mins <= 278;
  }}

  function collectAllTwCodes() {{
    var map = {{}};
    (DATA.all_items || []).concat(DATA.watchlist_items || []).forEach(function(it) {{
      if (it && it.stock_code && /\\.(TW|TWO)$/i.test(it.stock_code)) {{
        map[it.stock_code] = String(it.base_code || it.stock_code.split(".")[0]);
      }}
    }});
    return map;
  }}

  function applyLivePriceMap(quoteByBase) {{
    var updated = 0;
    function patchList(arr) {{
      if (!Array.isArray(arr)) return;
      arr.forEach(function(it) {{
        var base = String(it.base_code || String(it.stock_code || "").split(".")[0]);
        var q = quoteByBase[base];
        if (!q || !(q.price > 0)) return;
        it.price = q.price;
        it.change_pct = q.pct;
        if (q.name && (!it.stock_name || it.stock_name === base)) {{
          it.stock_name = q.name;
        }}
        updated++;
      }});
    }}
    patchList(DATA.top35);
    patchList(DATA.top100);
    patchList(DATA.all_items);
    patchList(DATA.watchlist_items);
    localWlAdded.forEach(function(rec) {{
      var b = normBaseCode(rec.base_code || rec.stock_code);
      var q = quoteByBase[b];
      if (!q) return;
      rec.price = q.price;
      rec.change_pct = q.pct;
      if (q.name && (!rec.stock_name || rec.stock_name === b)) rec.stock_name = q.name;
    }});
    if (localWlAdded.length) saveLocalWatchlistState();
    return updated;
  }}

  async function refreshLiveQuotes(manual) {{
    if (state.liveBusy) return;
    var codeMap = collectAllTwCodes();
    var bases = Object.keys(codeMap).map(function(k) {{ return codeMap[k]; }});
    bases = Array.from(new Set(bases));
    if (!bases.length) return;

    state.liveBusy = true;
    var btn = document.getElementById("btn-live-refresh");
    if (btn) btn.disabled = true;
    var quoteByBase = {{}};
    try {{
      for (var i = 0; i < bases.length; i += 40) {{
        var batch = bases.slice(i, i + 40);
        var syms = batch.map(function(b) {{ return "TWS:" + b + ":STOCK"; }}).join(",");
        var resp = await fetch(LIVE_QUOTE_API_BASE + encodeURIComponent(syms));
        if (!resp.ok) continue;
        var payload = await resp.json();
        var rows = Array.isArray(payload && payload.data) ? payload.data : [];
        rows.forEach(function(row) {{
          var sym = String(row["0"] || "");
          var parts = sym.split(":");
          var base = parts.length >= 2 ? parts[1] : "";
          var price = Number(row["6"]);
          var pct = Number(row["56"]);
          var nm = String(row["200009"] || row["200024"] || "").trim();
          if (base && Number.isFinite(price) && price > 0) {{
            quoteByBase[base] = {{
              price: Number(price.toFixed(2)),
              pct: Number.isFinite(pct) ? Number(pct.toFixed(2)) : 0,
              name: nm
            }};
          }}
        }});
      }}
      var cnt = applyLivePriceMap(quoteByBase);
      if (cnt > 0) {{
        var now = new Date(Date.now() + 8 * 3600 * 1000);
        var hhmmss = String(now.getUTCHours()).padStart(2, "0") + ":" +
          String(now.getUTCMinutes()).padStart(2, "0") + ":" +
          String(now.getUTCSeconds()).padStart(2, "0");
        state.liveUpdatedAt = hhmmss;
        var pill = document.getElementById("live-status-pill");
        if (pill) pill.textContent = "⚡ 即時報價已同步 " + hhmmss + " (" + Object.keys(quoteByBase).length + "檔)";
        rebuildWatchlistAndFlags();
        renderKpis();
        renderContent();
      }} else if (manual) {{
        var pill2 = document.getElementById("live-status-pill");
        if (pill2) pill2.textContent = "🕒 目前維持報表快照價格";
      }}
    }} catch (err) {{
      if (manual) {{
        var pill3 = document.getElementById("live-status-pill");
        if (pill3) pill3.textContent = "⚠️ 即時報價連線暫時不可用";
      }}
    }} finally {{
      state.liveBusy = false;
      if (btn) btn.disabled = false;
    }}
  }}

  /* === Init === */
  document.querySelectorAll(".tab-btn").forEach(function(btn) {{
    btn.addEventListener("click", function() {{
      state.tab = btn.getAttribute("data-tab");
      state.workbench = null;
      document.querySelectorAll(".tab-btn").forEach(function(x) {{
        x.classList.toggle("active", x.getAttribute("data-tab") === state.tab);
      }});
      renderAll();
    }});
  }});

  document.querySelectorAll("[data-view-mode]").forEach(function(btn) {{
    btn.addEventListener("click", function() {{
      var m = btn.getAttribute("data-view-mode");
      if (m !== "table" && m !== "room" && m !== "wall") return;
      state.viewMode = m;
      applyViewMode();
      renderToolbar();
      renderContent();
    }});
  }});

  var contentEl = document.getElementById("content-area");
  if (contentEl) {{
    contentEl.addEventListener("click", function(ev) {{
      var pinBtn = ev.target && ev.target.closest ? ev.target.closest("[data-pin-code]") : null;
      if (pinBtn) {{
        ev.stopPropagation();
        togglePinCode(pinBtn.getAttribute("data-pin-code"));
        return;
      }}
      var sortTh = ev.target && ev.target.closest ? ev.target.closest("[data-sort-col]") : null;
      if (sortTh) {{
        var col = sortTh.getAttribute("data-sort-col");
        if (state.sortCol === col) {{
          state.sortDir = state.sortDir === "desc" ? "asc" : "desc";
        }} else {{
          state.sortCol = col;
          state.sortDir = "desc";
        }}
        renderContent();
        return;
      }}
      var toggleBtn = ev.target && ev.target.closest ? ev.target.closest("[data-toggle-wl]") : null;
      if (toggleBtn) {{
        ev.stopPropagation();
        toggleWatchlistCode(toggleBtn.getAttribute("data-toggle-wl"));
        return;
      }}
      var editGrpBtn = ev.target && ev.target.closest ? ev.target.closest("[data-edit-wl-grp]") : null;
      if (editGrpBtn) {{
        ev.stopPropagation();
        openGroupEditModal(editGrpBtn.getAttribute("data-edit-wl-grp"));
        return;
      }}
      var remBtn = ev.target && ev.target.closest ? ev.target.closest("[data-remove-wl]") : null;
      if (remBtn) {{
        ev.stopPropagation();
        removeWatchlistCode(remBtn.getAttribute("data-remove-wl"));
        return;
      }}
      var quickAddBtn = ev.target && ev.target.closest ? ev.target.closest("[data-quick-add-wl]") : null;
      if (quickAddBtn) {{
        addWatchlistCodesFromInput(quickAddBtn.getAttribute("data-quick-add-wl"));
        return;
      }}
      var clearFilterBtn = ev.target && ev.target.closest ? ev.target.closest("#btn-wl-clear-filter") : null;
      if (clearFilterBtn) {{
        state.wlFilter = "all";
        state.pinnedOnly = false;
        renderAll();
        return;
      }}
      if (ev.target && ev.target.closest && ev.target.closest("a")) return;
      var actionBtn = ev.target && ev.target.closest ? ev.target.closest("[data-action-list]") : null;
      if (actionBtn) {{
        openActionWorkbench(actionBtn.getAttribute("data-action-list"));
        return;
      }}
      var detailEl = ev.target && ev.target.closest ? ev.target.closest("[data-open-detail], article.stock-card[data-code]") : null;
      if (detailEl) {{
        var dCode = detailEl.getAttribute("data-open-detail") || detailEl.getAttribute("data-code");
        if (dCode) {{
          /* Wall card click (mirror radar): leave the wall, open the
             split room with this stock's detail on the right. Same for a
             table-row click in table mode: the table is full-width there
             (detail pane hidden), so open the room to show the detail. */
          var inTableRow = isTableMode() && detailEl.closest && detailEl.closest("tr[data-open-detail]");
          if ((detailEl.closest && detailEl.closest(".wall-card")) || inTableRow) {{
            state.viewMode = "room";
            applyViewMode();
            renderToolbar();
            renderContent();
          }}
          (window.openStockFocus && (!window.getStockViewPref || window.getStockViewPref() !== "split")) ? window.openStockFocus(dCode) : selectStock(dCode);
        }}
      }}
    }});
  }}

  var paneEl = document.getElementById("detail-pane");
  if (paneEl) {{
    paneEl.addEventListener("click", function(ev) {{
      var tabBtn = ev.target && ev.target.closest ? ev.target.closest("[data-detail-tab]") : null;
      if (tabBtn) {{
        state.detailTab = tabBtn.getAttribute("data-detail-tab");
        renderDetailPane(true);
        return;
      }}
      var clearBtn = ev.target && ev.target.closest ? ev.target.closest("[data-clear-detail]") : null;
      if (clearBtn) {{
        clearDetailPane();
        return;
      }}
      var pinBtn = ev.target && ev.target.closest ? ev.target.closest("[data-pin-code]") : null;
      if (pinBtn) {{
        togglePinCode(pinBtn.getAttribute("data-pin-code"));
        return;
      }}
      var editPaneBtn = ev.target && ev.target.closest ? ev.target.closest("[data-edit-wl-grp]") : null;
      if (editPaneBtn) {{
        openGroupEditModal(editPaneBtn.getAttribute("data-edit-wl-grp"));
        return;
      }}
      var wlBtn = ev.target && ev.target.closest ? ev.target.closest("[data-toggle-wl]") : null;
      if (wlBtn) {{
        var c = wlBtn.getAttribute("data-toggle-wl");
        toggleWatchlistCode(c);
        renderDetailPane(true);
      }}
    }});
  }}

  var liveBtn = document.getElementById("btn-live-refresh");
  if (liveBtn) liveBtn.addEventListener("click", function() {{ refreshLiveQuotes(true); }});

  /* === MaTuiTui Floating Modal Event Handlers === */
  var maModalEl = document.getElementById("ma-xinfa-modal");
  var closeMaBtn = document.getElementById("close-ma-xinfa-btn");
  if (closeMaBtn && maModalEl) closeMaBtn.addEventListener("click", function() {{ maModalEl.classList.remove("open"); }});
  if (maModalEl) {{
    maModalEl.addEventListener("click", function(ev) {{
      if (ev.target === maModalEl) maModalEl.classList.remove("open");
    }});
  }}
  document.addEventListener("click", function(ev) {{
    var maTrig = ev.target && ev.target.closest ? ev.target.closest("[data-open-ma-modal]") : null;
    if (maTrig) {{
      openMaXinfaModal();
    }}
  }});

  /* === Radar-style Watchlist Group Edit & Manager Modal Event Handlers === */
  var wlGrpModalEl = document.getElementById("wl-grp-modal");
  var closeWlGrpBtn = document.getElementById("close-wl-grp-btn");
  if (closeWlGrpBtn && wlGrpModalEl) closeWlGrpBtn.addEventListener("click", function() {{ wlGrpModalEl.classList.remove("open"); }});
  if (wlGrpModalEl) {{
    wlGrpModalEl.addEventListener("click", function(ev) {{
      if (ev.target === wlGrpModalEl) {{ wlGrpModalEl.classList.remove("open"); return; }}
      var qBtn = ev.target && ev.target.closest ? ev.target.closest("[data-quick-move-grp]") : null;
      if (qBtn && wlGrpEditCode) {{
        var tgt = qBtn.getAttribute("data-quick-move-grp");
        applyGroupsForCode(wlGrpEditCode, [tgt], "✓ 已將 " + wlGrpEditCode + " 移動至「" + tgt + "」");
        wlGrpModalEl.classList.remove("open");
        var mgrEl = document.getElementById("wl-mgr-modal");
        if (mgrEl && mgrEl.classList.contains("open")) renderWlMgrModalBody();
      }}
    }});
  }}
  var saveWlGrpBtn = document.getElementById("wl-grp-save-btn");
  if (saveWlGrpBtn && wlGrpModalEl) {{
    saveWlGrpBtn.addEventListener("click", function() {{
      if (!wlGrpEditCode) return;
      var checked = [];
      wlGrpModalEl.querySelectorAll('#wl-grp-check-grid input[type="checkbox"]:checked').forEach(function(cb) {{ checked.push(cb.value); }});
      applyGroupsForCode(wlGrpEditCode, checked, "✓ 已更新 " + wlGrpEditCode + " 分組（" + (checked.length ? checked.join("、") : "未分組") + "）");
      wlGrpModalEl.classList.remove("open");
      var mgrEl = document.getElementById("wl-mgr-modal");
      if (mgrEl && mgrEl.classList.contains("open")) renderWlMgrModalBody();
    }});
  }}
  var addCustomGrpBtn = document.getElementById("wl-grp-add-custom-btn");
  if (addCustomGrpBtn && wlGrpModalEl) {{
    addCustomGrpBtn.addEventListener("click", function() {{
      var inp = document.getElementById("wl-grp-new-input");
      var name = String((inp && inp.value) || "").trim();
      if (!name || !wlGrpEditCode) {{ showToast("請輸入新分組名稱"); return; }}
      var checked = [];
      wlGrpModalEl.querySelectorAll('#wl-grp-check-grid input[type="checkbox"]:checked').forEach(function(cb) {{ checked.push(cb.value); }});
      checked.push(name);
      applyGroupsForCode(wlGrpEditCode, checked, "✓ 已新增分組「" + name + "」並加入 " + wlGrpEditCode);
      openGroupEditModal(wlGrpEditCode);
      var mgrEl = document.getElementById("wl-mgr-modal");
      if (mgrEl && mgrEl.classList.contains("open")) renderWlMgrModalBody();
    }});
  }}
  var remWlGrpBtn = document.getElementById("wl-grp-remove-stock-btn");
  if (remWlGrpBtn && wlGrpModalEl) {{
    remWlGrpBtn.addEventListener("click", function() {{
      if (!wlGrpEditCode) return;
      removeWatchlistCode(wlGrpEditCode);
      wlGrpModalEl.classList.remove("open");
      var mgrEl = document.getElementById("wl-mgr-modal");
      if (mgrEl && mgrEl.classList.contains("open")) renderWlMgrModalBody();
    }});
  }}

  var wlMgrModalEl = document.getElementById("wl-mgr-modal");
  var closeWlMgrBtn = document.getElementById("close-wl-mgr-btn");
  if (closeWlMgrBtn && wlMgrModalEl) closeWlMgrBtn.addEventListener("click", function() {{ wlMgrModalEl.classList.remove("open"); }});
  var mgrAddGrpBtn = document.getElementById("wl-mgr-add-grp-btn");
  if (mgrAddGrpBtn) {{
    mgrAddGrpBtn.addEventListener("click", function() {{
      var inp = document.getElementById("wl-mgr-new-grp-input");
      var name = String((inp && inp.value) || "").trim();
      if (!name) {{ showToast("請輸入分組名稱"); return; }}
      if (getAllWatchlistGroups().indexOf(name) < 0) {{
        localWlCustomGroups.push(name);
        DATA.watchlist_groups = getAllWatchlistGroups();
        saveLocalWatchlistState();
        renderToolbar();
        showToast("✓ 已新增分組「" + name + "」");
      }}
      if (inp) inp.value = "";
      wlMgrFilterGrp = name;
      renderWlMgrModalBody();
    }});
  }}
  var mgrCopyYamlBtn = document.getElementById("wl-mgr-copy-yaml-btn");
  if (mgrCopyYamlBtn) mgrCopyYamlBtn.addEventListener("click", copyWatchlistYaml);
  var mgrSyncRadarBtn = document.getElementById("wl-mgr-sync-radar-btn");
  if (mgrSyncRadarBtn) mgrSyncRadarBtn.addEventListener("click", syncWatchlistFromRadar);
  var mgrImportBtn = document.getElementById("wl-mgr-import-btn");
  if (mgrImportBtn) mgrImportBtn.addEventListener("click", function() {{
    var ta = document.getElementById("wl-mgr-import-text");
    importRadarWatchlistText(ta ? ta.value : "");
    if (ta) ta.value = "";
  }});
  if (wlMgrModalEl) {{
    wlMgrModalEl.addEventListener("click", function(ev) {{
      if (ev.target === wlMgrModalEl) {{ wlMgrModalEl.classList.remove("open"); return; }}
      var upBtn = ev.target && ev.target.closest ? ev.target.closest("[data-grp-up]") : null;
      if (upBtn) {{ moveWatchlistGroup(upBtn.getAttribute("data-grp-up"), -1); return; }}
      var dnBtn = ev.target && ev.target.closest ? ev.target.closest("[data-grp-dn]") : null;
      if (dnBtn) {{ moveWatchlistGroup(dnBtn.getAttribute("data-grp-dn"), 1); return; }}
      var renBtn = ev.target && ev.target.closest ? ev.target.closest("[data-grp-ren]") : null;
      if (renBtn) {{ renameWatchlistGroup(renBtn.getAttribute("data-grp-ren")); return; }}
      var delGrpBtn = ev.target && ev.target.closest ? ev.target.closest("[data-grp-del]") : null;
      if (delGrpBtn) {{ deleteWatchlistGroup(delGrpBtn.getAttribute("data-grp-del")); return; }}
      var fBtn = ev.target && ev.target.closest ? ev.target.closest("[data-mgr-grp]") : null;
      if (fBtn) {{
        wlMgrFilterGrp = fBtn.getAttribute("data-mgr-grp") || "all";
        renderWlMgrModalBody();
        return;
      }}
      var eBtn = ev.target && ev.target.closest ? ev.target.closest("[data-edit-wl-grp]") : null;
      if (eBtn) {{
        openGroupEditModal(eBtn.getAttribute("data-edit-wl-grp"));
        return;
      }}
      var dBtn = ev.target && ev.target.closest ? ev.target.closest("[data-mgr-del]") : null;
      if (dBtn) {{
        removeWatchlistCode(dBtn.getAttribute("data-mgr-del"));
        renderWlMgrModalBody();
        return;
      }}
    }});
  }}

  /* === Interactive UI Layout Studio Event Handlers === */
  var lsBtn = document.getElementById("btn-layout-studio");
  var lsModal = document.getElementById("layout-studio-modal");
  var lsClose = document.getElementById("close-layout-studio-btn");
  if (lsBtn) lsBtn.addEventListener("click", openLayoutStudioModal);
  if (lsClose && lsModal) lsClose.addEventListener("click", function() {{ lsModal.classList.remove("open"); }});
  if (lsModal) {{
    lsModal.addEventListener("click", function(ev) {{
      if (ev.target === lsModal) {{ lsModal.classList.remove("open"); return; }}
      var dup = ev.target && ev.target.closest ? ev.target.closest("[data-ls-dup]") : null;
      if (dup) {{
        var k = dup.getAttribute("data-ls-dup");
        var i = uiLayout.detailOrder.indexOf(k);
        if (i > 0) {{ var t = uiLayout.detailOrder[i - 1]; uiLayout.detailOrder[i - 1] = k; uiLayout.detailOrder[i] = t; saveAndApplyUiLayout(); renderLayoutStudioBody(); renderDetailPane(true); }}
        return;
      }}
      var ddn = ev.target && ev.target.closest ? ev.target.closest("[data-ls-ddn]") : null;
      if (ddn) {{
        var k2 = ddn.getAttribute("data-ls-ddn");
        var i2 = uiLayout.detailOrder.indexOf(k2);
        if (i2 >= 0 && i2 < uiLayout.detailOrder.length - 1) {{ var t2 = uiLayout.detailOrder[i2 + 1]; uiLayout.detailOrder[i2 + 1] = k2; uiLayout.detailOrder[i2] = t2; saveAndApplyUiLayout(); renderLayoutStudioBody(); renderDetailPane(true); }}
        return;
      }}
    }});
    lsModal.addEventListener("change", function(ev) {{
      var el = ev.target;
      if (!el) return;
      if (el.hasAttribute("data-ls-top")) {{
        uiLayout[el.getAttribute("data-ls-top")] = !!el.checked;
        saveAndApplyUiLayout();
      }} else if (el.hasAttribute("data-ls-col")) {{
        uiLayout.tableCols[el.getAttribute("data-ls-col")] = !!el.checked;
        saveAndApplyUiLayout();
      }} else if (el.hasAttribute("data-ls-dshow")) {{
        uiLayout.detailShow[el.getAttribute("data-ls-dshow")] = !!el.checked;
        saveAndApplyUiLayout();
        renderDetailPane(true);
      }} else if (el.id === "ls-kpi-cols") {{
        uiLayout.kpiCols = Number(el.value) || 5;
        saveAndApplyUiLayout();
      }} else if (el.id === "ls-density") {{
        uiLayout.density = el.value || "normal";
        saveAndApplyUiLayout();
      }}
    }});
    lsModal.addEventListener("input", function(ev) {{
      var el = ev.target;
      if (!el) return;
      if (el.id === "ls-left-width") {{
        uiLayout.leftWidth = Number(el.value) || 320;
        var v = document.getElementById("ls-left-width-val"); if (v) v.textContent = uiLayout.leftWidth + "px";
        saveAndApplyUiLayout();
      }} else if (el.id === "ls-kline-scale") {{
        uiLayout.klineScale = Number(el.value) || 100;
        var v2 = document.getElementById("ls-kline-scale-val"); if (v2) v2.textContent = uiLayout.klineScale + "%";
        saveAndApplyUiLayout();
      }}
    }});
  }}
  var lsPreC = document.getElementById("ls-preset-compact");
  if (lsPreC) lsPreC.addEventListener("click", function() {{
    uiLayout.showKpi = true; uiLayout.showMa = false; uiLayout.showTfBar = false; uiLayout.showBudget = false;
    uiLayout.kpiCols = 5; uiLayout.density = "compact"; uiLayout.klineScale = 80;
    saveAndApplyUiLayout(); renderLayoutStudioBody(); renderDetailPane(true);
    showToast("✓ 已套用「極速看盤」配置");
  }});
  var lsPreF = document.getElementById("ls-preset-full");
  if (lsPreF) lsPreF.addEventListener("click", function() {{
    uiLayout = JSON.parse(JSON.stringify(DEFAULT_UI_LAYOUT));
    saveAndApplyUiLayout(); renderLayoutStudioBody(); renderDetailPane(true);
    showToast("✓ 已套用「完整研究」配置");
  }});
  var lsReset = document.getElementById("ls-reset-btn");
  if (lsReset) lsReset.addEventListener("click", function() {{
    uiLayout = JSON.parse(JSON.stringify(DEFAULT_UI_LAYOUT));
    try {{ localStorage.removeItem(LS_UI_LAYOUT_KEY); }} catch (e) {{}}
    saveAndApplyUiLayout(); renderLayoutStudioBody(); renderDetailPane(true);
    showToast("↺ 已還原預設版面");
  }});
  var lsCopy = document.getElementById("ls-copy-json");
  if (lsCopy) lsCopy.addEventListener("click", function() {{
    var txt = JSON.stringify(uiLayout, null, 2);
    if (navigator.clipboard && navigator.clipboard.writeText) {{
      navigator.clipboard.writeText(txt).then(function() {{ showToast("✓ 已複製版面設定 JSON，貼給 AI 即可設為永久預設！"); }}).catch(function() {{ showToast("複製失敗"); }});
    }}
  }});

  initStaticRiskStore();
  loadUiLayout();
  saveAndApplyUiLayout();
  loadLocalWatchlistState();
  rebuildWatchlistAndFlags();
  initDisplayAndTheme();
  renderAll();

  if (isTaipeiTradingHours()) {{
    refreshLiveQuotes(false);
    setInterval(function() {{
      if (isTaipeiTradingHours()) refreshLiveQuotes(false);
    }}, 45000);
  }}
}})();
</script>{render_dsa_stock_focus_tail()}</body>
</html>
"""
    return html_doc


def write_cloud_cockpit_pages(
    *,
    output_dir: Path | str,
    comparison: Dict[str, Any],
    watchlist: Dict[str, Any],
    run_meta: Optional[Dict[str, Any]] = None,
    low_zone: Optional[Dict[str, Any]] = None,
    buy_list: Optional[List[Dict[str, Any]]] = None,
    sell_list: Optional[List[Dict[str, Any]]] = None,
    ma_xinfa: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Write index.html, cloud_cockpit_latest.json, dated archive HTML, and .nojekyll."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    archive_dir = out_dir / "archive"
    archive_dir.mkdir(parents=True, exist_ok=True)

    bundle = build_cloud_cockpit_bundle(
        comparison=comparison,
        watchlist=watchlist,
        run_meta=run_meta,
        low_zone=low_zone,
        buy_list=buy_list,
        sell_list=sell_list,
        ma_xinfa=ma_xinfa,
    )
    html_text = render_cloud_cockpit_html(
        comparison=comparison,
        watchlist=watchlist,
        run_meta=run_meta,
        low_zone=low_zone,
        buy_list=buy_list,
        sell_list=sell_list,
        ma_xinfa=ma_xinfa,
    )

    index_path = out_dir / "index.html"
    json_path = out_dir / "cloud_cockpit_latest.json"
    archive_path = archive_dir / f"DSA_Cockpit_{bundle['trade_date']}.html"
    nojekyll_path = out_dir / ".nojekyll"

    index_path.write_text(html_text, encoding="utf-8")
    json_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    archive_path.write_text(html_text, encoding="utf-8")
    nojekyll_path.write_text("", encoding="utf-8")

    validate_published_pages(out_dir)

    logger.info(
        "[CloudCockpit] Wrote static pages to %s (top35=%d, watchlist=%d, bytes=%d)",
        out_dir,
        len(bundle["top35"]),
        len(bundle["watchlist_items"]),
        len(html_text.encode("utf-8")),
    )
    return {
        "index_path": str(index_path),
        "json_path": str(json_path),
        "archive_path": str(archive_path),
        "trade_date": bundle["trade_date"],
        "top35_count": len(bundle["top35"]),
        "watchlist_count": len(bundle["watchlist_items"]),
        "html_bytes": len(html_text.encode("utf-8")),
    }


def validate_published_pages(output_dir: Path | str) -> None:
    """Pre-publish health gate verifying rendered HTML and JSON integrity."""
    out_dir = Path(output_dir)
    index_path = out_dir / "index.html"
    json_path = out_dir / "cloud_cockpit_latest.json"

    if not index_path.is_file():
        raise RuntimeError(f"Pre-publish gate failed: missing {index_path}")
    html_text = index_path.read_text(encoding="utf-8")
    if len(html_text) < 4000 or "</html>" not in html_text or "dsa_cloud_cockpit.v1" not in html_text:
        raise RuntimeError("Pre-publish gate failed: index.html appears truncated or malformed")

    if not json_path.is_file():
        raise RuntimeError(f"Pre-publish gate failed: missing {json_path}")
    parsed = json.loads(json_path.read_text(encoding="utf-8"))
    if parsed.get("schema_version") != "dsa_cloud_cockpit.v1":
        raise RuntimeError("Pre-publish gate failed: invalid cloud_cockpit_latest.json schema")
