"""Affiliate monetization unit economics simulator, sensitivity grid, and viability gates."""

import math
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import yaml


@dataclass(frozen=True)
class NicheScenarioInput:
    """Input parameters for one VN affiliate niche monetization scenario."""

    niche_id: str
    niche_label_vi: str
    scenario: str  # bear | base | bull
    aov_vnd: int
    commission_rate: float
    commission_cap_vnd: int | None
    cpa_payout_vnd: int | None
    raw_cvr: float
    attribution_retention: float
    cancel_rate: float
    pit_tax_rate: float = 0.10
    fixed_monthly_cost_vnd: int = 250_000


DEFAULT_VN_NICHES: tuple[NicheScenarioInput, ...] = (
    # 1. Shopee / Tiki mass coupon aggregation (subject to 30-40k base order cap)
    NicheScenarioInput(
        niche_id="shopee_mass_coupon",
        niche_label_vi="Mã đại trà Shopee / Tiki (bị chặn trần ~35.000đ/đơn)",
        scenario="bear",
        aov_vnd=250_000,
        commission_rate=0.025,
        commission_cap_vnd=35_000,
        cpa_payout_vnd=None,
        raw_cvr=0.025,
        attribution_retention=0.55,
        cancel_rate=0.28,
    ),
    NicheScenarioInput(
        niche_id="shopee_mass_coupon",
        niche_label_vi="Mã đại trà Shopee / Tiki (bị chặn trần ~35.000đ/đơn)",
        scenario="base",
        aov_vnd=320_000,
        commission_rate=0.030,
        commission_cap_vnd=35_000,
        cpa_payout_vnd=None,
        raw_cvr=0.040,
        attribution_retention=0.65,
        cancel_rate=0.22,
    ),
    NicheScenarioInput(
        niche_id="shopee_mass_coupon",
        niche_label_vi="Mã đại trà Shopee / Tiki (bị chặn trần ~35.000đ/đơn)",
        scenario="bull",
        aov_vnd=400_000,
        commission_rate=0.040,
        commission_cap_vnd=35_000,
        cpa_payout_vnd=None,
        raw_cvr=0.055,
        attribution_retention=0.75,
        cancel_rate=0.18,
    ),
    # 2. Tech & Home Appliances (CellphoneS, FPT Shop, Shopee Mall XTRA - uncapped)
    NicheScenarioInput(
        niche_id="tech_retail_xtra",
        niche_label_vi="Công nghệ & Gia dụng chính hãng (CellphoneS / FPT / Shopee XTRA)",
        scenario="bear",
        aov_vnd=2_000_000,
        commission_rate=0.015,
        commission_cap_vnd=None,
        cpa_payout_vnd=None,
        raw_cvr=0.018,
        attribution_retention=0.65,
        cancel_rate=0.18,
    ),
    NicheScenarioInput(
        niche_id="tech_retail_xtra",
        niche_label_vi="Công nghệ & Gia dụng chính hãng (CellphoneS / FPT / Shopee XTRA)",
        scenario="base",
        aov_vnd=3_000_000,
        commission_rate=0.022,
        commission_cap_vnd=None,
        cpa_payout_vnd=None,
        raw_cvr=0.028,
        attribution_retention=0.75,
        cancel_rate=0.15,
    ),
    NicheScenarioInput(
        niche_id="tech_retail_xtra",
        niche_label_vi="Công nghệ & Gia dụng chính hãng (CellphoneS / FPT / Shopee XTRA)",
        scenario="bull",
        aov_vnd=4_500_000,
        commission_rate=0.030,
        commission_cap_vnd=None,
        cpa_payout_vnd=None,
        raw_cvr=0.040,
        attribution_retention=0.85,
        cancel_rate=0.12,
    ),
    # 3. Beauty & FMCG on TikTok Shop CPS / Shopee XTRA
    NicheScenarioInput(
        niche_id="tiktok_beauty_fmcg",
        niche_label_vi="Mỹ phẩm & Tiêu dùng (TikTok Shop CPS / Shopee XTRA không trần)",
        scenario="bear",
        aov_vnd=260_000,
        commission_rate=0.080,
        commission_cap_vnd=None,
        cpa_payout_vnd=None,
        raw_cvr=0.025,
        attribution_retention=0.50,
        cancel_rate=0.25,
    ),
    NicheScenarioInput(
        niche_id="tiktok_beauty_fmcg",
        niche_label_vi="Mỹ phẩm & Tiêu dùng (TikTok Shop CPS / Shopee XTRA không trần)",
        scenario="base",
        aov_vnd=340_000,
        commission_rate=0.110,
        commission_cap_vnd=None,
        cpa_payout_vnd=None,
        raw_cvr=0.038,
        attribution_retention=0.60,
        cancel_rate=0.20,
    ),
    NicheScenarioInput(
        niche_id="tiktok_beauty_fmcg",
        niche_label_vi="Mỹ phẩm & Tiêu dùng (TikTok Shop CPS / Shopee XTRA không trần)",
        scenario="bull",
        aov_vnd=450_000,
        commission_rate=0.150,
        commission_cap_vnd=None,
        cpa_payout_vnd=None,
        raw_cvr=0.050,
        attribution_retention=0.70,
        cancel_rate=0.15,
    ),
    # 4. Hybrid Finance & E-Wallet CPA (MB Bank, ShopeePay CPR)
    NicheScenarioInput(
        niche_id="hybrid_finance_cpa",
        niche_label_vi="Phối hợp CPA Tài chính / Ví (MB Bank, ShopeePay đã duyệt)",
        scenario="bear",
        aov_vnd=0,
        commission_rate=0.0,
        commission_cap_vnd=None,
        cpa_payout_vnd=45_000,
        raw_cvr=0.012,
        attribution_retention=0.75,
        cancel_rate=0.25,
    ),
    NicheScenarioInput(
        niche_id="hybrid_finance_cpa",
        niche_label_vi="Phối hợp CPA Tài chính / Ví (MB Bank, ShopeePay đã duyệt)",
        scenario="base",
        aov_vnd=0,
        commission_rate=0.0,
        commission_cap_vnd=None,
        cpa_payout_vnd=60_000,
        raw_cvr=0.020,
        attribution_retention=0.80,
        cancel_rate=0.20,
    ),
    NicheScenarioInput(
        niche_id="hybrid_finance_cpa",
        niche_label_vi="Phối hợp CPA Tài chính / Ví (MB Bank, ShopeePay đã duyệt)",
        scenario="bull",
        aov_vnd=0,
        commission_rate=0.0,
        commission_cap_vnd=None,
        cpa_payout_vnd=75_000,
        raw_cvr=0.030,
        attribution_retention=0.85,
        cancel_rate=0.15,
    ),
)

