"""Integration tests for Tiki v2 JSON, Retail HTML/JSON-LD/Next.js, WAF detection, and Backfill."""

from datetime import UTC, datetime

from dealtruth.adapters.backfill import parse_backfill_csv, parse_backfill_records
from dealtruth.adapters.base import FetchStatus, is_waf_challenge
from dealtruth.adapters.retail_vn import parse_retail_html
from dealtruth.adapters.tiki import parse_tiki_product_json
from dealtruth.engine.models import Platform, SourceType


def test_tiki_v2_configurable_variants_parsing():
    now = datetime(2026, 12, 12, 0, 0, tzinfo=UTC)
    payload = {
        "id": 276118815,
        "name": "Tai nghe Apple AirPods 4 ANC",
        "url_path": "tai-nghe-apple-airpods-4-p276118815.html",
        "current_seller": {"id": 1, "name": "Tiki Trading", "is_best_store": True},
        "inventory_status": "available",
        "vouchers": [
            {"coupon_code": "TIKI100K", "short_description": "Giảm 100k", "discount_amount": 100000, "min_order_value": 2000000}
        ],
        "configurable_products": [
            {
                "id": 276118816,
                "sku": "AP4-STD",
                "name": "AirPods 4 Bản Thường",
                "price": 3290000,
                "list_price": 3490000,
                "option_attributes": [{"code": "edition", "value": "Bản Thường"}],
                "inventory_status": "available",
            },
            {
                "id": 276118817,
                "sku": "AP4-ANC",
                "name": "AirPods 4 Chống Ồn",
                "price": 4190000,
                "list_price": 4790000,
                "option_attributes": [{"code": "edition", "value": "Chống Ồn ANC"}],
                "inventory_status": "available",
            },
        ],
    }
    res = parse_tiki_product_json(payload, now_ts=now)
    assert res.status == FetchStatus.OK
    assert len(res.skus) == 2
    assert res.skus[0].platform_sku_id == "276118816"
    assert res.skus[1].observation.selling_price_vnd == 4_190_000
    assert res.skus[1].observation.public_vouchers[0].code == "TIKI100K"


def test_retail_html_jsonld_separates_conditional_promos_and_gifts():
    now = datetime(2026, 12, 12, 0, 0, tzinfo=UTC)
    html = """
    <html>
      <head>
        <script type="application/ld+json">
          {
            "@context": "https://schema.org/",
            "@type": "Product",
            "name": "Samsung Galaxy S24 Ultra 256GB",
            "sku": "S24U-256",
            "offers": {
              "@type": "Offer",
              "priceCurrency": "VND",
              "price": "26990000",
              "availability": "https://schema.org/InStock"
            }
          }
        </script>
      </head>
      <body>
        <h1>Samsung Galaxy S24 Ultra 256GB</h1>
        <span class="product__price--through">33.990.000đ</span>
        <div class="promotion-item">Thu cũ đổi mới trợ giá 2.000.000đ</div>
        <div class="promotion-item">Giảm thêm 500.000đ khi thanh toán qua VNPay-QR</div>
        <div class="promotion-item">Tặng củ sạc nhanh 45W chính hãng</div>
      </body>
    </html>
    """
    res = parse_retail_html(
        Platform.CELLPHONES,
        html,
        "https://cellphones.com.vn/samsung-galaxy-s24-ultra.html",
        "s24-ultra",
        now_ts=now,
    )
    assert res.status == FetchStatus.OK
    sku = res.skus[0]
    assert sku.observation.selling_price_vnd == 26_990_000
    assert sku.observation.original_price_vnd == 33_990_000
    assert len(sku.observation.conditional_offers) == 2
    assert any(o.kind == "trade_in" for o in sku.observation.conditional_offers)
    assert any(o.kind == "ewallet" and o.estimated_discount_vnd == 500_000 for o in sku.observation.conditional_offers)
    assert sku.observation.gifts == ["Tặng củ sạc nhanh 45W chính hãng"]


def test_retail_nextjs_fallback_and_waf_detection():
    now = datetime(2026, 12, 12, 0, 0, tzinfo=UTC)
    next_html = """
    <html><body>
      <script id="__NEXT_DATA__" type="application/json">
        {"props": {"pageProps": {"product": {"name": "Laptop Asus Zenbook", "pricing": {"sellingPrice": 21990000, "originalPrice": 24990000}}}}}
      </script>
    </body></html>
    """
    res = parse_retail_html(Platform.FPTSHOP, next_html, "https://fptshop.com.vn/zenbook", "zenbook", now_ts=now)
    assert res.status == FetchStatus.OK
    assert res.skus[0].observation.selling_price_vnd == 21_990_000

    assert is_waf_challenge(403, "Forbidden") is True
    assert is_waf_challenge(200, "<html><title>Just a moment...</title><div class='cf-browser-verification'></div></html>") is True


