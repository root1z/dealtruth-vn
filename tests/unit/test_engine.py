"""Unit tests for 3-layer voucher stacking, Dual-Anchor baseline, and 5-trap detector."""

from datetime import UTC, datetime, timedelta

from dealtruth.engine.baseline import compute_dual_anchor_baseline, split_current_and_history
from dealtruth.engine.detector import evaluate_sku_deal
from dealtruth.engine.models import (
    ConditionalOffer,
    CrossShopQuote,
    DealVerdict,
    Platform,
    PriceObservation,
    SourceType,
    TrapCode,
    VoucherItem,
    VoucherScope,
)
from dealtruth.engine.voucher import calculate_price_layers, compute_gift_signature


def _obs(
    now: datetime,
    days_ago: int,
    sell: int,
    orig: int | None = None,
    vouchers: list[VoucherItem] | None = None,
    conds: list[ConditionalOffer] | None = None,
    gifts: list[str] | None = None,
    pack_qty: float = 1.0,
    hours_ago: int = 0,
    valid_to: datetime | None = None,
    source_type: SourceType = SourceType.EXTENSION_CAPTURE,
) -> PriceObservation:
    ts = now - timedelta(days=days_ago, hours=hours_ago)
    return PriceObservation(
        valid_from=ts,
        valid_to=valid_to,
        original_price_vnd=orig or sell,
        selling_price_vnd=sell,
        public_vouchers=vouchers or [],
        conditional_offers=conds or [],
        gifts=gifts or [],
        pack_quantity=pack_qty,
        source_type=source_type,
    )


def test_3layer_voucher_stacking_and_conditional_separation():
    now = datetime(2026, 12, 12, 0, 10, tzinfo=UTC)
    obs = PriceObservation(
        valid_from=now,
        original_price_vnd=600_000,
        selling_price_vnd=500_000,
        est_shipping_vnd=25_000,
        public_vouchers=[
            VoucherItem(
                code="SHOP20K",
                title="Shop giảm 20k",
                scope=VoucherScope.SHOP_PUBLIC,
                discount_type="fixed_vnd",
                discount_value=20_000,
                min_spend_vnd=300_000,
            ),
            VoucherItem(
                code="PLAT10P",
                title="Mã sàn 10% tối đa 60k",
                scope=VoucherScope.PLATFORM_PUBLIC,
                discount_type="percent",
                discount_value=10.0,
                max_discount_vnd=60_000,
                min_spend_vnd=400_000,
            ),
            VoucherItem(
                code="LIVE20P",
                title="Mã Shopee Live 20% tối đa 120k",
                scope=VoucherScope.PERSONAL_LIVE_VIDEO,
                discount_type="percent",
                discount_value=20.0,
                max_discount_vnd=120_000,
                min_spend_vnd=400_000,
            ),
            VoucherItem(
                code="FSHIP",
                title="Freeship 15k",
                scope=VoucherScope.FREESHIP_PUBLIC,
                discount_type="fixed_vnd",
                discount_value=15_000,
            ),
        ],
        conditional_offers=[
            ConditionalOffer(
                title="Thu cũ đổi mới trợ giá 100k",
                kind="trade_in",
                estimated_discount_vnd=100_000,
            ),
            ConditionalOffer(
                title="Giảm qua thẻ ngân hàng 30k",
                kind="bank_card",
                estimated_discount_vnd=30_000,
            ),
        ],
    )
    bd = calculate_price_layers(obs)
    # After shop 20k -> 480k. Platform 10% of 480k = 48k (< 60k cap). Net ship = 25k - 15k = 10k.
    assert bd.effective_public_price_vnd == 480_000 - 48_000 + 10_000
    # Layer 3 replaces platform 48k with Live 20% of 480k = 96k (extra 48k) + bank card 30k
    # Trade-in (100k) MUST NOT be folded into conditional cash price, only flagged!
    assert bd.has_trade_in_promo is True
    assert bd.conditional_promo_price_vnd == bd.effective_public_price_vnd - 48_000 - 30_000


