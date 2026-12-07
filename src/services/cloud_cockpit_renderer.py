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
  .b-pass {{ background: rgba(16, 185, 129, 0.18); color: #34d399; border-color: rgba(16, 185, 129, 0.45); }}
  .b-block {{ background: rgba(244, 63, 94, 0.16); color: #fda4af; border-color: rgba(244, 63, 94, 0.45); }}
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
    background: rgba(15, 23, 42, 0.35);
    border: 1px solid var(--border);
    border-radius: 7px;
    padding: 2px;
  }}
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
        <div class="brand-badge">DT</div>
        <div>
          <h1 class="brand-title">台股 DayTrader 主引擎戰情室 × 時光機 10,000 次回測</h1>
          <div class="brand-sub">
            <span class="pill-meta">📅 {title_date} · {run_label}</span>
            <span class="pill-meta">🎯 {ai_mode}</span>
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
    <section id="toolbar-area" class="toolbar"></section>
    <section id="content-area"></section>

    <footer class="footer">
      <div>主引擎：Day-Trader-Skill 台股版（型態掃描 · 進出場計畫 · 10,000 次時光機蒙地卡羅回測 · 紀律風控閘門）｜輔助：DSA Groq AI &amp; tw_stock_radar 體質籌碼</div>
      <div>台股紅漲綠跌視覺標準 · 停損與回測僅供歷史統計與風控試算參考，不構成投資建議</div>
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
  var LS_BUDGET_KEY = "dsa_cloud_dt_budget_v1";
  var LS_MAXLOSS_KEY = "dsa_cloud_dt_maxloss_v1";
  var LIVE_QUOTE_API_BASE = "https://ws.api.cnyes.com/ws/api/v1/quote/quotes/";
  var INITIAL_CLOUD_WL = Array.isArray(DATA.watchlist_items) ? DATA.watchlist_items.slice() : [];
  var localWlAdded = [];
  var localWlRemoved = [];

  var savedBudget = 500000;
  var savedMaxLoss = 5000;
  try {{
    var sb = Number(localStorage.getItem(LS_BUDGET_KEY));
    if (Number.isFinite(sb) && sb >= 10000) savedBudget = sb;
    var sm = Number(localStorage.getItem(LS_MAXLOSS_KEY));
    if (Number.isFinite(sm) && sm >= 500) savedMaxLoss = sm;
  }} catch (e) {{}}

  var state = {{
    tab: "dual",
    dualScope: "top35",
    dualFilter: "all",
    dualIndustry: "all",
    dualSort: "daytrader",
    dualSearch: "",
    dualView: "cards",
    wlGroup: "all",
    wlFilter: "all",
    wlSearch: "",
    wlView: "cards",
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
    if (state.dualFilter === "pass") list = list.filter(function(it) {{ return it.dt_risk_verdict === "PASS"; }});
    else if (state.dualFilter === "triggered") list = list.filter(function(it) {{ return it.dt_entry_status === "triggered"; }});
    else if (state.dualFilter === "has_setup") list = list.filter(function(it) {{ return Array.isArray(it.dt_setups) && it.dt_setups.length > 0; }});
    else if (state.dualFilter === "pos_ev") list = list.filter(function(it) {{ return it.dt_tm && num(it.dt_tm.avg_R) !== null && num(it.dt_tm.avg_R) > 0; }});
    else if (state.dualFilter === "block") list = list.filter(function(it) {{ return it.dt_risk_verdict === "BLOCK"; }});
    else if (state.dualFilter === "orange") list = list.filter(function(it) {{ return !!it.orange_highlight; }});
    else if (state.dualFilter === "near_orange") list = list.filter(function(it) {{ return Number(it.orange_score || 0) >= 4; }});
    else if (state.dualFilter === "s_consensus") list = list.filter(function(it) {{ return it.consensus_tier === "s_consensus"; }});
    else if (state.dualFilter === "inst_buy") list = list.filter(function(it) {{ return Number(it.inst_streak_days || 0) >= 2; }});
    else if (state.dualFilter === "inst_sell") list = list.filter(function(it) {{ return Number(it.inst_streak_days || 0) <= -2; }});
    else if (state.dualFilter === "rr1") list = list.filter(function(it) {{ return num(it.risk_reward_ratio) !== null && num(it.risk_reward_ratio) > 1.0; }});
    else if (state.dualFilter === "watchlist") list = list.filter(function(it) {{ return !!it.in_personal_watchlist; }});

    var vRank = {{ PASS: 3, WARN: 2, BLOCK: 1 }};
    list.sort(function(a, b) {{
      if (state.dualSort === "tm_ev") return (num(b.dt_tm && b.dt_tm.avg_R) || -99) - (num(a.dt_tm && a.dt_tm.avg_R) || -99);
      if (state.dualSort === "tm_win") return (num(b.dt_tm && b.dt_tm.p_target) || -1) - (num(a.dt_tm && a.dt_tm.p_target) || -1);
      if (state.dualSort === "radar") return (num(b.radar_score) || -1) - (num(a.radar_score) || -1);
      if (state.dualSort === "dsa") return (num(b.dsa_aux_score != null ? b.dsa_aux_score : b.dsa_score) || -1) - (num(a.dsa_aux_score != null ? a.dsa_aux_score : a.dsa_score) || -1);
      if (state.dualSort === "chg") return (num(b.change_pct) || -999) - (num(a.change_pct) || -999);
      if (state.dualSort === "rev") return (num(b.radar_rev_yoy) || -999) - (num(a.radar_rev_yoy) || -999);
      if (state.dualSort === "rr") return (num(b.risk_reward_ratio) || -999) - (num(a.risk_reward_ratio) || -999);
      if (state.dualSort === "inst") return ((num(b.radar_foreign_5d) || 0) + (num(b.radar_trust_5d) || 0)) - ((num(a.radar_foreign_5d) || 0) + (num(a.radar_trust_5d) || 0));
      var va = vRank[a.dt_risk_verdict] || 0, vb = vRank[b.dt_risk_verdict] || 0;
      if (vb !== va) return vb - va;
      return (num(b.dt_final_score != null ? b.dt_final_score : b.consensus_score) || -1) - (num(a.dt_final_score != null ? a.dt_final_score : a.consensus_score) || -1);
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
    return list;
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
        kpiCard("⛔ BLOCK 攔截", gBlock, "轉弱/連跌/處置迴避", "tw-down");
      return;
    }}
    el.innerHTML =
      kpiCard("DayTrader 精選名單", (DATA.top35 || []).length, "全池已回測 " + (cs.dt_covered_count || (DATA.all_items || []).length) + " 檔") +
      kpiCard("✅ PASS 風控通過", cs.dt_pass_count || 0, "符合風報比與趨勢紀律", "tw-up") +
      kpiCard("⚡ 已觸發進場", cs.dt_triggered_count || 0, "盤中 ORB 觸發 " + (cs.dt_orb_count || 0) + " 檔", "", true) +
      kpiCard("⏳ 時光機正期望", cs.dt_positive_ev_count || 0, "10,000次模擬 均R > 0", "tw-up") +
      kpiCard("⚠️ WARN 觀察等待", cs.dt_warn_count || 0, "🔥 橘框輔助 " + (cs.orange_highlight_count || 0) + " 檔") +
      kpiCard("⛔ BLOCK 風控攔截", cs.dt_block_count || 0, "破線轉弱/處置自動擋下", "tw-down");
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
          chipBtn("dualFilter", "pass", "✅ PASS 通過") +
          chipBtn("dualFilter", "triggered", "⚡ 已觸發進場", "orange-chip") +
          chipBtn("dualFilter", "has_setup", "📈 有技術型態") +
          chipBtn("dualFilter", "pos_ev", "⏳ 時光機正期望") +
          chipBtn("dualFilter", "orange", "🔥 橘框輔助") +
          chipBtn("dualFilter", "watchlist", "⭐ 自選重疊") +
          chipBtn("dualFilter", "block", "⛔ 風控攔截") +
        '</div>' +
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
          '<div class="segmented">' +
            '<button type="button" class="seg-btn' + (state.dualView === "cards" ? ' active' : '') + '" data-dview="cards">卡片</button>' +
            '<button type="button" class="seg-btn' + (state.dualView === "table" ? ' active' : '') + '" data-dview="table">表格</button>' +
          '</div>' +
        '</div>' +
        renderBudgetBarHtml();
      bindDualToolbar();
      bindBudgetBar();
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
        chipBtn("wlFilter", "pass", "✅ PASS 通過") +
        chipBtn("wlFilter", "triggered", "⚡ 已觸發") +
        chipBtn("wlFilter", "pos_ev", "⏳ 時光機正期望") +
        chipBtn("wlFilter", "warn", "⚠️ WARN 觀察") +
        chipBtn("wlFilter", "block", "⛔ BLOCK 攔截") +
        chipBtn("wlFilter", "mops", "📢 有重訊") +
      '</div>' +
      '<div class="toolbar-right">' +
        '<input type="search" class="input" id="inp-wl-search" placeholder="搜尋自選代號或股名…" value="' + escHtml(state.wlSearch) + '" />' +
        '<div class="segmented">' +
          '<button type="button" class="seg-btn' + (state.wlView === "cards" ? ' active' : '') + '" data-wview="cards">卡片</button>' +
          '<button type="button" class="seg-btn' + (state.wlView === "table" ? ' active' : '') + '" data-wview="table">表格</button>' +
        '</div>' +
      '</div>' +
      renderBudgetBarHtml() +
      '<div class="wl-add-bar">' +
        '<input type="text" class="input" id="inp-wl-add" style="min-width:240px;flex:1;max-width:360px;" placeholder="輸入台股代號直接新增自選（如 2330, 00878, 3231）" />' +
        '<button type="button" class="btn" id="btn-wl-add">＋ 加入自選</button>' +
        '<button type="button" class="btn" id="btn-wl-copy" title="複製目前自選清單，貼到 GitHub Variables STOCK_LIST 即可讓雲端排程永久分析">📋 複製 STOCK_LIST</button>' +
        (hasLocalDiff ? '<button type="button" class="btn" id="btn-wl-reset">↺ 還原雲端預設</button>' : '') +
      '</div>';
    bindWatchlistToolbar();
    bindBudgetBar();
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
    return '<div class="tm-fan" title="時光機 10,000 次模擬扇形區間 (5%-95% / 25%-75% / 中位數)">' +
      '<svg width="' + w + '" height="' + h + '" viewBox="0 0 ' + w + ' ' + h + '" style="display:block;">' +
        '<polygon points="' + p95.concat(p05).join(" ") + '" fill="rgba(56,189,248,0.16)"/>' +
        '<polygon points="' + p75.concat(p25).join(" ") + '" fill="rgba(56,189,248,0.28)"/>' +
        tLine + sLine +
        '<polyline fill="none" stroke="#38bdf8" stroke-width="1.6" points="' + p50 + '"/>' +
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
    var histText = hist.triggered ? ("歷史實測 " + hist.triggered + "次：勝" + hist.target + "/敗" + hist.stop + (hist.avg_R != null ? (" · 均R " + (hist.avg_R > 0 ? "+" : "") + Number(hist.avg_R).toFixed(2)) : "")) : "";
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
          (histText ? '<div style="width:100%;font-size:0.69rem;color:var(--muted);">' + escHtml(histText) + '</div>' : '') +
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
    var eb = renderEntryBadge(it);
    if (eb) badges.push(eb);
    if (Array.isArray(it.dt_setup_labels)) {{
      it.dt_setup_labels.slice(0, 2).forEach(function(lbl) {{
        badges.push('<span class="badge b-accent">📈 ' + escHtml(lbl) + '</span>');
      }});
    }}
    if (it.in_personal_watchlist) badges.push('<span class="badge b-purple">⭐ 自選</span>');
    if (isOrange) badges.push('<span class="badge b-orange">🔥 橘框5/5</span>');
    var sb = renderStreakBadge(it);
    if (sb) badges.push(sb);
    if (isDisp) badges.push('<span class="badge b-block">⛔ 官方處置</span>');
    else if (it.is_notice) badges.push('<span class="badge b-amber">⚠️ 注意股</span>');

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
          '<a href="' + escHtml(it.yahoo_url || "#") + '" target="_blank" rel="noopener">Yahoo</a>' +
          '<a href="' + escHtml(it.twse_url || "#") + '" target="_blank" rel="noopener">證交所</a>' +
          '<a href="' + escHtml(it.mops_url || "#") + '" target="_blank" rel="noopener">重訊</a>' +
        '</span>' +
      '</div>' +
    '</article>';
  }}

  function renderDualTable(items) {{
    var rows = items.map(function(it, idx) {{
      var tm = it.dt_tm || {{}};
      var plan = it.dt_plan || {{}};
      var sz = calcLivePositionSize(plan.entry != null ? plan.entry : it.dsa_ideal_buy, plan.stop != null ? plan.stop : it.dsa_stop_loss);
      var dtScore = num(it.dt_final_score != null ? it.dt_final_score : it.consensus_score);
      var avgR = num(tm.avg_R);
      var pt = num(tm.p_target), ps = num(tm.p_stop);
      return '<tr class="' + (it.orange_highlight ? 'orange-row' : '') + '">' +
        '<td class="mono">#' + (idx + 1) + '</td>' +
        '<td><strong>' + escHtml(it.stock_name) + '</strong> <span class="stock-code mono">' + escHtml(it.base_code) + '</span> ' + renderRiskBadge(it) + ' ' + renderEntryBadge(it) + '</td>' +
        '<td class="num mono ' + clsSign(it.change_pct) + '" data-live-price="' + escHtml(it.stock_code) + '">' + fmtPrice(it.price) + '</td>' +
        '<td class="num mono ' + clsSign(it.change_pct) + '" data-live-chg="' + escHtml(it.stock_code) + '">' + fmtPct(it.change_pct) + '</td>' +
        '<td class="num mono"><strong>' + (dtScore !== null ? dtScore.toFixed(1) : "--") + '</strong></td>' +
        '<td class="num mono"><span class="tw-up">' + (pt !== null ? (pt * 100).toFixed(0) + '%' : '--') + '</span> / <span class="tw-down">' + (ps !== null ? (ps * 100).toFixed(0) + '%' : '--') + '</span></td>' +
        '<td class="num mono ' + clsSign(avgR) + '">' + (avgR !== null ? ((avgR > 0 ? '+' : '') + avgR.toFixed(2) + 'R') : '--') + '</td>' +
        '<td class="num mono">' + fmtPrice(plan.entry != null ? plan.entry : it.dsa_ideal_buy) + ' / ' + fmtPrice(plan.stop != null ? plan.stop : it.dsa_stop_loss) + ' / ' + fmtPrice(plan.target != null ? plan.target : it.dsa_take_profit) + '</td>' +
        '<td class="num mono" style="color:var(--accent);">' + (sz ? escHtml(sz.label) : '--') + '</td>' +
        '<td class="num mono">' + (num(it.dsa_aux_score != null ? it.dsa_aux_score : it.dsa_score) !== null ? num(it.dsa_aux_score != null ? it.dsa_aux_score : it.dsa_score).toFixed(0) : '--') + ' / ' + (num(it.radar_score) !== null ? num(it.radar_score).toFixed(0) : '--') + '</td>' +
        '<td style="max-width:260px;overflow:hidden;text-overflow:ellipsis;">' + escHtml((Array.isArray(it.dt_block_reasons) && it.dt_block_reasons.length ? it.dt_block_reasons[0] : (tm.verdict_label || it.dt_entry_reason || "--"))) + '</td>' +
      '</tr>';
    }}).join("");
    return '<div class="table-wrap"><table><thead><tr>' +
      '<th>排名</th><th>個股 / 風控 / 進場狀態</th><th class="num">現價</th><th class="num">漲跌%</th>' +
      '<th class="num">主評分</th><th class="num">達標/停損%</th><th class="num">時光機均R</th>' +
      '<th class="num">進場 / 停損 / 目標</th><th class="num">建議部位</th><th class="num">DSA/Radar輔</th><th>判決 / 攔截理由</th>' +
      '</tr></thead><tbody>' + rows + '</tbody></table></div>';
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
            renderEntryBadge(it) +
            (Array.isArray(it.dt_setup_labels) ? it.dt_setup_labels.slice(0, 2).map(function(lbl) {{ return '<span class="badge b-orange">📈 ' + escHtml(lbl) + '</span>'; }}).join("") : '') +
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
    var rows = items.map(function(it, idx) {{
      var tm = it.dt_tm || {{}};
      var plan = it.dt_plan || {{}};
      var sz = calcLivePositionSize(plan.entry != null ? plan.entry : it.ideal_buy, plan.stop != null ? plan.stop : it.stop_loss);
      var dtScore = num(it.dt_final_score != null ? it.dt_final_score : it.sentiment_score);
      var avgR = num(tm.avg_R);
      var pt = num(tm.p_target), ps = num(tm.p_stop);
      return '<tr>' +
        '<td class="mono">#' + (idx + 1) + '</td>' +
        '<td><strong>' + escHtml(it.stock_name) + '</strong> <span class="stock-code mono">' + escHtml(it.base_code) + '</span> ' + renderRiskBadge(it) + '</td>' +
        '<td>' + (Array.isArray(it.radar_groups) && it.radar_groups.length ? escHtml(it.radar_groups.join(", ")) : "--") + '</td>' +
        '<td class="num mono ' + clsSign(it.change_pct) + '" data-live-price="' + escHtml(it.stock_code) + '">' + fmtPrice(it.price) + '</td>' +
        '<td class="num mono ' + clsSign(it.change_pct) + '" data-live-chg="' + escHtml(it.stock_code) + '">' + fmtPct(it.change_pct) + '</td>' +
        '<td class="num mono"><strong>' + (dtScore !== null ? dtScore.toFixed(1) : "--") + '</strong></td>' +
        '<td class="num mono"><span class="tw-up">' + (pt !== null ? (pt * 100).toFixed(0) + '%' : '--') + '</span>/<span class="tw-down">' + (ps !== null ? (ps * 100).toFixed(0) + '%' : '--') + '</span></td>' +
        '<td class="num mono ' + clsSign(avgR) + '">' + (avgR !== null ? ((avgR > 0 ? '+' : '') + avgR.toFixed(2) + 'R') : '--') + '</td>' +
        '<td class="num mono">' + fmtPrice(plan.entry != null ? plan.entry : it.ideal_buy) + ' / ' + fmtPrice(plan.stop != null ? plan.stop : it.stop_loss) + ' / ' + fmtPrice(plan.target != null ? plan.target : it.take_profit) + '</td>' +
        '<td class="num mono" style="color:var(--accent);">' + (sz ? escHtml(sz.label) : '--') + '</td>' +
        '<td style="max-width:280px;overflow:hidden;text-overflow:ellipsis;">' + escHtml((Array.isArray(it.dt_block_reasons) && it.dt_block_reasons.length ? it.dt_block_reasons[0] : (it.dsa_aux_summary || it.one_sentence || "--"))) + '</td>' +
      '</tr>';
    }}).join("");
    return '<div class="table-wrap"><table><thead><tr>' +
      '<th>#</th><th>個股 / 風控</th><th>自選群組</th><th class="num">現價</th><th class="num">漲跌%</th>' +
      '<th class="num">主評分</th><th class="num">達標/損%</th><th class="num">時光機均R</th>' +
      '<th class="num">進 / 損 / 目標</th><th class="num">建議部位</th><th>風控理由 / DSA 輔助</th>' +
      '</tr></thead><tbody>' + rows + '</tbody></table></div>';
  }}

  function renderDivergenceBoard() {{
    var poolMap = {{}};
    var combined = [];
    (Array.isArray(DATA.watchlist_items) ? DATA.watchlist_items : []).concat(Array.isArray(DATA.all_items) ? DATA.all_items : []).forEach(function(it) {{
      var b = normBaseCode(it.base_code || it.stock_code);
      if (!b || poolMap[b]) return;
      poolMap[b] = true;
      combined.push(it);
    }});
    var buckets = [
      {{ key: "pass", title: "✅ PASS 可執行計畫", cls: "tw-up", list: combined.filter(function(x) {{ return x.dt_risk_verdict === "PASS"; }}) }},
      {{ key: "tm_edge", title: "⏳ 時光機高勝率優勢", cls: "tw-up", list: combined.filter(function(x) {{ return x.dt_tm && num(x.dt_tm.edge_pct) !== null && num(x.dt_tm.edge_pct) >= 5; }}) }},
      {{ key: "warn", title: "⚠️ WARN 等待確認", cls: "", list: combined.filter(function(x) {{ return x.dt_risk_verdict === "WARN"; }}) }},
      {{ key: "block", title: "⛔ BLOCK 風控攔截／排雷", cls: "tw-down", list: combined.filter(function(x) {{ return x.dt_risk_verdict === "BLOCK" || x.is_disposal; }}) }}
    ];
    return '<div class="bucket-grid">' + buckets.map(function(b) {{
      var body = b.list.length ? b.list.slice(0, 30).map(function(it) {{
        var tm = it.dt_tm || {{}};
        var avgR = num(tm.avg_R);
        var reason = (Array.isArray(it.dt_block_reasons) && it.dt_block_reasons.length)
          ? it.dt_block_reasons[0]
          : ((Array.isArray(it.dt_warn_reasons) && it.dt_warn_reasons.length) ? it.dt_warn_reasons[0] : (tm.verdict_label || it.dt_entry_reason || ""));
        return '<div class="bucket-item' + (it.orange_highlight ? ' orange-card' : '') + '">' +
          '<div style="display:flex;justify-content:space-between;gap:6px;">' +
            '<span><strong>' + escHtml(it.stock_name) + '</strong> <span class="stock-code mono">' + escHtml(it.base_code) + '</span></span>' +
            '<span class="mono ' + clsSign(it.change_pct) + '">' + fmtPrice(it.price) + ' (' + fmtPct(it.change_pct) + ')</span>' +
          '</div>' +
          '<div style="display:flex;justify-content:space-between;margin-top:4px;font-size:0.71rem;color:var(--muted);">' +
            '<span>主評分 <strong class="mono">' + (num(it.dt_final_score != null ? it.dt_final_score : it.consensus_score) !== null ? num(it.dt_final_score != null ? it.dt_final_score : it.consensus_score).toFixed(1) : "--") + '</strong></span>' +
            '<span class="mono ' + clsSign(avgR) + '">時光機均R ' + (avgR !== null ? ((avgR > 0 ? "+" : "") + avgR.toFixed(2)) : "--") + '</span>' +
          '</div>' +
          (reason ? '<div style="margin-top:3px;font-size:0.70rem;color:var(--text-2);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">' + escHtml(reason) + '</div>' : '') +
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
