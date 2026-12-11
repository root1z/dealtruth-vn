"""Unit tests for product URL parsing, SSRF guardrails, Tiki discovery, and retail HTML fallback."""

from datetime import UTC, datetime

import pytest

from dealtruth.adapters.base import AdapterSkuPayload, FetchStatus
from dealtruth.adapters.discovery import (
    DiscoveredProduct,
    extract_pack_info,
    filter_relevant_compare_items,
    infer_category_from_query,
    parse_fptshop_search_html,
    parse_lazada_search_results,
    parse_product_url,
    parse_tiki_search_results,
    select_primary_tiki_sku,
)
from dealtruth.adapters.retail_vn import parse_retail_html
from dealtruth.engine.models import Platform, PriceObservation, SourceType


@pytest.mark.parametrize(
    ("url", "expected_platform", "expected_item", "expected_sku", "expected_mode"),
    [
        (
            "https://tiki.vn/tai-nghe-apple-airpods-4-p276117054.html?spid=276117055#top",
            Platform.TIKI,
            "276117054",
            "276117055",
            "worker_24x7",
        ),
        (
            "https://tiki.vn/p194503421.html",
            Platform.TIKI,
            "194503421",
            None,
            "worker_24x7",
        ),
        (
            "https://cellphones.com.vn/apple-airpods-5.html",
            Platform.CELLPHONES,
            "apple-airpods-5",
            None,
            "worker_24x7",
        ),
        (
            "https://www.thegioididong.com/tai-nghe/airpods-5",
            Platform.TGDD,
            "airpods-5",
            None,
            "worker_24x7",
        ),
        (
            "https://fptshop.com.vn/phu-kien/tai-nghe-airpods-5",
            Platform.FPTSHOP,
            "tai-nghe-airpods-5",
            None,
            "worker_24x7",
        ),
        (
            "https://shopee.vn/Tai-nghe-Apple-i.88201679.25912345678",
            Platform.SHOPEE,
            "88201679.25912345678",
            None,
            "extension_only",
        ),
        (
            "https://www.lazada.vn/products/kem-chong-nang-i123456789-s456789.html",
            Platform.LAZADA,
            "i123456789",
            None,
            "extension_only",
        ),
        (
            "https://shop.tiktok.com/view/product/1729845123456789",
            Platform.TIKTOK_SHOP,
            "1729845123456789",
            None,
            "extension_only",
        ),
    ],
)
def test_parse_product_url_supported_platforms(
    url: str,
    expected_platform: Platform,
    expected_item: str,
    expected_sku: str | None,
    expected_mode: str,
):
    parsed = parse_product_url(url)
    assert parsed.platform == expected_platform
    assert parsed.platform_item_id == expected_item
    assert parsed.platform_sku_id == expected_sku
    assert parsed.poll_mode == expected_mode
    assert "#" not in parsed.normalized_url


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://127.0.0.1:8000/api/v1/watchlist",
        "http://169.254.169.254/latest/meta-data",
        "https://evil.com/tiki.vn/item-p12345.html",
        "https://faketiki.vn/item-p12345.html",
        "javascript:alert(1)",
        "https://tiki.vn/khong-co-id",
    ],
)
def test_parse_product_url_rejects_ssrf_and_invalid(bad_url: str):
    with pytest.raises(ValueError):
        parse_product_url(bad_url)


