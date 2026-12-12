"""Unit tests for AccessTrade affiliate utilities, SSRF host checks, and Telegram formatting."""

from types import SimpleNamespace

from dealtruth.adapters import affiliate as aff_mod
from dealtruth.notifier.telegram import (
    extract_first_url,
    format_affiliate_posts,
    format_voucher_roundup_post,
)


def test_allowed_commerce_hosts_and_ssrf_rejection() -> None:
    assert aff_mod.is_allowed_commerce_host("shopee.vn") is True
    assert aff_mod.is_allowed_commerce_host("s.shopee.vn") is True
    assert aff_mod.is_allowed_commerce_host("tiki.vn") is True
    assert aff_mod.is_allowed_commerce_host("www.lazada.vn") is True
    assert aff_mod.is_allowed_commerce_host("shop.tiktok.com") is True
    assert aff_mod.is_allowed_commerce_host("cellphones.com.vn") is True
    assert aff_mod.is_allowed_commerce_host("fptshop.com.vn") is True
    assert aff_mod.is_allowed_commerce_host("www.thegioididong.com") is True

    assert aff_mod.is_allowed_commerce_host("127.0.0.1") is False
    assert aff_mod.is_allowed_commerce_host("169.254.169.254") is False
    assert aff_mod.is_allowed_commerce_host("localhost") is False
    assert aff_mod.is_allowed_commerce_host("evil.com") is False
    assert aff_mod.is_allowed_commerce_host("fakeshopee.vn") is False
    assert aff_mod.is_allowed_commerce_host("") is False


def test_map_campaign_to_platform() -> None:
    assert (
        aff_mod.map_campaign_to_platform(
            "shopeepay_cpr",
            "[ShopeePay] Shopee Pay CPR Shoppe",
            "https://motaikhoanspp.caiapp.online",
        )
        == "other"
    )
    assert aff_mod.map_campaign_to_platform("cellphones_cps", "CellphoneS", "https://cellphones.com.vn/") == "cellphones"
    assert aff_mod.map_campaign_to_platform("tiktok_cps", "TIKTOK SHOP CPS", "https://www.tiktok.com/") == "tiktok_shop"
    assert aff_mod.map_campaign_to_platform("lazada_ph", "Lazada Philippines", "https://www.lazada.com.ph/") == "other"
    assert aff_mod.map_campaign_to_platform("shopee", "Shopee VN", "https://shopee.vn") == "shopee"
    assert aff_mod.map_campaign_to_platform("tikivn", "Tiki", "https://tiki.vn") == "tiki"


def test_build_deeplink_and_title_extraction() -> None:
    deep = aff_mod.build_deeplink_url(
        "https://shopee.vn/item-1",
        "5072843838151560533",
        campaign_id="6259155740535091857",
        utm_medium="bot",
        utm_campaign="airpods",
    )
    assert deep.startswith("https://go.isclix.com/deep_link/5072843838151560533/6259155740535091857?")
    assert "utm_medium=bot" in deep
    assert "utm_campaign=airpods" in deep
    assert "https%3A%2F%2Fshopee.vn%2Fitem-1" in deep

    assert aff_mod.build_deeplink_url("https://tiki.vn/a", "") == "https://tiki.vn/a"

    assert (
        aff_mod.extract_title_from_url_slug("https://shopee.vn/Loa-Bluetooth-JBL-Go-4-i.88201679.25912345678")
        == "Loa Bluetooth JBL Go 4"
    )
    assert (
        aff_mod.extract_title_from_url_slug("https://www.lazada.vn/products/sua-tuoi-th-true-milk-i1663-s789.html")
        == "Sua tuoi th true milk"
    )


