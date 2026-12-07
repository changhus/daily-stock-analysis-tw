#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Interactive CLI for Taiwan Day-Trader-Skill primary engine (Scanner + Entry + Exit + Time Machine + Risk)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from src.services.day_trader_engine import (
    analyze_stock_live,
    calculate_tw_position_size,
)


def _norm_code(raw: str) -> str:
    s = str(raw or "").strip().upper()
    if s.endswith((".TW", ".TWO")):
        return s
    return f"{s}.TW"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Taiwan Day-Trader-Skill Time Machine & Risk CLI")
    parser.add_argument("codes", nargs="+", help="Taiwan stock codes, e.g. 2330 2379 5425.TWO")
    parser.add_argument("--budget", type=float, default=500000.0, help="Account budget in TWD (default: 500000)")
    parser.add_argument("--max-loss", type=float, default=5000.0, help="Max loss per trade in TWD (default: 5000)")
    parser.add_argument("--replays", type=int, default=10000, help="Time Machine Monte Carlo replays (default: 10000)")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Print raw JSON output")
    args = parser.parse_args(argv)

    out = []
    for raw in args.codes:
        code = _norm_code(raw)
        res = analyze_stock_live(code, replays=args.replays, fetch_intraday=True)
        plan = res.get("exit_plan") or {}
        if plan.get("valid"):
            res["position_size"] = calculate_tw_position_size(
                entry=float(plan["entry"]),
                stop=float(plan["stop"]),
                budget_twd=args.budget,
                max_loss_twd=args.max_loss,
            )
        out.append(res)

    if args.as_json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    for res in out:
        code = res["stock_code"]
        daily = res.get("daily") or {}
        entry = res.get("entry") or {}
        plan = res.get("exit_plan") or {}
        tm = res.get("timemachine") or {}
        risk = res.get("risk_gate") or {}
        sizing = res.get("position_size") or {}
        scoring = res.get("scoring") or {}

        print(f"=== {code} | {risk.get('label')} | {entry.get('status_label')} | 主評分 {scoring.get('final_score')} ({scoring.get('action_label')}) ===")
        print(f"  收盤: {daily.get('close')} ({daily.get('change_pct')}%) | MA5乖離: {daily.get('bias_ma5')}% | RSI14: {daily.get('rsi14')} | 型態: {', '.join(entry.get('all_setup_labels') or ['無'])}")
        if plan.get("valid"):
            print(f"  交易計畫 ({plan.get('flat_by')}): 進場 {plan.get('entry')} | 停損 {plan.get('stop')} (-{plan.get('risk_pct')}%) | 目標 {plan.get('target')} ({plan.get('target_r')}R)")
            print(f"  部位試算 (資金 NT${int(args.budget):,} / 單筆上限 NT${int(args.max_loss):,}): {sizing.get('lots')} 張 {sizing.get('odd_shares')} 股 (投入 NT${sizing.get('notional_twd', 0):,}，觸損約 NT${sizing.get('max_loss_at_stop_twd', 0):,})")
        if tm:
            print(f"  時光機 ({tm.get('mode_label')}): {tm.get('verdict_text')}")
            hist = tm.get("history") or {}
            if hist.get("triggered"):
                print(f"  歷史實測 ({hist.get('sessions')}期): 觸發 {hist.get('triggered')} 次 → 達標 {hist.get('target')} / 停損 {hist.get('stop')} / 到期 {hist.get('close')} (均R {hist.get('avg_R')})")
        if risk.get("block_reasons"):
            print("  ⛔ 攔截理由:", "；".join(risk["block_reasons"]))
        if risk.get("warn_reasons"):
            print("  ⚠️ 警示提醒:", "；".join(risk["warn_reasons"]))
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
