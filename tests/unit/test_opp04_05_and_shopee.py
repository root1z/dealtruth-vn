"""Unit tests for Shopee Affiliate Open GraphQL adapter and OPP_04 + OPP_05 calculators."""

import hashlib
import json

import httpx
import pytest

from dealtruth.adapters.affiliate import build_affiliate_link, build_platform_readiness
from dealtruth.adapters.discovery import parse_product_url
from dealtruth.adapters.shopee_graphql import (
    SHOPEE_AFFILIATE_GRAPHQL_VN_URL,
    build_shopee_graphql_auth_header,
    fetch_shopee_xtra_offers,
    generate_shopee_short_link,
)
from dealtruth.config import Settings
from dealtruth.engine.models import Platform
from dealtruth.notifier.telegram import _parse_vnd_arg
from dealtruth.opp04_05 import OPP04_VERIFIED_TECH_CATALOG, compute_opp05_checkout_optimization


@pytest.mark.asyncio
async def test_shopee_graphql_signature_shortlink_and_xtra_offers() -> None:
    app_id = "1234567890"
    secret = "unit_test_shopee_secret_do_not_leak"
    payload = '{"query":"{test}"}'
    ts = 1765000000

    header = build_shopee_graphql_auth_header(app_id, secret, payload, timestamp=ts)
    expected_sig = hashlib.sha256(f"{app_id}{ts}{payload}{secret}".encode()).hexdigest()
    assert header == f"SHA256 Credential={app_id}, Timestamp={ts}, Signature={expected_sig}"
    assert secret not in header

    captured_requests: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == SHOPEE_AFFILIATE_GRAPHQL_VN_URL
        assert request.headers["Authorization"].startswith(f"SHA256 Credential={app_id},")
        body = json.loads(request.content.decode("utf-8"))
        captured_requests.append(body)
        if "generateShortLink" in body["query"]:
            return httpx.Response(
                200,
                json={"data": {"generateShortLink": {"shortLink": "https://s.shopee.vn/9fDealTruthXtra"}}},
            )
        return httpx.Response(
            200,
            json={
                "data": {
                    "productOfferV2": {
                        "nodes": [
                            {
                                "itemId": "259112233",
                                "productName": "Tai nghe Sony WH-1000XM5 Chính hãng",
                                "shopName": "Sony Official Store",
                                "priceMin": 6490000,
                                "commissionRate": 0.085,
                                "sellerCommissionRate": 0.06,
                                "shopeeCommissionRate": 0.025,
                                "imageUrl": "https://cf.shopee.vn/file/sony.jpg",
                                "productLink": "https://shopee.vn/product/1/259112233",
                                "offerLink": "https://s.shopee.vn/sonyXtra1",
                            }
                        ]
                    }
                }
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_client:
        short = await generate_shopee_short_link(
            app_id,
            secret,
            "https://shopee.vn/Sony-XM5-i.1.259112233",
            sub_ids=["exp_opp04_tech_cpa", "telegram@bot!", ""],
            client=mock_client,
        )
        assert short == "https://s.shopee.vn/9fDealTruthXtra"
        assert captured_requests[0]["variables"]["input"]["subIds"] == [
            "exp_opp04_tech_cpa",
            "telegrambot",
        ]

        offers = await fetch_shopee_xtra_offers(app_id, secret, keyword="sony", limit=5, client=mock_client)
        assert len(offers) == 1
        assert offers[0]["price_min_vnd"] == 6_490_000
        assert offers[0]["seller_commission_rate_pct"] == 6.0
        assert offers[0]["offer_link"] == "https://s.shopee.vn/sonyXtra1"

        link_res = await build_affiliate_link(
            "https://shopee.vn/Sony-XM5-i.1.259112233",
            platform="shopee",
            pub_id="5072843838151560533",
            shopee_aff_app_id=app_id,
            shopee_aff_secret=secret,
            utm_medium="telegram_channel",
            utm_campaign="exp_opp04_tech_cpa",
            utm_content="exp_opp04_tech_cpa",
            call_shortlink_api=True,
            client=mock_client,
        )
        assert link_res.campaign_approved is True
        assert link_res.tracking_mode == "shopee_direct_xtra_graphql"
        assert link_res.short_link == "https://s.shopee.vn/9fDealTruthXtra"

    readiness = build_platform_readiness([], shopee_direct_configured=True)
    shopee_row = next(r for r in readiness if r["platform"] == "shopee")
    assert shopee_row["approved"] is True
    assert shopee_row["campaign_id"] == "shopee_direct_xtra"


def test_opp05_checkout_optimization_math_and_domain_flags() -> None:
    res = compute_opp05_checkout_optimization(
        item_price_vnd=18_990_000,
        installment_months=6,
        installment_conversion_fee_pct=2.5,
        card_cashback_pct=3.0,
        card_cashback_cap_vnd=300_000,
        ewallet_promo_vnd=50_000,
    )
    assert res["recommended_option_id"] == "credit_card_cashback"
    assert res["max_saving_vnd"] == 300_000
    by_id = {o["id"]: o for o in res["options"]}
    assert by_id["ewallet_qr"]["net_outlay_vnd"] == 18_940_000
    assert by_id["credit_card_cashback"]["net_outlay_vnd"] == 18_690_000
    assert by_id["installment_0pct"]["net_outlay_vnd"] == 18_990_000 + round(18_990_000 * 0.025)
    assert by_id["installment_0pct"]["saving_vs_sticker_vnd"] < 0

    assert Settings(public_base_url="").fixed_domain_configured is False
    assert Settings(public_base_url="https://oils-utah-true-assured.trycloudflare.com").fixed_domain_configured is False
    assert Settings(public_base_url="http://localhost:5173").fixed_domain_configured is False
    assert Settings(public_base_url="https://dealtruth.vn").fixed_domain_configured is True


def test_opp04_catalog_urls_and_telegram_vnd_parser() -> None:
    assert len(OPP04_VERIFIED_TECH_CATALOG) == 8
    for spec in OPP04_VERIFIED_TECH_CATALOG:
        parsed = parse_product_url(spec["url"])
        assert parsed.platform == Platform.CELLPHONES
        assert parsed.poll_mode == "worker_24x7"

    assert _parse_vnd_arg("18tr9") == 18_900_000
    assert _parse_vnd_arg("25.290.000đ") == 25_290_000
    assert _parse_vnd_arg("970k") == 970_000
    assert _parse_vnd_arg("", default_vnd=15_000_000) == 15_000_000


def test_ssr_pages_retail_polish_and_day_counts():
    """Verify SSR /cong-cu, /deal/{id}, and /chinh-sach share Retail Utility polish and clean day counts."""
    from dealtruth.api.ssr_pages import (
        render_public_deal_detail_html,
        render_public_policy_html,
        render_public_tools_hub_html,
    )

    tools_html = render_public_tools_hub_html(
        base_url="https://dealtruth.vn",
        tech_deals=[
            {
                "sku_id": 50,
                "title": "Loa Bluetooth JBL Go 4 Chính Hãng",
                "platform": "cellphones",
                "shop_name": "CellphoneS Tech",
                "effective_price_vnd": 990_000,
                "old_normal_price_vnd": None,
                "verdict": "INSUFFICIENT_HISTORY",
                "url": "https://cellphones.com.vn/loa-jbl-go-4.html",
            }
        ],
        opp05_offers=[],
        telegram_channel="@affconsole",
        calc_params={"orig": 22_990_000, "sell": 18_990_000, "old": 19_990_000, "shop_v": 0, "plat_v": 500_000, "cond_v": 500_000},
    )
    assert "#f5efe2" in tools_html.lower()
    assert "Bricolage Grotesque" in tools_html
    assert "Be Vietnam Pro" in tools_html
    assert "radar-compare-link" in tools_html
    assert "foldVi" in tools_html
    assert "Sổ Deal" not in tools_html
    assert "Góc KOC/Publisher" not in tools_html

    deal_html = render_public_deal_detail_html(
        base_url="https://dealtruth.vn",
        sku_detail={
            "sku_info": {
                "sku_id": 50,
                "title": "Loa Bluetooth JBL Go 4",
                "platform": "cellphones",
                "shop_name": "CellphoneS Tech",
                "url": "https://cellphones.com.vn/loa-jbl-go-4.html",
            },
            "analysis": {
                "verdict": "INSUFFICIENT_HISTORY",
                "summary_vi": "Chưa đủ lịch sử (1.78/7 ngày tối thiểu) — đang tích lũy dữ liệu giá hàng ngày.",
                "current_breakdown": {
                    "original_price_vnd": 1_290_000,
                    "selling_price_vnd": 990_000,
                    "effective_public_price_vnd": 990_000,
                    "conditional_promo_price_vnd": 940_000,
                },
                "baseline": {
                    "old_normal_price_vnd": None,
                    "min_90d_price_vnd": 990_000,
                    "clean_observed_days": 1.78,
                },
                "traps": [],
            },
            "cross_shop_quotes": [],
        },
        opp05_offers=[],
        telegram_channel="@affconsole",
    )
    assert "#f5efe2" in deal_html.lower()
    assert "Bricolage Grotesque" in deal_html
    assert "Be Vietnam Pro" in deal_html
    assert "application/ld+json" in deal_html
    assert "(2/7 ngày tối thiểu)" in deal_html
    assert "1.78/7" not in deal_html
    assert "0.0/7" not in deal_html
    assert "Sổ Deal" not in deal_html
    assert "Không phát hiện bẫy bơm giá ảo" not in deal_html
    assert "Mô Tả &amp; Thông Số Sản Phẩm" not in deal_html

    deal_with_desc_html = render_public_deal_detail_html(
        base_url="https://dealtruth.vn",
        sku_detail={
            "sku_info": {
                "sku_id": 50,
                "title": "Loa Bluetooth JBL Go 4",
                "platform": "cellphones",
                "shop_name": "CellphoneS Tech",
                "url": "https://cellphones.com.vn/loa-jbl-go-4.html",
                "description": "Loa <script>alert(1)</script> JBL Go 4 pin 7 giờ chống nước IP67.",
                "specs": [{"label": "Thương hiệu", "value": "JBL <Pro>"}],
            },
            "analysis": None,
            "cross_shop_quotes": [],
        },
        opp05_offers=[],
        telegram_channel="@affconsole",
    )
    assert "Mô Tả &amp; Thông Số Sản Phẩm" in deal_with_desc_html
    assert "<script>alert(1)</script>" not in deal_with_desc_html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in deal_with_desc_html
    assert "JBL &lt;Pro&gt;" in deal_with_desc_html

    policy_html = render_public_policy_html(
        base_url="https://dealtruth.vn",
        telegram_channel="@affconsole",
    )
    assert "#f5efe2" in policy_html.lower()
    assert "Bricolage Grotesque" in policy_html
    assert "Be Vietnam Pro" in policy_html
    assert "Affiliate Disclosure" in policy_html
    assert "2345/QĐ-NHNN" in policy_html
    assert "Sổ Deal" not in policy_html
