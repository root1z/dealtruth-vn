"""True-Discount & Anti-Fake Pricing Analytics Engine."""

from dealtruth.engine.baseline import compute_dual_anchor_baseline
from dealtruth.engine.detector import evaluate_sku_deal
from dealtruth.engine.models import (
    ConditionalOffer,
    ConfidenceLevel,
    CrossShopQuote,
    DealAnalysisResult,
    DealVerdict,
    Platform,
    PriceBreakdown,
    PriceObservation,
    SourceType,
    TrapCode,
    TrapSignal,
    VoucherItem,
    VoucherScope,
)
from dealtruth.engine.voucher import calculate_price_layers, compute_gift_signature

__all__ = [
    "ConfidenceLevel",
    "ConditionalOffer",
    "CrossShopQuote",
    "DealAnalysisResult",
    "DealVerdict",
    "Platform",
    "PriceBreakdown",
    "PriceObservation",
    "SourceType",
    "TrapCode",
    "TrapSignal",
    "VoucherItem",
    "VoucherScope",
    "calculate_price_layers",
    "compute_dual_anchor_baseline",
    "compute_gift_signature",
    "evaluate_sku_deal",
]
