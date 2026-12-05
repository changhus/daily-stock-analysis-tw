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
) -> Dict[str, Any]:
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
        "pages_url": str(meta.get("pages_url") or ""),
        "analyzed_count": int(meta.get("analyzed_count") or 0),
        "available_industries": list(comparison.get("available_industries") or []),
        "active_snapshot": comparison.get("active_snapshot"),
        "comparison_summary": cmp_summary,
        "watchlist_summary": wl_summary,
        "watchlist_groups": list(watchlist.get("watchlist_groups") or []),
        "top35": top35,
        "top100": top100,
        "all_items": all_items,
        "watchlist_items": wl_items_sorted,
    }


def render_cloud_cockpit_html(
    *,
    comparison: Dict[str, Any],
    watchlist: Dict[str, Any],
    run_meta: Optional[Dict[str, Any]] = None,
) -> str:
    """Render a self-contained static HTML dashboard for GitHub Pages."""
    bundle = build_cloud_cockpit_bundle(
        comparison=comparison,
        watchlist=watchlist,
        run_meta=run_meta,
    )
    payload_json = _js_safe_json(bundle)
    title_date = _esc(bundle["trade_date"])
    run_label = _esc(bundle["run_label"])
    ai_mode = _esc(bundle["ai_mode_label"])
    radar_url = _esc(bundle["radar_source_url"])
    generated_at = _esc(bundle["generated_at"].replace("T", " ")[:19])

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-Hant" data-theme="dark" data-display-mode="1080p" data-display-pref="auto">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>台股 DSA 雲端戰情室 × 雙引擎超精選 Top 35 ({title_date})</title>
<style>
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
    --tw-up: #ef4444;
    --tw-up-soft: rgba(239, 68, 68, 0.15);
    --tw-up-text: #f87171;
    --tw-down: #22c55e;
    --tw-down-soft: rgba(34, 197, 94, 0.14);
    --tw-down-text: #4ade80;
    --orange: #f97316;
    --orange-soft: rgba(249, 115, 22, 0.16);
    --orange-glow: 0 0 0 1px rgba(249, 115, 22, 0.55), 0 8px 26px rgba(249, 115, 22, 0.22);
    --amber: #f59e0b;
    --purple: #a78bfa;
    --shadow: 0 10px 30px rgba(2, 6, 23, 0.38);

    /* Display mode adaptive tokens (1080p default) */
    --page-max-w: 1720px;
    --base-font: 14px;
    --page-px: 20px;
    --card-gap: 14px;
    --card-pad: 14px;
    --grid-cols: 4;
    --kpi-cols: 6;
    --radius: 14px;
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
    --base-font: 13px;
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
    --base-font: 14px;
    --page-px: 20px;
    --card-gap: 14px;
    --card-pad: 14px;
    --grid-cols: 4;
    --kpi-cols: 6;
    --radius: 14px;
  }}

  /* 4K Ultra-Wide / High-Res Mode: expansive 5-column command wall with scaled typography */
  html[data-display-mode="4k"] {{
    --page-max-w: 2520px;
    --base-font: 16px;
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

  /* KPI Strip */
  .kpi-grid {{
    display: grid;
    grid-template-columns: repeat(var(--kpi-cols), minmax(0, 1fr));
    gap: var(--card-gap);
    margin-bottom: 14px;
  }}
  .kpi-card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 11px 13px;
    box-shadow: var(--shadow);
  }}
  .kpi-card.orange {{ border-color: rgba(249, 115, 22, 0.55); background: linear-gradient(160deg, var(--orange-soft), var(--surface)); }}
  .kpi-label {{ font-size: 0.75rem; color: var(--muted); font-weight: 600; }}
  .kpi-val {{ font-size: 1.42rem; font-weight: 800; margin-top: 3px; line-height: 1.15; }}
  .kpi-sub {{ font-size: 0.72rem; color: var(--muted); margin-top: 3px; }}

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
  .badge {{
    display: inline-flex;
    align-items: center;
    gap: 3px;
    font-size: 0.71rem;
    font-weight: 700;
    padding: 2px 7px;
    border-radius: 999px;
    border: 1px solid transparent;
    white-space: nowrap;
  }}
  .b-muted {{ background: var(--surface-2); color: var(--text-2); border-color: var(--border); }}
  .b-up {{ background: var(--tw-up-soft); color: var(--tw-up-text); border-color: rgba(239, 68, 68, 0.35); }}
  .b-down {{ background: var(--tw-down-soft); color: var(--tw-down-text); border-color: rgba(34, 197, 94, 0.35); }}
  .b-orange {{ background: var(--orange-soft); color: #fb923c; border-color: rgba(249, 115, 22, 0.55); }}
  .b-accent {{ background: var(--accent-soft); color: var(--accent); border-color: rgba(56, 189, 248, 0.35); }}
  .b-amber {{ background: rgba(245, 158, 11, 0.16); color: #fbbf24; border-color: rgba(245, 158, 11, 0.4); }}
  .b-purple {{ background: rgba(167, 139, 250, 0.16); color: #c4b5fd; border-color: rgba(167, 139, 250, 0.38); }}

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
  .consensus-lbl {{ font-size: 0.67rem; color: var(--muted); margin-top: 2px; }}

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
  .sniper-lbl {{ color: var(--muted); font-size: 0.67rem; }}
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
    border: 1px solid var(--border);
    background: var(--surface-2);
    color: var(--text-2);
    border-radius: 7px;
    padding: 2px 7px;
    font-size: 0.71rem;
    font-weight: 700;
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

  /* Table view */
  .table-wrap {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    overflow-x: auto;
    box-shadow: var(--shadow);
  }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.8rem; }}
  th, td {{ padding: 9px 10px; border-bottom: 1px solid var(--border); text-align: left; white-space: nowrap; }}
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
  }}
  @media (max-width: 680px) {{
    .card-grid {{ grid-template-columns: 1fr !important; }}
    .kpi-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)) !important; }}
    .bucket-grid {{ grid-template-columns: 1fr !important; }}
  }}