def test_dual_anchor_ignores_flash_sale_and_pre_sale_pump():
    now = datetime(2026, 12, 12, 0, 5, tzinfo=UTC)
    # 50 days steady 500k, 1 day flash sale 420k at T-20d, 7 days pump 650k at T-8..T-2
    history = []
    for d in range(55, 0, -1):
        if d == 20:
            history.append(_obs(now, d, 420_000, 600_000))
        elif 2 <= d <= 8:
            history.append(_obs(now, d, 650_000, 750_000))
        else:
            history.append(_obs(now, d, 500_000, 600_000))

    baseline, _ = compute_dual_anchor_baseline(history, now)
    assert baseline is not None
    assert baseline.old_normal_price_vnd == 500_000
    assert baseline.min_30d_price_vnd == 420_000
    assert baseline.min_90d_price_vnd == 420_000


def test_pump_and_drop_verdict_and_delta():
    now = datetime(2026, 12, 12, 0, 10, tzinfo=UTC)
    history = [
        _obs(now, d, 480_000 if 2 <= d <= 9 else 350_000, 550_000)
        for d in range(40, 0, -1)
    ]
    current = _obs(now, 0, 349_000, 550_000)
    res = evaluate_sku_deal(current, history, now_ts=now)

    assert res.verdict == DealVerdict.FAKE_DISCOUNT_PUMP_AND_DROP
    assert res.baseline is not None
    assert res.baseline.old_normal_price_vnd == 350_000
    assert res.delta_vs_old_vnd == -1_000
    assert any(t.code == TrapCode.T2_PUMP_AND_DROP for t in res.traps)


def test_voucher_driven_genuine_deal_and_decomposition():
    now = datetime(2026, 12, 12, 0, 10, tzinfo=UTC)
    history = [_obs(now, d, 500_000, 550_000) for d in range(35, 0, -1)]
    v_plat = VoucherItem(
        code="SALE12",
        title="Voucher 12.12 giảm 80k",
        scope=VoucherScope.PLATFORM_PUBLIC,
        discount_type="fixed_vnd",
        discount_value=80_000,
        min_spend_vnd=400_000,
    )
    current = _obs(now, 0, 500_000, 550_000, vouchers=[v_plat])
    res = evaluate_sku_deal(current, history, now_ts=now)

    assert res.verdict == DealVerdict.GENUINE_DEEP_DEAL
    assert res.current_breakdown.effective_public_price_vnd == 420_000
    assert res.delta_vs_old_vnd == -80_000
    assert res.shop_drop_vnd == 0
    assert res.voucher_gain_vnd == -80_000


def test_voucher_offset_trap():
    now = datetime(2026, 12, 12, 0, 10, tzinfo=UTC)
    history = [_obs(now, d, 500_000, 550_000) for d in range(35, 0, -1)]
    v_shop = VoucherItem(
        code="SHOP30K",
        title="Shop Voucher 30k",
        scope=VoucherScope.SHOP_PUBLIC,
        discount_type="fixed_vnd",
        discount_value=30_000,
    )
    current = _obs(now, 0, 530_000, 580_000, vouchers=[v_shop])
    res = evaluate_sku_deal(current, history, now_ts=now)

    assert res.verdict == DealVerdict.NO_REAL_DISCOUNT
    assert any(t.code == TrapCode.T3_VOUCHER_OFFSET for t in res.traps)


def test_gift_signature_and_bait_sku_drift():
    assert compute_gift_signature(["Tặng Sữa rửa mặt 15ml", "Bông tẩy trang"]) == compute_gift_signature(
        ["bông tẩy trang", "Tặng sữa rửa mặt 15ml!"]
    )
    now = datetime(2026, 12, 12, 0, 10, tzinfo=UTC)
    history = [
        _obs(now, d, 600_000, 700_000, gifts=["Tặng mini 15ml"], pack_qty=2.0)
        for d in range(35, 0, -1)
    ]
    # Changed to single pack at higher unit price (340k vs 300k/unit) AND gift removed
    current = _obs(now, 0, 340_000, 380_000, gifts=[], pack_qty=1.0)
    res = evaluate_sku_deal(
        current,
        history,
        now_ts=now,
        listing_peer_selling_prices=[340_000, 620_000],
    )
    assert res.verdict == DealVerdict.OVERPRICED_VS_HISTORY
    assert res.gift_or_bundle_changed is True
    assert res.delta_vs_old_vnd == 40_000
    assert any(t.code == TrapCode.T4_BAIT_SKU_DRIFT for t in res.traps)