def test_backfill_step_series_expansion_and_csv():
    now = datetime(2026, 12, 12, 0, 0, tzinfo=UTC)
    records = [
        {"timestamp": "2026-10-20T00:00:00Z", "price": 500_000, "list_price": 600_000},
        {"timestamp": "2026-11-25T00:00:00Z", "price": 550_000, "list_price": 600_000},
    ]
    obs = parse_backfill_records(records, expand_step_series=True, now_ts=now)
    assert len(obs) > 30
    assert all(o.source_type == SourceType.BACKFILL_IMPORT for o in obs)
    assert all(o.source_confidence == 0.65 for o in obs)

    csv_obs = parse_backfill_csv(
        "date,price,original_price_vnd\n2026-11-01T00:00:00Z,350000,450000\n2026-11-20T00:00:00Z,420000,450000\n",
        expand_step_series=False,
    )
    assert len(csv_obs) == 2
    assert csv_obs[0].selling_price_vnd == 350_000


def test_retail_jsonld_decimal_price_and_installment_min_spend():
    now = datetime(2026, 12, 12, 0, 0, tzinfo=UTC)
    html = """
    <html>
      <head>
        <script type="application/ld+json">
          {
            "@type": ["Product"],
            "name": "iPhone 16 Pro",
            "offers": {"price": "26990000.00", "highPrice": "28990000.00"}
          }
        </script>
      </head>
      <body>
        <div class="promotion-item">Trả góp 0% đơn từ 3.000.000đ</div>
        <div class="promotion-item">Giảm 10% tối đa 500k cho đơn từ 5.000.000đ qua VNPay</div>
      </body>
    </html>
    """
    res = parse_retail_html(Platform.TGDD, html, "https://www.thegioididong.com/dtdd/iphone-16", "ip16", now_ts=now)
    assert res.status == FetchStatus.OK
    sku = res.skus[0]
    assert sku.observation.selling_price_vnd == 26_990_000
    assert sku.observation.original_price_vnd == 28_990_000
    offers = {o.kind: o.estimated_discount_vnd for o in sku.observation.conditional_offers}
    assert offers["installment"] == 0
    assert offers["ewallet"] == 500_000

    next_html = """
    <html><body>
      <script id="__NEXT_DATA__" type="application/json">
        {"props": {"pageProps": {"product": {"name": "Laptop", "pricing": {"sellingPrice": "21.990.000", "originalPrice": "24990000.00"}}}}}
      </script>
    </body></html>
    """
    next_res = parse_retail_html(Platform.FPTSHOP, next_html, "https://fptshop.com.vn/laptop", "lap", now_ts=now)
    assert next_res.status == FetchStatus.OK
    assert next_res.skus[0].observation.selling_price_vnd == 21_990_000
    assert next_res.skus[0].observation.original_price_vnd == 24_990_000


def test_backfill_bom_unix_epoch_formatted_vnd_and_stop_before_ts():
    now = datetime(2026, 12, 12, 0, 0, tzinfo=UTC)
    stop_ts = datetime(2026, 11, 20, 0, 0, tzinfo=UTC)
    csv_text = (
        "\ufeffdate,price,original_price_vnd\n"
        "1762300800,500.000,600.000\n"
        "bad-date,500000,600000\n"
        "2026-11-25T00:00:00Z,520000,600000\n"
    )
    obs = parse_backfill_csv(csv_text, expand_step_series=True, stop_before_ts=stop_ts, now_ts=now)
    assert len(obs) > 0
    assert all(o.valid_from < stop_ts for o in obs)
    assert all((o.valid_to or o.valid_from) <= stop_ts for o in obs)
    assert obs[0].selling_price_vnd == 500_000


def test_tiki_skips_zero_price_variants():
    now = datetime(2026, 12, 12, 0, 0, tzinfo=UTC)
    payload = {
        "id": 123,
        "name": "Test Tiki",
        "configurable_products": [
            {"id": 1, "price": 0, "list_price": 500_000},
            {"id": 2, "price": 450_000, "list_price": 500_000},
        ],
    }
    res = parse_tiki_product_json(payload, now_ts=now)
    assert res.status == FetchStatus.OK
    assert len(res.skus) == 1
    assert res.skus[0].platform_sku_id == "2"

    all_zero = parse_tiki_product_json({"id": 124, "name": "Zero", "price": 0}, now_ts=now)
    assert all_zero.status == FetchStatus.PARSE_ERROR
