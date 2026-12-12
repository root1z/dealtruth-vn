"""Unified crawl snapshot contract, SHA-256 event ID, and boundary validators."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from dealtruth.adapters.base import AdapterSkuPayload
from dealtruth.adapters.discovery import parse_product_url
from dealtruth.db.repository import _ensure_utc
from dealtruth.engine.models import ConditionalOffer, Platform, SourceType, VoucherItem

if TYPE_CHECKING:
    from dealtruth.api.schemas import SnapshotIngestRequest

_DEFAULT_SOURCE_CONFIDENCE: dict[SourceType, float] = {
    SourceType.WORKER_API: 1.00,
    SourceType.WORKER_HTML: 0.95,
    SourceType.EXTENSION_CAPTURE: 0.85,
    SourceType.BACKFILL_IMPORT: 0.65,
}

_FORBIDDEN_METADATA_KEYS: frozenset[str] = frozenset(
    {
        "cookie",
        "cookies",
        "set-cookie",
        "authorization",
        "bearer",
        "bearer_token",
        "access_token",
        "token",
        "raw_ip",
        "client_ip",
        "x-forwarded-for",
        "email",
        "phone",
        "cccd",
        "chat_id",
        "zalo_id",
        "bank_account",
    }
)


def compute_event_id(
    platform: Platform,
    item_id: str,
    sku_id: str,
    observed_at: datetime,
    source_type: SourceType,
) -> str:
    """Compute deterministic SHA-256 event_id bucketed by UTC minute."""
    utc_dt = _ensure_utc(observed_at)
    utc_minute_bucket = utc_dt.strftime("%Y%m%d%H%M")
    plat_val = platform.value if isinstance(platform, Platform) else str(platform)
    src_val = source_type.value if isinstance(source_type, SourceType) else str(source_type)
    raw = f"{plat_val}|{item_id}|{sku_id}|{utc_minute_bucket}|{src_val}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def classify_contract_error(exc: Exception) -> str:
    """Distinguish zero/negative price schema drift from general contract validation errors."""
    if isinstance(exc, ValidationError):
        for err in exc.errors():
            loc = err.get("loc") or ()
            inp = err.get("input")
            if "selling_price_vnd" in loc and isinstance(inp, (int, float)) and inp <= 0:
                return "SCHEMA_DRIFT_ZERO_PRICE"
    return "CONTRACT_VALIDATION_ERROR"


class CrawlSnapshotContract(BaseModel):
    """Canonical validated snapshot shared across worker adapters and extension ingest."""

    schema_version: Literal["1.0"] = "1.0"
    event_id: str = Field(min_length=1, max_length=128)
    observed_at: datetime
    platform: Platform
    platform_item_id: str = Field(min_length=1, max_length=128)
    platform_sku_id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=512)
    url: str = Field(min_length=8, max_length=1024)
    selling_price_vnd: int = Field(ge=1_000, le=500_000_000)
    original_price_vnd: int = Field(ge=0, le=1_000_000_000)
    pack_quantity: float = Field(default=1.0, gt=0.0, le=500.0)
    unit_label: str = Field(default="sản phẩm", min_length=1, max_length=64)
    public_vouchers: list[VoucherItem] = Field(default_factory=list)
    conditional_offers: list[ConditionalOffer] = Field(default_factory=list)
    gifts: list[str] = Field(default_factory=list)
    stock_status: str = Field(default="in_stock", min_length=1, max_length=32)
    source_type: SourceType
    source_confidence: float = Field(ge=0.1, le=1.0)
    extractor_version: str = Field(min_length=1, max_length=32)
    client_fingerprint_hash: str | None = Field(default=None, max_length=128)
    raw_metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("observed_at")
    @classmethod
    def _validate_utc_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("observed_at must be timezone-aware UTC")
        return value.astimezone(UTC)

    @field_validator("title")
    @classmethod
    def _validate_non_empty_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("title cannot be empty")
        return cleaned[:512]

    @field_validator("raw_metadata")
    @classmethod
    def _reject_pii_metadata(cls, value: dict[str, Any]) -> dict[str, Any]:
        stack: list[Any] = [value]
        while stack:
            curr = stack.pop()
            if isinstance(curr, dict):
                for key, item in curr.items():
                    if str(key).strip().lower() in _FORBIDDEN_METADATA_KEYS:
                        raise ValueError(f"Sensitive PII/cookie key is forbidden in raw_metadata: {key}")
                    if isinstance(item, (dict, list)):
                        stack.append(item)
            elif isinstance(curr, list):
                for item in curr:
                    if isinstance(item, (dict, list)):
                        stack.append(item)
        return value

    @model_validator(mode="after")
    def _validate_url_and_platform(self) -> CrawlSnapshotContract:
        parsed = parse_product_url(self.url)
        if parsed.platform != self.platform:
            raise ValueError(
                f"URL platform '{parsed.platform.value}' does not match contract platform '{self.platform.value}'"
            )
        return self


def adapter_sku_to_contract(
    payload: AdapterSkuPayload,
    extractor_version: str,
    http_status: int = 200,
) -> CrawlSnapshotContract:
    """Convert a worker adapter SKU payload into a validated CrawlSnapshotContract."""
    obs = payload.observation
    observed_at = _ensure_utc(obs.valid_from)
    confidence = (
        obs.source_confidence
        if obs.source_confidence is not None
        else _DEFAULT_SOURCE_CONFIDENCE.get(obs.source_type, 0.95)
    )
    return CrawlSnapshotContract(
        schema_version="1.0",
        event_id=compute_event_id(
            payload.platform,
            payload.platform_item_id,
            payload.platform_sku_id,
            observed_at,
            obs.source_type,
        ),
        observed_at=observed_at,
        platform=payload.platform,
        platform_item_id=payload.platform_item_id,
        platform_sku_id=payload.platform_sku_id,
        title=payload.title,
        url=payload.url,
        selling_price_vnd=obs.selling_price_vnd,
        original_price_vnd=obs.original_price_vnd,
        pack_quantity=obs.pack_quantity,
        unit_label=obs.unit_label,
        public_vouchers=obs.public_vouchers,
        conditional_offers=obs.conditional_offers,
        gifts=obs.gifts,
        stock_status=obs.stock_status,
        source_type=obs.source_type,
        source_confidence=confidence,
        extractor_version=extractor_version,
        client_fingerprint_hash=None,
        raw_metadata={
            "http_status": http_status,
            "shop_id": payload.shop_id,
            "shop_name": payload.shop_name,
            "is_official_mall": payload.is_official_mall,
            "sku_name": payload.sku_name,
            "est_shipping_vnd": obs.est_shipping_vnd,
        },
    )


def ingest_request_to_contract(
    req: SnapshotIngestRequest,
    *,
    source_confidence: float,
    client_fingerprint_hash: str | None = None,
    now_utc: datetime | None = None,
    strict_clock_skew: bool = False,
    extractor_version: str = "extension_v1",
) -> CrawlSnapshotContract:
    """Convert an extension SnapshotIngestRequest into a validated CrawlSnapshotContract."""
    ref_now = _ensure_utc(now_utc) if now_utc is not None else datetime.now(UTC)
    observed_at = _ensure_utc(req.observed_at) if req.observed_at is not None else ref_now
    if strict_clock_skew:
        skew_sec = (observed_at - ref_now).total_seconds()
        if skew_sec > 600.0 or observed_at < (ref_now - timedelta(days=30)):
            raise ValueError(
                f"observed_at clock skew out of allowed window (+600s / -30d): skew={skew_sec:.1f}s"
            )
    return CrawlSnapshotContract(
        schema_version="1.0",
        event_id=compute_event_id(
            req.platform,
            req.platform_item_id,
            req.platform_sku_id,
            observed_at,
            SourceType.EXTENSION_CAPTURE,
        ),
        observed_at=observed_at,
        platform=req.platform,
        platform_item_id=req.platform_item_id,
        platform_sku_id=req.platform_sku_id,
        title=req.title,
        url=req.url,
        selling_price_vnd=req.selling_price_vnd,
        original_price_vnd=req.original_price_vnd,
        pack_quantity=req.pack_quantity,
        unit_label=req.unit_label,
        public_vouchers=req.public_vouchers,
        conditional_offers=req.conditional_offers,
        gifts=req.gifts,
        stock_status=req.stock_status,
        source_type=SourceType.EXTENSION_CAPTURE,
        source_confidence=source_confidence,
        extractor_version=extractor_version,
        client_fingerprint_hash=client_fingerprint_hash,
        raw_metadata={
            "shop_id": req.shop_id,
            "shop_name": req.shop_name,
            "is_official_mall": req.is_official_mall,
            "sku_name": req.sku_name,
            "category": req.category,
            "est_shipping_vnd": req.est_shipping_vnd,
        },
    )