def test_compressed_db_interval_splitting_preserves_30_days():
    now = datetime(2026, 12, 12, 0, 10, tzinfo=UTC)
    # Single compressed DB row representing 30 consecutive confirmed days at 500k
    compressed_row = PriceObservation(
        valid_from=now - timedelta(days=30),
        valid_to=now - timedelta(days=1),
        original_price_vnd=600_000,
        selling_price_vnd=500_000,
        source_type=SourceType.WORKER_API,
    )
    sale_row = PriceObservation(
        valid_from=now,
        valid_to=now,
        original_price_vnd=600_000,
        selling_price_vnd=420_000,
        source_type=SourceType.WORKER_API,
    )
    cur, prior, eval_ts = split_current_and_history([compressed_row, sale_row])
    res = evaluate_sku_deal(cur, prior, now_ts=eval_ts)

    assert res.verdict == DealVerdict.GENUINE_DEEP_DEAL
    assert res.baseline is not None
    assert res.baseline.old_normal_price_vnd == 500_000
    assert res.baseline.clean_observed_days >= 14.0


def test_cross_shop_benchmark_summary():
    now = datetime(2026, 12, 12, 0, 10, tzinfo=UTC)
    history = [_obs(now, d, 4_290_000) for d in range(30, 0, -1)]
    current = _obs(now, 0, 4_290_000)
    quotes = [
        CrossShopQuote(
            platform=Platform.TIKI,
            shop_name="Tiki Trading",
            is_official_mall=True,
            effective_public_price_vnd=3_790_000,
            selling_price_vnd=3_790_000,
            observed_at=now,
        ),
        CrossShopQuote(
            platform=Platform.CELLPHONES,
            shop_name="CellphoneS",
            is_official_mall=True,
            effective_public_price_vnd=3_850_000,
            selling_price_vnd=3_850_000,
            observed_at=now,
        ),
    ]
    res = evaluate_sku_deal(current, history, now_ts=now, cross_shop_quotes=quotes)
    assert res.cross_shop.peer_count == 2
    assert res.cross_shop.min_peer_price_vnd == 3_790_000
    assert res.cross_shop.is_cross_shop_overpriced is True


def test_skips_zero_price_and_out_of_stock_observations():
    now = datetime(2026, 12, 12, 0, 10, tzinfo=UTC)
    history = [_obs(now, d, 500_000, 600_000) for d in range(30, 0, -1)]
    # Inject invalid 0đ and out_of_stock observations that must be ignored
    history.append(PriceObservation(valid_from=now - timedelta(days=5), original_price_vnd=600_000, selling_price_vnd=0))
    history.append(
        PriceObservation(
            valid_from=now - timedelta(days=3),
            original_price_vnd=600_000,
            selling_price_vnd=100_000,
            stock_status="out_of_stock",
        )
    )
    res = evaluate_sku_deal(_obs(now, 0, 440_000, 600_000), history, now_ts=now)
    assert res.baseline is not None
    assert res.baseline.old_normal_price_vnd == 500_000
    assert res.baseline.min_90d_price_vnd == 500_000


