from __future__ import annotations

STOCK_FOCUS_CSS = r"""
/* === Full-Screen Stock Focus View (#stock/<code>) === */
body.sf-lock { overflow: hidden !important; }
#sf-overlay {
  display: none; position: fixed; inset: 0; z-index: 9800;
  background: var(--bg, #f8fafc); color: var(--ink, #0f172a);
  overflow-y: auto; -webkit-overflow-scrolling: touch;
  font-family: var(--font-sans, "Microsoft JhengHei", "PingFang TC", sans-serif);
}
#sf-overlay.open { display: block; }
.sf-topbar {
  position: sticky; top: 0; z-index: 20; display: flex; align-items: center;
  justify-content: space-between; gap: 8px; flex-wrap: wrap;
  padding: 10px 16px; background: var(--surface, #fff);
  border-bottom: 1px solid var(--border, rgba(148,163,184,0.3));
  backdrop-filter: blur(8px);
}
.sf-bar-group { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.sf-btn {
  display: inline-flex; align-items: center; gap: 4px; cursor: pointer;
  padding: 6px 11px; border-radius: 8px; font-size: 13.5px; font-weight: 600;
  border: 1px solid var(--border-strong, rgba(148,163,184,0.45));
  background: var(--surface, #fff); color: var(--ink, #0f172a); text-decoration: none;
}
.sf-btn:hover { background: var(--sub, #f1f5f9); }
.sf-btn.active { background: #2563eb; color: #fff; border-color: #2563eb; }
.sf-btn:disabled { opacity: 0.45; cursor: not-allowed; }
.sf-select {
  padding: 6px 10px; border-radius: 8px; font-size: 14px; font-weight: 600;
  border: 1px solid var(--border-strong, rgba(148,163,184,0.45));
  background: var(--surface, #fff); color: var(--ink, #0f172a); max-width: 240px;
}
.sf-wrap { max-width: 1480px; margin: 0 auto; padding: 14px 16px 32px; }
.sf-summary {
  background: var(--surface, #fff); border: 1px solid var(--border, rgba(148,163,184,0.28));
  border-radius: 14px; padding: 14px 18px; margin-bottom: 14px;
}
.sf-sum-top { display: flex; align-items: baseline; justify-content: space-between; gap: 14px; flex-wrap: wrap; }
.sf-title-row { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; }
.sf-name { font-size: 22px; font-weight: 800; }
.sf-code { font-family: var(--font-mono, monospace); font-size: 14px; color: var(--muted, #64748b); }
.sf-price { font-family: var(--font-mono, monospace); font-size: 30px; font-weight: 800; }
.sf-chg { font-family: var(--font-mono, monospace); font-size: 15px; font-weight: 700; padding: 2px 8px; border-radius: 6px; }
.sf-bull { color: #dc2626; } .sf-bear { color: #059669; }
:root[data-theme="dark"] .sf-bull { color: #f87171; } :root[data-theme="dark"] .sf-bear { color: #34d399; }
.sf-chg.sf-bull { background: rgba(239,68,68,0.12); } .sf-chg.sf-bear { background: rgba(16,185,129,0.12); }
.sf-ohlc-grid { display: flex; gap: 16px; flex-wrap: wrap; font-size: 13px; color: var(--muted, #64748b); }
.sf-ohlc-grid b { display: block; font-family: var(--font-mono, monospace); font-size: 14.5px; color: var(--ink, #0f172a); margin-top: 2px; }
.sf-verdict-line {
  display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
  margin-top: 10px; padding-top: 10px; border-top: 1px solid var(--border, rgba(148,163,184,0.22));
  font-size: 14px;
}
.sf-pill {
  display: inline-flex; align-items: center; padding: 2px 8px; border-radius: 999px;
  font-size: 12.5px; font-weight: 700; border: 1px solid var(--border, rgba(148,163,184,0.35));
  background: var(--sub, #f1f5f9);
}
.sf-pill.bull { color: #dc2626; background: rgba(239,68,68,0.1); border-color: rgba(239,68,68,0.35); }
.sf-pill.bear { color: #059669; background: rgba(16,185,129,0.1); border-color: rgba(16,185,129,0.35); }
.sf-pill.warn { color: #d97706; background: rgba(245,158,11,0.12); border-color: rgba(245,158,11,0.35); }
.sf-extra-tabs { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 12px; }
.sf-grid { display: grid; grid-template-columns: minmax(0, 1.85fr) minmax(300px, 1fr); gap: 14px; align-items: start; }
@media (max-width: 1060px) { .sf-grid { grid-template-columns: 1fr; } }
.sf-card {
  background: var(--surface, #fff); border: 1px solid var(--border, rgba(148,163,184,0.28));
  border-radius: 14px; padding: 14px; margin-bottom: 12px;
}
.sf-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; margin-bottom: 8px; }
.sf-seg { display: inline-flex; gap: 3px; background: var(--sub, #f1f5f9); padding: 3px; border-radius: 9px; flex-wrap: wrap; }
.sf-seg button {
  border: none; background: transparent; color: var(--ink, #0f172a); padding: 4px 10px;
  border-radius: 7px; font-size: 13px; font-weight: 600; cursor: pointer;
}
.sf-seg button.active { background: #2563eb; color: #fff; }
.sf-range-panel { display: flex; flex-direction: column; gap: 5px; margin-bottom: 8px; padding: 7px 9px; background: var(--sub, #f1f5f9); border-radius: 10px; }
.sf-range-row { display: flex; align-items: center; gap: 4px; flex-wrap: wrap; }
.sf-range-lbl { font-size: 11.5px; font-weight: 700; color: var(--muted, #64748b); margin-right: 3px; white-space: nowrap; }
.sf-rbtn { border: 1px solid var(--border, rgba(148,163,184,0.35)); background: var(--surface, #fff); color: var(--ink, #0f172a); padding: 2px 7px; border-radius: 6px; font-size: 12px; font-weight: 600; cursor: pointer; line-height: 1.35; }
.sf-rbtn:hover { border-color: #2563eb; color: #2563eb; }
.sf-rbtn.active { background: #2563eb; border-color: #2563eb; color: #fff; }
.sf-ind-wrap { position: relative; margin-bottom: 8px; }
.sf-ind-menu {
  display: none; margin-top: 6px; padding: 12px; border-radius: 10px;
  background: var(--sub, #f1f5f9); border: 1px solid var(--border-strong, rgba(148,163,184,0.4));
}
.sf-ind-menu.open { display: block; }
.sf-ind-cols { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; margin-top: 8px; }
@media (max-width: 640px) { .sf-ind-cols { grid-template-columns: 1fr; } }
.sf-ind-chk { display: flex; align-items: center; gap: 6px; font-size: 13px; padding: 3px 0; cursor: pointer; }
.sf-chart-info {
  font-size: 12.5px; font-family: var(--font-mono, monospace); color: var(--muted, #64748b);
  padding: 6px 10px; background: var(--sub, #f1f5f9); border-radius: 8px; margin-bottom: 8px;
}
.sf-svg-box { width: 100%; overflow: hidden; user-select: none; touch-action: pan-y; }
.sf-svg-box svg { display: block; width: 100%; height: auto; }
.sf-subchart { border-top: 1px solid var(--border, rgba(148,163,184,0.22)); padding-top: 6px; margin-top: 6px; }
.sf-subhead { display: flex; align-items: center; justify-content: space-between; font-size: 12.5px; gap: 8px; margin-bottom: 2px; flex-wrap: wrap; }
.sf-x { border: none; background: transparent; color: var(--muted, #64748b); cursor: pointer; font-size: 16px; line-height: 1; padding: 0 4px; }
.sf-x:hover { color: #dc2626; }
details.sf-acc {
  background: var(--surface, #fff); border: 1px solid var(--border, rgba(148,163,184,0.28));
  border-radius: 12px; margin-bottom: 10px; overflow: hidden;
}
details.sf-acc > summary {
  list-style: none; cursor: pointer; padding: 12px 14px; font-size: 14.5px; font-weight: 800;
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
}
details.sf-acc > summary::-webkit-details-marker { display: none; }
details.sf-acc > summary::after { content: "▸"; color: var(--muted, #64748b); font-size: 13px; }
details.sf-acc[open] > summary::after { content: "▾"; }
.sf-acc-body { padding: 0 14px 14px; font-size: 13.5px; line-height: 1.55; }
.sf-verdict-box { padding: 10px 12px; border-radius: 10px; font-size: 14.5px; font-weight: 700; margin-bottom: 10px; border: 1px solid transparent; }
.sf-verdict-box.bull { background: rgba(239,68,68,0.1); border-color: rgba(239,68,68,0.3); }
.sf-verdict-box.bear { background: rgba(16,185,129,0.1); border-color: rgba(16,185,129,0.3); }
.sf-verdict-box.neutral { background: rgba(245,158,11,0.12); border-color: rgba(245,158,11,0.35); }
.sf-scen { display: flex; gap: 8px; align-items: flex-start; padding: 7px 0; border-bottom: 1px dashed var(--border, rgba(148,163,184,0.28)); }
.sf-scen:last-of-type { border-bottom: none; }
.sf-prob { flex-shrink: 0; font-size: 12px; font-weight: 700; padding: 2px 7px; border-radius: 999px; background: var(--sub, #f1f5f9); }
.sf-prob.hi { background: #2563eb; color: #fff; } .sf-prob.mid { background: #64748b; color: #fff; }
.sf-tbl { width: 100%; border-collapse: collapse; font-size: 13px; font-family: var(--font-mono, monospace); }
.sf-tbl th, .sf-tbl td { padding: 5px 6px; border-bottom: 1px solid var(--border, rgba(148,163,184,0.2)); text-align: right; }
.sf-tbl th:first-child, .sf-tbl td:first-child { text-align: left; font-family: var(--font-sans, sans-serif); }
.sf-tbl tr.sf-spot { background: rgba(37,99,235,0.1); font-weight: 800; }
.sf-kv { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; }
.sf-kv-item { background: var(--sub, #f1f5f9); border-radius: 8px; padding: 7px 9px; font-size: 12.5px; }
.sf-kv-item span { display: block; color: var(--muted, #64748b); font-size: 11.5px; }
.sf-kv-item b { font-family: var(--font-mono, monospace); font-size: 13.5px; }
.sf-muted { color: var(--muted, #64748b); font-size: 12px; }
.sf-ev-grp h5 { margin: 8px 0 3px; font-size: 12.5px; color: var(--muted, #64748b); }
.sf-ev-grp ul { margin: 0; padding-left: 18px; font-size: 13px; }
"""


