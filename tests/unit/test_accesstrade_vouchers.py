"""Unit tests for AccessTrade offer parsing, pasted deal text parsing, and product-voucher matching."""

from datetime import UTC, datetime

from dealtruth.adapters.accesstrade import (
    match_vouchers_for_product,
    parse_accesstrade_offers,
    parse_money_vnd,
    parse_pasted_vouchers_text,
    parse_voucher_terms,
)
from dealtruth.db.schema import VoucherOffer
from dealtruth.engine.models import Platform


def test_parse_money_and_voucher_terms():
    assert parse_money_vnd("50K") == 50_000
    assert parse_money_vnd("1,000,000 VNĐ") == 1_000_000
    assert parse_money_vnd("1.5tr") == 1_500_000
    assert parse_money_vnd("899.000đ") == 899_000

    shopee_pct = parse_voucher_terms("[HELINO]-Giảm 10%-tối đa 100,000 VNĐ cho đơn tối thiểu 899,000 VNĐ")
    assert shopee_pct.scope == "shop_public"
    assert shopee_pct.shop_name == "HELINO"
    assert shopee_pct.discount_type == "percent"
    assert shopee_pct.discount_value == 10.0
    assert shopee_pct.max_discount_vnd == 100_000
    assert shopee_pct.min_spend_vnd == 899_000

    tiki_fix = parse_voucher_terms("[Long Hưng Official Store]-Giảm 50K cho đơn hàng từ 499K")
    assert tiki_fix.scope == "shop_public"
    assert tiki_fix.shop_name_norm == "long hung official store"
    assert tiki_fix.discount_type == "fixed_vnd"
    assert tiki_fix.discount_value == 50_000.0
    assert tiki_fix.min_spend_vnd == 499_000

    coins = parse_voucher_terms("[minhchau082006]-Giảm 69000 Xu cho đơn tối thiểu 99,000 VNĐ")
    assert coins.discount_type == "coins"
    assert coins.discount_value == 69_000.0
    assert coins.min_spend_vnd == 99_000


def test_parse_accesstrade_offers_and_pasted_text():
    rows = parse_accesstrade_offers(
        [
            {
                "id": "998877",
                "merchant": "tikivn",
                "name": "[Long Hưng Official Store]-Giảm 50K cho đơn hàng từ 499K",
                "content": "Áp dụng cho sản phẩm của Long Hưng Official Store.",
                "coupons": [{"coupon_code": "PK8MVVZOYG", "coupon_desc": "Giảm 50K đơn từ 499K"}],
                "aff_link": "https://go.isclix.com/deep_link/test",
                "end_time": "2027-02-28",
            }
        ]
    )
    assert len(rows) == 1
    assert rows[0]["platform"] == "tiki"
    assert rows[0]["coupon_code"] == "PK8MVVZOYG"
    assert rows[0]["discount_value"] == 50_000.0

    pasted = parse_pasted_vouchers_text(
        "- Shopee giảm 15% tối đa 50k đơn từ 199k Mã SP15K12\n"
        "- Lazada giảm 40k đơn từ 250k Mã LAZ40K\n"
        "- dòng linh tinh không có mức giảm\n",
        default_platform=Platform.SHOPEE,
    )
    assert len(pasted) == 2
    assert pasted[0]["platform"] == "shopee"
    assert pasted[0]["coupon_code"] == "SP15K12"
    assert pasted[0]["max_discount_vnd"] == 50_000
    assert pasted[1]["platform"] == "lazada"
    assert pasted[1]["coupon_code"] == "LAZ40K"
    assert pasted[1]["min_spend_vnd"] == 250_000