def test_parse_tiki_search_results_and_primary_sku_selection():
    items = parse_tiki_search_results(
        {
            "data": [
                {
                    "id": 1001,
                    "name": "AirPods 5 Chính hãng",
                    "price": 3_490_000,
                    "original_price": 4_190_000,
                    "seller_name": "Tiki Trading",
                    "url_path": "airpods-5-p1001.html?spid=1002",
                    "quantity_sold": {"value": 45},
                    "rating_average": 4.9,
                },
                {"id": 1002, "name": "Zero price row", "price": 0},
            ]
        },
        category="tech_appliance",
    )
    assert len(items) == 1
    assert items[0].is_official_mall is True
    assert items[0].discount_rate_pct == 17
    assert items[0].url == "https://tiki.vn/airpods-5-p1001.html?spid=1002"

    now = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
    skus = [
        AdapterSkuPayload(
            platform=Platform.TIKI,
            platform_item_id="1001",
            platform_sku_id="sku-oos",
            sku_name="Trắng (Hết)",
            title="AirPods",
            shop_id="1",
            shop_name="Tiki Trading",
            is_official_mall=True,
            url="https://tiki.vn/p1001.html",
            observation=PriceObservation(
                valid_from=now, original_price_vnd=4_000_000, selling_price_vnd=3_500_000, stock_status="out_of_stock"
            ),
        ),
        AdapterSkuPayload(
            platform=Platform.TIKI,
            platform_item_id="1001",
            platform_sku_id="sku-in",
            sku_name="Đen",
            title="AirPods",
            shop_id="1",
            shop_name="Tiki Trading",
            is_official_mall=True,
            url="https://tiki.vn/p1001.html",
            observation=PriceObservation(
                valid_from=now, original_price_vnd=4_000_000, selling_price_vnd=3_490_000, stock_status="in_stock"
            ),
        ),
    ]
    assert select_primary_tiki_sku(skus).platform_sku_id == "sku-in"
    assert select_primary_tiki_sku(skus, preferred_sku_id="sku-oos").platform_sku_id == "sku-oos"


def test_parse_retail_html_del_and_line_through_fallback():
    html_del = """
    <html><body>
      <script type="application/ld+json">
        {"@type": "Product", "name": "AirPods 5", "offers": {"price": "3590000"}}
      </script>
      <del class="text-neutral-400">3.790.000đ</del>
    </body></html>
    """
    res = parse_retail_html(Platform.CELLPHONES, html_del, "https://cellphones.com.vn/airpods-5.html", "airpods-5")
    assert res.status == FetchStatus.OK
    assert res.skus[0].observation.selling_price_vnd == 3_590_000
    assert res.skus[0].observation.original_price_vnd == 3_790_000

    # Implausible >2.5x del tag (e.g., combo bundle price) must be ignored
    html_implausible = """
    <html><body>
      <script type="application/ld+json">
        {"@type": "Product", "name": "Cáp sạc", "offers": {"price": "200000"}}
      </script>
      <span class="line-through">9.990.000đ</span>
      <span class="line-through">250.000đ</span>
    </body></html>
    """
    res2 = parse_retail_html(Platform.FPTSHOP, html_implausible, "https://fptshop.com.vn/cap", "cap")
    assert res2.skus[0].observation.original_price_vnd == 250_000
    assert res2.skus[0].observation.source_type == SourceType.WORKER_HTML


