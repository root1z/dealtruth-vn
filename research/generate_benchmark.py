"""Generate the 60-case labeled benchmark dataset for DealTruth VN research evaluation."""

import json
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

BASE_NOW = datetime(2026, 12, 12, 0, 15, tzinfo=UTC)
RNG = random.Random(20261212)


def _jitter_price(base: int, rel_noise: float = 0.015) -> int:
    """Apply realistic VND rounding noise (+/-1.5%) around a baseline price."""
    factor = 1.0 + RNG.uniform(-rel_noise, rel_noise)
    return int(round((base * factor) / 1000.0) * 1000)


def _daily_obs(
    days_ago: int,
    sell: int,
    orig: int | None = None,
    shop_v: int = 0,
    plat_v: int = 0,
    gifts: list[str] | None = None,
    pack_qty: float = 1.0,
    unit_label: str = "sản phẩm",
    source_type: str = "extension_capture",
    cond_offers: list[dict] | None = None,
) -> dict:
    ts = BASE_NOW - timedelta(days=days_ago)
    vouchers = []
    if shop_v > 0:
        vouchers.append(
            {
                "code": "SHOPV",
                "title": f"Voucher Shop {shop_v}",
                "scope": "shop_public",
                "discount_type": "fixed_vnd",
                "discount_value": shop_v,
                "min_spend_vnd": 0,
            }
        )
    if plat_v > 0:
        vouchers.append(
            {
                "code": "PLATV",
                "title": f"Voucher Sàn {plat_v}",
                "scope": "platform_public",
                "discount_type": "fixed_vnd",
                "discount_value": plat_v,
                "min_spend_vnd": 0,
            }
        )
    return {
        "valid_from": ts.isoformat(),
        "original_price_vnd": orig if orig is not None else round(sell * 1.15),
        "selling_price_vnd": sell,
        "public_vouchers": vouchers,
        "conditional_offers": cond_offers or [],
        "gifts": gifts or [],
        "pack_quantity": pack_qty,
        "unit_label": unit_label,
        "source_type": source_type,
    }


def _series(days_range, fn) -> list[dict]:
    return [fn(d) for d in days_range]


