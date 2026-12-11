"""Shared adapter interfaces and polite rate-limiting/WAF detection."""

from enum import StrEnum

from pydantic import BaseModel, Field

from dealtruth.engine.models import Platform, PriceObservation

WAF_CHALLENGE_MARKERS = (
    "cf-browser-verification",
    "attention required! | cloudflare",
    "just a moment...",
    "g-recaptcha",
    "h-captcha",
    "verify you are human",
    "captcha-delivery",
)


class FetchStatus(StrEnum):
    OK = "ok"
    WAF_BLOCKED = "waf_blocked"
    PARSE_ERROR = "parse_error"
    HTTP_ERROR = "http_error"


class AdapterSkuPayload(BaseModel):
    """Normalized SKU record produced by a platform adapter."""

    platform: Platform
    platform_item_id: str
    platform_sku_id: str
    sku_name: str = "Mặc định"
    title: str
    shop_id: str = ""
    shop_name: str = ""
    is_official_mall: bool = False
    url: str
    thumbnail_url: str = ""
    attributes_json: dict = Field(default_factory=dict)
    observation: PriceObservation


class AdapterFetchResult(BaseModel):
    status: FetchStatus
    skus: list[AdapterSkuPayload] = Field(default_factory=list)
    error_message: str | None = None
    raw_snippet: str = ""


def is_waf_challenge(status_code: int, body: str) -> bool:
    """Detect WAF/CAPTCHA barriers so workers gracefully hand off to browser extension."""
    if status_code in (403, 429, 503):
        return True
    lowered = body[:12000].lower()
    return any(marker in lowered for marker in WAF_CHALLENGE_MARKERS)
