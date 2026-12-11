"""Unit tests for Telegram deal alert gating, formatting, and 23:30 Pre-0h Digest."""

from datetime import UTC, datetime, timedelta

from dealtruth.engine.detector import evaluate_sku_deal
from dealtruth.engine.models import PriceObservation
from dealtruth.notifier.telegram import (
    DigestCandidate,
    format_instant_alert,
    format_pre_0h_digest,
    should_trigger_instant_alert,
)


def test_instant_alert_triggers_only_on_genuine_deals():
    now = datetime(2026, 12, 12, 0, 5, tzinfo=UTC)
    hist = [
        PriceObservation(
            valid_from=now - timedelta(days=d),
            original_price_vnd=600_000,
            selling_price_vnd=580_000 if 2 <= d <= 8 else 500_000,
        )
        for d in range(35, 0, -1)
    ]

    # Fake pump-and-drop at 495k MUST NOT trigger instant deal alert
    fake_cur = PriceObservation(valid_from=now, original_price_vnd=600_000, selling_price_vnd=495_000)
    fake_res = evaluate_sku_deal(fake_cur, hist, now_ts=now)
    assert should_trigger_instant_alert(fake_res) is False

    # Genuine deep deal at 430k (-14%) MUST trigger instant deal alert
    real_cur = PriceObservation(valid_from=now, original_price_vnd=600_000, selling_price_vnd=430_000)
    real_res = evaluate_sku_deal(real_cur, hist, now_ts=now)
    assert should_trigger_instant_alert(real_res, min_discount_pct=8.0) is True
    msg = format_instant_alert(
        "Tai nghe Test", "Đen", "tiki", "Tiki Trading", "https://tiki.vn/p1.html", real_res
    )
    assert "SALE THẬT SÂU" in msg
    assert "430.000đ" in msg
    assert "500.000đ" in msg


def test_pre_0h_digest_groups_genuine_pump_and_extension():
    now = datetime(2026, 12, 11, 23, 30, tzinfo=UTC)
    hist = [
        PriceObservation(
            valid_from=now - timedelta(days=d),
            original_price_vnd=600_000,
            selling_price_vnd=590_000 if 2 <= d <= 7 else 500_000,
        )
        for d in range(30, 0, -1)
    ]
    good_res = evaluate_sku_deal(
        PriceObservation(valid_from=now, original_price_vnd=600_000, selling_price_vnd=440_000),
        hist,
        now_ts=now,
    )
    pump_res = evaluate_sku_deal(
        PriceObservation(valid_from=now, original_price_vnd=600_000, selling_price_vnd=498_000),
        hist,
        now_ts=now,
    )

    digest = format_pre_0h_digest(
        "12.12",
        [
            DigestCandidate(1, "Sản phẩm Sale Thật", "Mặc định", "tiki", "Tiki Trading", "https://tiki.vn/1", "worker_24x7", good_res),
            DigestCandidate(2, "Sản phẩm Bơm Giá", "Mặc định", "shopee", "Shop A", "https://shopee.vn/2", "extension_only", pump_res),
            DigestCandidate(3, "Sản phẩm Cần Quét Lại", "Mặc định", "cellphones", "CellphoneS", "https://cellphones.com.vn/3", "needs_extension_capture", pump_res),
        ],
    )
    assert "Đáng săn lúc 0h (1)" in digest
    assert "Đang bơm giá / Đắt hơn thường ngày cần né (1)" in digest
    assert "Cần mở bằng Chrome Extension trước 0h (1)" in digest
