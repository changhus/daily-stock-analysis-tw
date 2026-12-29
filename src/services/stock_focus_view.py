from __future__ import annotations

from .stock_focus_assets import (
    STOCK_FOCUS_CSS,
    STOCK_FOCUS_MATH_JS,
    render_stock_focus_shell,
)

STOCK_FOCUS_UI_JS = r"""
  // ---- SVG Chart Builders (pure inline SVG, synced crosshair) ----
  function sfLinePath(arr, i0, i1, xFn, yFn) {
    var d = "", pen = false;
    for (var i = i0; i < i1; i++) {
      var v = arr && arr[i];
      if (v == null || !isFinite(v)) { pen = false; continue; }
      d += (pen ? "L" : "M") + xFn(i).toFixed(1) + "," + yFn(v).toFixed(1); pen = true;
    }
    return d;
  }
  function sfBuildMainSvg(ind, i0, i1, en, nearRes, nearSup, hov) {
    var W = 820, H = 310, pl = 10, pr = 64, pt = 14, pb = 22, cnt = Math.max(1, i1 - i0);
    var pw = W - pl - pr, ph = H - pt - pb, bars = ind.ohlc;
    var lo = Infinity, hi = -Infinity;
    function acc(v) { if (v != null && isFinite(v) && v > 0) { if (v < lo) lo = v; if (v > hi) hi = v; } }
    for (var i = i0; i < i1; i++) {
      acc(bars[i][1]); acc(bars[i][2]);
      if (en.ma) [5, 20, 60, 120, 240].forEach(function(p) { acc(ind.ma[p][i]); });
      if (en.bbi) acc(ind.bbi[i]);
      if (en.boll) { acc(ind.boll.upper[i]); acc(ind.boll.lower[i]); }
      if (en.donchian) { acc(ind.donchian.upper[i]); acc(ind.donchian.lower[i]); }
      if (en.supertrend) acc(ind.supertrend.value[i]);
      if (en.cdp) { acc(ind.cdp.nh[i]); acc(ind.cdp.nl[i]); }
    }
    if (!isFinite(lo) || !isFinite(hi)) { lo = 0; hi = 1; }
    var pad = Math.max((hi - lo) * 0.08, hi * 0.01); lo = Math.max(0, lo - pad); hi += pad;
    var step = pw / cnt, cw = Math.max(1.5, Math.min(11, step * 0.68));
    var xFn = function(idx) { return pl + (idx - i0 + 0.5) * step; };
    var yFn = function(v) { return pt + (hi - v) / (hi - lo || 1) * ph; };
    var g = [];
    for (var t = 0; t <= 4; t++) {
      var pv = lo + (hi - lo) * (t / 4), yy = yFn(pv);
      g.push('<line x1="' + pl + '" x2="' + (W - pr) + '" y1="' + yy.toFixed(1) + '" y2="' + yy.toFixed(1) + '" stroke="rgba(148,163,184,0.22)"/>');
      g.push('<text x="' + (W - pr + 5) + '" y="' + (yy + 4).toFixed(1) + '" font-size="11" fill="#64748b">' + pv.toFixed(pv >= 1000 ? 0 : 1) + '</text>');
    }
    if (nearRes && nearRes.price >= lo && nearRes.price <= hi) {
      var yr = yFn(nearRes.price);
      g.push('<line x1="' + pl + '" x2="' + (W - pr) + '" y1="' + yr.toFixed(1) + '" y2="' + yr.toFixed(1) + '" stroke="#ef4444" stroke-dasharray="4 3" opacity="0.7"/>');
      g.push('<text x="' + (pl + 4) + '" y="' + (yr - 3).toFixed(1) + '" font-size="11" fill="#dc2626">壓力 ' + sfEsc(nearRes.label) + ' ' + nearRes.price.toFixed(0) + '</text>');
    }
    if (nearSup && nearSup.price >= lo && nearSup.price <= hi) {
      var ys = yFn(nearSup.price);
      g.push('<line x1="' + pl + '" x2="' + (W - pr) + '" y1="' + ys.toFixed(1) + '" y2="' + ys.toFixed(1) + '" stroke="#10b981" stroke-dasharray="4 3" opacity="0.7"/>');
      g.push('<text x="' + (pl + 4) + '" y="' + (ys + 12).toFixed(1) + '" font-size="11" fill="#059669">支撐 ' + sfEsc(nearSup.label) + ' ' + nearSup.price.toFixed(0) + '</text>');
    }
    for (var k = i0; k < i1; k++) {
      var br = bars[k], cx = xFn(k), bull = br[3] >= br[0], col = bull ? "#ef4444" : "#10b981";
      var yo = yFn(br[0]), yc = yFn(br[3]), yt = yFn(br[1]), yb = yFn(br[2]);
      g.push('<line x1="' + cx.toFixed(1) + '" x2="' + cx.toFixed(1) + '" y1="' + yt.toFixed(1) + '" y2="' + yb.toFixed(1) + '" stroke="' + col + '" stroke-width="1"/>');
      g.push('<rect x="' + (cx - cw / 2).toFixed(1) + '" y="' + Math.min(yo, yc).toFixed(1) + '" width="' + cw.toFixed(1) + '" height="' + Math.max(1.2, Math.abs(yc - yo)).toFixed(1) + '" fill="' + col + '"/>');
    }
    if (en.ma) { [["5","#eab308"],["20","#3b82f6"],["60","#a855f7"],["120","#f97316"],["240","#06b6d4"]].forEach(function(mc) { var dp = sfLinePath(ind.ma[mc[0]], i0, i1, xFn, yFn); if (dp) g.push('<path d="' + dp + '" fill="none" stroke="' + mc[1] + '" stroke-width="1.4"/>'); }); }
    if (en.bbi) { var db = sfLinePath(ind.bbi, i0, i1, xFn, yFn); if (db) g.push('<path d="' + db + '" fill="none" stroke="#ec4899" stroke-width="1.5" stroke-dasharray="3 2"/>'); }
    if (en.boll) { [ind.boll.upper, ind.boll.lower].forEach(function(arr) { var dp = sfLinePath(arr, i0, i1, xFn, yFn); if (dp) g.push('<path d="' + dp + '" fill="none" stroke="#6366f1" stroke-width="1.2" opacity="0.8"/>'); }); }
    if (en.donchian) { [ind.donchian.upper, ind.donchian.lower].forEach(function(arr) { var dp = sfLinePath(arr, i0, i1, xFn, yFn); if (dp) g.push('<path d="' + dp + '" fill="none" stroke="#0ea5e9" stroke-width="1.2" stroke-dasharray="5 3"/>'); }); }
    if (en.supertrend) {
      var upP = ind.supertrend.value.map(function(v, i) { return ind.supertrend.dir[i] === 1 ? v : null; });
      var dnP = ind.supertrend.value.map(function(v, i) { return ind.supertrend.dir[i] === -1 ? v : null; });
      var pu = sfLinePath(upP, i0, i1, xFn, yFn), pd = sfLinePath(dnP, i0, i1, xFn, yFn);
      if (pu) g.push('<path d="' + pu + '" fill="none" stroke="#dc2626" stroke-width="1.8"/>');
      if (pd) g.push('<path d="' + pd + '" fill="none" stroke="#059669" stroke-width="1.8"/>');
    }
    if (en.cdp) { [["nh","#f97316"],["nl","#14b8a6"]].forEach(function(cc) { var dp = sfLinePath(ind.cdp[cc[0]], i0, i1, xFn, yFn); if (dp) g.push('<path d="' + dp + '" fill="none" stroke="' + cc[1] + '" stroke-width="1" opacity="0.65" stroke-dasharray="2 2"/>'); }); }
    if (hov >= i0 && hov < i1) { var xh = xFn(hov); g.push('<line x1="' + xh.toFixed(1) + '" x2="' + xh.toFixed(1) + '" y1="' + pt + '" y2="' + (H - pb) + '" stroke="#2563eb" stroke-dasharray="3 3" opacity="0.7"/>'); }
    var dIdx = [i0, Math.floor((i0 + i1 - 1) / 2), i1 - 1];
    dIdx.forEach(function(di, q) { if (ind.dates[di]) g.push('<text x="' + xFn(di).toFixed(1) + '" y="' + (H - 5) + '" text-anchor="' + (q === 0 ? "start" : (q === 2 ? "end" : "middle")) + '" font-size="10.5" fill="#64748b">' + sfEsc(ind.dates[di]) + '</text>'); });
    return '<svg viewBox="0 0 ' + W + ' ' + H + '" data-sf-svg="main">' + g.join("") + '</svg>';
  }
  function sfBuildSubSvg(id, ind, i0, i1, hov) {
    var W = 820, H = 98, pl = 10, pr = 64, pt = 10, pb = 10, cnt = Math.max(1, i1 - i0), pw = W - pl - pr, ph = H - pt - pb, step = pw / cnt;
    var xFn = function(idx) { return pl + (idx - i0 + 0.5) * step; }, lines = [], hist = null, zero = false;
    if (id === "vol") {
      var mx = 1; for (var i = i0; i < i1; i++) mx = Math.max(mx, ind.vols[i] || 0);
      var cw = Math.max(1.4, Math.min(10, step * 0.68)), yv = function(v) { return pt + (1 - v / mx) * ph; }, parts = [];
      for (var k = i0; k < i1; k++) { var col = ind.ohlc[k][3] >= ind.ohlc[k][0] ? "#ef4444" : "#10b981"; var top = yv(ind.vols[k] || 0); parts.push('<rect x="' + (xFn(k) - cw / 2).toFixed(1) + '" y="' + top.toFixed(1) + '" width="' + cw.toFixed(1) + '" height="' + Math.max(1, pt + ph - top).toFixed(1) + '" fill="' + col + '" opacity="0.78"/>'); }
      var dp = sfLinePath(ind.vol_ma5, i0, i1, xFn, yv); if (dp) parts.push('<path d="' + dp + '" fill="none" stroke="#3b82f6" stroke-width="1.3"/>');
      if (hov >= i0 && hov < i1) parts.push('<line x1="' + xFn(hov).toFixed(1) + '" x2="' + xFn(hov).toFixed(1) + '" y1="' + pt + '" y2="' + (H - pb) + '" stroke="#2563eb" stroke-dasharray="3 3" opacity="0.65"/>');
      parts.push('<text x="' + (W - pr + 5) + '" y="' + (pt + 9) + '" font-size="10.5" fill="#64748b">' + Math.round(mx).toLocaleString() + '</text>');
      return '<svg viewBox="0 0 ' + W + ' ' + H + '">' + parts.join("") + '</svg>';
    }
    if (id === "obv") lines = [[ind.obv, "#3b82f6"]];
    else if (id === "kdj") lines = [[ind.kdj.k, "#eab308"], [ind.kdj.d, "#3b82f6"], [ind.kdj.j, "#a855f7"]];
    else if (id === "rsi") lines = [[ind.rsi.rsi5, "#ef4444"], [ind.rsi.rsi10, "#3b82f6"]];
    else if (id === "wr") lines = [[ind.wr, "#ec4899"]];
    else if (id === "cci") { lines = [[ind.cci, "#0ea5e9"]]; zero = true; }
    else if (id === "bias") { lines = [[ind.bias.bias10, "#f97316"], [ind.bias.bias20, "#3b82f6"]]; zero = true; }
    else if (id === "macd") { lines = [[ind.macd.dif, "#eab308"], [ind.macd.dea, "#3b82f6"]]; hist = ind.macd.osc; zero = true; }
    else if (id === "dmi") lines = [[ind.dmi.pdi, "#ef4444"], [ind.dmi.mdi, "#10b981"], [ind.dmi.adx, "#3b82f6"], [ind.dmi.adxr, "#a855f7"]];
    else if (id === "atr") lines = [[ind.atr, "#f97316"]];
    var lo = Infinity, hi = -Infinity;
    lines.forEach(function(ln) { for (var q = i0; q < i1; q++) { var v = ln[0][q]; if (v != null && isFinite(v)) { if (v < lo) lo = v; if (v > hi) hi = v; } } });
    if (hist) for (var qh = i0; qh < i1; qh++) { var vh = hist[qh]; if (vh != null && isFinite(vh)) { if (vh < lo) lo = vh; if (vh > hi) hi = vh; } }
    if (zero) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
    if (!isFinite(lo) || !isFinite(hi)) { lo = 0; hi = 1; }
    if (Math.abs(hi - lo) < 1e-6) { lo -= 1; hi += 1; }
    var yf = function(v) { return pt + (hi - v) / (hi - lo) * ph; }, out = [];
    if (zero) out.push('<line x1="' + pl + '" x2="' + (W - pr) + '" y1="' + yf(0).toFixed(1) + '" y2="' + yf(0).toFixed(1) + '" stroke="rgba(148,163,184,0.45)"/>');
    if (hist) {
      var cw2 = Math.max(1.2, Math.min(8, step * 0.56)), y0 = yf(0);
      for (var kh = i0; kh < i1; kh++) { var vhv = hist[kh] || 0, yyh = yf(vhv); out.push('<rect x="' + (xFn(kh) - cw2 / 2).toFixed(1) + '" y="' + Math.min(y0, yyh).toFixed(1) + '" width="' + cw2.toFixed(1) + '" height="' + Math.max(0.8, Math.abs(yyh - y0)).toFixed(1) + '" fill="' + (vhv >= 0 ? "#ef4444" : "#10b981") + '" opacity="0.72"/>'); }
    }
    lines.forEach(function(ln) { var dp = sfLinePath(ln[0], i0, i1, xFn, yf); if (dp) out.push('<path d="' + dp + '" fill="none" stroke="' + ln[1] + '" stroke-width="1.35"/>'); });
    if (hov >= i0 && hov < i1) out.push('<line x1="' + xFn(hov).toFixed(1) + '" x2="' + xFn(hov).toFixed(1) + '" y1="' + pt + '" y2="' + (H - pb) + '" stroke="#2563eb" stroke-dasharray="3 3" opacity="0.65"/>');
    out.push('<text x="' + (W - pr + 5) + '" y="' + (pt + 9) + '" font-size="10.5" fill="#64748b">' + hi.toFixed(1) + '</text>');
    out.push('<text x="' + (W - pr + 5) + '" y="' + (H - pb) + '" font-size="10.5" fill="#64748b">' + lo.toFixed(1) + '</text>');
    return '<svg viewBox="0 0 ' + W + ' ' + H + '">' + out.join("") + '</svg>';
  }
  function sfSubLegend(id, ind, idx) {
    if (idx < 0 || idx >= ind.ohlc.length) idx = ind.ohlc.length - 1;
    if (id === "vol") return "量 " + Math.round(ind.vols[idx] || 0).toLocaleString() + " 張 · MA5 " + sfFmt(ind.vol_ma5[idx], 0);
    if (id === "obv") return "OBV " + Math.round(ind.obv[idx] || 0).toLocaleString();
    if (id === "kdj") return "K " + sfFmt(ind.kdj.k[idx], 1) + " · D " + sfFmt(ind.kdj.d[idx], 1) + " · J " + sfFmt(ind.kdj.j[idx], 1);
    if (id === "rsi") return "RSI5 " + sfFmt(ind.rsi.rsi5[idx], 1) + " · RSI10 " + sfFmt(ind.rsi.rsi10[idx], 1);
    if (id === "wr") return "%R(9) " + sfFmt(ind.wr[idx], 1);
    if (id === "cci") return "CCI(20) " + sfFmt(ind.cci[idx], 1);
    if (id === "bias") return "BIAS10 " + sfFmt(ind.bias.bias10[idx], 2) + "% · BIAS20 " + sfFmt(ind.bias.bias20[idx], 2) + "%";
    if (id === "macd") return "DIF " + sfFmt(ind.macd.dif[idx], 2) + " · MACD " + sfFmt(ind.macd.dea[idx], 2) + " · OSC " + sfFmt(ind.macd.osc[idx], 2);
    if (id === "dmi") return "+DI " + sfFmt(ind.dmi.pdi[idx], 1) + " · −DI " + sfFmt(ind.dmi.mdi[idx], 1) + " · ADX " + sfFmt(ind.dmi.adx[idx], 1) + " · ADXR " + sfFmt(ind.dmi.adxr[idx], 1);
    if (id === "atr") return "ATR(14) " + sfFmt(ind.atr[idx], 2);
    return "";
  }

  function sfCalcWindow(total, dates) {
    var rk = String(sfState.range || "6m");
    var want = total;
    if (rk !== "all") {
      var dm = /^(\d+)d$/.exec(rk), mm = /^(\d+(?:\.\d+)?)m$/.exec(rk);
      if (dm) {
        var dn = parseInt(dm[1], 10);
        want = sfState.period === "D" ? dn : (sfState.period === "W" ? Math.max(2, Math.ceil(dn / 5)) : Math.max(2, Math.ceil(dn / 20)));
      } else if (mm || rk === "1y") {
        var mo = rk === "1y" ? 12 : parseFloat(mm[1]);
        if (Array.isArray(dates) && dates.length === total && total > 1 && /^\d{4}-\d{2}-\d{2}/.test(String(dates[total - 1]))) {
          var ep = String(dates[total - 1]).split("-"), cut = new Date(parseInt(ep[0], 10), parseInt(ep[1], 10) - 1, parseInt(ep[2], 10));
          var tm = cut.getMonth() - Math.floor(mo);
          cut.setDate(Math.min(cut.getDate(), new Date(cut.getFullYear(), tm + 1, 0).getDate()));
          cut.setMonth(tm); cut.setDate(cut.getDate() - Math.round((mo % 1) * 30));
          var cs = cut.getFullYear() + "-" + String(cut.getMonth() + 1).padStart(2, "0") + "-" + String(cut.getDate()).padStart(2, "0");
          var sIdx = total - 1; while (sIdx > 0 && String(dates[sIdx - 1]) > cs) sIdx--;
          want = total - sIdx;
        } else {
          want = sfState.period === "D" ? Math.round(mo * 21) : (sfState.period === "W" ? Math.round(mo * 4.33) : Math.ceil(mo));
        }
      }
    }
    if (!sfState.winCount) sfState.winCount = Math.min(total, want);
    sfState.winCount = Math.max(1, Math.min(total, sfState.winCount));
    sfState.winStart = Math.max(0, Math.min(Math.max(0, total - sfState.winCount), total - sfState.winCount - sfState.winStart));
    return [sfState.winStart, Math.min(total, sfState.winStart + sfState.winCount)];
  }
  function sfRangePanelHtml() {
    var dBtns = [], mBtns = [[1,"1月"],[1.5,"1.5月"],[2,"2月"],[2.5,"2.5月"],[3,"3月"],[4,"4月"],[5,"5月"],[6,"6月"],[7,"7月"],[8,"8月"],[9,"9月"],[10,"10月"],[11,"11月"],[12,"1年"]];
    for (var d = 1; d <= 30; d++) { var dk = d + "d"; dBtns.push('<button type="button" class="sf-rbtn' + (sfState.range === dk ? ' active' : '') + '" data-sf-range="' + dk + '">' + d + '日</button>'); }
    var mHtml = mBtns.map(function(x) { var mk = x[0] + "m"; return '<button type="button" class="sf-rbtn' + (sfState.range === mk ? ' active' : '') + '" data-sf-range="' + mk + '">' + x[1] + '</button>'; }).join("") +
      '<button type="button" class="sf-rbtn' + (sfState.range === "all" ? ' active' : '') + '" data-sf-range="all">全部</button>';
    return '<div class="sf-range-panel"><div class="sf-range-row"><span class="sf-range-lbl">交易日</span>' + dBtns.join("") + '</div><div class="sf-range-row"><span class="sf-range-lbl">月／年</span>' + mHtml + '</div></div>';
  }

  function sfRender() {
    var ov = document.getElementById("sf-overlay"), body = document.getElementById("sf-body");
    if (!ov || !body || !sfState.open) return;
    var ad = window.__STOCK_FOCUS_ADAPTER__;
    if (!ad) return;
    var stock = ad.getStock(sfState.code);
    if (!stock) { body.innerHTML = '<div class="sf-card">找不到標的資料：' + sfEsc(sfState.code) + '</div>'; return; }
    var list = ad.listStocks() || [];
    sfState.lastList = list;
    var sel = document.getElementById("sf-stock-select");
    if (sel) {
      sel.innerHTML = list.map(function(x) {
        return '<option value="' + sfEsc(x.code) + '"' + (String(x.code).toUpperCase() === String(stock.code).toUpperCase() ? " selected" : "") + '>' + sfEsc(x.name || x.code) + ' (' + sfEsc(x.code) + ')</option>';
      }).join("");
    }
    var curIdx = list.findIndex(function(x) { return String(x.code).toUpperCase() === String(stock.code).toUpperCase(); });
    var prevB = document.getElementById("sf-prev-btn"), nextB = document.getElementById("sf-next-btn");
    if (prevB) prevB.disabled = curIdx <= 0;
    if (nextB) nextB.disabled = curIdx < 0 || curIdx >= list.length - 1;
    var yh = document.getElementById("sf-yahoo-link"), mp = document.getElementById("sf-mops-link"), wlb = document.getElementById("sf-wl-btn");
    if (yh) { yh.href = stock.yahoo_url || "#"; yh.style.display = stock.yahoo_url ? "inline-flex" : "none"; }
    if (mp) { mp.href = stock.mops_url || "#"; mp.style.display = stock.mops_url ? "inline-flex" : "none"; }
    if (wlb && ad.onToggleWatchlist) { wlb.style.display = "inline-flex"; wlb.textContent = stock.in_watchlist ? "⭐ 已自選" : "☆ 加自選"; }

    var hasBars = Array.isArray(stock.ohlc) && stock.ohlc.length >= 2 && Array.isArray(stock.dates) && stock.dates.length >= 2;
    var ind = hasBars ? sfComputeAll(stock.ohlc, stock.dates, stock.vols || [], sfState.period) : null;
    sfState.lastData = ind;
    var fc = ind ? sfForecast(ind, stock) : { verdict: "目前無足夠日 K 歷史資料（可從右欄檢視籌碼與基本面）。", tone: "neutral", scenarios: [], ev: { sup: [], lim: [], bull: [], inv: [] } };
    var lad = ind ? sfLadder(ind, stock) : [];
    var en = {}; sfState.enabled.forEach(function(k) { en[k] = true; });
    var lastBar = ind ? ind.ohlc[ind.ohlc.length - 1] : null;
    var closeV = lastBar ? lastBar[3] : sfNum(stock.close), pctV = sfNum(stock.pct);
    var pCls = (pctV || 0) > 0 ? "sf-bull" : ((pctV || 0) < 0 ? "sf-bear" : "");
    var perLbl = sfState.period === "D" ? "日線" : (sfState.period === "W" ? "週線" : "月線");

    var extraTabsHtml = "";
    if (Array.isArray(stock.extra_tabs) && stock.extra_tabs.length && ad.onOpenExtraTab) {
      extraTabsHtml = '<div class="sf-extra-tabs"><button type="button" class="sf-btn active">★ 深度技術分析（16指標）</button>' +
        stock.extra_tabs.map(function(t) { return '<button type="button" class="sf-btn" data-sf-extra-tab="' + sfEsc(t.id) + '">' + sfEsc(t.label) + '</button>'; }).join("") + '</div>';
    }

    var chartHtml = '<div class="sf-card">暫無足夠 K 線資料，請選擇其他標的或確認來源。</div>';
    if (ind && ind.ohlc.length) {
      var n = ind.ohlc.length, win = sfCalcWindow(n, ind.dates), i0 = win[0], i1 = win[1];
      var hiIdx = sfState.hoverIdx >= i0 && sfState.hoverIdx < i1 ? sfState.hoverIdx : i1 - 1;
      var hb = ind.ohlc[hiIdx], spot = ind.ohlc[n - 1][3];
      var rNear = lad.filter(function(x) { return x.grp !== "spot" && x.grp !== "sys" && x.price > spot; }).sort(function(a, b) { return a.price - b.price; })[0];
      var sNear = lad.filter(function(x) { return x.grp !== "spot" && x.grp !== "sys" && x.price < spot; }).sort(function(a, b) { return b.price - a.price; })[0];
      var ovChks = SF_IND_META.filter(function(m) { return m.grp === "ov"; }).map(function(m) {
        return '<label class="sf-ind-chk"><input type="checkbox" data-sf-ind="' + m.id + '"' + (en[m.id] ? " checked" : "") + '> ' + sfEsc(m.label) + '</label>';
      }).join("");
      var subChks = SF_IND_META.filter(function(m) { return m.grp === "sub"; }).map(function(m) {
        return '<label class="sf-ind-chk"><input type="checkbox" data-sf-ind="' + m.id + '"' + (en[m.id] ? " checked" : "") + '> ' + sfEsc(m.label) + '</label>';
      }).join("");
      var subsHtml = SF_IND_META.filter(function(m) { return m.grp === "sub" && en[m.id]; }).map(function(m) {
        return '<div class="sf-subchart"><div class="sf-subhead"><span><b>' + sfEsc(m.label) + '</b> <span class="sf-muted">' + sfEsc(sfSubLegend(m.id, ind, hiIdx)) + '</span></span><button type="button" class="sf-x" data-sf-drop="' + m.id + '" title="關閉此副圖">×</button></div><div class="sf-svg-box">' + sfBuildSubSvg(m.id, ind, i0, i1, sfState.hoverIdx) + '</div></div>';
      }).join("");
      chartHtml = '<div class="sf-card">' +
        '<div class="sf-toolbar">' +
          '<div class="sf-seg">' + [["D","日線"],["W","週線"],["M","月線"]].map(function(p) { return '<button type="button" data-sf-period="' + p[0] + '"' + (sfState.period === p[0] ? ' class="active"' : '') + '>' + p[1] + '</button>'; }).join("") + '</div>' +
          '<div class="sf-bar-group"><button type="button" class="sf-btn" id="sf-zout">−</button><button type="button" class="sf-btn" id="sf-zin">＋</button><button type="button" class="sf-btn" id="sf-zreset">重設</button></div>' +
        '</div>' +
        sfRangePanelHtml() +
        '<div class="sf-ind-wrap">' +
          '<button type="button" class="sf-btn" id="sf-ind-toggle">技術指標 <b>' + sfState.enabled.length + ' / 16</b> ' + (sfState.indOpen ? "▴" : "▾") + '</button>' +
          (ind.meta.partial ? ' <span class="sf-pill warn">' + sfEsc(ind.dates[n - 1]) + ' · 盤中未收盤</span>' : ' <span class="sf-muted">快照 ' + sfEsc(ind.dates[n - 1]) + '</span>') +
          '<div class="sf-ind-menu' + (sfState.indOpen ? " open" : "") + '">' +
            '<div class="sf-bar-group"><span class="sf-muted">快速組合：</span>' +
              [["default","預設"],["trend","趨勢"],["osc","擺盪"],["all","全部"],["none","清除"]].map(function(pr) { return '<button type="button" class="sf-btn" data-sf-preset="' + pr[0] + '">' + pr[1] + '</button>'; }).join("") +
            '</div>' +
            '<div class="sf-ind-cols"><div><div class="sf-muted"><b>主圖疊圖（畫在 K 線上）</b></div>' + ovChks + '</div><div><div class="sf-muted"><b>指標子圖（可多開）</b></div>' + subChks + '</div></div>' +
          '</div>' +
        '</div>' +
        '<div class="sf-chart-info" id="sf-hover-bar">' + sfEsc(ind.dates[hiIdx]) + '　開 ' + sfFmt(hb[0]) + '　高 ' + sfFmt(hb[1]) + '　低 ' + sfFmt(hb[2]) + '　收 ' + sfFmt(hb[3]) + '　量 ' + Math.round(ind.vols[hiIdx] || 0).toLocaleString() + ' 張　(' + sfEsc(ind.dates[i0]) + ' ~ ' + sfEsc(ind.dates[i1 - 1]) + ' · ' + (i1 - i0) + '根)</div>' +
        '<div class="sf-svg-box" id="sf-main-box">' + sfBuildMainSvg(ind, i0, i1, en, rNear, sNear, sfState.hoverIdx) + '</div>' +
        subsHtml +
      '</div>';
    }

    var scenHtml = fc.scenarios.map(function(s) {
      var pc = s.prob === "較高" ? "hi" : (s.prob === "中等" ? "mid" : "");
      return '<div class="sf-scen"><span class="sf-prob ' + pc + '">' + sfEsc(s.prob) + '</span><div><b>' + sfEsc(s.title) + '</b>：' + sfEsc(s.body) + '</div></div>';
    }).join("");
    var ladRows = lad.map(function(r) {
      var cls = r.grp === "spot" ? ' class="sf-spot"' : "";
      var dStr = r.grp === "spot" ? "現價" : ((r.dist > 0 ? "+" : "") + r.dist.toFixed(2) + "%");
      var dCls = r.dist > 0 ? "sf-bull" : (r.dist < 0 ? "sf-bear" : "");
      return '<tr' + cls + '><td>' + sfEsc(r.label) + '</td><td>' + r.price.toFixed(2) + '</td><td class="' + dCls + '">' + dStr + '</td></tr>';
    }).join("");
    var chipsItems = [
      ["籌碼基準日", stock.chips_latest_date || "–"],
      ["連買賣狀態", stock.streak_label || "–"],
      ["外資 5 日(張)", sfFmtLots(stock.foreign_5d)],
      ["投信 5 日(張)", sfFmtLots(stock.trust_5d)],
      ["自營 5 日(張)", sfFmtLots(stock.dealer_5d)],
      ["三大合計 5 日", sfFmtLots(stock.total_5d)],
      ["60m 三刀流", stock.blade_formation || "–"],
      ["反養套殺風控", stock.anti_trap_severity || "normal"]
    ];
    if (stock.chips_1d) {
      chipsItems.push(["單日外資(張)", sfFmtLots(stock.chips_1d.foreign)]);
      chipsItems.push(["單日投信(張)", sfFmtLots(stock.chips_1d.trust)]);
    }
    var fundItems = [
      ["產業類別", stock.industry || "–"], ["本益比 PE", sfFmt(stock.pe, 1)],
      ["股價淨值比 PB", sfFmt(stock.pb, 2)], ["殖利率 %", sfFmt(stock.dy, 2)],
      ["營收年月", stock.rev_ym || "–"], ["營收 YoY %", sfFmt(stock.rev_yoy, 1)],
      ["營收 MoM %", sfFmt(stock.rev_mom, 1)], ["累計 YoY %", sfFmt(stock.rev_cum_yoy, 1)]
    ];
    var valTable = "";
    if (ind && ind.ohlc.length) {
      var li = ind.ohlc.length - 1;
      var vals = [
        ["MA5 / MA20", sfFmt(ind.ma[5][li]) + " / " + sfFmt(ind.ma[20][li])],
        ["MA60 / MA120 / MA240", sfFmt(ind.ma[60][li]) + " / " + sfFmt(ind.ma[120][li]) + " / " + sfFmt(ind.ma[240][li])],
        ["BBI", sfFmt(ind.bbi[li])],
        ["布林 下/中/上", sfFmt(ind.boll.lower[li]) + " / " + sfFmt(ind.boll.mid[li]) + " / " + sfFmt(ind.boll.upper[li])],
        ["唐奇安 下/上", sfFmt(ind.donchian.lower[li]) + " / " + sfFmt(ind.donchian.upper[li])],
        ["超級趨勢", sfFmt(ind.supertrend.value[li]) + (ind.supertrend.dir[li] === 1 ? " (多)" : (ind.supertrend.dir[li] === -1 ? " (空)" : ""))],
        ["CDP NL/CDP/NH", sfFmt(ind.cdp.nl[li]) + " / " + sfFmt(ind.cdp.cdp[li]) + " / " + sfFmt(ind.cdp.nh[li])],
        ["KDJ (9,5,5)", sfFmt(ind.kdj.k[li], 1) + " / " + sfFmt(ind.kdj.d[li], 1) + " / " + sfFmt(ind.kdj.j[li], 1)],
        ["RSI5 / RSI10", sfFmt(ind.rsi.rsi5[li], 1) + " / " + sfFmt(ind.rsi.rsi10[li], 1)],
        ["%R(9) / CCI(20)", sfFmt(ind.wr[li], 1) + " / " + sfFmt(ind.cci[li], 1)],
        ["BIAS10 / BIAS20", sfFmt(ind.bias.bias10[li], 2) + "% / " + sfFmt(ind.bias.bias20[li], 2) + "%"],
        ["MACD DIF/DEA/OSC", sfFmt(ind.macd.dif[li]) + " / " + sfFmt(ind.macd.dea[li]) + " / " + sfFmt(ind.macd.osc[li])],
        ["DMI +DI/−DI/ADX", sfFmt(ind.dmi.pdi[li], 1) + " / " + sfFmt(ind.dmi.mdi[li], 1) + " / " + sfFmt(ind.dmi.adx[li], 1)],
        ["ATR(14)", sfFmt(ind.atr[li])]
      ];
      valTable = '<table class="sf-tbl"><tbody>' + vals.map(function(v) { return '<tr><td>' + sfEsc(v[0]) + '</td><td>' + sfEsc(v[1]) + '</td></tr>'; }).join("") + '</tbody></table>';
    }

    body.innerHTML =
      '<div class="sf-summary">' +
        '<div class="sf-sum-top">' +
          '<div><div class="sf-title-row"><span class="sf-name">' + sfEsc(stock.name || stock.code) + '</span><span class="sf-code">' + sfEsc(/\.(TW|TWO)$/i.test(String(stock.code || "")) ? stock.code : (stock.code + "." + (stock.market || "TW"))) + (stock.industry ? " · " + sfEsc(stock.industry) : "") + '</span></div>' +
          '<div style="display:flex;align-items:baseline;gap:10px;margin-top:4px;"><span class="sf-price ' + pCls + '">' + sfFmt(closeV) + '</span>' + (pctV !== null ? '<span class="sf-chg ' + pCls + '">' + (pctV > 0 ? "+" : "") + pctV.toFixed(2) + '%</span>' : '') + '<span class="sf-muted">' + perLbl + '</span></div></div>' +
          '<div class="sf-ohlc-grid">' +
            '<div>開盤<b>' + (lastBar ? sfFmt(lastBar[0]) : "–") + '</b></div><div>最高<b>' + (lastBar ? sfFmt(lastBar[1]) : "–") + '</b></div>' +
            '<div>最低<b>' + (lastBar ? sfFmt(lastBar[2]) : "–") + '</b></div><div>成交量(張)<b>' + (ind ? Math.round(ind.vols[ind.vols.length - 1] || 0).toLocaleString() : "–") + '</b></div>' +
            '<div>近五均量<b>' + (ind && ind.vol_ma5[ind.vol_ma5.length - 1] != null ? Math.round(ind.vol_ma5[ind.vol_ma5.length - 1]).toLocaleString() : "–") + '</b></div>' +
          '</div>' +
        '</div>' +
        '<div class="sf-verdict-line">' +
          (stock.action ? '<span class="sf-pill">' + sfEsc(stock.action) + '</span>' : '') +
          (stock.score != null ? '<span class="sf-pill">評分 ' + sfFmt(stock.score, 1) + '</span>' : '') +
          (stock.blade_formation ? '<span class="sf-pill">三刀流 · ' + sfEsc(stock.blade_formation) + '</span>' : '') +
          '<span class="sf-pill ' + fc.tone + '">判讀</span><span>' + sfEsc(fc.verdict) + '</span>' +
        '</div>' +
      '</div>' +
      extraTabsHtml +
      '<div class="sf-grid"><div>' + chartHtml + '</div><div>' +
        '<details class="sf-acc" open><summary>技術指標判讀與股價預測</summary><div class="sf-acc-body">' +
          '<div class="sf-verdict-box ' + fc.tone + '">' + sfEsc(fc.verdict) + '</div>' +
          '<div class="sf-muted" style="margin-bottom:4px;"><b>情境推估</b>（定性估計，非統計機率）</div>' + scenHtml +
          '<div class="sf-ev-grp"><h5>支持因素</h5><ul>' + fc.ev.sup.map(function(x) { return '<li>' + sfEsc(x) + '</li>'; }).join("") + '</ul></div>' +
          '<div class="sf-ev-grp"><h5>限制因素</h5><ul>' + fc.ev.lim.map(function(x) { return '<li>' + sfEsc(x) + '</li>'; }).join("") + '</ul></div>' +
          '<div class="sf-ev-grp"><h5>轉強確認訊號</h5><ul>' + fc.ev.bull.map(function(x) { return '<li>' + sfEsc(x) + '</li>'; }).join("") + '</ul></div>' +
          '<div class="sf-ev-grp"><h5>失效訊號</h5><ul>' + fc.ev.inv.map(function(x) { return '<li>' + sfEsc(x) + '</li>'; }).join("") + '</ul></div>' +
          '<div class="sf-muted" style="margin-top:8px;">以上為依技術指標規則自動產生之判讀，不構成投資建議。</div>' +
        '</div></details>' +
        '<details class="sf-acc"><summary>支撐／壓力價位階梯</summary><div class="sf-acc-body"><table class="sf-tbl"><thead><tr><th>價位</th><th>價格</th><th>距現價</th></tr></thead><tbody>' + (ladRows || '<tr><td colspan="3">資料不足</td></tr>') + '</tbody></table></div></details>' +
        '<details class="sf-acc"><summary>法人籌碼與風控體質</summary><div class="sf-acc-body"><div class="sf-kv">' + chipsItems.map(function(kv) { return '<div class="sf-kv-item"><span>' + sfEsc(kv[0]) + '</span><b>' + sfEsc(kv[1]) + '</b></div>'; }).join("") + '</div>' + (stock.anti_trap_summary ? '<div class="sf-muted" style="margin-top:8px;">反養套殺：' + sfEsc(stock.anti_trap_summary) + '</div>' : '') + '</div></details>' +
        '<details class="sf-acc"><summary>基本面／事件背景</summary><div class="sf-acc-body"><div class="sf-kv">' + fundItems.map(function(kv) { return '<div class="sf-kv-item"><span>' + sfEsc(kv[0]) + '</span><b>' + sfEsc(kv[1]) + '</b></div>'; }).join("") + '</div></div></details>' +
        '<details class="sf-acc"><summary>最新指標值</summary><div class="sf-acc-body">' + (valTable || "資料不足") + '</div></details>' +
      '</div></div>' +
      '<details class="sf-acc"><summary>資料說明（來源、公式與基準）</summary><div class="sf-acc-body">' +
        '<div>日／週／月線與 16 項指標皆於瀏覽器端即時依精簡 OHLCV 計算，零額外 HTML 體積與零 LLM Token 成本。KDJ 採 Yahoo! TW 口徑（9, 5, 5，J=3D−2K）；唐奇安通道排除當根 K 棒避免前視偏差；超級趨勢採 Wilder RMA ATR(10)×3。</div>' +
        '<div class="sf-muted" style="margin-top:6px;">資料來源：TWSE / TPEx / FinMind / Yahoo Finance（依現有 1–2 年日 K 範圍即時重算）。本頁僅供量化研究輔助，不構成投資建議。</div>' +
      '</div></details>';

    // Bind crosshair hover on main SVG
    var mSvg = body.querySelector('svg[data-sf-svg="main"]');
    if (mSvg && ind) {
      mSvg.addEventListener("mousemove", function(ev) {
        var rect = mSvg.getBoundingClientRect(); if (!rect.width) return;
        var relX = ((ev.clientX - rect.left) / rect.width) * 820;
        var w = sfCalcWindow(ind.ohlc.length, ind.dates), frac = (relX - 10) / (820 - 74);
        var idx = Math.max(w[0], Math.min(w[1] - 1, w[0] + Math.floor(frac * (w[1] - w[0]))));
        if (idx !== sfState.hoverIdx) { sfState.hoverIdx = idx; var hbEl = document.getElementById("sf-hover-bar"); if (hbEl && ind.ohlc[idx]) { var b0 = ind.ohlc[idx]; hbEl.textContent = ind.dates[idx] + "　開 " + sfFmt(b0[0]) + "　高 " + sfFmt(b0[1]) + "　低 " + sfFmt(b0[2]) + "　收 " + sfFmt(b0[3]) + "　量 " + Math.round(ind.vols[idx] || 0).toLocaleString() + " 張"; } }
      });
    }
  }

  function sfClose(skipHash) {
    var ov = document.getElementById("sf-overlay");
    if (ov) ov.classList.remove("open");
    document.body.classList.remove("sf-lock");
    sfState.open = false;
    window.scrollTo(0, sfState.savedScrollY || 0);
    if (!skipHash && /^#stock\//i.test(location.hash)) history.replaceState(null, "", location.pathname + location.search);
  }
  function sfOpen(code, opts) {
    var c = String(code || "").trim().toUpperCase();
    if (!c) return;
    if (!sfState.open) sfState.savedScrollY = window.scrollY || 0;
    sfState.open = true; sfState.code = c; sfState.hoverIdx = -1; sfState.winStart = 0; sfState.winCount = 0;
    var ov = document.getElementById("sf-overlay");
    if (ov) { ov.classList.add("open"); ov.scrollTop = 0; }
    document.body.classList.add("sf-lock");
    if (!opts || !opts.fromHash) {
      var targetHash = "#stock/" + encodeURIComponent(c);
      if (location.hash !== targetHash) history.pushState(null, "", targetHash);
    }
    sfRender();
  }
  function sfStep(delta) {
    var list = sfState.lastList || [];
    var idx = list.findIndex(function(x) { return String(x.code).toUpperCase() === String(sfState.code).toUpperCase(); });
    if (idx < 0) return;
    var nxt = idx + delta;
    if (nxt >= 0 && nxt < list.length) sfOpen(list[nxt].code);
  }

  window.getStockViewPref = function() {
    try { return localStorage.getItem(SF_MODE_KEY) === "split" ? "split" : "focus"; } catch (e) { return "focus"; }
  };
  window.setStockViewPref = function(mode) {
    try { localStorage.setItem(SF_MODE_KEY, mode === "split" ? "split" : "focus"); } catch (e) {}
  };
  window.openStockFocus = sfOpen;
  window.closeStockFocus = sfClose;

  document.addEventListener("click", function(e) {
    var ov = document.getElementById("sf-overlay");
    if (!ov || !ov.classList.contains("open")) return;
    if (e.target.closest("#sf-back-btn")) { sfClose(false); return; }
    if (e.target.closest("#sf-prev-btn")) { sfStep(-1); return; }
    if (e.target.closest("#sf-next-btn")) { sfStep(1); return; }
    if (e.target.closest("#sf-ind-toggle")) { sfState.indOpen = !sfState.indOpen; sfRender(); return; }
    if (e.target.closest("#sf-mode-split-btn")) {
      window.setStockViewPref("split");
      var cc = sfState.code; sfClose(false);
      var ad = window.__STOCK_FOCUS_ADAPTER__;
      if (ad && ad.onSwitchSplit) ad.onSwitchSplit(cc);
      return;
    }
    if (e.target.closest("#sf-wl-btn")) {
      var ad2 = window.__STOCK_FOCUS_ADAPTER__;
      if (ad2 && ad2.onToggleWatchlist) { ad2.onToggleWatchlist(sfState.code); sfRender(); }
      return;
    }
    var ex = e.target.closest("[data-sf-extra-tab]");
    if (ex) {
      var ad3 = window.__STOCK_FOCUS_ADAPTER__;
      var c3 = sfState.code, tid = ex.getAttribute("data-sf-extra-tab");
      sfClose(false);
      if (ad3 && ad3.onOpenExtraTab) ad3.onOpenExtraTab(c3, tid);
      return;
    }
    var pb = e.target.closest("[data-sf-period]");
    if (pb) { sfState.period = pb.getAttribute("data-sf-period"); sfState.winCount = 0; sfState.winStart = 0; sfState.hoverIdx = -1; sfRender(); return; }
    var rb = e.target.closest("[data-sf-range]");
    if (rb) { sfState.range = rb.getAttribute("data-sf-range"); sfState.winCount = 0; sfState.winStart = 0; sfState.hoverIdx = -1; sfRender(); return; }
    var pr = e.target.closest("[data-sf-preset]");
    if (pr) { sfState.enabled = (SF_PRESETS[pr.getAttribute("data-sf-preset")] || []).slice(); sfRender(); return; }
    var dr = e.target.closest("[data-sf-drop]");
    if (dr) { var did = dr.getAttribute("data-sf-drop"); sfState.enabled = sfState.enabled.filter(function(x) { return x !== did; }); sfRender(); return; }
    if (e.target.closest("#sf-zin") && sfState.lastData) { sfState.winCount = Math.max(15, Math.floor((sfState.winCount || 126) * 0.72)); sfRender(); return; }
    if (e.target.closest("#sf-zout") && sfState.lastData) { sfState.winCount = Math.min(sfState.lastData.ohlc.length, Math.ceil((sfState.winCount || 126) * 1.4)); sfRender(); return; }
    if (e.target.closest("#sf-zreset")) { sfState.range = "6m"; sfState.winCount = 0; sfState.winStart = 0; sfState.hoverIdx = -1; sfRender(); return; }
  });
  document.addEventListener("change", function(e) {
    if (e.target && e.target.id === "sf-stock-select") { sfOpen(e.target.value); return; }
    if (e.target && e.target.matches && e.target.matches("input[data-sf-ind]")) {
      var id = e.target.getAttribute("data-sf-ind");
      if (e.target.checked && sfState.enabled.indexOf(id) < 0) sfState.enabled.push(id);
      if (!e.target.checked) sfState.enabled = sfState.enabled.filter(function(x) { return x !== id; });
      sfRender();
    }
  });
  document.addEventListener("keydown", function(e) {
    if (!sfState.open) return;
    if (e.target && /^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName)) return;
    if (e.key === "Escape") sfClose(false);
    else if (e.key === "ArrowLeft") sfStep(-1);
    else if (e.key === "ArrowRight") sfStep(1);
  });
  window.addEventListener("hashchange", function() {
    var m = /^#stock\/(.+)$/i.exec(location.hash || "");
    if (m) sfOpen(decodeURIComponent(m[1]), { fromHash: true });
    else if (sfState.open) sfClose(true);
  });
  setTimeout(function() {
    var m = /^#stock\/(.+)$/i.exec(location.hash || "");
    if (m) sfOpen(decodeURIComponent(m[1]), { fromHash: true });
  }, 120);
})();
"""

