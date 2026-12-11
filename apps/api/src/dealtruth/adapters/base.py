"""Shared adapter interfaces and polite rate-limiting/WAF detection."""

import re
from enum import StrEnum

from bs4 import BeautifulSoup
from pydantic import BaseModel, Field

from dealtruth.engine.models import Platform, PriceObservation

_TIKI_TAX_DISCLAIMER_RE = re.compile(
    r"Giá\s+sản\s+phẩm\s+trên\s+Tiki\s+đã\s+bao\s+gồm\s+thuế\s+theo\s+luật\s+hiện\s+hành.*",
    re.IGNORECASE | re.DOTALL,
)
_EMPTY_SPEC_VALUES = frozenset({"", "n/a", "none", "null", "-", "--", "đang cập nhật"})

WAF_CHALLENGE_MARKERS = (
    "cf-browser-verification",
    "attention required! | cloudflare",
    "just a moment...",
    "g-recaptcha",
    "h-captcha",
    "verify you are human",
    "captcha-delivery",
)


def clean_product_description(raw: str, max_len: int = 1600) -> str:
    """Normalize plain-text product descriptions across retail HTML and JSON APIs."""
    if not raw or not isinstance(raw, str):
        return ""
    text = raw.replace("\xa0", " ").replace("\r\n", "\n").replace("\r", "\n").strip()
    while len(text) >= 2 and ((text[0] == '"' and text[-1] == '"') or (text[0] == "'" and text[-1] == "'")):
        text = text[1:-1].strip()
    text = _TIKI_TAX_DISCLAIMER_RE.sub("", text)
    text = re.sub(r"[\t \f\v]+", " ", text)

    lines: list[str] = []
    prev_blank = False
    for raw_line in text.split("\n"):
        line = raw_line.strip()
        if not line:
            if lines and not prev_blank:
                lines.append("")
                prev_blank = True
            continue
        lines.append(line)
        prev_blank = False
    while lines and not lines[-1]:
        lines.pop()

    cleaned = "\n".join(lines).strip()
    if sum(1 for ch in cleaned if ch.isalnum()) < 15:
        return ""
    if len(cleaned) <= max_len:
        return cleaned
    cut = cleaned[: max_len - 3]
    last_space = cut.rfind(" ")
    if last_space > max_len // 2:
        cut = cut[:last_space]
    return cut.rstrip(" ,;:-") + "..."


def _strip_html_fragment(raw: str) -> str:
    if "<" in raw and ">" in raw:
        return BeautifulSoup(raw, "html.parser").get_text(" ", strip=True)
    return raw


def normalize_product_specs(raw_specs: list[dict] | None, max_items: int = 16) -> list[dict[str, str]]:
    """Sanitize and deduplicate structured product specification pairs."""
    if not raw_specs or not isinstance(raw_specs, list):
        return []
    out: list[dict[str, str]] = []
    seen_labels: set[str] = set()
    for item in raw_specs:
        if not isinstance(item, dict):
            continue
        raw_label = str(item.get("label") or item.get("name") or "")
        raw_val = str(item.get("value") or "")
        label = re.sub(r"\s+", " ", _strip_html_fragment(raw_label).replace("\xa0", " ")).strip().rstrip(":").strip()
        value = re.sub(r"\s+", " ", _strip_html_fragment(raw_val).replace("\xa0", " ")).strip()
        if not label or not value or value.lower() in _EMPTY_SPEC_VALUES:
            continue
        key = label.lower()
        if key in seen_labels:
            continue
        seen_labels.add(key)
        out.append({"label": label[:80], "value": value[:300]})
        if len(out) >= max_items:
            break
    return out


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
    description: str = ""
    specs: list[dict[str, str]] = Field(default_factory=list)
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