RESEARCH_HYPOTHESES: list[dict[str, str]] = [
    {
        "id": "H1",
        "title": "Đơn vị kinh tế theo ngách (Uncapped vs Cap)",
        "hypothesis": "Ngách Công nghệ/Gia dụng (CellphoneS, FPT, Shopee XTRA) và TikTok Shop CPS tạo EPC thực nhận >= 3x so với bắn mã Shopee phổ thông bị chặn trần ~35.000đ/đơn.",
        "metric": "EPC ròng (đ/click), AOV, Approval Rate (%)",
        "falsification": "EPC toàn phễu < 200đ/click hoặc tỷ lệ hủy/từ chối > 40%.",
    },
    {
        "id": "H2",
        "title": "Kênh kéo traffic nhanh trong 60 ngày đầu",
        "hypothesis": "Nội dung bóc sale ảo vs deal thật trên Telegram + Social ngắn (Facebook/Threads/TikTok) tạo click chất lượng nhanh hơn SEO Web Coupon thuần trong giai đoạn đầu.",
        "metric": "Giờ công / 100 click hợp lệ, CTR bài đăng, Tăng trưởng subscriber/tuần",
        "falsification": "CTR < 1,5% hoặc sau 4 tuần không đạt >= 500 click thực/tháng.",
    },
    {
        "id": "H3",
        "title": "Lợi thế khác biệt của Kiểm toán Giá + Poster PNG",
        "hypothesis": "Bài đăng có chứng minh giá cũ 30–90 ngày + Poster PNG (exp_audit_card) đạt CTR và hiệu suất đơn cao hơn >= 40% so với tổng hợp mã thuần (exp_voucher_plain).",
        "metric": "A/B CTR (/go/ click / lượt xem) và EPC theo experiment_group",
        "falsification": "Chênh lệch CTR giữa exp_audit_card và exp_voucher_plain < 15%.",
    },
    {
        "id": "H4",
        "title": "Rò rỉ Last-Click trên App & Khung Giờ Vàng",
        "hypothesis": "Link tối ưu mở App kết hợp đẩy kèo sát khung giờ vàng (23:30–00:15 ngày đôi/Payday) giữ tỷ lệ chuyển đổi hiệu dụng (Effective CVR) >= 2%.",
        "metric": "Effective CVR (Đơn sàn / Click /go/) theo giờ vàng vs giờ thường",
        "falsification": "Effective CVR < 1% dù CTR cao (bị KOC livestream khác đè Last-Click).",
    },
    {
        "id": "H5",
        "title": "Tính bền vững dữ liệu & Tuân thủ sàn",
        "hypothesis": "Có thể lấy nguồn chính thống qua Shopee Affiliate Open GraphQL API / AccessTrade MCN / Extension opt-in mà giữ 0 cảnh báo vi phạm scraping/spam trong 30 ngày.",
        "metric": "Trạng thái duyệt chiến dịch Shopee/TikTok/Lazada; số cảnh báo IVT",
        "falsification": "Bị từ chối toàn bộ chiến dịch sàn lớn hoặc bị gắn cờ Invalid Traffic.",
    },
    {
        "id": "H6",
        "title": "Doanh thu lai (Hybrid Monetization)",
        "hypothesis": "Kết hợp CPA Tài chính/Ví (MB Bank, ShopeePay đã duyệt) hoặc gói công cụ/cảnh báo giá cho Chủ shop & KOC giảm rủi ro khi sàn cắt hoa hồng.",
        "metric": "Tỷ trọng doanh thu ngoài CPS sàn (%) và mức độ sẵn sàng trả phí (WTP)",
        "falsification": "100% doanh thu phụ thuộc 1 sàn và khảo sát WTP < 10%.",
    },
]

