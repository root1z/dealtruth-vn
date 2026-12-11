"""Shared research benchmark evaluator used by CLI and Web Research Lab API."""

import json
from datetime import datetime
from pathlib import Path

import yaml

from dealtruth.engine.detector import evaluate_sku_deal
from dealtruth.engine.models import CrossShopQuote, DealVerdict, PriceObservation, TrapCode

VERDICT_LABELS = [v.value for v in DealVerdict]


def _compute_classification_metrics(
    y_true: list[str], y_pred: list[str], labels: list[str]
) -> dict:
    matrix: dict[str, dict[str, int]] = {t: {p: 0 for p in labels} for t in labels}
    for t, p in zip(y_true, y_pred, strict=True):
        if t in matrix and p in matrix[t]:
            matrix[t][p] += 1

    per_class: dict[str, dict[str, float | int]] = {}
    f1_scores: list[float] = []
    for label in labels:
        tp = matrix[label][label]
        fp = sum(matrix[other][label] for other in labels if other != label)
        fn = sum(matrix[label][other] for other in labels if other != label)
        support = tp + fn
        prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        per_class[label] = {
            "support": support,
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
        }
        if support > 0:
            f1_scores.append(f1)

    macro_f1 = round(sum(f1_scores) / len(f1_scores), 4) if f1_scores else 0.0
    accuracy = round(
        sum(1 for t, p in zip(y_true, y_pred, strict=True) if t == p) / max(len(y_true), 1), 4
    )
    return {
        "accuracy": accuracy,
        "macro_f1": macro_f1,
        "per_class": per_class,
        "confusion_matrix": matrix,
    }


def run_benchmark_evaluation(dataset_path: Path) -> dict:
    """Evaluate DealTruth engine against the labeled benchmark JSON dataset."""
    raw = json.loads(dataset_path.read_text(encoding="utf-8"))
    cases = raw.get("cases", [])

    y_true: list[str] = []
    y_pred: list[str] = []
    full_apes: list[float] = []
    cold_apes: list[float] = []
    trap_hits = {t.value: {"tp": 0, "fp": 0, "fn": 0} for t in TrapCode}
    case_results: list[dict] = []

    for case in cases:
        now_ts = datetime.fromisoformat(case["now_ts"])
        current = PriceObservation.model_validate(case["current"])
        history = [PriceObservation.model_validate(h) for h in case.get("history", [])]
        peers = case.get("listing_peer_selling_prices") or None
        cross = [CrossShopQuote.model_validate(q) for q in case.get("cross_shop_quotes", [])]

        res = evaluate_sku_deal(
            current,
            history,
            now_ts=now_ts,
            listing_peer_selling_prices=peers,
            cross_shop_quotes=cross,
        )

        expected_verdict = case["expected_verdict"]
        y_true.append(expected_verdict)
        y_pred.append(res.verdict.value)

        expected_old = case.get("expected_old_normal_vnd")
        ape = None
        if expected_old and expected_old > 0 and res.baseline is not None:
            ape = abs(res.baseline.old_normal_price_vnd - expected_old) / expected_old * 100.0
            if case.get("regime") == "cold_start":
                cold_apes.append(ape)
            else:
                full_apes.append(ape)

        expected_traps = set(case.get("expected_traps", []))
        actual_traps = {t.code.value for t in res.traps}
        for code in trap_hits:
            if code in expected_traps and code in actual_traps:
                trap_hits[code]["tp"] += 1
            elif code not in expected_traps and code in actual_traps:
                trap_hits[code]["fp"] += 1
            elif code in expected_traps and code not in actual_traps:
                trap_hits[code]["fn"] += 1

        case_results.append(
            {
                "id": case["id"],
                "title": case["title"],
                "regime": case.get("regime", "full_history"),
                "expected_verdict": expected_verdict,
                "predicted_verdict": res.verdict.value,
                "verdict_match": expected_verdict == res.verdict.value,
                "expected_old_normal_vnd": expected_old,
                "predicted_old_normal_vnd": res.baseline.old_normal_price_vnd if res.baseline else None,
                "ape_pct": round(ape, 3) if ape is not None else None,
                "expected_traps": sorted(expected_traps),
                "predicted_traps": sorted(actual_traps),
            }
        )

    cls_metrics = _compute_classification_metrics(y_true, y_pred, VERDICT_LABELS)
    t2_recall = cls_metrics["per_class"][DealVerdict.FAKE_DISCOUNT_PUMP_AND_DROP.value]["recall"]
    mape_full = round(sum(full_apes) / len(full_apes), 4) if full_apes else 0.0
    mape_cold = round(sum(cold_apes) / len(cold_apes), 4) if cold_apes else 0.0

    trap_summary = {}
    for code, counts in trap_hits.items():
        tp, fp, fn = counts["tp"], counts["fp"], counts["fn"]
        prec = tp / (tp + fp) if (tp + fp) > 0 else 1.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 1.0
        trap_summary[code] = {
            **counts,
            "precision": round(prec, 4),
            "recall": round(rec, 4),
        }

    return {
        "total_cases": len(cases),
        "accuracy": cls_metrics["accuracy"],
        "macro_f1": cls_metrics["macro_f1"],
        "t2_pump_and_drop_recall": t2_recall,
        "mape_full_history_pct": mape_full,
        "mape_cold_start_pct": mape_cold,
        "acceptance_gates": {
            "macro_f1_ge_0_90": cls_metrics["macro_f1"] >= 0.90,
            "t2_recall_ge_0_95": t2_recall >= 0.95,
            "mape_full_le_3_pct": mape_full <= 3.0,
            "mape_cold_le_5_pct": mape_cold <= 5.0,
        },
        "per_class": cls_metrics["per_class"],
        "confusion_matrix": cls_metrics["confusion_matrix"],
        "trap_metrics": trap_summary,
        "cases": case_results,
    }


def load_seed_watchlist_summary(seed_path: Path) -> dict:
    """Summarize the 40-SKU research watchlist YAML by category and platform."""
    if not seed_path.exists():
        return {"groups": 0, "total_listings": 0, "by_category": {}, "by_platform": {}, "items": []}
    data = yaml.safe_load(seed_path.read_text(encoding="utf-8")) or {}
    groups = data.get("canonical_groups", [])
    by_cat: dict[str, int] = {}
    by_plat: dict[str, int] = {}
    flat_items: list[dict] = []
    for g in groups:
        cat = g.get("category", "tech_appliance")
        for l_item in g.get("listings", []):
            plat = l_item.get("platform", "unknown")
            by_cat[cat] = by_cat.get(cat, 0) + 1
            by_plat[plat] = by_plat.get(plat, 0) + 1
            flat_items.append(
                {
                    "slug": g["slug"],
                    "brand": g.get("brand"),
                    "model_code": g.get("model_code"),
                    "category": cat,
                    "platform": plat,
                    "shop_name": l_item.get("shop_name"),
                    "poll_mode": l_item.get("poll_mode"),
                    "url": l_item.get("url"),
                }
            )
    return {
        "groups": len(groups),
        "total_listings": len(flat_items),
        "by_category": by_cat,
        "by_platform": by_plat,
        "items": flat_items,
    }