def test_pack_info_category_inference_lazada_and_fptshop_parsers():
    assert infer_category_from_query("sữa TH true milk") == "cosmetics_fmcg"
    assert infer_category_from_query("AirPods 5") == "tech_appliance"

    assert extract_pack_info("Thùng 48 hộp sữa tươi TH True Milk 180ml") == (48.0, "hộp (180ml)")
    assert extract_pack_info("Thùng 12 hộp sữa tươi TH True Milk 1L") == (12.0, "hộp (1L)")
    assert extract_pack_info("Lốc 4 hộp sữa TH true MILK 180ml") == (4.0, "hộp (180ml)")
    assert extract_pack_info("Tai nghe Sony WH-1000XM5") == (1.0, "sản phẩm")

    laz_items = parse_lazada_search_results(
        {
            "mods": {
                "listItems": [
                    {
                        "itemId": "1663170016",
                        "name": "Thùng 48 hộp sữa tươi tiệt trùng TH True Milk 180ml",
                        "price": "628022",
                        "originalPrice": "634366",
                        "discount": "1% Off",
                        "sellerName": "TH true mart",
                        "itemUrl": "//www.lazada.vn/products/pdp-i1663170016.html?skuId=7354",
                        "itemSoldCntShow": "1.2K sold",
                        "ratingScore": "4.9",
                        "icons": [
                            {"bizType": "lazMall"},
                            {"bizType": "Freeshipping"},
                            {"bizType": "campaign"},
                        ],
                    }
                ]
            }
        },
        category="cosmetics_fmcg",
    )
    assert len(laz_items) == 1
    laz = laz_items[0]
    assert laz.platform == Platform.LAZADA
    assert laz.url == "https://www.lazada.vn/products/pdp-i1663170016.html"
    assert laz.is_official_mall is True
    assert laz.has_freeship is True
    assert laz.quantity_sold == 1200
    assert laz.pack_quantity == 48.0
    assert laz.unit_label == "hộp (180ml)"
    assert laz.unit_price_vnd == round(628022 / 48)
    assert "LazMall" in laz.promo_badges
    assert "Freeship" in laz.promo_badges

    fpt_html = """
    <html><body>
      <a href="/tin-tuc/airpods-review">4.000.000đ Review</a>
      <a href="/phu-kien/tai-nghe-airpods-5" aria-label="Tai nghe AirPods 5" title="Tai nghe AirPods 5">
        <span>3.799.000đ - 6 % 3.570.000đ Giảm 229.000đ Tai nghe AirPods 5</span>
      </a>
    </body></html>
    """
    fpt_items = parse_fptshop_search_html(fpt_html, category="tech_appliance")
    assert len(fpt_items) == 1
    fpt = fpt_items[0]
    assert fpt.platform == Platform.FPTSHOP
    assert fpt.title == "Tai nghe AirPods 5"
    assert fpt.original_price_vnd == 3_799_000
    assert fpt.selling_price_vnd == 3_570_000
    assert fpt.discount_rate_pct == 6
    assert "Giảm trực tiếp 229.000đ" in fpt.promo_badges


def _make_dp(item_id: str, title: str, price_vnd: int, platform: Platform = Platform.TIKI) -> DiscoveredProduct:
    return DiscoveredProduct(
        platform=platform,
        platform_item_id=item_id,
        title=title,
        url=f"https://example.com/{item_id}",
        shop_name="Official Store",
        is_official_mall=True,
        selling_price_vnd=price_vnd,
        original_price_vnd=price_vnd,
        discount_rate_pct=0,
        rating_average=4.9,
        quantity_sold=10,
        thumbnail_url="",
        category="tech_appliance",
        effective_price_vnd=price_vnd,
    )


def test_filter_relevant_compare_items_strips_accessories_and_outliers():
    mac_items = [
        _make_dp("1", "Bàn phím tiếng Việt dành cho MacBook Air M3", 487_831),
        _make_dp("2", "Ốp lưng Hard Shell MacBook Air M3 13 inch", 250_000),
        _make_dp("3", "MacBook Air M3 13 inch Mô hình trưng bày", 1_500_000),
        _make_dp("4", "Apple MacBook Air M3 13 inch 16GB/256GB", 24_990_000, Platform.FPTSHOP),
        _make_dp("5", "Apple MacBook Air M3 15 inch 24GB/512GB", 34_890_000, Platform.FPTSHOP),
    ]
    kept, dropped = filter_relevant_compare_items("MacBook Air M3", mac_items)
    assert dropped == 3
    assert [it.platform_item_id for it in kept] == ["4", "5"]

    airpods_items = [
        _make_dp("10", "Nút tai nghe AirPods Pro 2 silicone", 65_000),
        _make_dp("11", "Tai nghe Apple AirPods Pro 2 USB-C", 5_490_000),
    ]
    kept_ap, dropped_ap = filter_relevant_compare_items("AirPods Pro 2", airpods_items)
    assert dropped_ap == 1
    assert [it.platform_item_id for it in kept_ap] == ["11"]

    explicit_acc, dropped_acc = filter_relevant_compare_items("bàn phím macbook", mac_items[:2])
    assert dropped_acc == 0
    assert len(explicit_acc) == 2