EXPERIMENT_GROUPS: list[dict[str, str]] = [
    {
        "id": "exp_audit_card",
        "label_vi": "Treatment: Deal kiểm toán 3 lớp + Poster PNG",
        "description": "Bài đăng kèm chứng cứ giá cũ 30–90 ngày, ảnh Poster PNG và nút bấm CTA.",
    },
    {
        "id": "exp_voucher_plain",
        "label_vi": "Control: Bản tin mã giảm giá thuần (Text)",
        "description": "Nhóm đối chứng chỉ liệt kê mã giảm giá văn bản thuần để đo chênh lệch H3.",
    },
    {
        "id": "exp_golden_hour",
        "label_vi": "Treatment: Kèo sát Giờ Vàng (23:30–00:15)",
        "description": "Đo hiệu quả chống mất cookie Last-Click khi phát tín hiệu ngay trước lúc chốt đơn.",
    },
    {
        "id": "exp_opp04_tech_cpa",
        "label_vi": "OPP_04+05: Kèo Tech Không Trần + Ưu đãi Ví/Thẻ",
        "description": "Radar đồ công nghệ chính hãng (CellphoneS/Shopee XTRA) gắn kèm tiện ích thanh toán Ví/Ngân hàng số.",
    },
    {
        "id": "exp_opp05_finance",
        "label_vi": "OPP_05: Máy tính Trả góp / Ví / Ngân hàng số CPA",
        "description": "Click chuyển đổi từ công cụ so sánh Ví điện tử, Thẻ hoàn tiền và Trả góp 0% tuân thủ NHNN.",
    },
    {
        "id": "exp_bot_direct",
        "label_vi": "Kênh Bot Telegram tra mã & bọc link",
        "description": "Người dùng tự dán link sản phẩm hoặc dùng /ma, /tim qua @affconsole_bot.",
    },
    {
        "id": "organic",
        "label_vi": "Tự nhiên / Khác (Organic Web)",
        "description": "Click phát sinh tự nhiên từ Sổ Kiểm Toán hoặc link công cụ mặc định.",
    },
]

