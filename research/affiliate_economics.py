"""CLI script to run the DealTruth VN affiliate unit-economics viability model."""

import argparse
import json
from pathlib import Path

from dealtruth.affiliate_economics import run_affiliate_economics_model


def write_markdown_summary(result: dict, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Tóm Tắt Mô Phỏng Đơn Vị Kinh Tế Affiliate — DealTruth VN",
        "",
        "| Ngách | Kịch bản | AOV | Hoa hồng/đơn (sau trần) | CVR hiệu dụng | EPC ròng (sau 10% thuế) | Click/ngày đạt 10tr/tháng | Lãi ròng @300 click/ngày |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for niche in result["niches"]:
        for sc_key in ("bear", "base", "bull"):
            sc = niche["scenarios"][sc_key]
            cap_note = " (Chạm trần)" if sc["cap_hit"] else ""
            lines.append(
                f"| {niche['niche_id']} | {sc_key} | {sc['aov_vnd']:,}đ | "
                f"{sc['gross_comm_per_order_vnd']:,}đ{cap_note} | {sc['effective_cvr_pct']:.2f}% | "
                f"{sc['net_epc_vnd']:.1f}đ | {sc['clicks_daily_10m']} | "
                f"{sc['net_profit_at_300_clicks_day_vnd']:,}đ |"
            )
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulate VN affiliate unit economics for DealTruth VN")
    parser.add_argument(
        "--competitors",
        type=Path,
        default=Path("research/competitor_benchmark.yaml"),
        help="Path to VN competitor benchmark YAML",
    )
    parser.add_argument("--json-out", type=Path, default=None, help="Optional output JSON report path")
    parser.add_argument("--markdown-out", type=Path, default=None, help="Optional output Markdown table path")
    args = parser.parse_args()

    result = run_affiliate_economics_model(args.competitors)
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.markdown_out is not None:
        write_markdown_summary(result, args.markdown_out)

    compact = {
        "assumptions": result["assumptions"],
        "cap_impact": result["cap_impact"],
        "niches": [
            {
                "niche_id": n["niche_id"],
                "niche_label_vi": n["niche_label_vi"],
                "scenarios": {
                    k: {
                        "gross_comm_per_order_vnd": v["gross_comm_per_order_vnd"],
                        "cap_hit": v["cap_hit"],
                        "effective_cvr_pct": v["effective_cvr_pct"],
                        "net_epc_vnd": v["net_epc_vnd"],
                        "clicks_daily_5m": v["clicks_daily_5m"],
                        "clicks_daily_10m": v["clicks_daily_10m"],
                        "clicks_daily_30m": v["clicks_daily_30m"],
                        "net_profit_at_300_clicks_day_vnd": v["net_profit_at_300_clicks_day_vnd"],
                    }
                    for k, v in n["scenarios"].items()
                },
            }
            for n in result["niches"]
        ],
        "sensitivity_grid": result["sensitivity_grid"],
        "competitors_count": len(result["competitors"]),
        "hypotheses_count": len(result["hypotheses"]),
    }
    print(json.dumps(compact, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