def render_stock_focus_shell() -> str:
    return """
<div id="sf-overlay" role="dialog" aria-modal="true" aria-label="個股深度技術分析">
  <div class="sf-topbar">
    <div class="sf-bar-group">
      <button type="button" class="sf-btn" id="sf-back-btn">← 返回列表</button>
      <button type="button" class="sf-btn" id="sf-prev-btn" title="快捷鍵 ←">◀ 上一檔</button>
      <select class="sf-select" id="sf-stock-select" aria-label="選擇標的"></select>
      <button type="button" class="sf-btn" id="sf-next-btn" title="快捷鍵 →">下一檔 ▶</button>
    </div>
    <div class="sf-bar-group" id="sf-top-actions">
      <button type="button" class="sf-btn" id="sf-mode-split-btn" title="切回左右雙欄預覽模式">⇄ 雙欄預覽</button>
      <button type="button" class="sf-btn" id="sf-wl-btn" style="display:none;">☆ 自選</button>
      <a class="sf-btn" id="sf-yahoo-link" target="_blank" rel="noopener" style="display:none;">Yahoo ↗</a>
      <a class="sf-btn" id="sf-mops-link" target="_blank" rel="noopener" style="display:none;">重訊 ↗</a>
    </div>
  </div>
  <div class="sf-wrap" id="sf-body"></div>
</div>
"""