GATE_THRESHOLDS: dict[str, float | int] = {
    "min_sample_clicks": 100,
    "go_min_approved_epc_vnd": 400,
    "go_min_effective_cvr_pct": 2.0,
    "go_min_approval_rate_pct": 70.0,
    "go_min_weekly_growth_pct": 15.0,
    "stop_below_epc_vnd": 200,
    "stop_sample_clicks": 300,
    "pivot_leakage_cvr_pct": 1.0,
}


def compute_scenario_metrics(
    inp: NicheScenarioInput,
    monthly_targets_vnd: tuple[int, ...] = (5_000_000, 10_000_000, 30_000_000),
) -> dict:
    """Compute gross/net EPC, effective CVR, cap binding, and daily click break-even targets."""
    uncapped_gross = (
        inp.cpa_payout_vnd if inp.cpa_payout_vnd is not None else round(inp.aov_vnd * inp.commission_rate)
    )
    if inp.cpa_payout_vnd is None and inp.commission_cap_vnd is not None:
        gross_comm = min(uncapped_gross, inp.commission_cap_vnd)
        cap_hit = uncapped_gross > inp.commission_cap_vnd
    else:
        gross_comm = uncapped_gross
        cap_hit = False

    effective_cvr = max(0.0, inp.raw_cvr * inp.attribution_retention * (1.0 - inp.cancel_rate))
    gross_epc_vnd = gross_comm * effective_cvr
    net_epc_vnd = gross_epc_vnd * (1.0 - inp.pit_tax_rate)

    break_even_targets: list[dict[str, int | None]] = []
    clicks_daily_by_target: dict[int, int | None] = {}
    for target in monthly_targets_vnd:
        if net_epc_vnd > 0:
            monthly_clicks = math.ceil((target + inp.fixed_monthly_cost_vnd) / net_epc_vnd)
            daily_clicks = math.ceil(monthly_clicks / 30)
        else:
            monthly_clicks = None
            daily_clicks = None
        clicks_daily_by_target[target] = daily_clicks
        break_even_targets.append(
            {
                "target_monthly_net_vnd": target,
                "clicks_needed_monthly": monthly_clicks,
                "clicks_needed_daily": daily_clicks,
            }
        )

    return {
        **asdict(inp),
        "uncapped_gross_comm_per_order_vnd": uncapped_gross,
        "gross_comm_per_order_vnd": gross_comm,
        "cap_hit": cap_hit,
        "effective_cvr": round(effective_cvr, 6),
        "effective_cvr_pct": round(effective_cvr * 100.0, 2),
        "gross_epc_vnd": round(gross_epc_vnd, 1),
        "net_epc_vnd": round(net_epc_vnd, 1),
        "clicks_daily_5m": clicks_daily_by_target.get(5_000_000),
        "clicks_daily_10m": clicks_daily_by_target.get(10_000_000),
        "clicks_daily_30m": clicks_daily_by_target.get(30_000_000),
        "break_even_targets": break_even_targets,
        "net_profit_at_300_clicks_day_vnd": round(300 * 30 * net_epc_vnd - inp.fixed_monthly_cost_vnd),
        "net_profit_at_1000_clicks_day_vnd": round(1000 * 30 * net_epc_vnd - inp.fixed_monthly_cost_vnd),
    }


