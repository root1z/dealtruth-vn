"""Unit tests for affiliate unit economics simulator, gates, AccessTrade order grouping, and DB column migration."""

import sqlite3
from pathlib import Path

import httpx
from sqlalchemy import inspect, text

from dealtruth.adapters.affiliate import fetch_accesstrade_orders
from dealtruth.affiliate_economics import (
    NicheScenarioInput,
    compute_cap_impact_comparison,
    compute_scenario_metrics,
    evaluate_viability_gates,
    load_competitor_benchmark,
    run_affiliate_economics_model,
)
from dealtruth.db.session import create_db_engine, init_db


def test_shopee_cap_vs_uncapped_and_break_even_math() -> None:
    capped_case = NicheScenarioInput(
        niche_id="shopee_capped",
        niche_label_vi="Shopee Cap",
        scenario="base",
        aov_vnd=3_000_000,
        commission_rate=0.025,
        commission_cap_vnd=35_000,
        cpa_payout_vnd=None,
        raw_cvr=0.04,
        attribution_retention=0.5,
        cancel_rate=0.2,
        pit_tax_rate=0.10,
        fixed_monthly_cost_vnd=250_000,
    )
    capped_m = compute_scenario_metrics(capped_case)
    assert capped_m["uncapped_gross_comm_per_order_vnd"] == 75_000
    assert capped_m["gross_comm_per_order_vnd"] == 35_000
    assert capped_m["cap_hit"] is True
    # eff_cvr = 0.04 * 0.5 * 0.8 = 0.016 (1.6%)
    assert capped_m["effective_cvr_pct"] == 1.6
    # gross_epc = 35_000 * 0.016 = 560; net_epc = 560 * 0.9 = 504.0
    assert capped_m["net_epc_vnd"] == 504.0
    assert capped_m["clicks_daily_10m"] > 600

    uncapped_case = NicheScenarioInput(
        niche_id="xtra_uncapped",
        niche_label_vi="XTRA Uncapped",
        scenario="base",
        aov_vnd=3_000_000,
        commission_rate=0.025,
        commission_cap_vnd=None,
        cpa_payout_vnd=None,
        raw_cvr=0.04,
        attribution_retention=0.5,
        cancel_rate=0.2,
        pit_tax_rate=0.10,
        fixed_monthly_cost_vnd=250_000,
    )
    uncapped_m = compute_scenario_metrics(uncapped_case)
    assert uncapped_m["gross_comm_per_order_vnd"] == 75_000
    assert uncapped_m["cap_hit"] is False
    assert uncapped_m["net_epc_vnd"] == 1080.0

    cap_cmp = compute_cap_impact_comparison()
    assert cap_cmp["lost_commission_vnd"] == 40_000
    assert cap_cmp["commission_loss_pct"] == 53.3


def test_evaluate_viability_gates_all_outcomes() -> None:
    collecting = evaluate_viability_gates(
        total_clicks=45,
        approved_epc_vnd=900.0,
        effective_cvr_pct=4.0,
        approval_rate_pct=90.0,
        has_major_platform_approved=True,
    )
    assert collecting["verdict"] == "COLLECTING_DATA"

    go = evaluate_viability_gates(
        total_clicks=450,
        approved_epc_vnd=620.0,
        effective_cvr_pct=2.5,
        approval_rate_pct=82.0,
        has_major_platform_approved=True,
        weekly_growth_pct=22.0,
    )
    assert go["verdict"] == "GO"

    pivot_leak = evaluate_viability_gates(
        total_clicks=500,
        approved_epc_vnd=120.0,
        effective_cvr_pct=0.5,
        approval_rate_pct=80.0,
        has_major_platform_approved=True,
    )
    assert pivot_leak["verdict"] == "PIVOT"

    stop = evaluate_viability_gates(
        total_clicks=500,
        approved_epc_vnd=150.0,
        effective_cvr_pct=1.8,
        approval_rate_pct=80.0,
        has_major_platform_approved=True,
    )
    assert stop["verdict"] == "STOP"