STOCK_FOCUS_MATH_JS = r"""
(function() {
  var SF_MODE_KEY = "stock_focus_mode_v1";
  var SF_IND_META = [
    { id: "ma", grp: "ov", label: "均線 MA (5/20/60/120/240)" },
    { id: "bbi", grp: "ov", label: "多空指標 BBI" },
    { id: "boll", grp: "ov", label: "布林通道 (20,2)" },
    { id: "donchian", grp: "ov", label: "唐奇安通道 (20)" },
    { id: "supertrend", grp: "ov", label: "超級趨勢 (10,3)" },
    { id: "cdp", grp: "ov", label: "逆勢操作 CDP" },
    { id: "vol", grp: "sub", label: "成交量" },
    { id: "obv", grp: "sub", label: "能量潮 OBV" },
    { id: "kdj", grp: "sub", label: "隨機指標 KDJ (9,5,5)" },
    { id: "rsi", grp: "sub", label: "相對強弱 RSI (5,10)" },
    { id: "wr", grp: "sub", label: "威廉指標 %R (9)" },
    { id: "cci", grp: "sub", label: "順勢指標 CCI (20)" },
    { id: "bias", grp: "sub", label: "乖離率 BIAS (10,20)" },
    { id: "macd", grp: "sub", label: "異同均線 MACD" },
    { id: "dmi", grp: "sub", label: "動向指標 DMI (14)" },
    { id: "atr", grp: "sub", label: "真實波幅 ATR (14)" }
  ];
  var SF_PRESETS = {
    "default": ["ma", "vol", "kdj", "rsi", "macd", "dmi"],
    "trend": ["ma", "boll", "donchian", "supertrend", "vol", "macd", "dmi"],
    "osc": ["kdj", "rsi", "wr", "cci"],
    "all": SF_IND_META.map(function(x) { return x.id; }),
    "none": []
  };
  var sfState = {
    open: false, code: null, period: "D", range: "6m",
    indOpen: false, enabled: SF_PRESETS["default"].slice(),
    winStart: 0, winCount: 0, hoverIdx: -1, savedScrollY: 0,
    lastData: null, lastList: []
  };

  function sfEsc(s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }
  function sfNum(v) { var n = Number(v); return isFinite(n) ? n : null; }
  function sfFmt(v, d) { var n = sfNum(v); return n === null ? "–" : n.toFixed(d == null ? 2 : d); }
  function sfFmtLots(v) { var n = sfNum(v); if (n === null) return "–"; return (n > 0 ? "+" : "") + Math.round(n).toLocaleString(); }
  function sfRound(v) { return Math.round(v * 100) / 100; }

  // ---- Pure JS Math Engine (parity with tech_indicators_16.py) ----
  function sfSma(vals, p) {
    var n = vals.length, out = new Array(n).fill(null);
    if (n < p) return out;
    var s = 0; for (var i = 0; i < p; i++) s += vals[i];
    out[p - 1] = sfRound(s / p);
    for (var j = p; j < n; j++) { s += vals[j] - vals[j - p]; out[j] = sfRound(s / p); }
    return out;
  }
  function sfEma(vals, p) {
    var n = vals.length, out = new Array(n).fill(null);
    if (!n) return out;
    var k = 2 / (p + 1), cur = vals[0]; out[0] = cur;
    for (var i = 1; i < n; i++) { cur = vals[i] * k + cur * (1 - k); out[i] = cur; }
    return out;
  }
  function sfRma(vals, p) {
    var n = vals.length, out = new Array(n).fill(null);
    if (n < p) return out;
    var s = 0; for (var i = 0; i < p; i++) s += vals[i];
    var cur = s / p; out[p - 1] = cur;
    for (var j = p; j < n; j++) { cur = (cur * (p - 1) + vals[j]) / p; out[j] = cur; }
    return out;
  }
  function sfTrueRange(bars) {
    var tr = [];
    for (var i = 0; i < bars.length; i++) {
      var h = bars[i][1], l = bars[i][2];
      tr.push(i === 0 ? Math.max(0, h - l) : Math.max(0, h - l, Math.abs(h - bars[i - 1][3]), Math.abs(l - bars[i - 1][3])));
    }
    return tr;
  }
  function sfIsoWeekKey(ds) {
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(ds);
    if (!m) return ds.slice(0, 7);
    var d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
    var day = d.getUTCDay() || 7;
    d.setUTCDate(d.getUTCDate() + 4 - day);
    var ys = new Date(Date.UTC(d.getUTCFullYear(), 0, 1));
    var wk = Math.ceil((((d - ys) / 86400000) + 1) / 7);
    return d.getUTCFullYear() + "-W" + (wk < 10 ? "0" : "") + wk;
  }
  function sfResample(ohlc, dates, vols, period) {
    var n = Math.min(ohlc.length, dates.length);
    if (!n) return { ohlc: [], dates: [], vols: [], period: period, partial: false };
    if (period === "D") {
      return { ohlc: ohlc.slice(0, n), dates: dates.slice(0, n), vols: vols.slice(0, n).map(function(x) { return Math.max(0, +x || 0); }), period: "D", partial: false };
    }
    var oo = [], od = [], ov = [], ck = null, cb = null, cv = 0, cd = "";
    for (var i = 0; i < n; i++) {
      var ds = String(dates[i]).slice(0, 10), k = period === "W" ? sfIsoWeekKey(ds) : ds.slice(0, 7);
      var b = ohlc[i], v = Math.max(0, +vols[i] || 0);
      if (k !== ck) {
        if (cb) { oo.push(cb.map(sfRound)); od.push(cd); ov.push(Math.round(cv * 10) / 10); }
        ck = k; cb = [+b[0], +b[1], +b[2], +b[3]]; cv = v; cd = ds;
      } else {
        cb[1] = Math.max(cb[1], +b[1]); cb[2] = Math.min(cb[2], +b[2]); cb[3] = +b[3]; cv += v; cd = ds;
      }
    }
    if (cb) { oo.push(cb.map(sfRound)); od.push(cd); ov.push(Math.round(cv * 10) / 10); }
    var partial = false, ld = od[od.length - 1], pm = /^(\d{4})-(\d{2})-(\d{2})/.exec(ld);
    if (pm) {
      var dt = new Date(Date.UTC(+pm[1], +pm[2] - 1, +pm[3]));
      if (period === "W") { var wd = dt.getUTCDay(); partial = wd >= 1 && wd <= 4; }
      else { var nx = new Date(dt.getTime() + 86400000); partial = nx.getUTCMonth() === dt.getUTCMonth(); }
    }
    return { ohlc: oo, dates: od, vols: ov, period: period, partial: partial };
  }
  function sfComputeAll(ohlc, dates, vols, period) {
    var rs = sfResample(ohlc, dates, vols, period);
    var b = rs.ohlc, n = b.length, c = b.map(function(x) { return x[3]; });
    var ma = { 5: sfSma(c, 5), 20: sfSma(c, 20), 60: sfSma(c, 60), 120: sfSma(c, 120), 240: sfSma(c, 240) };
    var s3 = sfSma(c, 3), s6 = sfSma(c, 6), s12 = sfSma(c, 12), s24 = sfSma(c, 24);
    var bbi = c.map(function(_, i) { return (s3[i] != null && s6[i] != null && s12[i] != null && s24[i] != null) ? sfRound((s3[i] + s6[i] + s12[i] + s24[i]) / 4) : null; });
    var bm = ma[20], bu = new Array(n).fill(null), bl = new Array(n).fill(null);
    for (var i = 19; i < n; i++) {
      var m = bm[i], vr = 0; for (var j = i - 19; j <= i; j++) vr += Math.pow(c[j] - m, 2);
      var sd = Math.sqrt(vr / 20); bu[i] = sfRound(m + 2 * sd); bl[i] = sfRound(m - 2 * sd);
    }
    var du = new Array(n).fill(null), dl = new Array(n).fill(null);
    for (var i2 = 20; i2 < n; i2++) {
      var hi = -Infinity, lo = Infinity;
      for (var j2 = i2 - 20; j2 < i2; j2++) { if (b[j2][1] > hi) hi = b[j2][1]; if (b[j2][2] < lo) lo = b[j2][2]; }
      du[i2] = sfRound(hi); dl[i2] = sfRound(lo);
    }
    var tr = sfTrueRange(b), atr10 = sfRma(tr, 10), atr14 = sfRma(tr, 14).map(function(v) { return v == null ? null : sfRound(v); });
    var stv = new Array(n).fill(null), std = new Array(n).fill(0), fu = new Array(n).fill(0), fl = new Array(n).fill(0);
    for (var i3 = 9; i3 < n; i3++) {
      if (atr10[i3] == null) continue;
      var hl2 = (b[i3][1] + b[i3][2]) / 2, bU = hl2 + 3 * atr10[i3], bL = hl2 - 3 * atr10[i3];
      if (i3 === 9 || atr10[i3 - 1] == null) { fu[i3] = bU; fl[i3] = bL; std[i3] = c[i3] >= hl2 ? 1 : -1; }
      else {
        var pc = c[i3 - 1];
        fu[i3] = (bU < fu[i3 - 1] || pc > fu[i3 - 1]) ? bU : fu[i3 - 1];
        fl[i3] = (bL > fl[i3 - 1] || pc < fl[i3 - 1]) ? bL : fl[i3 - 1];
        std[i3] = (std[i3 - 1] === -1 && c[i3] > fu[i3]) ? 1 : ((std[i3 - 1] === 1 && c[i3] < fl[i3]) ? -1 : std[i3 - 1]);
      }
      stv[i3] = sfRound(std[i3] === 1 ? fl[i3] : fu[i3]);
    }
    var cdp = { ah: new Array(n).fill(null), nh: new Array(n).fill(null), cdp: new Array(n).fill(null), nl: new Array(n).fill(null), al: new Array(n).fill(null) };
    for (var i4 = 1; i4 < n; i4++) {
      var ph = b[i4 - 1][1], pl = b[i4 - 1][2], pcl = b[i4 - 1][3], pt = (ph + pl + 2 * pcl) / 4, rg = ph - pl;
      cdp.cdp[i4] = sfRound(pt); cdp.ah[i4] = sfRound(pt + rg); cdp.nh[i4] = sfRound(2 * pt - pl); cdp.nl[i4] = sfRound(2 * pt - ph); cdp.al[i4] = sfRound(pt - rg);
    }
    var obv = n ? [0] : [];
    for (var i5 = 1; i5 < n; i5++) obv.push(Math.round((obv[i5 - 1] + (c[i5] > c[i5 - 1] ? rs.vols[i5] : (c[i5] < c[i5 - 1] ? -rs.vols[i5] : 0))) * 10) / 10);
    var kk = new Array(n).fill(null), dd = new Array(n).fill(null), jj = new Array(n).fill(null), kv = 50, dv = 50;
    for (var i6 = 8; i6 < n; i6++) {
      var kh = -Infinity, kl = Infinity;
      for (var j6 = i6 - 8; j6 <= i6; j6++) { if (b[j6][1] > kh) kh = b[j6][1]; if (b[j6][2] < kl) kl = b[j6][2]; }
      var rsv = (kh - kl > 1e-9) ? (c[i6] - kl) / (kh - kl) * 100 : 50;
      kv = 0.8 * kv + 0.2 * rsv; dv = 0.8 * dv + 0.2 * kv;
      kk[i6] = sfRound(kv); dd[i6] = sfRound(dv); jj[i6] = sfRound(3 * dv - 2 * kv);
    }
    function sfRsi(p) {
      var out = new Array(n).fill(null); if (n <= p) return out;
      var ag = 0, al = 0;
      for (var q = 1; q <= p; q++) { var df = c[q] - c[q - 1]; if (df > 0) ag += df; else al -= df; }
      ag /= p; al /= p; out[p] = sfRound(al <= 1e-9 ? 100 : 100 - 100 / (1 + ag / al));
      for (var q2 = p + 1; q2 < n; q2++) {
        var df2 = c[q2] - c[q2 - 1]; ag = (ag * (p - 1) + (df2 > 0 ? df2 : 0)) / p; al = (al * (p - 1) + (df2 < 0 ? -df2 : 0)) / p;
        out[q2] = sfRound(al <= 1e-9 ? 100 : 100 - 100 / (1 + ag / al));
      }
      return out;
    }
    var wr = new Array(n).fill(null);
    for (var i7 = 8; i7 < n; i7++) {
      var wh = -Infinity, wl = Infinity;
      for (var j7 = i7 - 8; j7 <= i7; j7++) { if (b[j7][1] > wh) wh = b[j7][1]; if (b[j7][2] < wl) wl = b[j7][2]; }
      wr[i7] = wh - wl <= 1e-9 ? -50 : sfRound(-100 * (wh - c[i7]) / (wh - wl));
    }
    var tps = b.map(function(x) { return (x[1] + x[2] + x[3]) / 3; }), cci = new Array(n).fill(null);
    for (var i8 = 19; i8 < n; i8++) {
      var ts = 0; for (var j8 = i8 - 19; j8 <= i8; j8++) ts += tps[j8];
      var tm = ts / 20, md = 0; for (var j9 = i8 - 19; j9 <= i8; j9++) md += Math.abs(tps[j9] - tm);
      md /= 20; cci[i8] = md <= 1e-9 ? 0 : sfRound((tps[i8] - tm) / (0.015 * md));
    }
    var s10 = sfSma(c, 10), b10 = c.map(function(v, i) { return s10[i] ? sfRound((v - s10[i]) / s10[i] * 100) : null; });
    var b20 = c.map(function(v, i) { return ma[20][i] ? sfRound((v - ma[20][i]) / ma[20][i] * 100) : null; });
    var ef = sfEma(c, 12), es = sfEma(c, 26), difR = c.map(function(_, i) { return ef[i] - es[i]; }), deaR = sfEma(difR, 9);
    var macd = { dif: difR.map(sfRound), dea: deaR.map(sfRound), osc: difR.map(function(v, i) { return sfRound(v - deaR[i]); }) };
    var pdi = new Array(n).fill(null), mdi = new Array(n).fill(null), adx = new Array(n).fill(null), adxr = new Array(n).fill(null);
    if (n > 15) {
      var trL = new Array(n).fill(0), pL = new Array(n).fill(0), mL = new Array(n).fill(0);
      for (var d1 = 1; d1 < n; d1++) {
        var h1 = b[d1][1], l1 = b[d1][2], pc1 = b[d1 - 1][3], um = h1 - b[d1 - 1][1], dm = b[d1 - 1][2] - l1;
        trL[d1] = Math.max(0, h1 - l1, Math.abs(h1 - pc1), Math.abs(l1 - pc1));
        pL[d1] = (um > dm && um > 0) ? um : 0; mL[d1] = (dm > um && dm > 0) ? dm : 0;
      }
      var st = 0, sp = 0, sm = 0, dxs = [];
      for (var d2 = 1; d2 <= 14; d2++) { st += trL[d2]; sp += pL[d2]; sm += mL[d2]; }
      for (var d3 = 14; d3 < n; d3++) {
        if (d3 > 14) { st = st - st / 14 + trL[d3]; sp = sp - sp / 14 + pL[d3]; sm = sm - sm / 14 + mL[d3]; }
        var pi = st > 1e-9 ? 100 * sp / st : 0, mi = st > 1e-9 ? 100 * sm / st : 0;
        pdi[d3] = sfRound(pi); mdi[d3] = sfRound(mi);
        var dx = (pi + mi) > 1e-9 ? 100 * Math.abs(pi - mi) / (pi + mi) : 0; dxs.push(dx);
        if (dxs.length === 14) { var sx = 0; for (var qx = 0; qx < 14; qx++) sx += dxs[qx]; adx[d3] = sfRound(sx / 14); }
        else if (dxs.length > 14) adx[d3] = sfRound(((adx[d3 - 1] != null ? adx[d3 - 1] : dx) * 13 + dx) / 14);
        if (adx[d3] != null && d3 - 14 >= 0 && adx[d3 - 14] != null) adxr[d3] = sfRound((adx[d3] + adx[d3 - 14]) / 2);
      }
    }
    return { meta: { period: rs.period, count: n, partial: rs.partial }, dates: rs.dates, ohlc: b, vols: rs.vols, vol_ma5: sfSma(rs.vols, 5),
      ma: ma, bbi: bbi, boll: { mid: bm, upper: bu, lower: bl }, donchian: { upper: du, lower: dl }, supertrend: { value: stv, dir: std },
      cdp: cdp, obv: obv, kdj: { k: kk, d: dd, j: jj }, rsi: { rsi5: sfRsi(5), rsi10: sfRsi(10) }, wr: wr, cci: cci,
      bias: { bias10: b10, bias20: b20 }, macd: macd, dmi: { pdi: pdi, mdi: mdi, adx: adx, adxr: adxr }, atr: atr14 };
  }
  function sfLast(arr) { return arr && arr.length ? arr[arr.length - 1] : null; }
  function sfLadder(ind, stock) {
    var b = ind.ohlc; if (!b.length) return [];
    var cl = b[b.length - 1][3]; if (!cl) return [];
    var raw = [
      ["MA5", sfLast(ind.ma[5]), "ma"], ["MA20", sfLast(ind.ma[20]), "ma"], ["MA60", sfLast(ind.ma[60]), "ma"],
      ["MA120", sfLast(ind.ma[120]), "ma"], ["MA240", sfLast(ind.ma[240]), "ma"], ["BBI", sfLast(ind.bbi), "ma"],
      ["布林上軌", sfLast(ind.boll.upper), "ch"], ["布林下軌", sfLast(ind.boll.lower), "ch"],
      ["唐奇安上軌", sfLast(ind.donchian.upper), "ch"], ["唐奇安下軌", sfLast(ind.donchian.lower), "ch"],
      ["超級趨勢", sfLast(ind.supertrend.value), "tr"],
      ["CDP AH", sfLast(ind.cdp.ah), "cdp"], ["CDP NH", sfLast(ind.cdp.nh), "cdp"],
      ["CDP NL", sfLast(ind.cdp.nl), "cdp"], ["CDP AL", sfLast(ind.cdp.al), "cdp"],
      ["現價", cl, "spot"]
    ];
    if (stock && sfNum(stock.target_price)) raw.push(["系統目標價", +stock.target_price, "sys"]);
    if (stock && sfNum(stock.stop_loss)) raw.push(["系統停損價", +stock.stop_loss, "sys"]);
    return raw.filter(function(r) { return r[1] != null && r[1] > 0; }).map(function(r) {
      return { label: r[0], price: +r[1], dist: sfRound((r[1] - cl) / cl * 100), grp: r[2] };
    }).sort(function(a, b2) { return b2.price !== a.price ? b2.price - a.price : (a.grp === "spot" ? -1 : 1); });
  }
  function sfForecast(ind, stock) {
    var b = ind.ohlc; if (b.length < 2) return { verdict: "資料不足，無法產生技術判讀。", tone: "neutral", scenarios: [], ev: { sup: [], lim: [], bull: [], inv: [] } };
    var cl = b[b.length - 1][3], ma5 = sfLast(ind.ma[5]), ma20 = sfLast(ind.ma[20]), ma60 = sfLast(ind.ma[60]), bbi = sfLast(ind.bbi);
    var bu = sfLast(ind.boll.upper), bl = sfLast(ind.boll.lower), dl = sfLast(ind.donchian.lower), stv = sfLast(ind.supertrend.value), std = sfLast(ind.supertrend.dir);
    var rsi5 = sfLast(ind.rsi.rsi5), osc = sfLast(ind.macd.osc), kv = sfLast(ind.kdj.k), dv = sfLast(ind.kdj.d), pdi = sfLast(ind.dmi.pdi), mdi = sfLast(ind.dmi.mdi);
    var bp = 0, np = 0, sup = [], lim = [], cb = [], iv = [];
    if (ma5 != null && ma20 != null) {
      if (cl >= ma20 && ma5 >= ma20) { bp += 2; sup.push("站穩月線 MA20（" + ma20.toFixed(2) + "）且 MA5 在上"); }
      else if (cl < ma20 && ma5 < ma20) { np += 2; lim.push("低於月線 MA20（" + ma20.toFixed(2) + "）且 MA5 下彎"); }
    }
    if (ma60 != null) { if (cl >= ma60) { bp++; sup.push("守在季線 MA60（" + ma60.toFixed(2) + "）上方"); } else { np++; lim.push("位於季線 MA60（" + ma60.toFixed(2) + "）下方"); } }
    if (std === 1) { bp++; sup.push("超級趨勢維持多方" + (stv ? "（防守 " + stv.toFixed(2) + "）" : "")); }
    else if (std === -1) { np++; lim.push("超級趨勢為空方" + (stv ? "（壓力 " + stv.toFixed(2) + "）" : "")); }
    if (bbi != null) { if (cl >= bbi) sup.push("收盤高於 BBI（" + bbi.toFixed(2) + "）"); else lim.push("收盤低於 BBI（" + bbi.toFixed(2) + "）"); }
    if (osc != null) { if (osc > 0) { bp++; sup.push("MACD 柱狀體正值（" + (osc > 0 ? "+" : "") + osc.toFixed(2) + "）"); } else if (osc < 0) { np++; lim.push("MACD 柱狀體負值（" + osc.toFixed(2) + "）"); } }
    if (pdi != null && mdi != null) { if (pdi > mdi) sup.push("+DI（" + pdi.toFixed(1) + "）> −DI（" + mdi.toFixed(1) + "）"); else lim.push("−DI（" + mdi.toFixed(1) + "）> +DI（" + pdi.toFixed(1) + "）"); }
    var hot = (rsi5 != null && rsi5 >= 78) || (bu != null && cl > bu), cold = (rsi5 != null && rsi5 <= 22) || (bl != null && cl < bl);
    if (hot) lim.push("短線過熱" + (rsi5 != null ? "（RSI5=" + rsi5.toFixed(1) + "）" : "（觸及布林上軌）"));
    if (cold) sup.push("短線超賣" + (rsi5 != null ? "（RSI5=" + rsi5.toFixed(1) + "）" : "（觸及布林下軌）"));
    var lad = sfLadder(ind, stock).filter(function(x) { return x.grp !== "spot" && x.grp !== "sys"; });
    var res = lad.filter(function(x) { return x.price > cl; }).sort(function(a, b2) { return a.price - b2.price; });
    var sps = lad.filter(function(x) { return x.price < cl; }).sort(function(a, b2) { return b2.price - a.price; });
    var r1 = res[0] ? res[0].label + " " + res[0].price.toFixed(2) : "前高", r2 = res[1] ? res[1].label + " " + res[1].price.toFixed(2) : r1;
    var s1 = sps[0] ? sps[0].label + " " + sps[0].price.toFixed(2) : "前低", s2 = sps[1] ? sps[1].label + " " + sps[1].price.toFixed(2) : s1;
    if (res[0]) cb.push("放量站上 " + r1);
    if (ma20 != null && cl < ma20) cb.push("連續收盤站回月線 MA20（" + ma20.toFixed(2) + "）");
    if (kv != null && dv != null && kv < dv) cb.push("KDJ 由下往上黃金交叉");
    if (sps[0]) iv.push("帶量跌破 " + s1 + " 且收不回");
    if (ma60 != null && cl >= ma60) iv.push("有效跌破季線 MA60（" + ma60.toFixed(2) + "）");
    else if (dl != null) iv.push("再破唐奇安下軌（" + dl.toFixed(2) + "）");
    var diff = bp - np, tone = "neutral", verdict = "多空拉鋸，方向尚未明朗。", sc = [];
    if (diff >= 2 && hot) {
      tone = "bull"; verdict = "短中期趨勢偏多，均線結構完整，短線過熱，先回測再上攻的機率較高。";
      sc = [{ prob: "較高", title: "回測整理後再上攻", body: "先回測 " + s1 + "～" + s2 + "，守穩後再挑戰 " + r1 + "／" + r2 + "。" },
            { prob: "中等", title: "不回測、直接續攻", body: "強勢突破 " + r1 + "，上方留意 " + r2 + "。" },
            { prob: "較低", title: "高檔反轉破撐", body: "失守 " + s2 + " 且收不回，結構轉弱。" }];
    } else if (diff >= 2) {
      tone = "bull"; verdict = "趨勢偏多，均線與動能配合，拉回守穩支撐具續攻條件。";
      sc = [{ prob: "較高", title: "震盪墊高挑戰壓力", body: "守住 " + s1 + " 續推升，先測試 " + r1 + "，突破看 " + r2 + "。" },
            { prob: "中等", title: "區間量縮換手", body: "於 " + s1 + "～" + r1 + " 整理待量能表態。" },
            { prob: "較低", title: "跌破關鍵支撐轉空", body: "帶量跌破 " + s2 + " 則多頭失效。" }];
    } else if (diff <= -2) {
      tone = "bear"; verdict = cold ? "趨勢偏空但短線超賣，留意跌深反彈後的壓力測試。" : "趨勢偏空，尚未止跌確認。";
      sc = [{ prob: "較高", title: "弱勢探底或反彈遇壓", body: "受制 " + r1 + "／" + r2 + "，若失守 " + s1 + " 恐測 " + s2 + "。" },
            { prob: "中等", title: "築底橫盤止穩", body: "於 " + s1 + "～" + r1 + " 測底，等 MACD 收斂與 KDJ 金叉。" },
            { prob: "較低", title: "V 型強勢反轉", body: "需放量突破 " + r1 + " 並收復 " + r2 + "。" }];
    } else {
      sc = [{ prob: "較高", title: "區間震盪等待表態", body: "於 " + s1 + "～" + r1 + " 來回消化籌碼。" },
            { prob: "中等", title: "向上突破轉多", body: "放量站上 " + r1 + "，下一步測試 " + r2 + "。" },
            { prob: "較低", title: "向下破底轉空", body: "跌破 " + s1 + " 且收不回，下探 " + s2 + "。" }];
    }
    return { verdict: verdict, tone: tone, scenarios: sc, ev: { sup: sup.length ? sup : ["暫無明顯多方共識"], lim: lim.length ? lim : ["暫無明顯空方壓制"], bull: cb.length ? cb : ["續守 " + s1], inv: iv.length ? iv : ["跌破近期低點"] } };
  }


"""