def compute_cap_impact_comparison(
    order_value_vnd: int = 3_000_000,
    commission_rate: float = 0.025,
    shopee_base_cap_vnd: int = 35_000,
) -> dict:
    """Quantify Shopee base order commission cap distortion vs uncapped XTRA / CellphoneS."""
    uncapped_vnd = round(order_value_vnd * commission_rate)
    capped_vnd = min(uncapped_vnd, shopee_base_cap_vnd)
    lost_vnd = max(0, uncapped_vnd - capped_vnd)
    loss_pct = round((lost_vnd / uncapped_vnd) * 100.0, 1) if uncapped_vnd > 0 else 0.0
    effective_capped_rate_pct = round((capped_vnd / order_value_vnd) * 100.0, 2) if order_value_vnd > 0 else 0.0
    return {
        "order_value_vnd": order_value_vnd,
        "nominal_rate_pct": round(commission_rate * 100.0, 2),
        "shopee_base_cap_vnd": shopee_base_cap_vnd,
        "capped_commission_vnd": capped_vnd,
        "uncapped_commission_vnd": uncapped_vnd,
        "lost_commission_vnd": lost_vnd,
        "commission_loss_pct": loss_pct,
        "effective_capped_rate_pct": effective_capped_rate_pct,
    }


def compute_sensitivity_grid(niche_id: str = "tech_retail_xtra") -> list[dict]:
    """Build a 3x3 sensitivity matrix over raw_cvr multipliers and Last-Click retention."""
    base_inp = next(
        (s for s in DEFAULT_VN_NICHES if s.niche_id == niche_id and s.scenario == "base"),
        DEFAULT_VN_NICHES[0],
    )
    rows: list[dict] = []
    for cvr_mult in (0.7, 1.0, 1.3):
        for retention in (0.50, 0.70, 0.85):
            varied = replace(
                base_inp,
                raw_cvr=round(base_inp.raw_cvr * cvr_mult, 4),
                attribution_retention=retention,
            )
            metrics = compute_scenario_metrics(varied)
            rows.append(
                {
                    "cvr_multiplier": cvr_mult,
                    "raw_cvr_pct": round(varied.raw_cvr * 100.0, 2),
                    "attribution_retention_pct": round(retention * 100.0, 0),
                    "effective_cvr_pct": metrics["effective_cvr_pct"],
                    "net_epc_vnd": metrics["net_epc_vnd"],
                    "clicks_daily_10m": metrics["clicks_daily_10m"],
                }
            )
    return rows