STOCK_FOCUS_DSA_ADAPTER_JS = r"""
(function() {
  function _dsaInferFullDates(mmdds, refTradeDate) {
    var ref = String(refTradeDate || "").slice(0, 10);
    var yr = /^\d{4}/.test(ref) ? parseInt(ref.slice(0, 4), 10) : new Date().getFullYear();
    var out = new Array(mmdds.length);
    var prevMo = null;
    for (var i = mmdds.length - 1; i >= 0; i--) {
      var s = String(mmdds[i] || "");
      if (/^\d{4}-\d{2}-\d{2}/.test(s)) { out[i] = s.slice(0, 10); prevMo = parseInt(s.slice(5, 7), 10); continue; }
      var m = /^(\d{2})-(\d{2})$/.exec(s);
      if (!m) { out[i] = s; continue; }
      var mo = parseInt(m[1], 10);
      if (prevMo !== null && mo > prevMo + 2) yr -= 1;
      out[i] = yr + "-" + m[1] + "-" + m[2];
      prevMo = mo;
    }
    return out;
  }
  function _dsaData() {
    return window.__DSA_DATA__ || (typeof DATA !== "undefined" ? DATA : null);
  }
  function _dsaPool() {
    var map = {}, out = [], D = _dsaData();
    var arr = [].concat((D && D.watchlist_items) || [], (D && D.all_items) || []);
    arr.forEach(function(it) {
      var c = String((it && it.stock_code) || "").toUpperCase();
      if (!c || map[c]) return;
      map[c] = it; out.push(it);
    });
    return { map: map, list: out };
  }
  window.__STOCK_FOCUS_ADAPTER__ = {
    getStock: function(code) {
      var c = String(code || "").trim().toUpperCase(), pool = _dsaPool(), D = _dsaData();
      var it = pool.map[c] || pool.map[c + ".TW"] || pool.map[c + ".TWO"];
      if (!it) return null;
      var raw = Array.isArray(it.dt_chart_bars) ? it.dt_chart_bars : [];
      var dates = _dsaInferFullDates(raw.map(function(b) { return b[0]; }), (D && D.trade_date) || "");
      var ohlc = raw.map(function(b) { return [+b[1], +b[2], +b[3], +b[4]]; });
      var vols = raw.map(function(b) { return +b[5] || 0; });
      var sc = String(it.stock_code || c), mkt = sc.indexOf(".TWO") >= 0 ? "TWO" : "TW";
      var sdl = it.san_dao_liu || {}, plan = it.dt_plan || {};
      return {
        code: sc, name: it.stock_name || sc, market: mkt, industry: it.radar_industry || "",
        close: it.price, pct: it.change_pct,
        ohlc: ohlc, dates: dates, vols: vols,
        score: it.dt_final_score != null ? it.dt_final_score : it.radar_score,
        action: it.dt_action_label || it.action_label || "",
        blade_formation: sdl.formation || "",
        anti_trap_severity: it.anti_trap_severity || "normal",
        anti_trap_summary: it.anti_trap_summary || "",
        stop_loss: plan.stop || it.stop_loss, target_price: plan.target || it.take_profit,
        pe: it.pe_ratio, dy: it.dividend_yield,
        rev_yoy: it.radar_rev_yoy, rev_cum_yoy: it.radar_rev_cum_yoy,
        chips_latest_date: it.chips_latest_date || "",
        chips_1d: it.chips_1d || null,
        foreign_5d: it.radar_foreign_5d, trust_5d: it.radar_trust_5d,
        dealer_5d: it.radar_dealer_5d, total_5d: it.radar_total_5d,
        streak_label: it.inst_streak_label || "",
        yahoo_url: it.yahoo_url || ("https://tw.stock.yahoo.com/quote/" + encodeURIComponent(sc)),
        mops_url: it.mops_url || "",
        in_watchlist: !!it.in_personal_watchlist,
        extra_tabs: [
          { id: "timemachine", label: "⏳ 時光機 10,000次" },
          { id: "tfmatrix", label: "⏱️ 多週期矩陣" }
        ]
      };
    },
    listStocks: function() {
      return _dsaPool().list.map(function(it) {
        var sc = String(it.stock_code || "");
        return { code: sc, name: it.stock_name || sc, market: sc.indexOf(".TWO") >= 0 ? "TWO" : "TW" };
      });
    },
    onSwitchSplit: function(code) {
      var btn = document.querySelector('[data-open-detail="' + code + '"]');
      if (btn) btn.click();
    },
    onOpenExtraTab: function(code, tabId) {
      var btn = document.querySelector('[data-open-detail="' + code + '"]');
      if (btn) { btn.click(); setTimeout(function() { var tb = document.querySelector('[data-detail-tab="' + tabId + '"]'); if (tb) tb.click(); }, 80); }
    }
  };
})();
"""


def render_dsa_stock_focus_tail() -> str:
    """Return focus-view shell + DSA adapter + controller scripts as HTML."""
    return (
        render_stock_focus_shell()
        + "\n<script>\n"
        + STOCK_FOCUS_DSA_ADAPTER_JS
        + "\n</script>\n<script>\n"
        + STOCK_FOCUS_JS
        + "\n</script>"
    )


STOCK_FOCUS_JS = STOCK_FOCUS_MATH_JS + "\n" + STOCK_FOCUS_UI_JS
__all__ = ["STOCK_FOCUS_CSS", "STOCK_FOCUS_JS", "STOCK_FOCUS_DSA_ADAPTER_JS", "render_stock_focus_shell", "render_dsa_stock_focus_tail"]