async def test_build_affiliate_link_modes(monkeypatch) -> None:
    async def fake_create_product_link(*args, **kwargs):
        return (
            "https://go.isclix.com/deep_link/5072843838151560533/6259155740535091857?url=...",
            "https://shorten.asia/abc123",
        )

    monkeypatch.setattr(aff_mod, "create_accesstrade_product_link", fake_create_product_link)

    res_short = await aff_mod.build_affiliate_link(
        "https://cellphones.com.vn/airpods-4.html",
        platform="cellphones",
        pub_id="5072843838151560533",
        api_key="dummy-key",
        approved_campaign_id="6259155740535091857",
        call_shortlink_api=True,
    )
    assert res_short.tracking_mode == "accesstrade_approved_shortlink"
    assert res_short.short_link == "https://shorten.asia/abc123"
    assert res_short.campaign_approved is True
    assert res_short.warning_vi == ""

    res_fallback = await aff_mod.build_affiliate_link(
        "https://shopee.vn/item-i.1.2",
        platform="shopee",
        pub_id="5072843838151560533",
        api_key="dummy-key",
        approved_campaign_id="",
        call_shortlink_api=True,
    )
    assert res_fallback.tracking_mode == "accesstrade_deeplink_fallback"
    assert res_fallback.campaign_approved is False
    assert "pub2.accesstrade.vn" in res_fallback.warning_vi

    res_unconf = await aff_mod.build_affiliate_link(
        "https://tiki.vn/item-p1.html",
        platform="tiki",
        pub_id="",
    )
    assert res_unconf.tracking_mode == "direct_unmonetized"
    assert res_unconf.affiliate_url == "https://tiki.vn/item-p1.html"


def test_telegram_post_formatters_and_url_extraction() -> None:
    assert (
        extract_first_url("Cho xin mã con này với https://vn.shp.ee/abcd123, cảm ơn ad!")
        == "https://vn.shp.ee/abcd123"
    )
    assert extract_first_url("/tim loa jbl") is None

    tg_post, fb_post = format_affiliate_posts(
        title="Loa JBL Go 4",
        platform="tiki",
        shop_name="Long Hưng Official Store",
        selling_price_vnd=1_160_000,
        effective_price_vnd=1_060_000,
        voucher_discount_vnd=100_000,
        matched_vouchers=[{"code": "ER8Z4NMG28", "label": "Shop giảm -100.000đ [ER8Z4NMG28]"}],
        buy_link="https://shorten.asia/jblgo4",
        original_price_vnd=1_290_000,
    )
    assert "1.060.000đ" in tg_post
    assert "ER8Z4NMG28" in tg_post
    assert "https://shorten.asia/jblgo4" in tg_post
    assert "ER8Z4NMG28" in fb_post
    assert "https://shorten.asia/jblgo4" in fb_post

    roundup = format_voucher_roundup_post(
        vouchers=[
            SimpleNamespace(
                platform="shopee",
                coupon_code="SP50K",
                min_spend_vnd=300_000,
                discount_type="fixed_vnd",
                discount_value=50_000,
                max_discount_vnd=None,
                shop_name="Shopee",
                aff_link="https://go.isclix.com/deep_link/123",
                link="",
            )
        ],
        genuine_deals=[
            {
                "platform": "tiki",
                "title": "Sữa TH True Milk",
                "effective_price_vnd": 380_000,
                "delta_pct": -14.2,
                "buy_link": "https://go.isclix.com/deep_link/tiki-1",
            }
        ],
        heading="KÈO GIỜ VÀNG",
    )
    assert "KÈO GIỜ VÀNG" in roundup
    assert "SP50K" in roundup
    assert "Sữa TH True Milk" in roundup


def test_resolve_tracked_buy_link_prefers_go_path_when_public_base_url_set() -> None:
    assert (
        aff_mod.resolve_tracked_buy_link(
            "https://dealtruth.example.com/",
            tracked_go_path="/go/abc12345",
            short_link="https://shorten.asia/abc123",
            affiliate_url="https://go.isclix.com/deep_link/123",
        )
        == "https://dealtruth.example.com/go/abc12345"
    )
    assert (
        aff_mod.resolve_tracked_buy_link(
            "",
            tracked_go_path="/go/abc12345",
            short_link="https://shorten.asia/abc123",
            affiliate_url="https://go.isclix.com/deep_link/123",
        )
        == "https://shorten.asia/abc123"
    )
    assert (
        aff_mod.resolve_tracked_buy_link(
            "   ",
            tracked_go_path="/go/abc12345",
            short_link="   ",
            affiliate_url="https://go.isclix.com/deep_link/123",
        )
        == "https://go.isclix.com/deep_link/123"
    )
    assert (
        aff_mod.resolve_tracked_buy_link(
            "dealtruth.vn",
            tracked_go_path="/go/abc12345",
            short_link="https://shorten.asia/abc123",
            affiliate_url="https://go.isclix.com/deep_link/123",
        )
        == "https://shorten.asia/abc123"
    )


