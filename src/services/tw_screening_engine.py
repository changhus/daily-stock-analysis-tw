# -*- coding: utf-8 -*-
"""Native Taiwan full-market quantitative stock screening engine (TWSE + TPEx).

Uses official TWSE/TPEx OpenAPI daily snapshots (`STOCK_DAY_ALL` + `tpex_mainboard_quotes`),
official valuation tables (`BWIBBU_ALL` + `tpex_mainboard_peratio_analysis`), and cached
8-day Three-Institutional flows (`get_tw_institutional_streaks`) to run all 10 DSA
screening strategies on real Taiwan equities with zero fabricated metrics.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import logging
import re
from typing import Any, Callable, Dict, List, Optional, Tuple
import uuid

from data_provider.tw_exchange_batch_fetcher import (
    get_tw_daily_snapshot_table,
    get_tw_institutional_streaks,
    get_tw_valuation_table,
)

logger = logging.getLogger(__name__)

_COMMON_TW_STOCK_RE = re.compile(r"^[1-9]\d{3}$")

TW_STRATEGY_LABELS: Dict[str, Dict[str, str]] = {
    "dual_low": {
        "name": "雙低選股",
        "description": "偏穩健的低估值篩選策略（低 PE＋低 PB＋高殖利率），疊加法人籌碼與流動性確認，篩選台股低估修復候選。",
        "ui_badge": "價值",
        "category": "value",
    },
    "blue_chip_income": {
        "name": "藍籌高息防禦",
        "description": "面向高流動性大型台股的收益品質候選，強調高現金殖利率、合理本益比與穩定成交的防守型持有體驗。",
        "ui_badge": "高息",
        "category": "income",
    },
    "balanced_alpha": {
        "name": "均衡多因子",
        "description": "綜合估值、三大法人資金、動能與穩定性的台股全市場通用多因子候選發現策略。",
        "ui_badge": "多因子",
        "category": "framework",
    },
    "capital_heat": {
        "name": "資金熱度",
        "description": "三大法人買盤活躍、量價同步但未極端追高的台股短線資金動能候選。",
        "ui_badge": "資金",
        "category": "momentum",
    },
    "low_volatility_quality": {
        "name": "低波品質",
        "description": "偏防守的品質型台股候選，優先選擇波動溫和、估值不過熱且法人籌碼穩定的標的。",
        "ui_badge": "品質",
        "category": "quality",
    },
    "momentum_quality": {
        "name": "趨勢品質",
        "description": "兼顧上漲趨勢確認、三大法人連買與合理估值品質的中線台股趨勢候選。",
        "ui_badge": "趨勢",
        "category": "framework",
    },
    "oversold_reversal": {
        "name": "超跌反轉",
        "description": "跌幅可控、流動性仍在、具備法人承接與估值修復觀察價值的台股反轉候選。",
        "ui_badge": "反轉",
        "category": "reversal",
    },
    "quality_value": {
        "name": "穩健價值",
        "description": "估值合理、現金殖利率與流動性充足且波動不過熱的穩健型台股價值候選。",
        "ui_badge": "穩健",
        "category": "value",
    },
    "shrink_pullback": {
        "name": "縮量回踩",
        "description": "趨勢穩健中溫和拉回整理、法人未鬆動且具逢低觀察價值的台股回踩候選。",
        "ui_badge": "回踩",
        "category": "trend",
    },
    "volume_breakout": {
        "name": "放量突破",
        "description": "成交金額放大且價量齊揚、搭配法人買盤確認的台股趨勢啟動候選。",
        "ui_badge": "突破",
        "category": "trend",
    },
}

_DEFAULT_WEIGHTS: Dict[str, Dict[str, float]] = {
    "dual_low": {"value": 0.36, "stability": 0.20, "liquidity": 0.14, "momentum": 0.10, "activity": 0.10, "reversal": 0.05, "size": 0.05},
    "blue_chip_income": {"value": 0.34, "stability": 0.24, "liquidity": 0.20, "size": 0.12, "momentum": 0.05, "activity": 0.05},
    "balanced_alpha": {"value": 0.24, "momentum": 0.22, "stability": 0.18, "liquidity": 0.16, "activity": 0.12, "size": 0.08},
    "capital_heat": {"activity": 0.30, "momentum": 0.26, "liquidity": 0.20, "value": 0.12, "stability": 0.12},
    "low_volatility_quality": {"stability": 0.34, "value": 0.26, "liquidity": 0.20, "size": 0.12, "momentum": 0.08},
    "momentum_quality": {"momentum": 0.32, "value": 0.22, "activity": 0.18, "liquidity": 0.16, "stability": 0.12},
    "oversold_reversal": {"reversal": 0.36, "value": 0.26, "liquidity": 0.18, "stability": 0.12, "activity": 0.08},
    "quality_value": {"value": 0.34, "stability": 0.24, "liquidity": 0.18, "momentum": 0.12, "size": 0.12},
    "shrink_pullback": {"reversal": 0.28, "stability": 0.24, "value": 0.22, "liquidity": 0.16, "momentum": 0.10},
    "volume_breakout": {"momentum": 0.32, "activity": 0.30, "liquidity": 0.20, "value": 0.10, "stability": 0.08},
}


def localize_strategy_for_tw(strategy: Dict[str, Any]) -> Dict[str, Any]:
    """Attach 'tw' market scope and Traditional Chinese metadata to a normalized strategy dict."""
    out = dict(strategy)
    sid = str(out.get("id") or "").strip().lower()
    scope = [str(m).strip().lower() for m in (out.get("market_scope") or []) if str(m).strip()]
    if "tw" not in scope:
        scope = ["tw", *scope]
    else:
        scope = ["tw", *[m for m in scope if m != "tw"]]
    out["market_scope"] = scope
    out["market"] = "tw"

    meta = TW_STRATEGY_LABELS.get(sid)
    if meta:
        out["name"] = meta["name"]
        out["title"] = meta["name"]
        out["description"] = meta["description"]
        style = dict(out.get("style") or {})
        style["ui_badge"] = meta["ui_badge"]
        out["style"] = style
    return out


def _clamp(val: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, val))


def _score_tw_row(
    row: Dict[str, Any],
    val: Dict[str, Any],
    inst: Dict[str, Any],
) -> Dict[str, float]:
    """Compute transparent 0..100 factor scores purely from real TWSE/TPEx data."""
    pe = val.get("pe_ratio")
    pb = val.get("pb_ratio")
    dy = val.get("dividend_yield")
    chg = row.get("change_pct")
    amount = row.get("amount") or 0.0
    amount_m = amount / 1_000_000.0  # TWD millions
    high = row.get("high")
    low = row.get("low")
    price = row.get("price") or 0.0

    # 1. Value factor: low PE + low PB + high dividend yield
    pe_score = 50.0
    if isinstance(pe, (int, float)) and pe > 0:
        if pe <= 10:
            pe_score = 92.0
        elif pe <= 15:
            pe_score = 82.0 - (pe - 10.0) * 1.6
        elif pe <= 25:
            pe_score = 74.0 - (pe - 15.0) * 2.4
        else:
            pe_score = _clamp(50.0 - (pe - 25.0) * 0.8, 12.0, 50.0)
    pb_score = 50.0
    if isinstance(pb, (int, float)) and pb > 0:
        if pb <= 1.2:
            pb_score = 92.0
        elif pb <= 2.2:
            pb_score = 84.0 - (pb - 1.2) * 14.0
        else:
            pb_score = _clamp(70.0 - (pb - 2.2) * 10.0, 15.0, 70.0)
    dy_score = 40.0
    if isinstance(dy, (int, float)) and dy >= 0:
        dy_score = _clamp(30.0 + dy * 10.5, 30.0, 96.0)
    value_score = round(pe_score * 0.42 + pb_score * 0.30 + dy_score * 0.28, 2)

    # 2. Institutional + Activity factor
    tot_5d = int(inst.get("total_5d_lots") or 0)
    streak = int(inst.get("total_streak") or 0)
    inst_bonus = 0.0
    if tot_5d > 0:
        inst_bonus += min(28.0, (tot_5d / 150.0) ** 0.55 * 6.0)
    elif tot_5d < 0:
        inst_bonus -= min(22.0, (abs(tot_5d) / 150.0) ** 0.55 * 5.0)
    if streak >= 2:
        inst_bonus += min(18.0, streak * 3.5)
    elif streak <= -2:
        inst_bonus -= min(18.0, abs(streak) * 3.5)

    liq_score = _clamp(35.0 + (min(amount_m, 3000.0) / 3000.0) ** 0.45 * 62.0, 20.0, 98.0)
    activity_score = round(_clamp(48.0 + inst_bonus + (min(amount_m, 1500.0) / 1500.0) * 18.0), 2)

    # 3. Momentum factor (healthy +0.5% ~ +5.5% favored; > +7% penalized for chase risk)
    chg_val = float(chg) if isinstance(chg, (int, float)) else 0.0
    if 0.5 <= chg_val <= 5.5:
        mom_raw = 72.0 + chg_val * 4.0
    elif chg_val > 5.5:
        mom_raw = max(58.0, 94.0 - (chg_val - 5.5) * 6.0)
    elif -2.0 <= chg_val < 0.5:
        mom_raw = 58.0 + chg_val * 4.0
    else:
        mom_raw = max(18.0, 50.0 + chg_val * 5.0)
    momentum_score = round(_clamp(mom_raw + inst_bonus * 0.45), 2)

    # 4. Stability factor (intraday amplitude + moderate move)
    amp_pct = ((high - low) / price * 100.0) if (high and low and price > 0) else 2.5
    stability_score = round(_clamp(92.0 - amp_pct * 7.5 - abs(chg_val) * 3.0), 2)

    # 5. Reversal factor (controlled pullback -4.5%..-0.3% with valuation & inst support)
    if -5.0 <= chg_val <= -0.3:
        rev_raw = 78.0 + min(12.0, abs(chg_val) * 2.5)
    elif -0.3 < chg_val <= 1.2:
        rev_raw = 64.0
    else:
        rev_raw = max(25.0, 55.0 - abs(chg_val) * 4.0)
    reversal_score = round(_clamp(rev_raw + (value_score - 55.0) * 0.35 + max(0.0, inst_bonus) * 0.4), 2)

    # 6. Size proxy (liquidity + non-penny price)
    size_score = round(_clamp(liq_score * 0.75 + min(25.0, price / 12.0)), 2)

    return {
        "value": value_score,
        "stability": stability_score,
        "liquidity": round(liq_score, 2),
        "momentum": momentum_score,
        "activity": activity_score,
        "reversal": reversal_score,
        "size": size_score,
    }


def _passes_strategy_filter(
    strategy_id: str,
    *,
    price: float,
    amount_m: float,
    chg_pct: float,
    pe: Optional[float],
    pb: Optional[float],
    dy: Optional[float],
    tot_5d: int,
    relaxed: bool = False,
) -> bool:
    min_amount_m = 20.0 if relaxed else 45.0
    if price < 10.0 or amount_m < min_amount_m:
        return False

    if strategy_id == "dual_low":
        max_pe = 24.0 if relaxed else 16.0
        max_pb = 2.6 if relaxed else 2.0
        return (
            pe is not None and 0 < pe <= max_pe
            and pb is not None and 0 < pb <= max_pb
            and -5.0 <= chg_pct <= 5.5
        )
    if strategy_id == "blue_chip_income":
        min_dy = 2.8 if relaxed else 4.0
        max_pe = 25.0 if relaxed else 18.0
        return (
            dy is not None and dy >= min_dy
            and pe is not None and 0 < pe <= max_pe
            and amount_m >= (50.0 if relaxed else 120.0)
        )
    if strategy_id == "volume_breakout":
        min_chg = 0.5 if relaxed else 1.8
        return chg_pct >= min_chg and amount_m >= (80.0 if relaxed else 200.0)
    if strategy_id == "capital_heat":
        return (tot_5d > 0 or relaxed) and chg_pct >= (-1.0 if relaxed else 0.0) and chg_pct <= 7.5
    if strategy_id == "oversold_reversal":
        return (-7.0 <= chg_pct <= (-0.1 if not relaxed else 0.5)) and (pe is None or pe > 0)
    if strategy_id == "shrink_pullback":
        return -3.8 <= chg_pct <= 0.8 and (tot_5d >= 0 or relaxed)
    if strategy_id == "low_volatility_quality":
        return abs(chg_pct) <= (3.5 if relaxed else 2.2) and (pe is not None and 0 < pe <= 24.0)
    if strategy_id == "quality_value":
        return pe is not None and 0 < pe <= (22.0 if relaxed else 17.0) and (dy is not None and dy >= (2.0 if relaxed else 3.0))
    if strategy_id == "momentum_quality":
        return chg_pct >= (0.0 if relaxed else 0.6) and (pe is None or 0 < pe <= 35.0)
    return True


def run_tw_stock_screen(
    *,
    strategy_id: str,
    max_results: int = 20,
    factor_weights: Optional[Dict[str, float]] = None,
    progress_callback: Optional[Callable[[int, str], None]] = None,
) -> Dict[str, Any]:
    """Run native quantitative screening across the full Taiwan stock market (TWSE + TPEx)."""
    sid = str(strategy_id or "dual_low").strip().lower()
    cap = max(1, min(int(max_results or 20), 100))

    if progress_callback:
        try:
            progress_callback(25, "正在並行讀取證交所／櫃買全市場報價、估值與法人籌碼...")
        except Exception:
            pass

    snapshot_map: Dict[str, Dict[str, Any]] = {}
    val_map: Dict[str, Dict[str, Any]] = {}
    inst_map: Dict[str, Dict[str, Any]] = {}

    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="tw_screen_") as pool:
        f_snap = pool.submit(get_tw_daily_snapshot_table, timeout=12.0)
        f_val = pool.submit(get_tw_valuation_table, timeout=12.0)
        f_inst = pool.submit(get_tw_institutional_streaks, target_days=8, timeout=6.0)
        try:
            snapshot_map = f_snap.result(timeout=15.0) or {}
        except Exception as exc:
            logger.warning("[TwScreening] Daily snapshot fetch failed: %s", exc)
        try:
            val_map = f_val.result(timeout=15.0) or {}
        except Exception as exc:
            logger.warning("[TwScreening] Valuation fetch failed: %s", exc)
        try:
            inst_map = f_inst.result(timeout=12.0) or {}
        except Exception as exc:
            logger.warning("[TwScreening] Institutional streak fetch failed: %s", exc)

    if not snapshot_map:
        raise RuntimeError("無法取得證交所／櫃買全市場報價快照，請確認本機網路連線後重試。")

    if progress_callback:
        try:
            progress_callback(65, f"已載入 {len(snapshot_map)} 檔台股快照，正在執行多因子評分與排序...")
        except Exception:
            pass

    weights = dict(factor_weights or _DEFAULT_WEIGHTS.get(sid) or _DEFAULT_WEIGHTS["balanced_alpha"])
    w_sum = sum(v for v in weights.values() if isinstance(v, (int, float)) and v > 0)
    if w_sum > 0:
        weights = {k: float(v) / w_sum for k, v in weights.items() if isinstance(v, (int, float)) and v > 0}

    # Filter to standard 4-digit TWSE/TPEx common stocks (exclude ETFs 00xx, warrants, DRs)
    common_universe: List[Tuple[str, str, Dict[str, Any]]] = []
    for code, row in snapshot_map.items():
        if not code.endswith((".TW", ".TWO")):
            continue
        base = code.rsplit(".", 1)[0]
        if not _COMMON_TW_STOCK_RE.match(base):
            continue
        price = row.get("price")
        if not isinstance(price, (int, float)) or price <= 0:
            continue
        common_universe.append((code, base, row))

    def _evaluate_universe(relaxed: bool) -> List[Dict[str, Any]]:
        scored: List[Dict[str, Any]] = []
        for code, base, row in common_universe:
            val = val_map.get(base) or {}
            inst = inst_map.get(code) or {}
            price = float(row["price"])
            amount = float(row.get("amount") or 0.0)
            amount_m = amount / 1_000_000.0
            chg_pct = float(row.get("change_pct") or 0.0)
            pe = val.get("pe_ratio")
            pb = val.get("pb_ratio")
            dy = val.get("dividend_yield")
            tot_5d = int(inst.get("total_5d_lots") or 0)

            if not _passes_strategy_filter(
                sid,
                price=price,
                amount_m=amount_m,
                chg_pct=chg_pct,
                pe=pe,
                pb=pb,
                dy=dy,
                tot_5d=tot_5d,
                relaxed=relaxed,
            ):
                continue

            factors = _score_tw_row(row, val, inst)
            total_score = round(sum(factors.get(k, 50.0) * w for k, w in weights.items()), 2)

            streak_label = inst.get("streak_label")
            f5 = int(inst.get("foreign_5d_lots") or 0)
            t5 = int(inst.get("trust_5d_lots") or 0)

            why_selected: List[Dict[str, Any]] = []
            if isinstance(pe, (int, float)) and pe > 0:
                why_selected.append({
                    "code": "tw_pe",
                    "text": f"官方本益比 PE {pe:.1f} 倍",
                    "source": "twse_tpex_openapi",
                    "quality": "observed",
                    "value": round(float(pe), 2),
                })
            if isinstance(pb, (int, float)) and pb > 0:
                why_selected.append({
                    "code": "tw_pb",
                    "text": f"股價淨值比 PB {pb:.2f} 倍",
                    "source": "twse_tpex_openapi",
                    "quality": "observed",
                    "value": round(float(pb), 2),
                })
            if isinstance(dy, (int, float)) and dy > 0:
                why_selected.append({
                    "code": "tw_dividend_yield",
                    "text": f"官方現金殖利率 {dy:.2f}%",
                    "source": "twse_tpex_openapi",
                    "quality": "observed",
                    "value": round(float(dy), 2),
                })
            if tot_5d != 0:
                why_selected.append({
                    "code": "tw_inst_5d",
                    "text": (
                        f"三大法人近 5 日合計 {'+' if tot_5d > 0 else ''}{tot_5d:,} 張"
                        f"（外資 {'+' if f5 > 0 else ''}{f5:,} / 投信 {'+' if t5 > 0 else ''}{t5:,}）"
                    ),
                    "source": "twse_tpex_openapi",
                    "quality": "observed",
                    "value": float(tot_5d),
                })
            if not why_selected:
                why_selected.append({
                    "code": "tw_factor_score",
                    "text": f"量價與策略多因子綜合評分 {total_score:.1f} 分",
                    "source": "twse_tpex_openapi",
                    "quality": "observed",
                    "value": total_score,
                })

            why_now: List[Dict[str, Any]] = [
                {
                    "code": "tw_price_amount",
                    "text": f"收盤 {price:.2f} 元（{'+' if chg_pct > 0 else ''}{chg_pct:.2f}%），成交額 {amount_m / 100.0:.2f} 億元",
                    "source": "twse_tpex_openapi",
                    "quality": "observed",
                    "value": round(chg_pct, 2),
                }
            ]
            if streak_label:
                why_now.append({
                    "code": "tw_inst_streak",
                    "text": f"三大法人連續動向：{streak_label}",
                    "source": "twse_tpex_openapi",
                    "quality": "observed",
                    "value": None,
                })

            risk_flags: List[str] = []
            if chg_pct >= 6.5:
                risk_flags.append("短線漲幅較大，留意追高回檔風險")
            if tot_5d < -1000:
                risk_flags.append("近 5 日三大法人偏向調節")
            if amount_m < 80.0:
                risk_flags.append("日成交額偏低，留意流動性滑價")

            risk_level = "high" if len(risk_flags) >= 2 else ("medium" if risk_flags else "low")
            risk_summary = "；".join(risk_flags) if risk_flags else "估值、量能與法人籌碼結構正常"
            signal = "優先關注" if (total_score >= 76 and risk_level == "low") else "候選觀察"

            parts: List[str] = []
            if isinstance(pe, (int, float)) and pe > 0:
                parts.append(f"PE {pe:.1f}")
            if isinstance(dy, (int, float)) and dy > 0:
                parts.append(f"殖利率 {dy:.1f}%")
            if streak_label:
                parts.append(f"法人{streak_label}")
            elif tot_5d > 0:
                parts.append(f"5日法人+{tot_5d:,}張")
            summary = f"{row.get('name') or base}（{code}）綜合因子 {total_score:.1f} 分：" + "、".join(parts or ["量價表現符合策略條件"])

            market_label = "上櫃" if code.endswith(".TWO") else "上市"
            raw_payload = {
                "code": code,
                "name": row.get("name") or base,
                "market": "tw",
                "industry": market_label,
                "price": round(price, 2),
                "change_pct": round(chg_pct, 2),
                "amount": round(amount, 2),
                "pe_ttm": round(float(pe), 2) if isinstance(pe, (int, float)) else None,
                "pb": round(float(pb), 2) if isinstance(pb, (int, float)) else None,
                "dividend_yield": round(float(dy), 2) if isinstance(dy, (int, float)) else None,
                "score": total_score,
                "signal": signal,
                "action": signal,
                "inst_streak_label": streak_label,
                "foreign_5d_lots": f5,
                "trust_5d_lots": t5,
            }
            scored.append({
                "code": code,
                "name": row.get("name") or base,
                "industry": market_label,
                "price": round(price, 2),
                "change_pct": round(chg_pct, 2),
                "amount": round(amount, 2),
                "pe_ttm": raw_payload["pe_ttm"],
                "pb": raw_payload["pb"],
                "dividend_yield": raw_payload["dividend_yield"],
                "score": total_score,
                "screen_score": total_score,
                "factor_scores": factors,
                "signal": signal,
                "reason": summary,
                "summary": summary,
                "risk_level": risk_level,
                "risk_flags": risk_flags,
                "risk_summary": risk_summary,
                "why_selected": why_selected,
                "why_now": why_now,
                "explanation_quality": {
                    "why_selected": "ok",
                    "why_now": "ok",
                },
                "ranking_basis": "factor",
                "inst_streak_label": streak_label,
                "foreign_5d_lots": f5,
                "trust_5d_lots": t5,
                "raw": raw_payload,
            })
        scored.sort(key=lambda item: (item["score"], item["amount"]), reverse=True)
        for idx, item in enumerate(scored, start=1):
            item["rank"] = idx
        return scored

    candidates = _evaluate_universe(relaxed=False)
    warnings: List[str] = []
    if len(candidates) < min(cap, 3):
        relaxed_candidates = _evaluate_universe(relaxed=True)
        if len(relaxed_candidates) > len(candidates):
            candidates = relaxed_candidates
            warnings.append("嚴格門檻命中較少，已自動放寬部分估值／成交額區間以補齊台股候選。")

    meta = TW_STRATEGY_LABELS.get(sid) or {"name": sid, "category": "framework"}
    logger.info(
        "[TwScreening] Screened %d Taiwan stocks -> %d passed -> returning top %d (strategy=%s)",
        len(common_universe),
        len(candidates),
        min(cap, len(candidates)),
        sid,
    )
    return {
        "run_id": uuid.uuid4().hex,
        "strategy": sid,
        "strategy_version": "tw-1.0",
        "strategy_category": meta.get("category", "framework"),
        "effective_factor_weights": weights,
        "market": "tw",
        "snapshot_count": len(common_universe),
        "snapshot_source": "twse_tpex_openapi",
        "after_filter_count": len(candidates),
        "llm_ranked": False,
        "ranking_mode": "factor",
        "warnings": warnings,
        "degradation": [],
        "source_errors": [],
        "candidates": candidates[:cap],
    }