</style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <div class="brand">
        <div class="brand-badge">TW</div>
        <div>
          <h1 class="brand-title">台股 DSA 雲端戰情室 × 雙引擎超精選 Top 35</h1>
          <div class="brand-sub">
            <span class="pill-meta">📅 {title_date} · {run_label}</span>
            <span class="pill-meta">🤖 {ai_mode}</span>
            <span class="pill-meta" id="live-status-pill">🕒 報表產出 {generated_at}</span>
            <a class="pill-meta" href="{radar_url}" target="_blank" rel="noopener noreferrer">📡 前往 Radar 全市場雷達 ↗</a>
          </div>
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
        <button type="button" class="btn" id="btn-theme-toggle">☀️ 亮色</button>
      </div>
    </div>
  </header>

  <main class="container">
    <div class="tabs-bar">
      <div class="tab-list" role="tablist">
        <button type="button" class="tab-btn active" data-tab="dual" role="tab">
          🏆 雙引擎超精選 <span class="tab-badge mono" id="tab-cnt-dual">0</span>
        </button>
        <button type="button" class="tab-btn" data-tab="watchlist" role="tab">
          📊 台股自選戰情室 <span class="tab-badge mono" id="tab-cnt-wl">0</span>
        </button>
        <button type="button" class="tab-btn" data-tab="divergence" role="tab">
          🧭 分歧與排雷雷達 <span class="tab-badge mono" id="tab-cnt-div">0</span>
        </button>
      </div>
      <div class="pill-meta" id="viewport-indicator">螢幕偵測中…</div>
    </div>

    <section id="kpi-strip" class="kpi-grid"></section>
    <section id="toolbar-area" class="toolbar"></section>
    <section id="content-area"></section>

    <footer class="footer">
      <div>台股紅漲綠跌視覺標準 · 橘框條件：連3漲 + 體質≥70非處置 + 風報比&gt;1 + 月營收YoY≥30% + 累計營收YoY≥20%</div>
      <div>資料來源：TWSE / TPEx / MOPS / tw_stock_radar / DSA 雲端引擎（僅供研究參考，不構成投資建議）</div>
    </footer>
  </main>
  <div id="cloud-toast" class="toast-msg" role="status" aria-live="polite"></div>