def test_match_vouchers_for_product_shop_platform_and_near_miss():
    now = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
    vouchers = [
        VoucherOffer(
            id=1,
            external_id="v1",
            source="accesstrade",
            platform="tiki",
            scope="shop_public",
            shop_name="Long Hưng Official Store",
            shop_name_norm="long hung official store",
            coupon_code="LH100K",
            title="[Long Hưng Official Store]-Giảm 100K đơn từ 999K",
            description="Giảm 100K đơn từ 999K",
            discount_type="fixed_vnd",
            discount_value=100_000.0,
            max_discount_vnd=None,
            min_spend_vnd=999_000,
            category_hint="all",
            end_time="2027-02-28",
            active=True,
            synced_at=now,
        ),
        VoucherOffer(
            id=2,
            external_id="v2",
            source="manual_paste",
            platform="tiki",
            scope="platform_public",
            shop_name="",
            shop_name_norm="",
            coupon_code="TIKI30K",
            title="Giảm 30K đơn từ 300K",
            description="Toàn sàn",
            discount_type="fixed_vnd",
            discount_value=30_000.0,
            max_discount_vnd=None,
            min_spend_vnd=300_000,
            category_hint="all",
            end_time="2027-02-28",
            active=True,
            synced_at=now,
        ),
        VoucherOffer(
            id=3,
            external_id="v3",
            source="accesstrade",
            platform="tiki",
            scope="shop_public",
            shop_name="Other Shop",
            shop_name_norm="other shop",
            coupon_code="OTHER500",
            title="Shop khác",
            description="",
            discount_type="fixed_vnd",
            discount_value=500_000.0,
            min_spend_vnd=0,
            category_hint="all",
            end_time="2027-02-28",
            active=True,
            synced_at=now,
        ),
    ]

    # Product at 900k on Long Hung matches TIKI30K directly (-30k) AND shows LH100K as near-miss (missing 99k)
    hints, best_disc = match_vouchers_for_product(
        "tiki", "Long Hưng Official Store", 900_000, "tech_appliance", vouchers
    )
    assert best_disc == 30_000
    codes = [h["code"] for h in hints]
    assert "TIKI30K" in codes
    assert "LH100K" in codes
    assert "OTHER500" not in codes
    lh_hint = next(h for h in hints if h["code"] == "LH100K")
    assert lh_hint["missing_vnd"] == 99_000


def test_parse_voucher_terms_ignores_non_currency_usage_caps():
    """Verify usage limits like 'Tối đa 1 lượt' never populate max_discount_vnd."""
    from dealtruth.adapters.accesstrade import parse_voucher_terms

    tiki_limit = parse_voucher_terms(
        "BRITA - Giảm 10K đơn 0đ",
        "Giảm 10K cho mọi đơn hàng. Tối đa 1 lượt sử dụng / tài khoản.",
    )
    assert tiki_limit.discount_type == "fixed_vnd"
    assert tiki_limit.discount_value == 10_000.0
    assert tiki_limit.max_discount_vnd is None

    max_orders = parse_voucher_terms(
        "Giảm 15k cho đơn từ 199k",
        "Áp dụng toàn sàn, max 5 đơn / khách hàng.",
    )
    assert max_orders.discount_type == "fixed_vnd"
    assert max_orders.discount_value == 15_000.0
    assert max_orders.min_spend_vnd == 199_000
    assert max_orders.max_discount_vnd is None

    pct_with_currency_cap = parse_voucher_terms(
        "Giảm 10% tối đa 50k",
        "Đơn tối thiểu 300k, mỗi khách tối đa 2 lượt.",
    )
    assert pct_with_currency_cap.discount_type == "percent"
    assert pct_with_currency_cap.discount_value == 10.0
    assert pct_with_currency_cap.max_discount_vnd == 50_000
    assert pct_with_currency_cap.min_spend_vnd == 300_000

    pct_without_currency_cap = parse_voucher_terms(
        "Giảm 12% toàn gian hàng",
        "Mỗi tài khoản tối đa 3 lượt dùng.",
    )
    assert pct_without_currency_cap.discount_type == "percent"
    assert pct_without_currency_cap.max_discount_vnd is None