def test_competitor_yaml_and_full_economics_model() -> None:
    yaml_path = Path("research/competitor_benchmark.yaml")
    bench = load_competitor_benchmark(yaml_path)
    assert len(bench["competitors"]) == 5
    assert bench["vn_market_context"]["gmv_2025_billion_vnd"] == 429700

    model = run_affiliate_economics_model(yaml_path)
    assert len(model["niches"]) == 4
    assert len(model["hypotheses"]) == 6
    assert len(model["sensitivity_grid"]) == 9


async def test_fetch_accesstrade_orders_aggregates_by_experiment() -> None:
    sample_payload = {
        "data": [
            {
                "order_id": "ORD-A1",
                "merchant": "cellphones_cps",
                "status": 1,
                "billing": 2_000_000,
                "pub_commission": 50_000,
                "utm_source": "dealtruth",
                "utm_campaign": "exp_audit_card",
                "utm_content": "exp_audit_card",
                "sales_time": "2026-12-06T12:00:00Z",
            },
            {
                "order_id": "ORD-P1",
                "merchant": "tiktok_cps",
                "status": 0,
                "billing": 300_000,
                "pub_commission": 25_000,
                "utm_source": "dealtruth",
                "utm_campaign": "exp_voucher_plain",
                "utm_content": "exp_voucher_plain",
                "sales_time": "2026-12-06T13:00:00Z",
            },
        ]
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=sample_payload)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        res = await fetch_accesstrade_orders("dummy-at-key", days=14, client=client)

    assert res["approved_orders"] == 1
    assert res["pending_orders"] == 1
    assert res["by_experiment_orders"]["exp_audit_card"]["approved_commission_vnd"] == 50_000
    assert res["by_experiment_orders"]["exp_voucher_plain"]["pending_commission_vnd"] == 25_000
    assert res["recent_orders"][0]["utm_content"] == "exp_audit_card"


async def test_init_db_migrates_legacy_affiliate_clicks_columns(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.db"
    con = sqlite3.connect(db_path)
    con.execute(
        """
        CREATE TABLE affiliate_clicks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            click_code VARCHAR(24) NOT NULL UNIQUE,
            platform VARCHAR(32) NOT NULL,
            source_channel VARCHAR(32) NOT NULL DEFAULT 'web',
            title VARCHAR(512) NOT NULL DEFAULT '',
            target_url VARCHAR(1024) NOT NULL,
            affiliate_url VARCHAR(1536) NOT NULL,
            short_link VARCHAR(512) NOT NULL DEFAULT '',
            tracking_mode VARCHAR(48) NOT NULL DEFAULT 'direct_unmonetized',
            voucher_code VARCHAR(64) NOT NULL DEFAULT '',
            utm_campaign VARCHAR(128) NOT NULL DEFAULT '',
            click_count INTEGER NOT NULL DEFAULT 0,
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            last_clicked_at DATETIME
        )
        """
    )
    con.execute(
        """
        INSERT INTO affiliate_clicks (click_code, platform, target_url, affiliate_url, click_count)
        VALUES ('LEGACY123', 'cellphones', 'https://cellphones.com.vn/a.html', 'https://go.isclix.com/x', 4)
        """
    )
    con.commit()
    con.close()

    engine = create_db_engine(f"sqlite:///{db_path}")
    try:
        await init_db(engine)
        await init_db(engine)  # verify second call stays idempotent
        async with engine.connect() as conn:
            col_names = await conn.run_sync(
                lambda sc: {c["name"] for c in inspect(sc).get_columns("affiliate_clicks")}
            )
            assert "experiment_group" in col_names
            assert "is_golden_hour" in col_names
            row = (
                await conn.execute(
                    text(
                        "SELECT click_code, click_count, experiment_group, is_golden_hour "
                        "FROM affiliate_clicks WHERE click_code = 'LEGACY123'"
                    )
                )
            ).one()
            assert row.click_count == 4
            assert row.experiment_group == "organic"
            assert bool(row.is_golden_hour) is False
    finally:
        await engine.dispose()
