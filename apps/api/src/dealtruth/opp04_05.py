"""OPP_04 (Uncapped VN Tech Radar) + OPP_05 (Compliant Finance/Wallet/Insurance CPA Overlay) helpers."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dealtruth.adapters.affiliate import build_deeplink_url
from dealtruth.db.repository import (
    create_affiliate_click,
    discover_accesstrade_pub_id,
    load_approved_campaigns,
)
from dealtruth.db.schema import AffiliateClick

# Live-verified 24/7 CellphoneS high-ticket tech products (970k -> 31M VND) matching cellphones_cps
OPP04_VERIFIED_TECH_CATALOG: tuple[dict[str, str], ...] = (
    {
        "slug": "apple-iphone-16-pro-max-256gb",
        "name": "Điện thoại iPhone 16 Pro Max 256GB Chính hãng VN/A",
        "brand": "Apple",
        "model_code": "IPHONE-16-PRO-MAX-256",
        "category": "tech_appliance",
        "standard_unit": "chiếc",
        "url": "https://cellphones.com.vn/iphone-16-pro-max.html",
    },
    {
        "slug": "samsung-galaxy-s24-ultra-256gb",
        "name": "Điện thoại Samsung Galaxy S24 Ultra 12GB 256GB",
        "brand": "Samsung",
        "model_code": "SM-S928B",
        "category": "tech_appliance",
        "standard_unit": "chiếc",
        "url": "https://cellphones.com.vn/samsung-galaxy-s24-ultra.html",
    },
    {
        "slug": "apple-macbook-air-m3-13-2024",
        "name": "Apple MacBook Air M3 13 inch 2024 8GB 256GB",
        "brand": "Apple",
        "model_code": "MACBOOK-AIR-M3-13",
        "category": "tech_appliance",
        "standard_unit": "chiếc",
        "url": "https://cellphones.com.vn/macbook-air-m3-13-inch-2024.html",
    },
    {
        "slug": "sony-wh-1000xm5",
        "name": "Tai nghe Bluetooth chụp tai Sony WH-1000XM5",
        "brand": "Sony",
        "model_code": "WH-1000XM5",
        "category": "tech_appliance",
        "standard_unit": "chiếc",
        "url": "https://cellphones.com.vn/tai-nghe-chup-tai-sony-wh-1000xm5.html",
    },
    {
        "slug": "marshall-emberton-ii",
        "name": "Loa Bluetooth Marshall Emberton II",
        "brand": "Marshall",
        "model_code": "EMBERTON-II",
        "category": "tech_appliance",
        "standard_unit": "chiếc",
        "url": "https://cellphones.com.vn/loa-bluetooth-marshall-emberton-ii.html",
    },
    {
        "slug": "logitech-mx-master-3s",
        "name": "Chuột không dây Logitech MX Master 3S",
        "brand": "Logitech",
        "model_code": "MX-MASTER-3S",
        "category": "tech_appliance",
        "standard_unit": "chiếc",
        "url": "https://cellphones.com.vn/chuot-khong-day-logitech-mx-master-3s.html",
    },
    {
        "slug": "xiaomi-air-purifier-4-compact",
        "name": "Máy lọc không khí Xiaomi Smart Air Purifier 4 Compact",
        "brand": "Xiaomi",
        "model_code": "AC-M18-SC",
        "category": "tech_appliance",
        "standard_unit": "chiếc",
        "url": "https://cellphones.com.vn/may-loc-khong-khi-xiaomi-air-purifier-4-compact.html",
    },
    {
        "slug": "jbl-go-4",
        "name": "Loa Bluetooth JBL Go 4",
        "brand": "JBL",
        "model_code": "JBL-GO-4",
        "category": "tech_appliance",
        "standard_unit": "chiếc",
        "url": "https://cellphones.com.vn/loa-bluetooth-jbl-go-4.html",
    },
)

# Live-verified FPT Shop & TGDĐ peer retail URLs sharing canonical slugs with OPP04_VERIFIED_TECH_CATALOG
OPP04_PEER_RETAIL_CATALOG: tuple[dict[str, str], ...] = (
    {
        "slug": "apple-iphone-16-pro-max-256gb",
        "name": "Điện thoại iPhone 16 Pro Max 256GB Chính hãng VN/A",
        "brand": "Apple",
        "model_code": "IPHONE-16-PRO-MAX-256",
        "category": "tech_appliance",
        "standard_unit": "chiếc",
        "url": "https://fptshop.com.vn/dien-thoai/iphone-16-pro-max",
    },
    {
        "slug": "samsung-galaxy-s24-ultra-256gb",
        "name": "Điện thoại Samsung Galaxy S24 Ultra 12GB 256GB",
        "brand": "Samsung",
        "model_code": "SM-S928B",
        "category": "tech_appliance",
        "standard_unit": "chiếc",
        "url": "https://fptshop.com.vn/dien-thoai/samsung-galaxy-s24-ultra",
    },
    {
        "slug": "apple-macbook-air-m3-13-2024",
        "name": "Apple MacBook Air M3 13 inch 2024 8GB 256GB",
        "brand": "Apple",
        "model_code": "MACBOOK-AIR-M3-13",
        "category": "tech_appliance",
        "standard_unit": "chiếc",
        "url": "https://fptshop.com.vn/may-tinh-xach-tay/macbook-air-m3-13-2024-8cpu-8gpu-16gb-256gb",
    },
    {
        "slug": "sony-wh-1000xm5",
        "name": "Tai nghe Bluetooth chụp tai Sony WH-1000XM5",
        "brand": "Sony",
        "model_code": "WH-1000XM5",
        "category": "tech_appliance",
        "standard_unit": "chiếc",
        "url": "https://fptshop.com.vn/phu-kien/tai-nghe-bluetooth-choang-dau-wh-1000xm5",
    },
    {
        "slug": "marshall-emberton-ii",
        "name": "Loa Bluetooth Marshall Emberton II",
        "brand": "Marshall",
        "model_code": "EMBERTON-II",
        "category": "tech_appliance",
        "standard_unit": "chiếc",
        "url": "https://fptshop.com.vn/phu-kien/loa-bluetooth-marshall-emberton-ii",
    },
    {
        "slug": "logitech-mx-master-3s",
        "name": "Chuột không dây Logitech MX Master 3S",
        "brand": "Logitech",
        "model_code": "MX-MASTER-3S",
        "category": "tech_appliance",
        "standard_unit": "chiếc",
        "url": "https://fptshop.com.vn/phu-kien/chuot-bluetooth-logitech-mx-master-3s",
    },
    {
        "slug": "xiaomi-air-purifier-4-compact",
        "name": "Máy lọc không khí Xiaomi Smart Air Purifier 4 Compact",
        "brand": "Xiaomi",
        "model_code": "AC-M18-SC",
        "category": "tech_appliance",
        "standard_unit": "chiếc",
        "url": "https://fptshop.com.vn/may-loc-khong-khi/may-loc-khong-khi-xiaomi-smart-air-purifier-4-compact",
    },
    {
        "slug": "xiaomi-air-purifier-4-compact",
        "name": "Máy lọc không khí Xiaomi Smart Air Purifier 4 Compact",
        "brand": "Xiaomi",
        "model_code": "AC-M18-SC",
        "category": "tech_appliance",
        "standard_unit": "chiếc",
        "url": "https://www.thegioididong.com/may-loc-khong-khi/xiaomi-smart-air-purifier-4-compact-eu-bhr5860eu-27w",
    },
    {
        "slug": "jbl-go-4",
        "name": "Loa Bluetooth JBL Go 4",
        "brand": "JBL",
        "model_code": "JBL-GO-4",
        "category": "tech_appliance",
        "standard_unit": "chiếc",
        "url": "https://fptshop.com.vn/phu-kien/loa-bluetooth-jbl-go-4",
    },
)

# Compliant metadata for approved finance / e-wallet / super-app CPA campaigns (SBV Decision 2345 compliant)
_OPP05_MERCHANT_META: dict[str, dict[str, str | int]] = {
    "shopeepay_cpr": {
        "kind": "ewallet",
        "title_vi": "Ví ShopeePay — Ưu đãi thanh toán QR & Voucher Sàn",
        "benefit_vi": "Liên kết ví thanh toán không tiền mặt, thường xuyên có mã giảm 20.000đ–50.000đ khi mua đồ công nghệ & thanh toán hóa đơn.",
        "compliance_note_vi": "Chỉ áp dụng cho người dùng mới thực hiện định danh hợp lệ trên ứng dụng chính thức.",
        "est_user_saving_vnd": 40_000,
        "priority": 1,
    },
    "mbbank_cpa_android": {
        "kind": "digital_bank",
        "title_vi": "Tài khoản số MB Bank — Chuyển khoản QR & Ưu đãi Thẻ/Trả góp",
        "benefit_vi": "Mở tài khoản ngân hàng số miễn phí chuyển khoản, thuận tiện thanh toán VietQR tại CellphoneS/FPT và xét mở thẻ tín dụng hoàn tiền.",
        "compliance_note_vi": "Yêu cầu eKYC sinh trắc học & CCCD gắn chip chính chủ theo Quyết định 2345/QĐ-NHNN và Thông tư 17/2024/TT-NHNN.",
        "est_user_saving_vnd": 50_000,
        "priority": 2,
    },
    "beapp_ios": {
        "kind": "super_app",
        "title_vi": "Ứng dụng Be (iOS) — Giao nhận & Thanh toán Ví/Thẻ",
        "benefit_vi": "Đặt xe, giao hàng nhanh trong ngày và tích hợp ưu đãi thẻ ngân hàng số Cake by VPBank.",
        "compliance_note_vi": "Áp dụng cho người dùng iOS đăng ký mới và phát sinh chuyến đi/giao dịch thực tế.",
        "est_user_saving_vnd": 30_000,
        "priority": 3,
    },
    "beapp_android": {
        "kind": "super_app",
        "title_vi": "Ứng dụng Be (Android) — Giao nhận & Thanh toán Ví/Thẻ",
        "benefit_vi": "Đặt xe, giao hàng nhanh trong ngày và tích hợp ưu đãi thẻ ngân hàng số Cake by VPBank.",
        "compliance_note_vi": "Áp dụng cho người dùng Android đăng ký mới và phát sinh chuyến đi/giao dịch thực tế.",
        "est_user_saving_vnd": 30_000,
        "priority": 4,
    },
}


def compute_opp05_checkout_optimization(
    *,
    item_price_vnd: int,
    installment_months: int = 6,
    installment_conversion_fee_pct: float = 2.5,
    card_cashback_pct: float = 3.0,
    card_cashback_cap_vnd: int = 300_000,
    ewallet_promo_vnd: int = 50_000,
) -> dict:
    """Compare 3 compliant payment paths on a high-ticket tech purchase (OPP_04 -> OPP_05 bridge)."""
    clean_price = max(0, int(item_price_vnd))
    clean_months = max(0, min(int(installment_months), 36))
    clean_ewallet = min(clean_price, max(0, int(ewallet_promo_vnd)))
    cashback_vnd = min(round(clean_price * max(0.0, card_cashback_pct) / 100.0), max(0, int(card_cashback_cap_vnd)))
    conv_fee_vnd = round(clean_price * max(0.0, installment_conversion_fee_pct) / 100.0) if clean_months > 0 else 0

    ewallet_net = clean_price - clean_ewallet
    card_full_net = clean_price - cashback_vnd
    installment_total = clean_price + conv_fee_vnd
    monthly_installment = round(installment_total / clean_months) if clean_months > 0 else clean_price

    options = [
        {
            "id": "ewallet_qr",
            "label_vi": "Thanh toán thẳng Ví / Ngân hàng số (VietQR / ShopeePay)",
            "net_outlay_vnd": ewallet_net,
            "saving_vs_sticker_vnd": clean_ewallet,
            "monthly_payment_vnd": ewallet_net,
            "note_vi": f"Trừ ngay mã thanh toán QR/Ví ~{clean_ewallet:,}đ, không phát sinh phí chuyển đổi.".replace(",", "."),
        },
        {
            "id": "credit_card_cashback",
            "label_vi": f"Quẹt thẻ tín dụng hoàn tiền ({card_cashback_pct:g}%, trần {card_cashback_cap_vnd:,}đ)".replace(",", "."),
            "net_outlay_vnd": card_full_net,
            "saving_vs_sticker_vnd": cashback_vnd,
            "monthly_payment_vnd": card_full_net,
            "note_vi": "Tối ưu nhất nếu bạn tất toán dư nợ đúng hạn 45–55 ngày (0đ lãi phát sinh).",
        },
        {
            "id": "installment_0pct",
            "label_vi": f"Trả góp 0% lãi suất ({clean_months or 6} tháng, phí chuyển đổi {installment_conversion_fee_pct:g}%)",
            "net_outlay_vnd": installment_total,
            "saving_vs_sticker_vnd": -conv_fee_vnd,
            "monthly_payment_vnd": monthly_installment,
            "note_vi": (
                f"Mỗi tháng trả ~{monthly_installment:,}đ; tổng chi thực tế đội thêm {conv_fee_vnd:,}đ phí chuyển đổi kỳ hạn.".replace(
                    ",", "."
                )
                if conv_fee_vnd > 0
                else "Trả góp 0% miễn phí chuyển đổi — giữ dòng tiền mặt mà không đội giá mua."
            ),
        },
    ]
    best = min(options, key=lambda x: x["net_outlay_vnd"])

    return {
        "item_price_vnd": clean_price,
        "installment_months": clean_months,
        "recommended_option_id": best["id"],
        "recommended_label_vi": best["label_vi"],
        "max_saving_vnd": max(0, clean_price - best["net_outlay_vnd"]),
        "options": options,
        "insurance_reference": {
            "device_accidental_est_vnd": round(clean_price * 0.035),
            "motorbike_tnds_mandatory_vnd": 66_000,
            "car_4_5_seat_tnds_mandatory_vnd": 480_700,
            "note_vi": "Chỉ mua kèm bảo hiểm thiết bị/rơi vỡ khi chi phí <= 4% giá trị máy và đọc rõ mức khấu trừ.",
        },
    }


async def ensure_approved_opp05_offers(
    session: AsyncSession,
    configured_pub_id: str = "",
) -> list[dict]:
    """Build & persist tracked /go/{click_code} rows for approved OPP_05 finance/wallet campaigns."""
    pub_id = await discover_accesstrade_pub_id(session, configured_pub_id)
    campaigns = await load_approved_campaigns(session)

    eligible = []
    for c in campaigns:
        merchant = (c.merchant or "").strip().lower()
        if merchant in _OPP05_MERCHANT_META:
            eligible.append((c, _OPP05_MERCHANT_META[merchant]))
        elif c.platform == "other" and any(
            kw in merchant for kw in ("bank", "card", "vpbank", "tpbank", "vib", "cake", "timo", "saladin", "insur", "pay")
        ):
            eligible.append(
                (
                    c,
                    {
                        "kind": "finance_cpa",
                        "title_vi": c.name or c.merchant,
                        "benefit_vi": "Tiện ích tài chính / thanh toán số đã được phê duyệt trên AccessTrade.",
                        "compliance_note_vi": "Tuân thủ điều kiện thẩm định & eKYC chính chủ của đơn vị cung cấp.",
                        "est_user_saving_vnd": 50_000,
                        "priority": 10,
                    },
                )
            )

    eligible.sort(key=lambda pair: int(pair[1]["priority"]))
    if not eligible:
        return []

    existing_clicks = list(
        (
            await session.scalars(
                select(AffiliateClick).where(AffiliateClick.experiment_group == "exp_opp05_finance")
            )
        ).all()
    )
    by_voucher_tag = {row.voucher_code: row for row in existing_clicks if row.voucher_code}

    created_any = False
    offers: list[dict] = []
    for camp, meta in eligible:
        merchant_tag = f"opp05:{camp.merchant}"[:64]
        target_domain = (camp.domain or "https://accesstrade.vn").strip()
        if not target_domain.startswith(("http://", "https://")):
            target_domain = f"https://{target_domain}"

        aff_url = (
            build_deeplink_url(
                target_domain,
                pub_id,
                campaign_id=camp.campaign_id,
                utm_source="dealtruth",
                utm_medium="opp05_calculator",
                utm_campaign="exp_opp05_finance",
                utm_content="exp_opp05_finance",
            )
            if pub_id
            else target_domain
        )

        click_row = by_voucher_tag.get(merchant_tag)
        if click_row is None:
            click_row = await create_affiliate_click(
                session,
                platform="other",
                source_channel="opp05_calculator",
                title=str(meta["title_vi"]),
                target_url=target_domain,
                affiliate_url=aff_url,
                short_link="",
                tracking_mode="accesstrade_approved_deeplink" if pub_id else "direct_unmonetized",
                voucher_code=merchant_tag,
                utm_campaign="exp_opp05_finance",
                experiment_group="exp_opp05_finance",
            )
            by_voucher_tag[merchant_tag] = click_row
            created_any = True
        elif pub_id and click_row.affiliate_url != aff_url:
            click_row.affiliate_url = aff_url
            click_row.tracking_mode = "accesstrade_approved_deeplink"
            created_any = True

        offers.append(
            {
                "campaign_id": camp.campaign_id,
                "merchant": camp.merchant,
                "kind": str(meta["kind"]),
                "title_vi": str(meta["title_vi"]),
                "benefit_vi": str(meta["benefit_vi"]),
                "compliance_note_vi": str(meta["compliance_note_vi"]),
                "est_user_saving_vnd": int(meta["est_user_saving_vnd"]),
                "affiliate_url": aff_url,
                "click_code": click_row.click_code,
                "tracked_go_path": f"/go/{click_row.click_code}",
                "click_count": click_row.click_count,
            }
        )

    if created_any:
        await session.commit()
    return offers