def test_cold_start_compressed_pre_pump_and_p85():
    now = datetime(2026, 12, 12, 0, 10, tzinfo=UTC)
    # Compressed <14d intervals: 3d normal @ 360k, 7d pumped @ 450k, drop back to 358k
    compressed_history = [
        PriceObservation(
            valid_from=now - timedelta(days=10),
            valid_to=now - timedelta(days=8),
            original_price_vnd=480_000,
            selling_price_vnd=360_000,
        ),
        PriceObservation(
            valid_from=now - timedelta(days=7),
            valid_to=now - timedelta(days=1),
            original_price_vnd=480_000,
            selling_price_vnd=450_000,
        ),
    ]
    res = evaluate_sku_deal(_obs(now, 0, 358_000, 480_000), compressed_history, now_ts=now)
    assert res.baseline is not None
    assert res.baseline.window_mode == "cold_start_pre_pump"
    assert res.baseline.old_normal_price_vnd == 360_000
    assert res.verdict == DealVerdict.FAKE_DISCOUNT_PUMP_AND_DROP
    assert any(t.code == TrapCode.T2_PUMP_AND_DROP for t in res.traps)


def test_split_current_and_history_short_vs_long_compressed_interval():
    now = datetime(2026, 12, 12, 0, 10, tzinfo=UTC)
    hist = [_obs(now, d, 500_000, 600_000) for d in range(30, 0, -1)]
    ongoing_2h_sale = PriceObservation(
        valid_from=now - timedelta(hours=2),
        valid_to=now,
        original_price_vnd=600_000,
        selling_price_vnd=420_000,
    )
    cur, prior, eval_ts = split_current_and_history(hist + [ongoing_2h_sale])
    res = evaluate_sku_deal(cur, prior, now_ts=eval_ts)
    assert res.baseline is not None
    assert res.baseline.min_90d_price_vnd == 500_000
    assert res.delta_vs_min90_vnd == -80_000


def test_overpriced_with_pre_pump_verdict_and_vietnamese_punctuation():
    now = datetime(2026, 12, 12, 0, 10, tzinfo=UTC)
    hist = [
        _obs(now, d, 575_000 if 2 <= d <= 8 else 500_000, 650_000)
        for d in range(35, 0, -1)
    ]
    res = evaluate_sku_deal(_obs(now, 0, 560_000, 650_000), hist, now_ts=now)
    assert res.verdict == DealVerdict.OVERPRICED_VS_HISTORY
    assert any(t.code == TrapCode.T2_PUMP_AND_DROP for t in res.traps)
    # Check Vietnamese commas preserved (no ". chênh" / ". từ")
    pump_hist_res = evaluate_sku_deal(_obs(now, 0, 495_000, 650_000), hist, now_ts=now)
    assert "495.000đ, chênh" in pump_hist_res.summary_vi
    assert ", từ voucher/freeship" in pump_hist_res.details_vi[0]


def test_two_variant_bait_sku_detection():
    now = datetime(2026, 12, 12, 0, 10, tzinfo=UTC)
    hist = [_obs(now, d, 29_000, 50_000) for d in range(10, 0, -1)]
    res = evaluate_sku_deal(_obs(now, 0, 29_000, 50_000), hist, now_ts=now, listing_peer_selling_prices=[600_000])
    assert any(t.code == TrapCode.T4_BAIT_SKU_DRIFT for t in res.traps)


def test_cross_shop_dedupes_identical_platform_shop_label_and_formats_distinct_shop():
    from dealtruth.engine.detector import _evaluate_cross_shop

    now = datetime(2026, 12, 12, 0, 10, tzinfo=UTC)
    same_name_summary = _evaluate_cross_shop(
        6_490_000,
        [
            CrossShopQuote(
                platform=Platform.CELLPHONES,
                shop_name="CellphoneS",
                is_official_mall=True,
                effective_public_price_vnd=5_990_000,
                selling_price_vnd=5_990_000,
                observed_at=now,
            )
        ],
    )
    assert same_name_summary.min_peer_shop == "CellphoneS"

    distinct_shop_summary = _evaluate_cross_shop(
        1_200_000,
        [
            CrossShopQuote(
                platform=Platform.TIKI,
                shop_name="Tiki Trading",
                is_official_mall=True,
                effective_public_price_vnd=990_000,
                selling_price_vnd=990_000,
                observed_at=now,
            )
        ],
    )
    assert distinct_shop_summary.min_peer_shop == "Tiki Trading (Tiki)"
