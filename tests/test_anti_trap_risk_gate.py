from __future__ import annotations

from src.services.buy_sell_list_service import build_buy_list, build_sell_list
from src.services.cloud_cockpit_renderer import build_cloud_cockpit_bundle, render_cloud_cockpit_html
from src.services.day_trader_engine import evaluate_risk_gate


def _healthy_inputs():
    return {
        "daily": {"trend_regime": "bull", "down_streak": 0, "bias_ma5": 1.2, "ret_5d_pct": 2.5},
        "entry_info": {"status": "triggered", "primary_setup": "bull_flag"},
        "exit_plan": {"valid": True, "target_r": 2.1, "risk_pct": 3.0},
        "timemachine": {"avg_R": 0.25, "verdict_tier": "strong_target"},
    }


def test_dsa_section5_only_regulatory_alert_blocks_and_excludes_buy_list():
    base = _healthy_inputs()
    # 6199 天品: REGULATORY_ALERT + HIGH_PLEDGE_RISK -> BLOCK (BLOCK > WARN) and BOTH reasons preserved
    rg_6199 = evaluate_risk_gate(
        **base,
        anti_trap={
            "risk_tags": ["REGULATORY_ALERT", "HIGH_PLEDGE_RISK"],
            "severity": "block",
            "risk_data_date": "2026-12-09",
            "pledge_data_date": "2026-11",
            "notice_count_5d": 1,
            "notice_reasons": ["第四款"],
            "director_pledge_ratio": 0.25,
        },
    )
    assert rg_6199["verdict"] == "BLOCK"
    assert any("注意股警戒" in r for r in rg_6199["block_reasons"])
    assert any("董監高質押" in r and "2026-11" in r for r in rg_6199["warn_reasons"])


def test_dsa_section5_non_regulatory_tags_downgrade_to_warn_never_block():
    base = _healthy_inputs()
    # 6782 視陽: RELATED_PLEDGE_RISK -> WARN only
    rg_6782 = evaluate_risk_gate(
        **base,
        anti_trap={
            "risk_tags": ["RELATED_PLEDGE_RISK"],
            "severity": "warn",
            "risk_data_date": "2026-12-09",
            "pledge_data_date": "2026-11",
            "director_pledge_ratio": 0.0,
            "related_pledge_ratio": 0.4307,
        },
    )
    assert rg_6782["verdict"] == "WARN"
    assert rg_6782["block_reasons"] == []
    assert any("關係人高質押" in r and "43.1%" in r for r in rg_6782["warn_reasons"])

    # Multiple WARN tags together (HIGH_PLEDGE_RISK + HIGH_MARGIN_RISK + SUSPECTED_FAKE_FOREIGN)
    # Per Section 5: ONLY REGULATORY_ALERT has veto power -> verdict stays WARN, ALL tags shown!
    rg_multi_warn = evaluate_risk_gate(
        **base,
        anti_trap={
            "risk_tags": ["HIGH_PLEDGE_RISK", "HIGH_MARGIN_RISK", "SUSPECTED_FAKE_FOREIGN"],
            "severity": "warn",
            "risk_data_date": "2026-12-09",
            "pledge_data_date": "2026-11",
            "director_pledge_ratio": 0.25,
            "margin_utilization_rate_pct": 20.08,
        },
    )
    assert rg_multi_warn["verdict"] == "WARN"
    assert rg_multi_warn["block_reasons"] == []
    assert any("董監高質押" in r for r in rg_multi_warn["warn_reasons"])
    assert any("高融資" in r and "20.08%" in r for r in rg_multi_warn["warn_reasons"])
    assert any("疑似假外資拉抬" in r for r in rg_multi_warn["warn_reasons"])


def test_dsa_buy_sell_list_and_cockpit_html_section51():
    item_6199 = {
        "stock_code": "6199.TWO",
        "base_code": "6199",
        "stock_name": "天品",
        "price": 181.5,
        "dt_ma20": 150.0,
        "dt_ma60": 120.0,
        "dt_final_score": 82.0,
        "radar_turnover_m": 1116.0,
        "dt_plan": {"stop": 165.0, "target": 215.0, "target_r": 2.0},
        "dt_risk_verdict": "BLOCK",
        "anti_trap_severity": "block",
        "anti_trap_flags": ["REGULATORY_ALERT", "HIGH_PLEDGE_RISK"],
        "anti_trap_summary": "注意股警戒（第四款）｜董監高質押25.0%（質押：2026-11）",
        "anti_trap_badges": [
            {"key": "trap_reg", "label": "⛔注意股警戒", "tone": "block", "tip": "注意股警戒"},
            {"key": "trap_pledge", "label": "⚠️董監高質押25%", "tone": "warn", "tip": "董監高質押"},
        ],
    }
    item_6782 = {
        "stock_code": "6782.TWO",
        "base_code": "6782",
        "stock_name": "視陽",
        "price": 337.5,
        "dt_ma20": 300.0,
        "dt_ma60": 280.0,
        "dt_final_score": 78.0,
        "radar_turnover_m": 385.0,
        "dt_plan": {"stop": 310.0, "target": 395.0, "target_r": 2.1},
        "dt_risk_verdict": "WARN",
        "anti_trap_severity": "warn",
        "anti_trap_flags": ["RELATED_PLEDGE_RISK"],
        "anti_trap_badges": [
            {"key": "trap_pledge_w", "label": "⚠️關係人質押43%", "tone": "warn", "tip": "關係人高質押 43.07%（2026-11）"},
        ],
    }
    # 6199 (REGULATORY_ALERT -> BLOCK) excluded from buy_list; 6782 (WARN only) retained!
    buys = build_buy_list(
        [item_6199, item_6782],
        san_dao_liu_by_code={"6199.TWO": {"formation": "bull"}, "6782.TWO": {"formation": "bull"}},
        low_zone={"status": "panic_zone", "status_label": "恐慌區"},
    )
    assert [b["stock_code"] for b in buys] == ["6782.TWO"]

    sells = build_sell_list([item_6199])
    assert len(sells) == 1
    assert any("反養套殺高危警戒" in t for t in sells[0]["triggers"])

    wl_dict = {"items": [item_6199, item_6782], "groups": ["自選股1"], "summary": {}}
    cmp_dict = {"all_items": [item_6199, item_6782], "top35": [item_6199, item_6782], "top100": [item_6199, item_6782], "summary": {}}
    bundle = build_cloud_cockpit_bundle(watchlist=wl_dict, comparison=cmp_dict)
    assert bundle["all_items"][0]["anti_trap_severity"] == "block"
    html = render_cloud_cockpit_html(comparison=cmp_dict, watchlist=wl_dict)
    for token in (
        "renderAntiTrapBadges",
        "renderAntiTrapDetailBox",
        "risk-badge-container",
        "b-trap-block",
        "b-trap-warn",
        "資料日期：",
    ):
        assert token in html, f"Missing DSA cockpit token: {token}"
