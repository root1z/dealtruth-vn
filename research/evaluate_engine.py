"""CLI script to evaluate DealTruth engine on benchmark_dataset.json and write research report."""

import argparse
import json
from pathlib import Path

from dealtruth.research_eval import load_seed_watchlist_summary, run_benchmark_evaluation


def write_markdown_report(report: dict, seed_summary: dict, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    gates = report["acceptance_gates"]
    lines = [
        "# Báo cáo Thực nghiệm & Đánh giá Benchmark — DealTruth VN",
        "",
        "## 1. Tổng hợp Chỉ số Đánh giá Tự động (60 Kịch bản Chuẩn)",
        "",
        f"- **Tổng số kịch bản kiểm thử**: `{report['total_cases']}`",
        f"- **Accuracy tổng thể**: `{report['accuracy'] * 100:.2f}%`",
        f"- **Macro-F1 Score**: `{report['macro_f1']:.4f}` (Mục tiêu `>= 0.90`: `{'ĐẠT' if gates['macro_f1_ge_0_90'] else 'CHƯA ĐẠT'}`)",
        f"- **Recall bẫy T2_PUMP_AND_DROP**: `{report['t2_pump_and_drop_recall'] * 100:.2f}%` (Mục tiêu `>= 95%`: `{'ĐẠT' if gates['t2_recall_ge_0_95'] else 'CHƯA ĐẠT'}`)",
        f"- **MAPE ước lượng Giá cũ (Đủ lịch sử >= 21d)**: `{report['mape_full_history_pct']:.3f}%` (Mục tiêu `<= 3.0%`: `{'ĐẠT' if gates['mape_full_le_3_pct'] else 'CHƯA ĐẠT'}`)",
        f"- **MAPE ước lượng Giá cũ (Cold-Start 12d / Backfill)**: `{report['mape_cold_start_pct']:.3f}%` (Mục tiêu `<= 5.0%`: `{'ĐẠT' if gates['mape_cold_le_5_pct'] else 'CHƯA ĐẠT'}`)",
        "",
        "## 2. Hiệu năng theo từng Nhãn Kết luận (`DealVerdict`)",
        "",
        "| Nhãn kết luận | Số mẫu | Precision | Recall | F1-Score |",
        "| :--- | ---: | ---: | ---: | ---: |",
    ]
    for label, stats in report["per_class"].items():
        lines.append(
            f"| `{label}` | {stats['support']} | {stats['precision']:.4f} | {stats['recall']:.4f} | {stats['f1']:.4f} |"
        )

    lines.extend(
        [
            "",
            "## 3. Hiệu năng phát hiện 5 Bẫy Giảm giá Ảo",
            "",
            "| Mã bẫy | TP | FP | FN | Precision | Recall |",
            "| :--- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for code, stats in report["trap_metrics"].items():
        lines.append(
            f"| `{code}` | {stats['tp']} | {stats['fp']} | {stats['fn']} | {stats['precision']:.4f} | {stats['recall']:.4f} |"
        )

    lines.extend(
        [
            "",
            "## 4. Tập mẫu Theo dõi Thực địa (`seed_watchlist.yaml`)",
            "",
            f"- **Nhóm sản phẩm đối chiếu chéo (Canonical Groups)**: `{seed_summary['groups']}`",
            f"- **Tổng số Listing theo dõi trên sàn/chuỗi**: `{seed_summary['total_listings']}`",
            f"- **Phân bổ ngành hàng**: `{json.dumps(seed_summary['by_category'], ensure_ascii=False)}`",
            f"- **Phân bổ theo sàn/chuỗi**: `{json.dumps(seed_summary['by_platform'], ensure_ascii=False)}`",
        ]
    )
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate DealTruth VN pricing engine")
    parser.add_argument(
        "--dataset",
        type=Path,
        default=Path("research/benchmark_dataset.json"),
        help="Path to labeled benchmark JSON dataset",
    )
    parser.add_argument(
        "--seed",
        type=Path,
        default=Path("research/seed_watchlist.yaml"),
        help="Path to seed watchlist YAML",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("reports/research_findings.md"),
        help="Output Markdown report path",
    )
    args = parser.parse_args()

    report = run_benchmark_evaluation(args.dataset)
    seed_summary = load_seed_watchlist_summary(args.seed)
    write_markdown_report(report, seed_summary, args.report)

    print(
        json.dumps(
            {
                "total_cases": report["total_cases"],
                "accuracy": report["accuracy"],
                "macro_f1": report["macro_f1"],
                "t2_pump_and_drop_recall": report["t2_pump_and_drop_recall"],
                "mape_full_history_pct": report["mape_full_history_pct"],
                "mape_cold_start_pct": report["mape_cold_start_pct"],
                "acceptance_gates": report["acceptance_gates"],
            },
            indent=2,
        )
    )
    gates = report["acceptance_gates"]
    if not all(gates.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