def evaluate_viability_gates(
    *,
    total_clicks: int,
    approved_epc_vnd: float,
    effective_cvr_pct: float,
    approval_rate_pct: float,
    has_major_platform_approved: bool,
    weekly_growth_pct: float | None = None,
) -> dict:
    """Evaluate live Phase 2 metrics against quantitative Go / Pivot / Stop thresholds."""
    checks = {
        "sufficient_clicks": total_clicks >= GATE_THRESHOLDS["min_sample_clicks"],
        "epc_ge_400": approved_epc_vnd >= GATE_THRESHOLDS["go_min_approved_epc_vnd"],
        "cvr_ge_2_pct": effective_cvr_pct >= GATE_THRESHOLDS["go_min_effective_cvr_pct"],
        "approval_ge_70_pct": approval_rate_pct >= GATE_THRESHOLDS["go_min_approval_rate_pct"],
        "major_platform_approved": has_major_platform_approved,
        "growth_ge_15_pct": (
            weekly_growth_pct is None or weekly_growth_pct >= GATE_THRESHOLDS["go_min_weekly_growth_pct"]
        ),
    }

    if total_clicks < GATE_THRESHOLDS["min_sample_clicks"]:
        missing = int(GATE_THRESHOLDS["min_sample_clicks"]) - total_clicks
        return {
            "verdict": "COLLECTING_DATA",
            "rationale_vi": (
                f"Chưa đủ cỡ mẫu tối thiểu 100 click để chấm cổng Go/Pivot/Stop "
                f"(hiện có {total_clicks} click, cần thêm {missing} click trong Phase 2)."
            ),
            "checks": checks,
        }

    if (
        checks["epc_ge_400"]
        and checks["cvr_ge_2_pct"]
        and checks["approval_ge_70_pct"]
        and checks["major_platform_approved"]
        and checks["growth_ge_15_pct"]
    ):
        return {
            "verdict": "GO",
            "rationale_vi": (
                f"Đạt toàn bộ ngưỡng mở rộng: EPC duyệt {approved_epc_vnd:.0f}đ/click, "
                f"Effective CVR {effective_cvr_pct:.2f}%, Approval {approval_rate_pct:.1f}%."
            ),
            "checks": checks,
        }

    if approved_epc_vnd < GATE_THRESHOLDS["stop_below_epc_vnd"] and total_clicks >= GATE_THRESHOLDS["stop_sample_clicks"]:
        if effective_cvr_pct < GATE_THRESHOLDS["pivot_leakage_cvr_pct"]:
            return {
                "verdict": "PIVOT",
                "rationale_vi": (
                    f"Rò rỉ Last-Click nặng (CVR {effective_cvr_pct:.2f}% < 1%, EPC {approved_epc_vnd:.0f}đ/click): "
                    "nên chuyển trục sang Tool/SaaS theo dõi giá đối thủ cho Chủ shop & KOC."
                ),
                "checks": checks,
            }
        return {
            "verdict": "STOP",
            "rationale_vi": (
                f"Sau {total_clicks} click, EPC duyệt chỉ đạt {approved_epc_vnd:.0f}đ/click (< 200đ) — "
                "dừng mở rộng Affiliate thuần, giữ hệ thống làm công cụ cá nhân."
            ),
            "checks": checks,
        }

    failed = [k for k, ok in checks.items() if not ok]
    return {
        "verdict": "PIVOT",
        "rationale_vi": (
            f"Đạt kết quả trung tính (EPC duyệt {approved_epc_vnd:.0f}đ/click, CVR {effective_cvr_pct:.2f}%). "
            f"Cần tối ưu các tiêu chí chưa đạt ({', '.join(failed)}) hoặc kết hợp mô hình Hybrid/SaaS."
        ),
        "checks": checks,
    }


def load_competitor_benchmark(yaml_path: Path | None) -> dict:
    """Load structured VN competitor benchmark YAML safely."""
    empty = {"vn_market_context": {}, "competitors": []}
    if yaml_path is None or not yaml_path.exists():
        return empty
    raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        return empty
    return {
        "vn_market_context": raw.get("vn_market_context") or {},
        "competitors": raw.get("competitors") or [],
    }


def run_affiliate_economics_model(competitor_yaml_path: Path | None = None) -> dict:
    """Compute full Phase 1 simulation tables, cap analysis, sensitivity grid, and benchmarks."""
    scenarios = [compute_scenario_metrics(inp) for inp in DEFAULT_VN_NICHES]

    by_niche: dict[str, dict] = {}
    for row in scenarios:
        nid = row["niche_id"]
        if nid not in by_niche:
            by_niche[nid] = {
                "niche_id": nid,
                "niche_label_vi": row["niche_label_vi"],
                "scenarios": {},
            }
        by_niche[nid]["scenarios"][row["scenario"]] = row

    comp_data = load_competitor_benchmark(competitor_yaml_path)
    return {
        "assumptions": {
            "pit_tax_rate_pct": 10.0,
            "fixed_monthly_cost_vnd": 250_000,
            "monthly_targets_vnd": [5_000_000, 10_000_000, 30_000_000],
        },
        "niches": list(by_niche.values()),
        "scenarios_flat": scenarios,
        "cap_impact": compute_cap_impact_comparison(),
        "sensitivity_grid": compute_sensitivity_grid("tech_retail_xtra"),
        "vn_market_context": comp_data["vn_market_context"],
        "competitors": comp_data["competitors"],
        "hypotheses": RESEARCH_HYPOTHESES,
        "experiment_groups": EXPERIMENT_GROUPS,
        "gate_thresholds": GATE_THRESHOLDS,
    }