def test_slug_helpers_ignore_numeric_only_paths_and_strip_tracking_params() -> None:
    assert (
        aff_mod.extract_title_from_url_slug("https://shopee.vn/product/277366270/12920723865")
        == "shopee.vn"
    )
    assert aff_mod.extract_product_slug_query("https://shopee.vn/product/277366270/12920723865") == ""
    assert (
        aff_mod.extract_product_slug_query(
            "https://shopee.vn/Loa-Bluetooth-JBL-Go-4-i.88201679.25912345678"
        )
        == "Loa Bluetooth JBL Go 4"
    )
    assert (
        aff_mod.strip_tracking_query_params(
            "https://shopee.vn/product/277366270/12920723865?d_id=1157d&uls_trackid=57bg&utm_content=abc"
        )
        == "https://shopee.vn/product/277366270/12920723865"
    )
    assert (
        aff_mod.strip_tracking_query_params(
            "https://tiki.vn/tai-nghe-p12345.html?spid=9988&utm_source=zalo"
        )
        == "https://tiki.vn/tai-nghe-p12345.html?spid=9988"
    )


def test_select_vouchers_without_price_prioritizes_official_high_value_and_prefixes_shop() -> None:
    from types import SimpleNamespace

    vouchers = [
        SimpleNamespace(
            platform="shopee",
            scope="shop_public",
            shop_name="Shop Lẻ Giá Rẻ",
            shop_name_norm="shop le gia re",
            coupon_code="MINI5K",
            title="[Shop Lẻ Giá Rẻ]-Giảm 5,000 VNĐ cho đơn tối thiểu 99,000 VNĐ",
            discount_type="fixed_vnd",
            discount_value=5_000.0,
            max_discount_vnd=5_000,
            min_spend_vnd=99_000,
            category_hint="all",
            aff_link="https://go.isclix.com/deep_link/1",
            link="",
            end_time="2026-12-31",
        ),
        SimpleNamespace(
            platform="shopee",
            scope="shop_public",
            shop_name="Kangaroo Official Store",
            shop_name_norm="kangaroo official store",
            coupon_code="KANGA500",
            title="[Kangaroo Official Store]-Giảm 10%-tối đa 500,000 VNĐ cho đơn tối thiểu 2,000,000 VNĐ",
            discount_type="percent",
            discount_value=10.0,
            max_discount_vnd=500_000,
            min_spend_vnd=2_000_000,
            category_hint="all",
            aff_link="https://go.isclix.com/deep_link/2",
            link="",
            end_time="2026-12-31",
        ),
    ]
    hints = aff_mod.select_vouchers_without_price("shopee", "", "all", vouchers, limit=2)
    assert [h["code"] for h in hints] == ["KANGA500", "MINI5K"]
    assert hints[0]["label"].startswith("[Kangaroo Official Store]")


def test_extract_product_slug_query_strips_bare_id_only_paths_and_select_vouchers_respects_category() -> None:
    assert aff_mod.extract_product_slug_query("https://www.lazada.vn/products/i99887766.html") == ""
    assert (
        aff_mod.extract_product_slug_query("https://www.lazada.vn/products/i99887766-s112233.html")
        == ""
    )
    assert aff_mod.extract_product_slug_query("https://tiki.vn/p276117999.html") == ""

    def _mk(code: str, shop: str, cat: str, val: float) -> SimpleNamespace:
        return SimpleNamespace(
            platform="shopee",
            scope="shop_public",
            shop_name=shop,
            shop_name_norm=shop.lower(),
            coupon_code=code,
            title=f"[{shop}] Giảm {int(val):,}đ",
            discount_type="fixed_vnd",
            discount_value=val,
            max_discount_vnd=int(val),
            min_spend_vnd=500_000,
            category_hint=cat,
            aff_link="https://go.isclix.com/deep_link/9",
            link="",
            end_time="2026-12-31",
        )

    tech_official_500k = _mk("TECH500", "Huawei Official Store", "tech_appliance", 500_000.0)
    all_official_100k = _mk("ALL100", "General Official Store", "all", 100_000.0)
    fmcg_official_80k = _mk("FMCG80", "Beauty Official Store", "cosmetics_fmcg", 80_000.0)

    picked = aff_mod.select_vouchers_without_price(
        "shopee",
        "",
        "cosmetics_fmcg",
        [tech_official_500k, all_official_100k, fmcg_official_80k],
        limit=3,
    )
    assert [h["code"] for h in picked] == ["FMCG80", "ALL100"]