def build_cases() -> list[dict]:
    cases: list[dict] = []

    # --- 1. GENUINE_DEEP_DEAL (12 cases) ---
    # 1..4: Noisy daily price fluctuations (+/-1.5%) + 1 mid-month flash dip, then genuine deep drop (-14% to -25%)
    for idx, (normal, sale, orig) in enumerate(
        [(500_000, 420_000, 650_000), (1_200_000, 960_000, 1_500_000), (350_000, 295_000, 450_000), (4_300_000, 3_690_000, 4_990_000)],
        start=1,
    ):
        hist = _series(
            range(45, 0, -1),
            lambda d, n=normal, o=orig: _daily_obs(
                d, round(n * 0.88) if d == 23 else _jitter_price(n, 0.012), o
            ),
        )
        cases.append(
            {
                "id": f"GDD_{idx:02d}",
                "title": f"Noisy history + deep drop case {idx}",
                "regime": "full_history",
                "now_ts": BASE_NOW.isoformat(),
                "expected_verdict": "GENUINE_DEEP_DEAL",
                "expected_old_normal_vnd": normal,
                "expected_traps": ["T1_MSRP_INFLATION"] if orig > 1.15 * normal else [],
                "history": hist,
                "current": _daily_obs(0, sale, orig),
            }
        )

    # 5..7: Voucher-driven deep deal (selling price flat, 12.12 platform + shop voucher drops net -16% to -22%)
    for idx, (normal, shop_v, plat_v) in enumerate(
        [(500_000, 30_000, 60_000), (800_000, 40_000, 100_000), (1_500_000, 50_000, 200_000)],
        start=5,
    ):
        hist = _series(range(40, 0, -1), lambda d, n=normal: _daily_obs(d, n, round(n * 1.1)))
        cases.append(
            {
                "id": f"GDD_{idx:02d}",
                "title": f"Voucher-stacked deep deal {idx}",
                "regime": "full_history",
                "now_ts": BASE_NOW.isoformat(),
                "expected_verdict": "GENUINE_DEEP_DEAL",
                "expected_old_normal_vnd": normal,
                "expected_traps": [],
                "history": hist,
                "current": _daily_obs(0, normal, round(normal * 1.1), shop_v=shop_v, plat_v=plat_v),
            }
        )

    # 8..9: Pump at T-8 THEN genuine deep drop (-16% below true normal) -> verdict GENUINE_DEEP_DEAL + T2 warning
    for idx, (normal, pumped, sale) in enumerate([(600_000, 720_000, 500_000), (900_000, 1_050_000, 760_000)], start=8):
        hist = _series(
            range(45, 0, -1),
            lambda d, n=normal, p=pumped: _daily_obs(d, p if 2 <= d <= 9 else n, round(n * 1.1)),
        )
        cases.append(
            {
                "id": f"GDD_{idx:02d}",
                "title": f"Pre-pump followed by genuine deep drop {idx}",
                "regime": "full_history",
                "now_ts": BASE_NOW.isoformat(),
                "expected_verdict": "GENUINE_DEEP_DEAL",
                "expected_old_normal_vnd": normal,
                "expected_traps": ["T2_PUMP_AND_DROP"],
                "history": hist,
                "current": _daily_obs(0, sale, round(normal * 1.1)),
            }
        )

    # 10..12: Cold-start (12d self with +/-1.5% noise + 30d backfill) deep deal
    for idx, (normal, sale) in enumerate([(400_000, 330_000), (750_000, 620_000), (2_200_000, 1_890_000)], start=10):
        hist = [
            _daily_obs(
                d,
                _jitter_price(normal, 0.015),
                round(normal * 1.1),
                source_type="backfill_import" if d > 12 else "extension_capture",
            )
            for d in range(42, 0, -1)
        ]
        cases.append(
            {
                "id": f"GDD_{idx:02d}",
                "title": f"Cold-start + backfill genuine deep deal {idx}",
                "regime": "cold_start",
                "now_ts": BASE_NOW.isoformat(),
                "expected_verdict": "GENUINE_DEEP_DEAL",
                "expected_old_normal_vnd": normal,
                "expected_traps": [],
                "history": hist,
                "current": _daily_obs(0, sale, round(normal * 1.1)),
            }
        )

    # --- 2. GENUINE_MODEST_DEAL (10 cases) ---
    # 1..5: Clean modest drops (-5% to -8.5%)
    for idx, (normal, sale) in enumerate(
        [(500_000, 465_000), (320_000, 298_000), (1_000_000, 930_000), (250_000, 232_000), (3_000_000, 2_790_000)],
        start=1,
    ):
        hist = _series(range(40, 0, -1), lambda d, n=normal: _daily_obs(d, n, round(n * 1.1)))
        cases.append(
            {
                "id": f"GMD_{idx:02d}",
                "title": f"Clean modest discount {idx}",
                "regime": "full_history",
                "now_ts": BASE_NOW.isoformat(),
                "expected_verdict": "GENUINE_MODEST_DEAL",
                "expected_old_normal_vnd": normal,
                "expected_traps": [],
                "history": hist,
                "current": _daily_obs(0, sale, round(normal * 1.1)),
            }
        )

    # 6..8: Dual-Anchor case: -12% vs normal, BUT had a lower 90d ATL flash sale -> classified MODEST (not deep ATL)
    for idx, (normal, atl, sale) in enumerate(
        [(500_000, 390_000, 440_000), (1_000_000, 800_000, 880_000), (650_000, 500_000, 570_000)],
        start=6,
    ):
        hist = _series(
            range(45, 0, -1),
            lambda d, n=normal, a=atl: _daily_obs(d, a if d in (31, 32) else n, round(n * 1.1)),
        )
        cases.append(
            {
                "id": f"GMD_{idx:02d}",
                "title": f"Dual-Anchor discount above 90d low {idx}",
                "regime": "full_history",
                "now_ts": BASE_NOW.isoformat(),
                "expected_verdict": "GENUINE_MODEST_DEAL",
                "expected_old_normal_vnd": normal,
                "expected_traps": [],
                "history": hist,
                "current": _daily_obs(0, sale, round(normal * 1.1)),
            }
        )

    # 9..10: Cold-start 12d (T-12..T-8 normal, T-7..T-1 slightly bumpy) modest deal
    for idx, (normal, sale) in enumerate([(450_000, 418_000), (800_000, 745_000)], start=9):
        hist = _series(
            range(12, 0, -1),
            lambda d, n=normal: _daily_obs(d, round(n * 1.05) if d <= 6 else n, round(n * 1.1)),
        )
        cases.append(
            {
                "id": f"GMD_{idx:02d}",
                "title": f"Cold-start 12d modest deal {idx}",
                "regime": "cold_start",
                "now_ts": BASE_NOW.isoformat(),
                "expected_verdict": "GENUINE_MODEST_DEAL",
                "expected_old_normal_vnd": normal,
                "expected_traps": [],
                "history": hist,
                "current": _daily_obs(0, sale, round(normal * 1.1)),
            }
        )

    # --- 3. FAKE_DISCOUNT_PUMP_AND_DROP (12 cases) ---
    # 1..8: Full history pump +12%..+40% at T-10..T-2, dropped back to ~normal on 12.12
    for idx, (normal, pumped, sale) in enumerate(
        [
            (350_000, 480_000, 349_000),
            (500_000, 620_000, 495_000),
            (1_200_000, 1_490_000, 1_190_000),
            (280_000, 390_000, 280_000),
            (750_000, 890_000, 740_000),
            (2_400_000, 2_890_000, 2_390_000),
            (420_000, 520_000, 415_000),
            (950_000, 1_150_000, 945_000),
        ],
        start=1,
    ):
        hist = _series(
            range(45, 0, -1),
            lambda d, n=normal, p=pumped: _daily_obs(d, p if 2 <= d <= 10 else n, round(p * 1.1)),
        )
        cases.append(
            {
                "id": f"FPD_{idx:02d}",
                "title": f"Classic T-10 pump and drop {idx}",
                "regime": "full_history",
                "now_ts": BASE_NOW.isoformat(),
                "expected_verdict": "FAKE_DISCOUNT_PUMP_AND_DROP",
                "expected_old_normal_vnd": normal,
                "expected_traps": ["T1_MSRP_INFLATION", "T2_PUMP_AND_DROP"],
                "history": hist,
                "current": _daily_obs(0, sale, round(pumped * 1.1)),
            }
        )

    # 9..12: Cold-start 12d pump at T-6..T-2 (T-12..T-8 clean normal -> T-6..T-2 pump -> 12.12 back to normal)
    for idx, (normal, pumped, sale) in enumerate(
        [(360_000, 450_000, 358_000), (620_000, 760_000, 615_000), (1_100_000, 1_350_000, 1_090_000), (490_000, 590_000, 488_000)],
        start=9,
    ):
        hist = _series(
            range(12, 0, -1),
            lambda d, n=normal, p=pumped: _daily_obs(d, p if 2 <= d <= 6 else n, round(p * 1.05)),
        )
        cases.append(
            {
                "id": f"FPD_{idx:02d}",
                "title": f"Cold-start 12d T-6 pump and drop {idx}",
                "regime": "cold_start",
                "now_ts": BASE_NOW.isoformat(),
                "expected_verdict": "FAKE_DISCOUNT_PUMP_AND_DROP",
                "expected_old_normal_vnd": normal,
                "expected_traps": ["T1_MSRP_INFLATION", "T2_PUMP_AND_DROP"],
                "history": hist,
                "current": _daily_obs(0, sale, round(pumped * 1.05)),
            }
        )

    # --- 4. NO_REAL_DISCOUNT (12 cases) ---
    # 1..4: T1 MSRP inflation permanently -40% badge, real price unchanged
    for idx, (normal, msrp) in enumerate(
        [(400_000, 700_000), (850_000, 1_300_000), (220_000, 390_000), (1_600_000, 2_500_000)],
        start=1,
    ):
        hist = _series(range(40, 0, -1), lambda d, n=normal, m=msrp: _daily_obs(d, n, m))
        cases.append(
            {
                "id": f"NRD_{idx:02d}",
                "title": f"Permanent MSRP inflation flat selling price {idx}",
                "regime": "full_history",
                "now_ts": BASE_NOW.isoformat(),
                "expected_verdict": "NO_REAL_DISCOUNT",
                "expected_old_normal_vnd": normal,
                "expected_traps": ["T1_MSRP_INFLATION"],
                "history": hist,
                "current": _daily_obs(0, normal, msrp),
            }
        )

    # 5..8: T3 Voucher offset (raise selling price +40k/+60k, give shop voucher -40k/-60k -> net unchanged)
    for idx, (normal, bump) in enumerate(
        [(500_000, 40_000), (650_000, 60_000), (350_000, 30_000), (1_000_000, 80_000)],
        start=5,
    ):
        hist = _series(range(40, 0, -1), lambda d, n=normal: _daily_obs(d, n, round(n * 1.1)))
        cases.append(
            {
                "id": f"NRD_{idx:02d}",
                "title": f"Voucher offset illusion {idx}",
                "regime": "full_history",
                "now_ts": BASE_NOW.isoformat(),
                "expected_verdict": "NO_REAL_DISCOUNT",
                "expected_old_normal_vnd": normal,
                "expected_traps": ["T3_VOUCHER_OFFSET"],
                "history": hist,
                "current": _daily_obs(0, normal + bump, round(normal * 1.1), shop_v=bump),
            }
        )

    # 9..10: T5 Conditional mask (public price flat, trade-in/VNPay makes promo look cheap)
    for idx, (normal, cond_disc) in enumerate([(10_000_000, 1_500_000), (4_200_000, 400_000)], start=9):
        hist = _series(range(35, 0, -1), lambda d, n=normal: _daily_obs(d, n, round(n * 1.1)))
        cases.append(
            {
                "id": f"NRD_{idx:02d}",
                "title": f"Retail conditional discount mask {idx}",
                "regime": "full_history",
                "now_ts": BASE_NOW.isoformat(),
                "expected_verdict": "NO_REAL_DISCOUNT",
                "expected_old_normal_vnd": normal,
                "expected_traps": ["T5_CONDITIONAL_MASK"],
                "history": hist,
                "current": _daily_obs(
                    0,
                    normal,
                    round(normal * 1.1),
                    cond_offers=[{"title": "Giảm qua VNPay-QR", "kind": "ewallet", "estimated_discount_vnd": cond_disc}],
                ),
            }
        )

    # 11..12: Trivial noise (< 10.000đ or < 2%) + gift stripped warning
    for idx, (normal, sale) in enumerate([(150_000, 145_000), (1_000_000, 985_000)], start=11):
        hist = _series(
            range(30, 0, -1),
            lambda d, n=normal, i=idx: _daily_obs(
                d, _jitter_price(n, 0.01), round(n * 1.1), gifts=["Túi mini 15ml"] if i == 12 else []
            ),
        )
        cases.append(
            {
                "id": f"NRD_{idx:02d}",
                "title": f"Minor noise / gift removal {idx}",
                "regime": "full_history",
                "now_ts": BASE_NOW.isoformat(),
                "expected_verdict": "NO_REAL_DISCOUNT",
                "expected_old_normal_vnd": normal,
                "expected_traps": ["T4_BAIT_SKU_DRIFT"] if idx == 12 else [],
                "history": hist,
                "current": _daily_obs(0, sale, round(normal * 1.1), gifts=[]),
            }
        )

    # --- 5. OVERPRICED_VS_HISTORY (8 cases) ---
    # 1..4: Direct price increase or regular voucher removed (+6% to +15%)
    for idx, (normal_sell, normal_v, cur_sell) in enumerate(
        [(500_000, 50_000, 495_000), (300_000, 0, 330_000), (800_000, 80_000, 780_000), (450_000, 0, 490_000)],
        start=1,
    ):
        hist = _series(range(35, 0, -1), lambda d, ns=normal_sell, nv=normal_v: _daily_obs(d, ns, round(ns * 1.1), shop_v=nv))
        cases.append(
            {
                "id": f"OVP_{idx:02d}",
                "title": f"Overpriced vs normal effective price {idx}",
                "regime": "full_history",
                "now_ts": BASE_NOW.isoformat(),
                "expected_verdict": "OVERPRICED_VS_HISTORY",
                "expected_old_normal_vnd": normal_sell - normal_v,
                "expected_traps": [],
                "history": hist,
                "current": _daily_obs(0, cur_sell, round(normal_sell * 1.1)),
            }
        )

    # 5..8: T4 Pack-size reduction (Combo 2 at 600k = 300k/chai -> 1 chai at 340k = +13.3% unit price!)
    for idx, (combo2, single_now) in enumerate(
        [(600_000, 340_000), (500_000, 280_000), (800_000, 440_000), (400_000, 225_000)],
        start=5,
    ):
        hist = _series(
            range(35, 0, -1),
            lambda d, c2=combo2: _daily_obs(d, c2, round(c2 * 1.1), pack_qty=2.0, unit_label="chai"),
        )
        cases.append(
            {
                "id": f"OVP_{idx:02d}",
                "title": f"Pack-size shrinkage T4 drift {idx}",
                "regime": "full_history",
                "now_ts": BASE_NOW.isoformat(),
                "expected_verdict": "OVERPRICED_VS_HISTORY",
                "expected_old_normal_vnd": round(combo2 / 2),
                "expected_traps": ["T4_BAIT_SKU_DRIFT"],
                "history": hist,
                "current": _daily_obs(0, single_now, round(single_now * 1.1), pack_qty=1.0, unit_label="chai"),
            }
        )

    # --- 6. INSUFFICIENT_HISTORY (6 cases) ---
    for idx, days_cnt in enumerate([0, 2, 4, 5, 3, 1], start=1):
        hist = _series(range(days_cnt, 0, -1), lambda d: _daily_obs(d, 450_000, 550_000))
        peers = [450_000, 480_000, 520_000] if idx == 6 else None
        cur_sell = 29_000 if idx == 6 else 420_000
        cases.append(
            {
                "id": f"INS_{idx:02d}",
                "title": f"Insufficient history ({days_cnt}d) case {idx}",
                "regime": "cold_start",
                "now_ts": BASE_NOW.isoformat(),
                "expected_verdict": "INSUFFICIENT_HISTORY",
                "expected_old_normal_vnd": None,
                "expected_traps": ["T4_BAIT_SKU_DRIFT"] if idx == 6 else [],
                "listing_peer_selling_prices": peers,
                "history": hist,
                "current": _daily_obs(0, cur_sell, 550_000),
            }
        )

    return cases


def main() -> None:
    out_path = Path(__file__).resolve().parent / "benchmark_dataset.json"
    cases = build_cases()
    payload = {
        "name": "DealTruth VN Benchmark v1",
        "total_cases": len(cases),
        "cases": cases,
    }
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Generated {len(cases)} benchmark cases at {out_path}")


if __name__ == "__main__":
    main()