<script>
(function() {{
  var DATA = {payload_json};
  var LS_DISPLAY_KEY = "dsa_cloud_display_mode_v1";
  var LS_THEME_KEY = "dsa_cloud_theme_v1";
  var LS_WL_ADDED_KEY = "dsa_cloud_wl_added_v1";
  var LS_WL_REMOVED_KEY = "dsa_cloud_wl_removed_v1";
  var LIVE_QUOTE_API_BASE = "https://ws.api.cnyes.com/ws/api/v1/quote/quotes/";
  var INITIAL_CLOUD_WL = Array.isArray(DATA.watchlist_items) ? DATA.watchlist_items.slice() : [];
  var localWlAdded = [];
  var localWlRemoved = [];

  var state = {{
    tab: "dual",
    dualScope: "top35",
    dualFilter: "all",
    dualIndustry: "all",
    dualSort: "consensus",
    dualSearch: "",
    dualView: "cards",
    wlGroup: "all",
    wlFilter: "all",
    wlSearch: "",
    wlView: "cards",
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

  function initDisplayAndTheme() {{
    var savedPref = "auto";
    try {{ savedPref = localStorage.getItem(LS_DISPLAY_KEY) || "auto"; }} catch (e) {{}}
    applyDisplayMode(savedPref);

    var savedTheme = "dark";
    try {{ savedTheme = localStorage.getItem(LS_THEME_KEY) || "dark"; }} catch (e) {{}}
    document.documentElement.setAttribute("data-theme", savedTheme === "light" ? "light" : "dark");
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
        var cur = document.documentElement.getAttribute("data-theme") === "light" ? "dark" : "light";
        document.documentElement.setAttribute("data-theme", cur);
        try {{ localStorage.setItem(LS_THEME_KEY, cur); }} catch (e) {{}}
        syncThemeBtn();
      }});
    }}
  }}

  function syncThemeBtn() {{
    var btn = document.getElementById("btn-theme-toggle");
    if (!btn) return;
    var isLight = document.documentElement.getAttribute("data-theme") === "light";
    btn.textContent = isLight ? "🌙 暗色" : "☀️ 亮色";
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
      return {{
        stock_code: dual.stock_code,
        base_code: dual.base_code || base,
        stock_name: dual.stock_name || nameHint || base,
        market_badge: dual.market_badge || (full.endsWith(".TWO") ? "上櫃" : "上市"),
        price: dual.price,
        change_pct: dual.change_pct,
        sparkline: dual.sparkline || [],
        pe_ratio: dual.radar_pe,
        dividend_yield: dual.radar_yield,
        foreign_net_lots: dual.radar_foreign_5d != null ? Math.round(dual.radar_foreign_5d / 5) : null,
        trust_net_lots: dual.radar_trust_5d != null ? Math.round(dual.radar_trust_5d / 5) : null,
        inst_total_lots: (dual.radar_foreign_5d != null || dual.radar_trust_5d != null)
          ? Math.round(((dual.radar_foreign_5d || 0) + (dual.radar_trust_5d || 0)) / 5) : null,
        bias_ma5: dual.dsa_bias_ma5,
        sentiment_score: dual.dsa_score,
        action: dual.dsa_action,
        action_label: dual.dsa_action_label,
        trend_prediction: dual.consensus_label || "雙引擎名單",
        confidence_level: "中",
        ideal_buy: dual.dsa_ideal_buy,
        stop_loss: dual.dsa_stop_loss,
        take_profit: dual.dsa_take_profit,
        one_sentence: dual.dsa_one_sentence || "已從雙引擎名單加入網頁自選追蹤。",
        mops_count: 0,
        mops_latest_title: null,
        model_used: "網頁自選(已帶入雙引擎)",
        yahoo_url: dual.yahoo_url || ("https://tw.stock.yahoo.com/quote/" + full),
        twse_url: dual.twse_url || "https://mis.twse.com.tw/",
        mops_url: dual.mops_url || "https://mops.twse.com.tw/",
        is_local_added: true
      }};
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
      merged.push(it);
    }});

    localWlAdded.forEach(function(rec) {{
      var b = normBaseCode(rec.base_code || rec.stock_code);
      if (!b || removedSet[b] || seen[b]) return;
      seen[b] = true;
      var entry = buildWatchlistEntryFromCode(rec.stock_code, rec.stock_name);
      if (rec.price != null) entry.price = rec.price;
      if (rec.change_pct != null) entry.change_pct = rec.change_pct;
      if (rec.stock_name && entry.stock_name === b) entry.stock_name = rec.stock_name;
      merged.push(entry);
    }});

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
      showToast("請輸入台股代號（例如 2330 或 00878）");
      return;
    }}
    var addedNow = [];
    tokens.forEach(function(tok) {{
      var full = normFullTwCode(tok);
      var base = normBaseCode(full);
      if (!/^[0-9A-Z]{{4,6}}$/.test(base)) return;
      localWlRemoved = localWlRemoved.filter(function(x) {{ return x !== base; }});
      var inCloud = INITIAL_CLOUD_WL.some(function(x) {{ return normBaseCode(x.base_code || x.stock_code) === base; }});
      var inAdded = localWlAdded.some(function(x) {{ return normBaseCode(x.base_code || x.stock_code) === base; }});
      if (!inCloud && !inAdded) {{
        var dual = findDualItemByBase(base);
        localWlAdded.push({{
          stock_code: dual ? dual.stock_code : full,
          base_code: base,
          stock_name: dual ? dual.stock_name : base
        }});
      }}
      addedNow.push(base);
    }});
    if (!addedNow.length) {{
      showToast("未辨識到有效台股代號（請輸入 4~6 碼代號）");
      return;
    }}
    saveLocalWatchlistState();
    rebuildWatchlistAndFlags();
    if (state.tab === "watchlist") {{
      state.wlGroup = "all";
      state.wlFilter = "all";
      state.wlSearch = "";
    }}
    renderAll();
    showToast("✓ 已加入自選：" + addedNow.join(", ") + "，正在同步即時報價…");
    refreshLiveQuotes(true);
  }}

  function removeWatchlistCode(rawCode) {{
    var base = normBaseCode(rawCode);
    if (!base) return;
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
  function getDualBaseList() {{
    if (state.dualScope === "top35") return Array.isArray(DATA.top35) ? DATA.top35 : [];
    if (state.dualScope === "top100") return Array.isArray(DATA.top100) ? DATA.top100 : [];
    return Array.isArray(DATA.all_items) ? DATA.all_items : [];
  }}

  function getFilteredDualItems() {{
    var list = getDualBaseList().slice();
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
    if (state.dualFilter === "orange") list = list.filter(function(it) {{ return !!it.orange_highlight; }});
    else if (state.dualFilter === "near_orange") list = list.filter(function(it) {{ return Number(it.orange_score || 0) >= 4; }});
    else if (state.dualFilter === "s_consensus") list = list.filter(function(it) {{ return it.consensus_tier === "s_consensus"; }});
    else if (state.dualFilter === "inst_buy") list = list.filter(function(it) {{ return Number(it.inst_streak_days || 0) >= 2; }});
    else if (state.dualFilter === "inst_sell") list = list.filter(function(it) {{ return Number(it.inst_streak_days || 0) <= -2; }});
    else if (state.dualFilter === "rr1") list = list.filter(function(it) {{ return num(it.risk_reward_ratio) !== null && num(it.risk_reward_ratio) > 1.0; }});
    else if (state.dualFilter === "watchlist") list = list.filter(function(it) {{ return !!it.in_personal_watchlist; }});

    list.sort(function(a, b) {{
      if (state.dualSort === "radar") return (num(b.radar_score) || -1) - (num(a.radar_score) || -1);
      if (state.dualSort === "dsa") return (num(b.dsa_score) || -1) - (num(a.dsa_score) || -1);
      if (state.dualSort === "chg") return (num(b.change_pct) || -999) - (num(a.change_pct) || -999);
      if (state.dualSort === "rev") return (num(b.radar_rev_yoy) || -999) - (num(a.radar_rev_yoy) || -999);
      if (state.dualSort === "rr") return (num(b.risk_reward_ratio) || -999) - (num(a.risk_reward_ratio) || -999);
      if (state.dualSort === "inst") return ((num(b.radar_foreign_5d) || 0) + (num(b.radar_trust_5d) || 0)) - ((num(a.radar_foreign_5d) || 0) + (num(a.radar_trust_5d) || 0));
      var oa = a.orange_highlight ? 1 : 0, ob = b.orange_highlight ? 1 : 0;
      if (ob !== oa) return ob - oa;
      return (num(b.consensus_score) || -1) - (num(a.consensus_score) || -1);
    }});
    return list;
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
    var q = state.wlSearch.trim().toLowerCase();
    if (q) {{
      list = list.filter(function(it) {{
        return String(it.stock_code || "").toLowerCase().indexOf(q) >= 0 ||
          String(it.stock_name || "").toLowerCase().indexOf(q) >= 0;
      }});
    }}
    if (state.wlFilter === "buy") list = list.filter(function(it) {{ return it.action === "buy"; }});
    else if (state.wlFilter === "hold") list = list.filter(function(it) {{ return it.action === "hold"; }});
    else if (state.wlFilter === "sell") list = list.filter(function(it) {{ return it.action === "sell"; }});
    else if (state.wlFilter === "up") list = list.filter(function(it) {{ return (num(it.change_pct) || 0) > 0; }});
    else if (state.wlFilter === "down") list = list.filter(function(it) {{ return (num(it.change_pct) || 0) < 0; }});
    else if (state.wlFilter === "mops") list = list.filter(function(it) {{ return Number(it.mops_count || 0) > 0; }});
    return list;
  }}

  /* === Render KPI Strip === */
  function renderKpis() {{
    var el = document.getElementById("kpi-strip");
    var cs = DATA.comparison_summary || {{}};
    var ws = DATA.watchlist_summary || {{}};
    if (state.tab === "watchlist") {{
      var grpList = getWatchlistByActiveGroup();
      var grpLabel = (state.wlGroup && state.wlGroup !== "all") ? ("（" + state.wlGroup + "）") : "";
      var gAnalyzed = grpList.filter(function(x) {{ return x.sentiment_score != null; }}).length;
      var gBuy = grpList.filter(function(x) {{ return x.action === "buy"; }}).length;
      var gHold = grpList.filter(function(x) {{ return x.action === "hold"; }}).length;
      var gSell = grpList.filter(function(x) {{ return x.action === "sell"; }}).length;
      var gUp = grpList.filter(function(x) {{ return (num(x.change_pct) || 0) > 0; }}).length;
      var gDown = grpList.filter(function(x) {{ return (num(x.change_pct) || 0) < 0; }}).length;
      el.innerHTML =
        kpiCard("自選持股總數" + grpLabel, grpList.length, "已分析 " + gAnalyzed + " 檔") +
        kpiCard("建議買進", gBuy, "Top Buy 優先排序", "tw-up") +
        kpiCard("續抱觀望", gHold, "紀律追蹤中") +
        kpiCard("減碼警戒", gSell, "注意停損風險", "tw-down") +
        kpiCard("紅盤上漲", gUp, "台股紅漲", "tw-up") +
        kpiCard("綠盤下跌", gDown, "台股綠跌", "tw-down");
      return;
    }}
    el.innerHTML =
      kpiCard("雙引擎超精選 Top 35", (DATA.top35 || []).length, "Top 100 覆蓋 " + (DATA.top100 || []).length + " 檔") +
      kpiCard("S 級高度共識", cs.s_consensus_count || 0, "Radar≥65 且 DSA 偏多", "tw-up") +
      kpiCard("🔥 5/5 橘框爆發", cs.orange_highlight_count || 0, "準橘框(4/5) " + (cs.near_orange_count || 0) + " 檔", "", true) +
      kpiCard("法人連買 (連2+)", cs.inst_buy_streak_count || 0, "三大法人連續買超", "tw-up") +
      kpiCard("法人連賣 (跑2+)", cs.inst_sell_streak_count || 0, "三大法人連續賣超", "tw-down") +
      kpiCard("官方處置排雷", cs.veto_count || 0, "處置股自動降權警示");
  }}

  function kpiCard(label, val, sub, valCls, isOrange) {{
    return '<div class="kpi-card' + (isOrange ? ' orange' : '') + '">' +
      '<div class="kpi-label">' + escHtml(label) + '</div>' +
      '<div class="kpi-val mono ' + (valCls || '') + '">' + escHtml(val) + '</div>' +
      '<div class="kpi-sub">' + escHtml(sub) + '</div>' +
      '</div>';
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
            '<button type="button" class="seg-btn' + (state.dualScope === "top35" ? ' active' : '') + '" data-scope="top35">Top 35</button>' +
            '<button type="button" class="seg-btn' + (state.dualScope === "top100" ? ' active' : '') + '" data-scope="top100">Top 100</button>' +
            '<button type="button" class="seg-btn' + (state.dualScope === "all" ? ' active' : '') + '" data-scope="all">全部名單</button>' +
          '</div>' +
          chipBtn("dualFilter", "all", "全部") +
          chipBtn("dualFilter", "orange", "🔥 橘框爆發", "orange-chip") +
          chipBtn("dualFilter", "near_orange", "⚡ 準橘框 4/5") +
          chipBtn("dualFilter", "s_consensus", "S 級共識") +
          chipBtn("dualFilter", "inst_buy", "法人連買") +
          chipBtn("dualFilter", "inst_sell", "法人連賣") +
          chipBtn("dualFilter", "rr1", "風報比 > 1") +
          chipBtn("dualFilter", "watchlist", "⭐ 自選重疊") +
        '</div>' +
        '<div class="toolbar-right">' +
          '<select class="select" id="sel-dual-ind">' + indOpts + '</select>' +
          '<select class="select" id="sel-dual-sort">' +
            opt("consensus", "排序：雙引擎共識分", state.dualSort) +
            opt("radar", "排序：Radar 雷達分", state.dualSort) +
            opt("dsa", "排序：DSA 情緒分", state.dualSort) +
            opt("chg", "排序：今日漲跌幅", state.dualSort) +
            opt("rev", "排序：月營收 YoY", state.dualSort) +
            opt("rr", "排序：風報比 R/R", state.dualSort) +
            opt("inst", "排序：5日外投買超", state.dualSort) +
          '</select>' +
          '<input type="search" class="input" id="inp-dual-search" placeholder="搜尋代號 / 股名 / 產業…" value="' + escHtml(state.dualSearch) + '" />' +
          '<div class="segmented">' +
            '<button type="button" class="seg-btn' + (state.dualView === "cards" ? ' active' : '') + '" data-dview="cards">卡片</button>' +
            '<button type="button" class="seg-btn' + (state.dualView === "table" ? ' active' : '') + '" data-dview="table">表格</button>' +
          '</div>' +
        '</div>';
      bindDualToolbar();
      return;
    }}
    var hasLocalDiff = localWlAdded.length > 0 || localWlRemoved.length > 0;
    var wlGroups = Array.isArray(DATA.watchlist_groups) ? DATA.watchlist_groups : [];
    var allWl = Array.isArray(DATA.watchlist_items) ? DATA.watchlist_items : [];
    var groupRowHtml = "";
    if (wlGroups.length) {{
      var gChips = '<button type="button" class="chip' + (state.wlGroup === "all" ? ' active' : '') + '" data-wl-group="all">📂 全部群組 (' + allWl.length + ')</button>' +
        wlGroups.map(function(g) {{
          var cnt = allWl.filter(function(x) {{ return Array.isArray(x.radar_groups) && x.radar_groups.indexOf(g) >= 0; }}).length;
          return '<button type="button" class="chip' + (state.wlGroup === g ? ' active' : '') + '" data-wl-group="' + escHtml(g) + '">📁 ' + escHtml(g) + ' (' + cnt + ')</button>';
        }}).join("");
      groupRowHtml = '<div class="chip-group" style="width:100%;padding-bottom:6px;border-bottom:1px dashed var(--border);">' + gChips + '</div>';
    }}
    el.innerHTML =
      groupRowHtml +
      '<div class="chip-group">' +
        chipBtn("wlFilter", "all", "全部自選") +
        chipBtn("wlFilter", "buy", "🔴 建議買進") +
        chipBtn("wlFilter", "hold", "🟡 觀望續抱") +
        chipBtn("wlFilter", "sell", "🟢 減碼警戒") +
        chipBtn("wlFilter", "up", "紅盤上漲") +
        chipBtn("wlFilter", "down", "綠盤下跌") +
        chipBtn("wlFilter", "mops", "📢 有重訊") +
      '</div>' +
      '<div class="toolbar-right">' +
        '<input type="search" class="input" id="inp-wl-search" placeholder="搜尋自選代號或股名…" value="' + escHtml(state.wlSearch) + '" />' +
        '<div class="segmented">' +
          '<button type="button" class="seg-btn' + (state.wlView === "cards" ? ' active' : '') + '" data-wview="cards">卡片</button>' +
          '<button type="button" class="seg-btn' + (state.wlView === "table" ? ' active' : '') + '" data-wview="table">表格</button>' +
        '</div>' +
      '</div>' +
      '<div class="wl-add-bar">' +
        '<input type="text" class="input" id="inp-wl-add" style="min-width:240px;flex:1;max-width:360px;" placeholder="輸入台股代號直接新增自選（如 2330, 00878, 3231）" />' +
        '<button type="button" class="btn" id="btn-wl-add">＋ 加入自選</button>' +
        '<button type="button" class="btn" id="btn-wl-copy" title="複製目前自選清單，貼到 GitHub Variables STOCK_LIST 即可讓雲端排程永久分析">📋 複製 STOCK_LIST</button>' +
        (hasLocalDiff ? '<button type="button" class="btn" id="btn-wl-reset">↺ 還原雲端預設</button>' : '') +
      '</div>';
    bindWatchlistToolbar();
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
    document.querySelectorAll('[data-ckey="dualFilter"]').forEach(function(b) {{
      b.addEventListener("click", function() {{ state.dualFilter = b.getAttribute("data-cval"); renderAll(); }});
    }});
    document.querySelectorAll("[data-dview]").forEach(function(b) {{
      b.addEventListener("click", function() {{ state.dualView = b.getAttribute("data-dview"); renderContent(); renderToolbar(); }});
    }});
    var indEl = document.getElementById("sel-dual-ind");
    if (indEl) indEl.addEventListener("change", function() {{ state.dualIndustry = indEl.value; renderContent(); }});
    var sortEl = document.getElementById("sel-dual-sort");
    if (sortEl) sortEl.addEventListener("change", function() {{ state.dualSort = sortEl.value; renderContent(); }});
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
      b.addEventListener("click", function() {{ state.wlView = b.getAttribute("data-wview"); renderContent(); renderToolbar(); }});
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
    var resetBtn = document.getElementById("btn-wl-reset");
    if (resetBtn) resetBtn.addEventListener("click", function() {{
      localWlAdded = [];
      localWlRemoved = [];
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
    var cardCls = "stock-card" + (isOrange ? " orange-card" : "") + (isDisp ? " disposal-card" : "");
    var rScore = num(it.radar_score);
    var dScore = num(it.dsa_score);
    var cScore = num(it.consensus_score);
    var f5 = num(it.radar_foreign_5d);
    var t5 = num(it.radar_trust_5d);
    var rr = num(it.risk_reward_ratio);

    var badges = [];
    if (it.market_badge) badges.push('<span class="badge b-muted">' + escHtml(it.market_badge) + '</span>');
    if (it.radar_industry) badges.push('<span class="badge b-accent">' + escHtml(it.radar_industry) + '</span>');
    if (it.in_personal_watchlist) badges.push('<span class="badge b-purple">⭐ 自選</span>');
    if (isOrange) badges.push('<span class="badge b-orange">🔥 5/5 橘框爆發</span>');
    else if (Number(it.orange_score || 0) === 4) badges.push('<span class="badge b-amber">⚡ 準橘框 4/5</span>');
    var sb = renderStreakBadge(it);
    if (sb) badges.push(sb);
    if (Number(it.price_up_streak || 0) >= 3) badges.push('<span class="badge b-up">連' + it.price_up_streak + '漲</span>');
    if (isDisp) badges.push('<span class="badge b-up">⛔ 官方處置</span>');
    else if (it.is_notice) badges.push('<span class="badge b-amber">⚠️ 注意股</span>');
    badges.push(renderActionBadge(it.dsa_action, it.dsa_action_label));

    var peYield = (num(it.radar_pe) !== null ? num(it.radar_pe).toFixed(1) : "--") + " / " +
      (num(it.radar_yield) !== null ? num(it.radar_yield).toFixed(1) + "%" : "--");
    var instHtml = '<span class="' + clsSign(f5) + '">' + fmtLots(f5) + '</span>/<span class="' + clsSign(t5) + '">' + fmtLots(t5) + '</span>';

    return '<article class="' + cardCls + '" data-code="' + escHtml(it.stock_code) + '">' +
      '<div class="card-head">' +
        '<div>' +
          '<div class="card-title-row">' +
            '<span class="rank-pill mono">#' + (idx + 1) + '</span>' +
            '<span class="stock-name">' + escHtml(it.stock_name) + '</span>' +
            '<span class="stock-code mono">' + escHtml(it.base_code || it.stock_code) + '</span>' +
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

      '<div class="badges-row">' + badges.join("") + '</div>' +

      '<div class="scores-box">' +
        '<div>' +
          '<div class="bar-row"><span class="bar-lbl">Radar</span><div class="bar-track"><div class="bar-fill-radar" style="width:' + Math.min(100, Math.max(0, rScore || 0)) + '%"></div></div><span class="bar-num mono">' + (rScore !== null ? rScore.toFixed(0) : "--") + '</span></div>' +
          '<div class="bar-row"><span class="bar-lbl">DSA</span><div class="bar-track"><div class="bar-fill-dsa" style="width:' + Math.min(100, Math.max(0, dScore || 0)) + '%"></div></div><span class="bar-num mono">' + (dScore !== null ? dScore.toFixed(0) : "--") + '</span></div>' +
        '</div>' +
        '<div class="consensus-box">' +
          '<div class="consensus-num mono ' + ((cScore || 0) >= 70 ? 'tw-up' : '') + '">' + (cScore !== null ? cScore.toFixed(1) : "--") + '</div>' +
          '<div class="consensus-lbl">雙引擎共識</div>' +
        '</div>' +
      '</div>' +

      '<div class="metrics-grid">' +
        '<div class="m-item"><span class="m-k">月營收 YoY</span><span class="m-v mono ' + clsSign(it.radar_rev_yoy) + '">' + fmtPct(it.radar_rev_yoy) + '</span></div>' +
        '<div class="m-item"><span class="m-k">累計 YoY</span><span class="m-v mono ' + clsSign(it.radar_rev_cum_yoy) + '">' + fmtPct(it.radar_rev_cum_yoy) + '</span></div>' +
        '<div class="m-item"><span class="m-k">PE / 殖利率</span><span class="m-v mono">' + escHtml(peYield) + '</span></div>' +
        '<div class="m-item"><span class="m-k">5日外/投(張)</span><span class="m-v mono">' + instHtml + '</span></div>' +
        '<div class="m-item"><span class="m-k">風報比 R/R</span><span class="m-v mono ' + (rr !== null && rr > 1 ? 'tw-up' : '') + '">' + (rr !== null ? rr.toFixed(2) + "x" : "--") + '</span></div>' +
        '<div class="m-item"><span class="m-k">MA5 乖離</span><span class="m-v mono ' + ((num(it.dsa_bias_ma5) || 0) > 5 ? 'tw-up' : '') + '">' + fmtPct(it.dsa_bias_ma5) + '</span></div>' +
      '</div>' +

      '<div class="sniper-row mono">' +
        '<div class="sniper-cell"><div class="sniper-lbl">理想買點</div><div class="sniper-val">' + fmtPrice(it.dsa_ideal_buy) + '</div></div>' +
        '<div class="sniper-cell"><div class="sniper-lbl">紀律停損</div><div class="sniper-val tw-down">' + fmtPrice(it.dsa_stop_loss) + '</div></div>' +
        '<div class="sniper-cell"><div class="sniper-lbl">波段目標</div><div class="sniper-val tw-up">' + fmtPrice(it.dsa_take_profit) + '</div></div>' +
      '</div>' +

      '<div class="summary-text">' + escHtml(it.dsa_one_sentence || (Array.isArray(it.radar_reasons) && it.radar_reasons.length ? it.radar_reasons.slice(0, 2).join("；") : "雙引擎追蹤名單")) + '</div>' +

      '<div class="card-foot">' +
        '<span class="muted">' + escHtml(it.consensus_label || "") + '</span>' +
        '<span class="ext-links">' +
          '<button type="button" class="mini-btn' + (it.in_personal_watchlist ? ' starred' : '') + '" data-toggle-wl="' + escHtml(it.stock_code) + '">' +
            (it.in_personal_watchlist ? '⭐ 已自選' : '☆ 加自選') +
          '</button>' +
          '<a href="' + escHtml(it.yahoo_url || "#") + '" target="_blank" rel="noopener">Yahoo</a>' +
          '<a href="' + escHtml(it.twse_url || "#") + '" target="_blank" rel="noopener">證交所</a>' +
          '<a href="' + escHtml(it.mops_url || "#") + '" target="_blank" rel="noopener">重訊</a>' +
        '</span>' +
      '</div>' +
    '</article>';
  }}

  function renderDualTable(items) {{
    var rows = items.map(function(it, idx) {{
      var f5 = num(it.radar_foreign_5d), t5 = num(it.radar_trust_5d);
      var rr = num(it.risk_reward_ratio);
      return '<tr class="' + (it.orange_highlight ? 'orange-row' : '') + '">' +
        '<td class="mono">#' + (idx + 1) + '</td>' +
        '<td><strong>' + escHtml(it.stock_name) + '</strong> <span class="stock-code mono">' + escHtml(it.base_code) + '</span>' +
          (it.orange_highlight ? ' <span class="badge b-orange">🔥橘框</span>' : '') +
          ' ' + renderStreakBadge(it) + '</td>' +
        '<td>' + escHtml(it.radar_industry || "--") + '</td>' +
        '<td class="num mono ' + clsSign(it.change_pct) + '" data-live-price="' + escHtml(it.stock_code) + '">' + fmtPrice(it.price) + '</td>' +
        '<td class="num mono ' + clsSign(it.change_pct) + '" data-live-chg="' + escHtml(it.stock_code) + '">' + fmtPct(it.change_pct) + '</td>' +
        '<td class="num mono"><strong>' + (num(it.consensus_score) !== null ? num(it.consensus_score).toFixed(1) : "--") + '</strong></td>' +
        '<td class="num mono">' + (num(it.radar_score) !== null ? num(it.radar_score).toFixed(0) : "--") + '</td>' +
        '<td class="num mono">' + (num(it.dsa_score) !== null ? num(it.dsa_score).toFixed(0) : "--") + '</td>' +
        '<td>' + renderActionBadge(it.dsa_action, it.dsa_action_label) + '</td>' +
        '<td class="num mono ' + clsSign(it.radar_rev_yoy) + '">' + fmtPct(it.radar_rev_yoy) + '</td>' +
        '<td class="num mono ' + clsSign(it.radar_rev_cum_yoy) + '">' + fmtPct(it.radar_rev_cum_yoy) + '</td>' +
        '<td class="num mono"><span class="' + clsSign(f5) + '">' + fmtLots(f5) + '</span>/<span class="' + clsSign(t5) + '">' + fmtLots(t5) + '</span></td>' +
        '<td class="num mono ' + (rr !== null && rr > 1 ? 'tw-up' : '') + '">' + (rr !== null ? rr.toFixed(2) + 'x' : '--') + '</td>' +
        '<td class="num mono">' + fmtPrice(it.dsa_ideal_buy) + ' / ' + fmtPrice(it.dsa_stop_loss) + ' / ' + fmtPrice(it.dsa_take_profit) + '</td>' +
      '</tr>';
    }}).join("");
    return '<div class="table-wrap"><table><thead><tr>' +
      '<th>排名</th><th>個股 / 標籤</th><th>產業</th><th class="num">現價</th><th class="num">漲跌%</th>' +
      '<th class="num">共識分</th><th class="num">Radar</th><th class="num">DSA</th><th>動作</th>' +
      '<th class="num">月營收YoY</th><th class="num">累計YoY</th><th class="num">5日外/投(張)</th>' +
      '<th class="num">風報比</th><th class="num">買 / 損 / 目標</th>' +
      '</tr></thead><tbody>' + rows + '</tbody></table></div>';
  }}

  function renderWatchlistCard(it, idx) {{
    var score = num(it.sentiment_score);
    var peYield = (num(it.pe_ratio) !== null ? num(it.pe_ratio).toFixed(1) : "--") + " / " +
      (num(it.dividend_yield) !== null ? num(it.dividend_yield).toFixed(1) + "%" : "--");
    var instNet = num(it.inst_total_lots);
    return '<article class="stock-card" data-code="' + escHtml(it.stock_code) + '">' +
      '<div class="card-head">' +
        '<div>' +
          '<div class="card-title-row">' +
            '<span class="rank-pill mono">#' + (idx + 1) + '</span>' +
            '<span class="stock-name">' + escHtml(it.stock_name) + '</span>' +
            '<span class="stock-code mono">' + escHtml(it.base_code || it.stock_code) + '</span>' +
          '</div>' +
          '<div class="badges-row" style="margin-top:5px;">' +
            '<span class="badge b-muted">' + escHtml(it.market_badge || "上市") + '</span>' +
            renderActionBadge(it.action, it.action_label) +
            (Array.isArray(it.radar_groups) ? it.radar_groups.slice(0, 3).map(function(g) {{ return '<span class="badge b-accent">📁 ' + escHtml(g) + '</span>'; }}).join("") : '') +
            (it.is_local_added ? '<span class="badge b-purple">📌 網頁新增</span>' : '') +
            (it.mops_count > 0 ? '<span class="badge b-amber">📢 重訊 ' + it.mops_count + '</span>' : '') +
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
          '<div class="bar-row"><span class="bar-lbl">情緒分</span><div class="bar-track"><div class="bar-fill-dsa" style="width:' + Math.min(100, Math.max(0, score || 0)) + '%"></div></div><span class="bar-num mono">' + (score !== null ? score.toFixed(0) : "--") + '</span></div>' +
          '<div style="font-size:0.72rem;color:var(--muted);">趨勢：' + escHtml(it.trend_prediction || "--") + ' · 信心：' + escHtml(it.confidence_level || "--") + '</div>' +
        '</div>' +
        '<div class="consensus-box">' +
          '<div class="consensus-num mono ' + ((score || 0) >= 65 ? 'tw-up' : '') + '">' + (score !== null ? score.toFixed(0) : "--") + '</div>' +
          '<div class="consensus-lbl">DSA 評分</div>' +
        '</div>' +
      '</div>' +

      '<div class="metrics-grid">' +
        '<div class="m-item"><span class="m-k">PE / 殖利率</span><span class="m-v mono">' + escHtml(peYield) + '</span></div>' +
        '<div class="m-item"><span class="m-k">MA5 乖離</span><span class="m-v mono ' + ((num(it.bias_ma5) || 0) > 5 ? 'tw-up' : '') + '">' + fmtPct(it.bias_ma5) + '</span></div>' +
        '<div class="m-item"><span class="m-k">三大法人(張)</span><span class="m-v mono ' + clsSign(instNet) + '">' + fmtLots(instNet) + '</span></div>' +
        '<div class="m-item"><span class="m-k">外資 / 投信</span><span class="m-v mono"><span class="' + clsSign(it.foreign_net_lots) + '">' + fmtLots(it.foreign_net_lots) + '</span>/<span class="' + clsSign(it.trust_net_lots) + '">' + fmtLots(it.trust_net_lots) + '</span></span></div>' +
      '</div>' +

      '<div class="sniper-row mono">' +
        '<div class="sniper-cell"><div class="sniper-lbl">理想買點</div><div class="sniper-val">' + fmtPrice(it.ideal_buy) + '</div></div>' +
        '<div class="sniper-cell"><div class="sniper-lbl">紀律停損</div><div class="sniper-val tw-down">' + fmtPrice(it.stop_loss) + '</div></div>' +
        '<div class="sniper-cell"><div class="sniper-lbl">波段目標</div><div class="sniper-val tw-up">' + fmtPrice(it.take_profit) + '</div></div>' +
      '</div>' +

      '<div class="summary-text">' + escHtml(it.one_sentence || "尚無最新 AI 一句話結論") + '</div>' +
      (it.mops_latest_title ? '<div style="font-size:0.72rem;color:#fbbf24;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">📢 ' + escHtml(it.mops_latest_title) + '</div>' : '') +

      '<div class="card-foot">' +
        '<span class="muted">' + escHtml(it.model_used || "量化/雲端模型") + '</span>' +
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
    var rows = items.map(function(it, idx) {{
      return '<tr>' +
        '<td class="mono">#' + (idx + 1) + '</td>' +
        '<td><strong>' + escHtml(it.stock_name) + '</strong> <span class="stock-code mono">' + escHtml(it.base_code) + '</span></td>' +
        '<td class="num mono ' + clsSign(it.change_pct) + '" data-live-price="' + escHtml(it.stock_code) + '">' + fmtPrice(it.price) + '</td>' +
        '<td class="num mono ' + clsSign(it.change_pct) + '" data-live-chg="' + escHtml(it.stock_code) + '">' + fmtPct(it.change_pct) + '</td>' +
        '<td>' + renderActionBadge(it.action, it.action_label) + '</td>' +
        '<td class="num mono"><strong>' + (num(it.sentiment_score) !== null ? num(it.sentiment_score).toFixed(0) : "--") + '</strong></td>' +
        '<td class="num mono">' + fmtPct(it.bias_ma5) + '</td>' +
        '<td class="num mono ' + clsSign(it.inst_total_lots) + '">' + fmtLots(it.inst_total_lots) + '</td>' +
        '<td class="num mono">' + fmtPrice(it.ideal_buy) + ' / ' + fmtPrice(it.stop_loss) + ' / ' + fmtPrice(it.take_profit) + '</td>' +
        '<td style="max-width:360px;overflow:hidden;text-overflow:ellipsis;">' + escHtml(it.one_sentence || "--") + '</td>' +
      '</tr>';
    }}).join("");
    return '<div class="table-wrap"><table><thead><tr>' +
      '<th>#</th><th>個股</th><th class="num">現價</th><th class="num">漲跌%</th><th>建議</th>' +
      '<th class="num">DSA分</th><th class="num">MA5乖離</th><th class="num">三大法人(張)</th>' +
      '<th class="num">買 / 損 / 目標</th><th>一句話決策</th>' +
      '</tr></thead><tbody>' + rows + '</tbody></table></div>';
  }}

  function renderDivergenceBoard() {{
    var items = Array.isArray(DATA.all_items) ? DATA.all_items : [];
    var buckets = [
      {{ key: "s_consensus", title: "🏆 S 級雙引擎高度共識", cls: "tw-up", list: items.filter(function(x) {{ return x.consensus_tier === "s_consensus"; }}) }},
      {{ key: "overheated", title: "⚠️ 財報強・乖離過熱/暫觀望", cls: "", list: items.filter(function(x) {{ return x.consensus_tier === "radar_strong_overheated"; }}) }},
      {{ key: "dsa_only", title: "💡 僅 DSA 自選強勢", cls: "", list: items.filter(function(x) {{ return x.consensus_tier === "dsa_strong_only"; }}) }},
      {{ key: "veto", title: "⛔ 官方處置／注意排雷", cls: "tw-down", list: items.filter(function(x) {{ return x.is_disposal || x.is_notice; }}) }}
    ];
    return '<div class="bucket-grid">' + buckets.map(function(b) {{
      var body = b.list.length ? b.list.slice(0, 25).map(function(it) {{
        return '<div class="bucket-item' + (it.orange_highlight ? ' orange-card' : '') + '">' +
          '<div style="display:flex;justify-content:space-between;gap:6px;">' +
            '<span><strong>' + escHtml(it.stock_name) + '</strong> <span class="stock-code mono">' + escHtml(it.base_code) + '</span></span>' +
            '<span class="mono ' + clsSign(it.change_pct) + '">' + fmtPrice(it.price) + ' (' + fmtPct(it.change_pct) + ')</span>' +
          '</div>' +
          '<div style="display:flex;justify-content:space-between;margin-top:4px;font-size:0.72rem;color:var(--muted);">' +
            '<span>Radar ' + (num(it.radar_score) !== null ? num(it.radar_score).toFixed(0) : "--") + ' · DSA ' + (num(it.dsa_score) !== null ? num(it.dsa_score).toFixed(0) : "--") + '</span>' +
            '<span>共識 <strong class="mono">' + (num(it.consensus_score) !== null ? num(it.consensus_score).toFixed(1) : "--") + '</strong></span>' +
          '</div>' +
        '</div>';
      }}).join("") : '<div class="empty-state" style="padding:18px 10px;">目前無符合條件個股</div>';
      return '<div class="bucket-col">' +
        '<div class="bucket-head"><span class="' + b.cls + '">' + escHtml(b.title) + '</span><span class="tab-badge mono">' + b.list.length + '</span></div>' +
        body +
      '</div>';
    }}).join("") + '</div>';
  }}

  function renderContent() {{
    var el = document.getElementById("content-area");
    if (state.tab === "dual") {{
      var items = getFilteredDualItems();
      if (!items.length) {{
        el.innerHTML = '<div class="empty-state">查無符合目前篩選條件的雙引擎個股，請放寬篩選或切換「全部名單」。</div>';
        return;
      }}
      el.innerHTML = state.dualView === "table"
        ? renderDualTable(items)
        : '<div class="card-grid">' + items.map(renderDualCard).join("") + '</div>';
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
      el.innerHTML = state.wlView === "table"
        ? renderWatchlistTable(wl)
        : '<div class="card-grid">' + wl.map(renderWatchlistCard).join("") + '</div>';
      return;
    }}
    el.innerHTML = renderDivergenceBoard();
  }}

  function renderAll() {{
    document.getElementById("tab-cnt-dual").textContent = String((DATA.top35 || []).length);
    document.getElementById("tab-cnt-wl").textContent = String((DATA.watchlist_items || []).length);
    var divCount = (DATA.all_items || []).filter(function(x) {{
      return x.consensus_tier === "s_consensus" || x.consensus_tier === "radar_strong_overheated" || x.consensus_tier === "dsa_strong_only" || x.is_disposal;
    }}).length;
    document.getElementById("tab-cnt-div").textContent = String(divCount);
    renderKpis();
    renderToolbar();
    renderContent();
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
      document.querySelectorAll(".tab-btn").forEach(function(x) {{
        x.classList.toggle("active", x.getAttribute("data-tab") === state.tab);
      }});
      renderAll();
    }});
  }});

  var contentEl = document.getElementById("content-area");
  if (contentEl) {{
    contentEl.addEventListener("click", function(ev) {{
      var toggleBtn = ev.target && ev.target.closest ? ev.target.closest("[data-toggle-wl]") : null;
      if (toggleBtn) {{
        toggleWatchlistCode(toggleBtn.getAttribute("data-toggle-wl"));
        return;
      }}
      var remBtn = ev.target && ev.target.closest ? ev.target.closest("[data-remove-wl]") : null;
      if (remBtn) {{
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
        renderAll();
      }}
    }});
  }}

  var liveBtn = document.getElementById("btn-live-refresh");
  if (liveBtn) liveBtn.addEventListener("click", function() {{ refreshLiveQuotes(true); }});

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
</script>
</body>
</html>
"""
    return html_doc


def write_cloud_cockpit_pages(
    *,
    output_dir: Path | str,
    comparison: Dict[str, Any],
    watchlist: Dict[str, Any],
    run_meta: Optional[Dict[str, Any]] = None,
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
    )
    html_text = render_cloud_cockpit_html(
        comparison=comparison,
        watchlist=watchlist,
        run_meta=run_meta,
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
