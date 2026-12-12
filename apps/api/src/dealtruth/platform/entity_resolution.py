"""Cross-platform canonical SKU entity resolution with hard variant vetoes and HITL review."""

import re
from datetime import UTC, datetime
from statistics import median
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from dealtruth.adapters.discovery import (
    _ACCESSORY_QUERY_TERMS,
    _ACCESSORY_TITLE_RE,
    extract_pack_info,
    infer_category_from_query,
    normalize_vi_ascii,
)
from dealtruth.db.repository import (
    load_cross_shop_quotes_for_canonicals,
    load_observations_for_skus,
    load_peer_prices_for_listings,
    upsert_sku_deal_snapshot,
)
from dealtruth.db.schema import (
    CanonicalProduct,
    EntityMatchCandidate,
    PriceInterval,
    SkuDealSnapshot,
    TrackedListing,
    TrackedSku,
)
from dealtruth.engine.baseline import split_current_and_history
from dealtruth.engine.detector import evaluate_sku_deal

_TIER_ORDER: tuple[str, ...] = ("pro", "max", "ultra", "plus", "mini", "lite", "fe", "se", "air", "anc")
_TIER_PATTERN = re.compile(r"\b(" + "|".join(_TIER_ORDER) + r")\b")
_RAM_SIZES = frozenset({2, 3, 4, 6, 8, 12, 16, 18, 24, 32, 36, 48, 64})
_EMPTY_SPEC_BRANDS = frozenset({"", "oem", "no brand", "nobrand", "khac", "generic", "unknown", "dang cap nhat"})

_BRAND_ALIASES: dict[str, str] = {
    "apple": "apple",
    "apple inc": "apple",
    "samsung": "samsung",
    "sony": "sony",
    "xiaomi": "xiaomi",
    "oppo": "oppo",
    "vivo": "vivo",
    "realme": "realme",
    "asus": "asus",
    "acer": "acer",
    "lenovo": "lenovo",
    "hp": "hp",
    "dell": "dell",
    "lg": "lg",
    "anker": "anker",
    "marshall": "marshall",
    "jbl": "jbl",
    "philips": "philips",
    "oral-b": "oral-b",
    "oral b": "oral-b",
    "panasonic": "panasonic",
    "electrolux": "electrolux",
    "dyson": "dyson",
    "logitech": "logitech",
    "baseus": "baseus",
    "ugreen": "ugreen",
    "spigen": "spigen",
    "nillkin": "nillkin",
    "la roche-posay": "la roche-posay",
    "la roche posay": "la roche-posay",
    "laroche-posay": "la roche-posay",
    "laroche posay": "la roche-posay",
    "lrp": "la roche-posay",
    "anessa": "anessa",
    "cerave": "cerave",
    "bioderma": "bioderma",
    "neutrogena": "neutrogena",
    "loreal": "loreal",
    "l'oreal": "loreal",
    "l oreal": "loreal",
    "simple": "simple",
    "th true milk": "th true milk",
    "th truemilk": "th true milk",
    "vinamilk": "vinamilk",
    "shiseido": "shiseido",
    "eucerin": "eucerin",
    "paula's choice": "paula's choice",
    "paulas choice": "paula's choice",
    "the ordinary": "the ordinary",
    "nintendo": "nintendo",
    "garmin": "garmin",
    "huawei": "huawei",
    "honor": "honor",
    "oneplus": "oneplus",
    "google": "google",
}

_BRAND_SORTED_KEYS = tuple(sorted(_BRAND_ALIASES.keys(), key=len, reverse=True))
_APPLE_ECOSYSTEM_RE = re.compile(r"\b(iphone|ipad|macbook|airpods|apple watch|imac|mac mini)\b")
_SAMSUNG_ECOSYSTEM_RE = re.compile(r"\bgalaxy\b")

_ACCESSORY_WORD_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(rf"\b{re.escape(term.strip())}\b")
    for term in _ACCESSORY_QUERY_TERMS
    if term.strip() and term.strip() != "skin"
) + (re.compile(r"\bpin\s+(?:sac\s+)?du\s+phong\b"),)
_TECH_SKIN_ACCESSORY_RE = re.compile(
    r"\b(?:skin\s+dan|dan\s+skin|mieng\s+dan\s+skin|decal\s+skin|"
    r"skin\s+(?:laptop|macbook|iphone|ipad|airpods|dien\s+thoai))\b"
)
_SKINCARE_CONTEXT_RE = re.compile(
    r"\b(?:sua\s+rua\s+mat|kem|serum|toner|nuoc\s+tay\s+trang|chong\s+nang|"
    r"spf\d*|aqua|perfecting|kind\s+to\s+skin|skincare|lotion|cleanser|"
    r"moisturizer|essence|bha|aha|retinol|niacinamide)\b"
)
_EXTRA_FMCG_BRANDS_AND_TERMS: tuple[str, ...] = (
    "shiseido",
    "eucerin",
    "paula's choice",
    "paulas choice",
    "the ordinary",
    "skin aqua",
    "senka",
    "klairs",
    "some by mi",
    "innisfree",
    "laneige",
    "kiehl's",
    "kiehls",
    "vaseline",
    "nivea",
    "garnier",
    "vichy",
    "cetaphil",
    "obagi",
    "skinceuticals",
    "kind to skin",
    "skin perfecting",
    "facial wash",
    "cleanser",
    "moisturizer",
    "toner",
    "sunscreen",
    "spf",
    "bha",
    "aha",
    "retinol",
    "niacinamide",
    "hyaluronic",
    "nuoc hoa hong",
    "sua tam",
    "dau xa",
    "kem duong",
)

_VN_MARKETING_NOISE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bchinh\s+hang\s+vn/a\b"),
    re.compile(r"\bchinh\s+hang\s+viet\s+nam\b"),
    re.compile(r"\bhang\s+chinh\s+hang\b"),
    re.compile(r"\bchinh\s+hang\b"),
    re.compile(r"\bvn/a\b|\bvna\b|\bll/a\b|\bzp/a\b|\bza/a\b"),
    re.compile(r"\bfull\s*box\b|\bnguyen\s+seal\b|\bmoi\s+100%\b|\bnew\s+100%\b"),
    re.compile(r"\btra\s+gop\s*0%\b|\btra\s+gop\b"),
    re.compile(r"\bgia\s+re\b|\bgia\s+soc\b|\bsieu\s+re\b"),
    re.compile(r"\bfreeship\b|\bmien\s+phi\s+van\s+chuyen\b"),
    re.compile(r"\bhang\s+cong\s+ty\b|\bnhap\s+khau\b|\bban\s+quoc\s+te\b|\bquoc\s+te\b"),
    re.compile(r"\bbao\s+hanh(?:\s+\d+\s+thang)?\b"),
)

_TECH_DESCRIPTOR_NOISE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\btai\s+nghe\b"),
    re.compile(r"\bdien\s+thoai(?:\s+(?:di\s+dong|thong\s+minh))?\b"),
    re.compile(r"\bsmartphone\b"),
    re.compile(r"\bmay\s+tinh\s+xach\s+tay\b|\blaptop\b"),
    re.compile(r"\bchoang\s+dau\b|\bchup\s+tai\b|\bnhet\s+tai\b"),
    re.compile(r"\bbluetooth\b|\bkhong\s+day\b|\bwireless\b|\btrue\s+wireless\b|\btws\b"),
    re.compile(r"\bover[\s-]ear\b|\bon[\s-]ear\b|\bin[\s-]ear\b"),
    re.compile(r"\bchong\s+on\s+chu\s+dong\b"),
)

_NON_MODEL_UNIT_RE = re.compile(
    r"^\d+(?:[.,]\d+)?(?:gb|tb|mb|mah|wh|w|v|a|hz|inch|mm|cm|ml|lit|l|g|gr|gam|kg|mg|k|mp|px|fps)$"
)
_PREFIXED_SPEC_TOKEN_RE = re.compile(
    r"^(?:spf\d+\+?|pa\++|pd\d+w?|qc\d+(?:\.\d+)?|usb\d+|gen\d+|v\d+\.\d+|bt\d+(?:\.\d+)?|wifi\d+[a-z]?)$"
)
_NON_MODEL_LINE_WORDS = frozenset(
    {
        "bao",
        "hanh",
        "thang",
        "nam",
        "ngay",
        "hop",
        "goi",
        "chai",
        "loc",
        "thung",
        "combo",
        "set",
        "ram",
        "ssd",
        "inch",
        "phien",
        "ban",
        "mau",
        "doi",
        "the",
        "he",
        "cho",
    }
)
_ALNUM_CODE_RE = re.compile(r"\b([a-z]{1,6}-?\d+[a-z0-9-]*)\b")
_APPLE_MPN_RE = re.compile(r"\b([a-z0-9]{5,7}(?:za|vn|zp|ll)/a)\b")
_ROMAN_GEN_RE = re.compile(r"\b(emberton|stanmore|acton|woburn|kilburn|major|minor)\s+(ii|iii|iv|v)\b")
_ROMAN_MAP = {"ii": "2", "iii": "3", "iv": "4", "v": "5"}


class ProductSignature(BaseModel):
    """Normalized structural signature extracted from product title, specs, and price."""

    brand: str = ""
    model_code: str = ""
    generation_num: str | None = None
    tier_modifiers: frozenset[str] = Field(default_factory=frozenset)
    ram_gb: int | None = None
    storage_gb: int | None = None
    volume_ml: float | None = None
    pack_quantity: float = 1.0
    gtin_mpn: str | None = None
    is_accessory: bool = False
    variant_key: str = "base"
    normalized_name: str = ""
    tokens: frozenset[str] = Field(default_factory=frozenset)
    price_vnd: int | None = None


class MatchCandidateScore(BaseModel):
    """Result of evaluating a listing signature against a canonical candidate."""

    candidate_canonical_id: int | None = None
    match_score: float
    veto_reason: str | None = None
    decision: Literal["auto_approved", "pending_review", "rejected"]
    feature_breakdown: dict[str, float] = Field(default_factory=dict)


def _normalize_brand_value(raw: str) -> str:
    cleaned = normalize_vi_ascii(raw).rstrip(".")
    if cleaned in _EMPTY_SPEC_BRANDS:
        return ""
    if cleaned in _BRAND_ALIASES:
        return _BRAND_ALIASES[cleaned]
    return cleaned


def _extract_spec_map(specs: list[dict[str, str]] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    if not specs:
        return out
    for item in specs:
        if not isinstance(item, dict):
            continue
        lbl = normalize_vi_ascii(str(item.get("label") or item.get("name") or ""))
        val = normalize_vi_ascii(str(item.get("value") or ""))
        if lbl and val:
            out[lbl] = val
    return out


def _extract_brand(ascii_title: str, spec_map: dict[str, str]) -> str:
    for spec_key in ("thuong hieu", "brand", "hang", "hang san xuat", "nha san xuat"):
        if spec_key in spec_map:
            b = _normalize_brand_value(spec_map[spec_key])
            if b:
                return b

    best_match: tuple[int, int, str] | None = None
    for alias in _BRAND_SORTED_KEYS:
        m = re.search(rf"\b{re.escape(alias)}\b", ascii_title)
        if m is not None:
            candidate = (m.start(), -len(alias), _BRAND_ALIASES[alias])
            if best_match is None or candidate < best_match:
                best_match = candidate
    if best_match is not None:
        return best_match[2]

    if _APPLE_ECOSYSTEM_RE.search(ascii_title):
        return "apple"
    if _SAMSUNG_ECOSYSTEM_RE.search(ascii_title):
        return "samsung"
    return ""


def _detect_is_accessory(ascii_title: str, category: str) -> bool:
    if _ACCESSORY_TITLE_RE.search(ascii_title):
        return True
    if any(pat.search(ascii_title) for pat in _ACCESSORY_WORD_PATTERNS):
        return True
    if _TECH_SKIN_ACCESSORY_RE.search(ascii_title):
        return True
    if category != "cosmetics_fmcg" and re.search(r"\bskin\b", ascii_title):
        return not _SKINCARE_CONTEXT_RE.search(ascii_title)
    return False


def _extract_gtin_mpn(ascii_title: str, spec_map: dict[str, str]) -> str | None:
    for key in ("gtin", "ean", "upc", "barcode", "ma vach", "mpn", "part number"):
        val = spec_map.get(key)
        if val:
            code = re.sub(r"[^A-Z0-9]", "", val.upper())
            if len(code) >= 6:
                return code
    m = _APPLE_MPN_RE.search(ascii_title)
    if m:
        return re.sub(r"[^A-Z0-9]", "", m.group(1).upper())
    return None


def _extract_ram_storage(ascii_title: str, spec_map: dict[str, str]) -> tuple[int | None, int | None]:
    ram_gb: int | None = None
    storage_gb: int | None = None

    # Pair pattern like "8GB/256GB" or "16GB - 512GB" or "16GB/1TB"
    pair_m = re.search(r"\b(\d{1,3})\s*gb\s*[/\-|]\s*(\d{1,4})\s*(gb|tb)\b", ascii_title)
    if pair_m:
        r_val = int(pair_m.group(1))
        s_val = int(pair_m.group(2)) * (1024 if pair_m.group(3) == "tb" else 1)
        if r_val in _RAM_SIZES and s_val >= 32:
            ram_gb = r_val
            storage_gb = s_val

    if ram_gb is None:
        ram_m = re.search(r"\bram\s*[:\-]?\s*(\d{1,3})\s*gb\b", ascii_title)
        if ram_m:
            ram_gb = int(ram_m.group(1))

    if storage_gb is None:
        sto_m = re.search(
            r"\b(?:rom|ssd|hdd|bo nho(?: trong)?|o cung|dung luong)\s*[:\-]?\s*(\d{1,4})\s*(gb|tb)\b",
            ascii_title,
        )
        if sto_m:
            storage_gb = int(sto_m.group(1)) * (1024 if sto_m.group(2) == "tb" else 1)

    # Scan remaining standalone GB/TB tokens
    for m in re.finditer(r"\b(\d{1,4})\s*(gb|tb)\b", ascii_title):
        val = int(m.group(1))
        unit = m.group(2)
        if unit == "tb":
            gb = val * 1024
            if storage_gb is None:
                storage_gb = gb
            continue
        if val >= 128:
            if storage_gb is None:
                storage_gb = val
        elif val in _RAM_SIZES:
            if val <= 24:
                if ram_gb is None:
                    ram_gb = val
            elif storage_gb is not None and ram_gb is None:
                ram_gb = val
            elif storage_gb is None:
                storage_gb = val

    # Spec fallbacks if still missing
    if ram_gb is None:
        for k, v in spec_map.items():
            if "ram" in k:
                m = re.search(r"\b(\d{1,3})\s*gb\b", v)
                if m:
                    ram_gb = int(m.group(1))
                    break
    if storage_gb is None:
        for k, v in spec_map.items():
            if any(tok in k for tok in ("bo nho", "rom", "dung luong", "o cung", "ssd")):
                m = re.search(r"\b(\d{1,4})\s*(gb|tb)\b", v)
                if m:
                    storage_gb = int(m.group(1)) * (1024 if m.group(2) == "tb" else 1)
                    break

    return ram_gb, storage_gb


def _extract_volume_weight_pack(
    title: str,
    ascii_title: str,
    spec_map: dict[str, str],
    category: str,
) -> tuple[float | None, float | None, float]:
    pack_qty, _ = extract_pack_info(title)
    if pack_qty == 1.0:
        mul_m = re.search(r"\b(\d+)\s*x\s*\d+(?:[.,]\d+)?\s*(?:ml|lit|l|g|gr|gam|kg)\b", ascii_title)
        if mul_m:
            cnt = int(mul_m.group(1))
            if 2 <= cnt <= 200:
                pack_qty = float(cnt)

    volume_ml: float | None = None
    vol_m = re.search(r"\b(\d+(?:[.,]\d+)?)\s*(ml|lit|l)\b", ascii_title)
    if vol_m:
        num = float(vol_m.group(1).replace(",", "."))
        unit = vol_m.group(2)
        if num > 0:
            volume_ml = num * 1000.0 if unit in ("l", "lit") else num
    elif "dung tich" in spec_map or "the tich" in spec_map:
        raw_v = spec_map.get("dung tich") or spec_map.get("the tich") or ""
        vm = re.search(r"\b(\d+(?:[.,]\d+)?)\s*(ml|lit|l)\b", raw_v)
        if vm:
            num = float(vm.group(1).replace(",", "."))
            if num > 0:
                volume_ml = num * 1000.0 if vm.group(2) in ("l", "lit") else num

    weight_g: float | None = None
    w_m = re.search(r"\b(\d+(?:[.,]\d+)?)\s*(g|gr|gam|kg)\b", ascii_title)
    if w_m:
        num = float(w_m.group(1).replace(",", "."))
        unit = w_m.group(2)
        if unit == "kg":
            weight_g = num * 1000.0
        elif not (category == "tech_appliance" and unit == "g" and num in (3.0, 4.0, 5.0)):
            weight_g = num

    return volume_ml, weight_g, pack_qty


def _extract_tier_modifiers(ascii_title: str, spec_map: dict[str, str]) -> frozenset[str]:
    found = set(_TIER_PATTERN.findall(ascii_title))
    if "chong on chu dong" in ascii_title or any("chong on chu dong" in v for v in spec_map.values()):
        found.add("anc")
    return frozenset(found)


def _extract_model_and_generation(
    ascii_title: str,
    brand: str,
    spec_map: dict[str, str],
) -> tuple[str, str | None]:
    # 1) Well-known product lines with explicit generation numbering
    ip_m = re.search(r"\biphone\s*(\d{1,2}[a-z]?|se)\b", ascii_title)
    if ip_m:
        gen = ip_m.group(1).lower()
        return f"IPHONE-{gen.upper()}", gen

    ap_m = re.search(r"\bairpods(?:\s+(?:pro|max))?\s*(\d+)\b", ascii_title)
    if ap_m:
        gen = ap_m.group(1)
        return f"AIRPODS-{gen}", gen
    ap_tier_m = re.search(r"\bairpods\s+(pro|max)\b", ascii_title)
    if ap_tier_m:
        return f"AIRPODS-{ap_tier_m.group(1).upper()}", None
    if re.search(r"\bairpods\b", ascii_title):
        return "AIRPODS", None

    mac_line_m = re.search(r"\b(macbook|ipad)\b", ascii_title)
    if mac_line_m:
        line = mac_line_m.group(1).upper()
        chip_m = re.search(r"\b(m[1-9]\d?)\b", ascii_title)
        if chip_m:
            gen = chip_m.group(1).lower()
            return f"{line}-{gen.upper()}", gen
        gen_m = re.search(r"\bgen\s*(\d{1,2})\b", ascii_title)
        if gen_m:
            gen = gen_m.group(1)
            return f"{line}-GEN{gen}", gen

    watch_m = re.search(
        r"\b(?:apple\s+)?watch(?:\s+(?:series|s|ultra|se))?\s*(\d{1,2})\b",
        ascii_title,
    )
    if watch_m:
        gen = watch_m.group(1)
        return f"WATCH-{gen}", gen

    gal_m = re.search(
        r"\bgalaxy\s+(s\d{1,2}|a\d{1,2}|m\d{1,2}|z\s*(?:fold|flip)\s*\d+|tab\s*s\d{1,2})\b",
        ascii_title,
    )
    if gal_m:
        raw_code = re.sub(r"\s+", "", gal_m.group(1)).lower()
        return f"GALAXY-{raw_code.upper()}", raw_code

    roman_m = _ROMAN_GEN_RE.search(ascii_title)
    if roman_m:
        line = roman_m.group(1).upper()
        gen = _ROMAN_MAP[roman_m.group(2)]
        return f"{line}-{gen}", gen

    # 2) Alphanumeric model codes (e.g., WH-1000XM5, A1689, SRS-XB13, H2O, B5)
    for m in _ALNUM_CODE_RE.finditer(ascii_title):
        tok = m.group(1)
        if _NON_MODEL_UNIT_RE.match(tok) or _PREFIXED_SPEC_TOKEN_RE.match(tok):
            continue
        if tok in ("0%", "100%", "4g", "5g"):
            continue
        if re.fullmatch(r"20[23]\d", tok):
            continue
        # Detect generation suffix like WH-1000XM4 vs WH-1000XM5 or M3/V12
        xm_m = re.search(r"(xm\d+)$", tok)
        gen: str | None = None
        if xm_m:
            gen = xm_m.group(1)
        elif re.fullmatch(r"[a-z]{1,2}\d{1,2}", tok) and tok[0] in ("m", "s", "v", "z"):
            gen = tok
        return tok.upper(), gen

    # 3) Brand + optional model line + bare generation number (e.g. "Xiaomi 14", "Marshall Emberton 2")
    if brand:
        for bn_m in re.finditer(
            rf"\b{re.escape(brand)}\s+(?:([a-z]+(?:\s+[a-z]+)?)\s+)?(\d{{1,2}})\b"
            r"(?!\s*(?:(?:thang|nam|ngay|hop|goi|chai|ml|lit|l|g|gr|gam|kg|gb|tb|w|mah|inch)\b|%))",
            ascii_title,
        ):
            raw_mid = (bn_m.group(1) or "").strip()
            mid_words = [w for w in raw_mid.split() if w not in _TIER_ORDER] if raw_mid else []
            if any(w in _NON_MODEL_LINE_WORDS for w in mid_words):
                continue
            gen = bn_m.group(2)
            if mid_words:
                return f"{'-'.join(w.upper() for w in mid_words)}-{gen}", gen
            return f"{brand.upper()}-{gen}", gen

    # 4) Spec fallback for explicit Model / Ma san pham
    for key in ("model", "ma san pham", "ma model"):
        val = spec_map.get(key)
        if val and val not in _EMPTY_SPEC_BRANDS:
            cleaned = re.sub(r"[^a-z0-9-]+", "-", val).strip("-").upper()
            if cleaned:
                return cleaned[:64], None

    return "", None


def _clean_normalized_name(ascii_title: str, category: str) -> str:
    txt = _ROMAN_GEN_RE.sub(
        lambda m: f"{m.group(1)} {_ROMAN_MAP[m.group(2)]}",
        ascii_title,
    )
    for pat in _VN_MARKETING_NOISE_PATTERNS:
        txt = pat.sub(" ", txt)
    if category == "tech_appliance":
        for pat in _TECH_DESCRIPTOR_NOISE_PATTERNS:
            txt = pat.sub(" ", txt)
    txt = re.sub(r"[()\[\]{},;|/]+", " ", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt[:255]


def _build_variant_key(
    tier_modifiers: frozenset[str],
    ram_gb: int | None,
    storage_gb: int | None,
    volume_ml: float | None,
    weight_g: float | None,
    pack_quantity: float,
) -> str:
    ordered_tiers = [t for t in _TIER_ORDER if t in tier_modifiers]
    parts: list[str] = ["+".join(ordered_tiers) if ordered_tiers else "base"]
    if ram_gb is not None:
        parts.append(f"ram{ram_gb}gb")
    if storage_gb is not None:
        parts.append(f"{storage_gb}gb")
    if volume_ml is not None:
        v_str = f"{int(volume_ml)}ml" if volume_ml.is_integer() else f"{volume_ml:g}ml"
        parts.append(v_str)
    if weight_g is not None:
        w_str = f"{int(weight_g)}g" if weight_g.is_integer() else f"{weight_g:g}g"
        parts.append(w_str)
    if abs(pack_quantity - 1.0) > 1e-6:
        p_str = f"x{int(pack_quantity)}" if pack_quantity.is_integer() else f"x{pack_quantity:g}"
        parts.append(p_str)
    return "|".join(parts)[:128]


def extract_product_signature(
    title: str,
    specs: list[dict[str, str]] | None,
    category: str,
    price_vnd: int | None = None,
) -> ProductSignature:
    """Extract normalized brand, model, variant attributes, and token sets from a product."""
    raw_title = title or ""
    ascii_title = normalize_vi_ascii(raw_title)
    # Collapse Vietnamese thousands separator in mAh/W/ml like "20.000mah" -> "20000mah"
    ascii_title = re.sub(r"(?<=\d)\.(?=\d{3}\b)", "", ascii_title)
    ascii_title = re.sub(
        r"(\b(?:iphone|galaxy|s|note|pad|a)\s*\d{1,3})\+",
        r"\1 plus",
        ascii_title,
    )
    spec_map = _extract_spec_map(specs)

    is_accessory = _detect_is_accessory(ascii_title, category)
    brand = _extract_brand(ascii_title, spec_map)
    gtin_mpn = _extract_gtin_mpn(ascii_title, spec_map)
    ram_gb, storage_gb = _extract_ram_storage(ascii_title, spec_map)
    volume_ml, weight_g, pack_qty = _extract_volume_weight_pack(raw_title, ascii_title, spec_map, category)
    tier_modifiers = _extract_tier_modifiers(ascii_title, spec_map)
    model_code, generation_num = _extract_model_and_generation(ascii_title, brand, spec_map)

    normalized_name = _clean_normalized_name(ascii_title, category)
    tokens_list = re.findall(r"[a-z0-9]+", normalized_name)
    tokens = frozenset(tokens_list)

    if not model_code:
        skip = {brand, *tier_modifiers}
        if brand:
            skip.update(re.findall(r"[a-z0-9]+", brand))
        core = [
            t.upper()
            for t in tokens_list
            if t not in skip
            and not _NON_MODEL_UNIT_RE.match(t)
            and not _PREFIXED_SPEC_TOKEN_RE.match(t)
            and len(t) >= 2
        ]
        if core:
            model_code = "-".join(core[:3])[:64]

    variant_key = _build_variant_key(tier_modifiers, ram_gb, storage_gb, volume_ml, weight_g, pack_qty)
    clean_price = int(price_vnd) if price_vnd is not None and price_vnd > 0 else None

    return ProductSignature(
        brand=brand,
        model_code=model_code,
        generation_num=generation_num,
        tier_modifiers=tier_modifiers,
        ram_gb=ram_gb,
        storage_gb=storage_gb,
        volume_ml=volume_ml,
        pack_quantity=pack_qty,
        gtin_mpn=gtin_mpn,
        is_accessory=is_accessory,
        variant_key=variant_key,
        normalized_name=normalized_name,
        tokens=tokens,
        price_vnd=clean_price,
    )


def _norm_model_code(code: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (code or "").upper())


def _pg_trigrams(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    grams: set[str] = set()
    for word in words:
        padded = f"  {word} "
        for idx in range(len(padded) - 2):
            grams.add(padded[idx : idx + 3])
    return grams


def _trigram_similarity(a: str, b: str) -> float:
    ga = _pg_trigrams(a)
    gb = _pg_trigrams(b)
    if not ga and not gb:
        return 1.0
    if not ga or not gb:
        return 0.0
    return len(ga & gb) / len(ga | gb)


def _compute_spec_overlap(a: ProductSignature, b: ProductSignature) -> float:
    checks: list[bool] = [a.is_accessory == b.is_accessory]
    if a.brand or b.brand:
        checks.append(bool(a.brand and b.brand and a.brand == b.brand))
    if a.generation_num or b.generation_num:
        checks.append(a.generation_num == b.generation_num)
    if a.tier_modifiers or b.tier_modifiers:
        checks.append(a.tier_modifiers == b.tier_modifiers)
    if a.ram_gb is not None or b.ram_gb is not None:
        checks.append(a.ram_gb == b.ram_gb)
    if a.storage_gb is not None or b.storage_gb is not None:
        checks.append(a.storage_gb == b.storage_gb)
    if a.volume_ml is not None or b.volume_ml is not None:
        checks.append(
            a.volume_ml is not None
            and b.volume_ml is not None
            and abs(a.volume_ml - b.volume_ml) / max(a.volume_ml, b.volume_ml, 1.0) <= 0.05
        )
    if abs(a.pack_quantity - 1.0) > 1e-6 or abs(b.pack_quantity - 1.0) > 1e-6:
        checks.append(abs(a.pack_quantity - b.pack_quantity) <= 1e-6)
    if a.variant_key or b.variant_key:
        checks.append(a.variant_key == b.variant_key)
    return sum(1 for ok in checks if ok) / len(checks)


def _veto_result(reason: str) -> MatchCandidateScore:
    return MatchCandidateScore(
        candidate_canonical_id=None,
        match_score=0.0,
        veto_reason=reason,
        decision="rejected",
        feature_breakdown={
            "model_code_sim": 0.0,
            "token_jaccard": 0.0,
            "trigram_sim": 0.0,
            "spec_overlap": 0.0,
        },
    )


def score_canonical_match(
    listing_sig: ProductSignature,
    canonical_sig: ProductSignature,
) -> MatchCandidateScore:
    """Enforce 7 hard variant vetoes and score similarity per Spec section 3.4."""
    if listing_sig.is_accessory != canonical_sig.is_accessory:
        return _veto_result("ACCESSORY_MISMATCH")

    if listing_sig.brand and canonical_sig.brand and listing_sig.brand != canonical_sig.brand:
        return _veto_result("BRAND_MISMATCH")

    if listing_sig.tier_modifiers != canonical_sig.tier_modifiers:
        return _veto_result("TIER_MISMATCH")

    if (
        listing_sig.generation_num
        and canonical_sig.generation_num
        and listing_sig.generation_num != canonical_sig.generation_num
    ):
        return _veto_result("GENERATION_MISMATCH")

    if (
        listing_sig.storage_gb is not None
        and canonical_sig.storage_gb is not None
        and listing_sig.storage_gb != canonical_sig.storage_gb
    ):
        return _veto_result("STORAGE_MISMATCH")

    if (
        listing_sig.ram_gb is not None
        and canonical_sig.ram_gb is not None
        and listing_sig.ram_gb != canonical_sig.ram_gb
    ):
        return _veto_result("RAM_MISMATCH")

    if abs(listing_sig.pack_quantity - canonical_sig.pack_quantity) > 1e-6:
        return _veto_result("PACK_VOLUME_MISMATCH")

    if listing_sig.volume_ml is not None and canonical_sig.volume_ml is not None:
        max_vol = max(listing_sig.volume_ml, canonical_sig.volume_ml)
        if max_vol > 0 and abs(listing_sig.volume_ml - canonical_sig.volume_ml) / max_vol > 0.05:
            return _veto_result("PACK_VOLUME_MISMATCH")

    if (
        listing_sig.price_vnd is not None
        and canonical_sig.price_vnd is not None
        and listing_sig.price_vnd > 0
        and canonical_sig.price_vnd > 0
    ):
        ratio = listing_sig.price_vnd / canonical_sig.price_vnd
        if ratio > 2.2 or ratio < 0.45:
            return _veto_result("PRICE_RATIO_OUTLIER")

    mc_a = _norm_model_code(listing_sig.model_code)
    mc_b = _norm_model_code(canonical_sig.model_code)
    if mc_a and mc_b:
        model_code_sim = 1.0 if mc_a == mc_b else _trigram_similarity(mc_a.lower(), mc_b.lower())
    else:
        model_code_sim = 0.0

    ta, tb = listing_sig.tokens, canonical_sig.tokens
    token_jaccard = (len(ta & tb) / len(ta | tb)) if (ta and tb) else 0.0

    trigram_sim = _trigram_similarity(listing_sig.normalized_name, canonical_sig.normalized_name)
    spec_overlap = _compute_spec_overlap(listing_sig, canonical_sig)

    if listing_sig.gtin_mpn and canonical_sig.gtin_mpn and listing_sig.gtin_mpn == canonical_sig.gtin_mpn:
        raw_score = 0.99
        breakdown = {
            "gtin_mpn_match": 1.0,
            "model_code_sim": round(model_code_sim, 4),
            "token_jaccard": round(token_jaccard, 4),
            "trigram_sim": round(trigram_sim, 4),
            "spec_overlap": round(spec_overlap, 4),
        }
    else:
        raw_score = (
            0.40 * model_code_sim
            + 0.30 * token_jaccard
            + 0.20 * trigram_sim
            + 0.10 * spec_overlap
        )
        breakdown = {
            "model_code_sim": round(model_code_sim, 4),
            "token_jaccard": round(token_jaccard, 4),
            "trigram_sim": round(trigram_sim, 4),
            "spec_overlap": round(spec_overlap, 4),
        }

    score = round(min(1.0, max(0.0, raw_score)), 4)
    exact_identity = (
        bool(listing_sig.brand)
        and listing_sig.brand == canonical_sig.brand
        and bool(mc_a)
        and mc_a == mc_b
        and listing_sig.variant_key == canonical_sig.variant_key
    )

    if score >= 0.90 and exact_identity:
        decision: Literal["auto_approved", "pending_review", "rejected"] = "auto_approved"
    elif score >= 0.72:
        decision = "pending_review"
    else:
        decision = "rejected"

    return MatchCandidateScore(
        candidate_canonical_id=None,
        match_score=score,
        veto_reason=None,
        decision=decision,
        feature_breakdown=breakdown,
    )


def _brand_filter_values(brand: str) -> tuple[str, ...]:
    aliases: set[str] = {brand}
    for alias_key, canonical_val in _BRAND_ALIASES.items():
        if canonical_val == brand:
            aliases.add(alias_key)
            if alias_key.endswith(" inc"):
                aliases.add(f"{alias_key}.")
    if brand == "loreal":
        aliases.add("l'oréal")
    aliases.update(_EMPTY_SPEC_BRANDS)
    aliases.update({"đang cập nhật", "khác"})
    return tuple(sorted(aliases))


def _build_pg_blocking_stmt(listing_sig: ProductSignature, category: str):
    q = listing_sig.normalized_name
    sim_expr = func.greatest(
        func.similarity(CanonicalProduct.normalized_name, q),
        func.similarity(func.lower(CanonicalProduct.name), q),
    )
    match_clauses = [
        func.similarity(CanonicalProduct.normalized_name, q) >= 0.30,
        and_(
            CanonicalProduct.normalized_name == "",
            func.similarity(func.lower(CanonicalProduct.name), q) >= 0.30,
        ),
    ]
    norm_mc = _norm_model_code(listing_sig.model_code)
    if norm_mc:
        match_clauses.append(
            func.regexp_replace(func.upper(CanonicalProduct.model_code), r"[^A-Z0-9]", "", "g")
            == norm_mc
        )
    stmt = (
        select(
            CanonicalProduct.id,
            CanonicalProduct.name,
            CanonicalProduct.brand,
            CanonicalProduct.model_code,
            CanonicalProduct.category,
            CanonicalProduct.variant_key,
            CanonicalProduct.normalized_name,
            CanonicalProduct.attributes_json,
        )
        .where(
            CanonicalProduct.category == category,
            or_(*match_clauses),
        )
    )
    if listing_sig.brand:
        stmt = stmt.where(
            func.lower(CanonicalProduct.brand).in_(_brand_filter_values(listing_sig.brand))
        )
    return stmt.order_by(sim_expr.desc()).limit(15)


async def _load_blocked_canonicals(
    session: AsyncSession,
    listing_sig: ProductSignature,
    category: str,
) -> list[Any]:
    dialect = session.bind.dialect.name if session.bind else ""
    if dialect == "postgresql" and listing_sig.normalized_name:
        return list((await session.execute(_build_pg_blocking_stmt(listing_sig, category))).all())

    rows = (
        await session.execute(
            select(
                CanonicalProduct.id,
                CanonicalProduct.name,
                CanonicalProduct.brand,
                CanonicalProduct.model_code,
                CanonicalProduct.category,
                CanonicalProduct.variant_key,
                CanonicalProduct.normalized_name,
                CanonicalProduct.attributes_json,
            ).where(CanonicalProduct.category == category)
        )
    ).all()

    scored_rows: list[tuple[float, Any]] = []
    for row in rows:
        row_brand = _normalize_brand_value(row.brand or "")
        if listing_sig.brand and row_brand and row_brand != listing_sig.brand:
            continue
        cand_norm = row.normalized_name or _clean_normalized_name(normalize_vi_ascii(row.name), category)
        cand_tokens = frozenset(re.findall(r"[a-z0-9]+", cand_norm))
        overlap = len(listing_sig.tokens & cand_tokens)
        tri = _trigram_similarity(listing_sig.normalized_name, cand_norm)
        mc_match = (
            bool(listing_sig.model_code)
            and _norm_model_code(listing_sig.model_code) == _norm_model_code(row.model_code)
        )
        if overlap == 0 and tri < 0.25 and not mc_match:
            continue
        rank = (overlap / max(1, len(listing_sig.tokens | cand_tokens))) + tri + (0.5 if mc_match else 0.0)
        scored_rows.append((rank, row))

    scored_rows.sort(key=lambda item: item[0], reverse=True)
    return [row for _, row in scored_rows[:15]]


async def _load_canonical_reference_prices(
    session: AsyncSession,
    canonical_rows: list[Any],
) -> dict[int, int]:
    prices: dict[int, int] = {}
    need_db_lookup: list[int] = []
    for row in canonical_rows:
        attrs = row.attributes_json or {}
        raw_ref = attrs.get("reference_price_vnd") or attrs.get("price_vnd")
        if isinstance(raw_ref, (int, float)) and raw_ref > 0:
            prices[int(row.id)] = int(raw_ref)
        else:
            need_db_lookup.append(int(row.id))

    if not need_db_lookup:
        return prices

    ranked_prices = (
        select(
            TrackedListing.canonical_product_id.label("canonical_product_id"),
            PriceInterval.selling_price_vnd.label("selling_price_vnd"),
            PriceInterval.last_confirmed_at.label("last_confirmed_at"),
            func.row_number()
            .over(
                partition_by=PriceInterval.sku_id,
                order_by=(
                    PriceInterval.last_confirmed_at.desc(),
                    PriceInterval.id.desc(),
                ),
            )
            .label("sku_rn"),
        )
        .join(TrackedSku, TrackedSku.id == PriceInterval.sku_id)
        .join(TrackedListing, TrackedListing.id == TrackedSku.listing_id)
        .where(
            TrackedListing.canonical_product_id.in_(need_db_lookup),
            PriceInterval.selling_price_vnd > 0,
        )
        .subquery()
    )
    bounded_per_canonical = (
        select(
            ranked_prices.c.canonical_product_id,
            ranked_prices.c.selling_price_vnd,
            func.row_number()
            .over(
                partition_by=ranked_prices.c.canonical_product_id,
                order_by=ranked_prices.c.last_confirmed_at.desc(),
            )
            .label("canon_rn"),
        )
        .where(ranked_prices.c.sku_rn == 1)
        .subquery()
    )
    peer_rows = (
        await session.execute(
            select(
                bounded_per_canonical.c.canonical_product_id,
                bounded_per_canonical.c.selling_price_vnd,
            ).where(bounded_per_canonical.c.canon_rn <= 50)
        )
    ).all()

    grouped: dict[int, list[int]] = {}
    for prow in peer_rows:
        if prow.canonical_product_id is None:
            continue
        grouped.setdefault(int(prow.canonical_product_id), []).append(int(prow.selling_price_vnd))
    for cid, vals in grouped.items():
        if vals:
            prices[cid] = round(median(vals))
    return prices


def _build_canonical_signature(row: Any, ref_price_vnd: int | None) -> ProductSignature:
    attrs = row.attributes_json or {}
    specs: list[dict[str, str]] = []
    norm_brand = _normalize_brand_value(row.brand or "")
    if norm_brand:
        specs.append({"label": "Thương hiệu", "value": row.brand})
    if attrs.get("gtin_mpn"):
        specs.append({"label": "GTIN", "value": str(attrs["gtin_mpn"])})

    sig = extract_product_signature(row.name, specs, row.category, price_vnd=ref_price_vnd)
    updates: dict[str, Any] = {}
    if not sig.model_code and row.model_code and row.model_code.upper() != "UNKNOWN":
        updates["model_code"] = row.model_code.upper()
    if row.variant_key and sig.variant_key == "base" and row.variant_key != "base":
        updates["variant_key"] = row.variant_key
    if updates:
        sig = sig.model_copy(update=updates)
    return sig


async def _upsert_entity_match_candidate(
    session: AsyncSession,
    *,
    listing_id: int,
    candidate_canonical_id: int,
    scored: MatchCandidateScore,
    now_utc: datetime,
) -> None:
    payload = {
        "listing_id": listing_id,
        "candidate_canonical_id": candidate_canonical_id,
        "match_score": float(scored.match_score),
        "veto_reason": scored.veto_reason,
        "feature_breakdown_json": scored.feature_breakdown,
        "status": scored.decision,
        "reviewed_by": None,
        "reviewed_at": None,
        "created_at": now_utc,
        "updated_at": now_utc,
    }
    dialect = session.bind.dialect.name if session.bind else ""
    if dialect == "postgresql":
        stmt = (
            pg_insert(EntityMatchCandidate)
            .values(**payload)
            .on_conflict_do_update(
                constraint="uq_entity_match_listing_canonical",
                set_={
                    "match_score": payload["match_score"],
                    "veto_reason": payload["veto_reason"],
                    "feature_breakdown_json": payload["feature_breakdown_json"],
                    "status": payload["status"],
                    "reviewed_by": None,
                    "reviewed_at": None,
                    "updated_at": now_utc,
                },
            )
        )
        await session.execute(stmt)
    elif dialect == "sqlite":
        stmt = (
            sqlite_insert(EntityMatchCandidate)
            .values(**payload)
            .on_conflict_do_update(
                index_elements=[
                    EntityMatchCandidate.listing_id,
                    EntityMatchCandidate.candidate_canonical_id,
                ],
                set_={
                    "match_score": payload["match_score"],
                    "veto_reason": payload["veto_reason"],
                    "feature_breakdown_json": payload["feature_breakdown_json"],
                    "status": payload["status"],
                    "reviewed_by": None,
                    "reviewed_at": None,
                    "updated_at": now_utc,
                },
            )
        )
        await session.execute(stmt)
    else:
        existing_id = await session.scalar(
            select(EntityMatchCandidate.id).where(
                EntityMatchCandidate.listing_id == listing_id,
                EntityMatchCandidate.candidate_canonical_id == candidate_canonical_id,
            )
        )
        if existing_id is None:
            session.add(EntityMatchCandidate(**payload))
        else:
            await session.execute(
                update(EntityMatchCandidate)
                .where(EntityMatchCandidate.id == existing_id)
                .values(
                    match_score=payload["match_score"],
                    veto_reason=payload["veto_reason"],
                    feature_breakdown_json=payload["feature_breakdown_json"],
                    status=payload["status"],
                    reviewed_by=None,
                    reviewed_at=None,
                    updated_at=now_utc,
                )
            )
    await session.flush()


async def _supersede_other_candidates(
    session: AsyncSession,
    *,
    listing_id: int,
    keep_canonical_id: int,
    now_utc: datetime,
) -> None:
    await session.execute(
        update(EntityMatchCandidate)
        .where(
            EntityMatchCandidate.listing_id == listing_id,
            EntityMatchCandidate.candidate_canonical_id != keep_canonical_id,
            EntityMatchCandidate.status.in_(("approved", "auto_approved", "pending_review")),
        )
        .values(status="superseded", updated_at=now_utc)
        .execution_options(synchronize_session="fetch")
    )


async def _close_unscored_pending_candidates(
    session: AsyncSession,
    *,
    listing_id: int,
    exclude_canonical_ids: set[int],
    now_utc: datetime,
) -> None:
    stmt = (
        update(EntityMatchCandidate)
        .where(
            EntityMatchCandidate.listing_id == listing_id,
            EntityMatchCandidate.status == "pending_review",
        )
        .values(
            status="rejected",
            match_score=0.0,
            veto_reason="NO_CANDIDATE_MATCH",
            reviewed_by=None,
            reviewed_at=None,
            updated_at=now_utc,
        )
        .execution_options(synchronize_session="fetch")
    )
    if exclude_canonical_ids:
        stmt = stmt.where(EntityMatchCandidate.candidate_canonical_id.notin_(sorted(exclude_canonical_ids)))
    await session.execute(stmt)


def _infer_listing_category(title: str, specs: list[dict[str, str]] | None = None) -> str:
    if infer_category_from_query(title) == "cosmetics_fmcg":
        return "cosmetics_fmcg"
    ascii_title = normalize_vi_ascii(title)
    if any(re.search(rf"\b{re.escape(kw)}\b", ascii_title) for kw in _EXTRA_FMCG_BRANDS_AND_TERMS):
        return "cosmetics_fmcg"
    spec_map = _extract_spec_map(specs)
    spec_brand = ""
    for key in ("thuong hieu", "brand", "hang", "hang san xuat", "nha san xuat"):
        if key in spec_map:
            spec_brand = _normalize_brand_value(spec_map[key])
            if spec_brand:
                break
    if spec_brand in _EXTRA_FMCG_BRANDS_AND_TERMS or spec_brand in (
        "la roche-posay",
        "anessa",
        "cerave",
        "bioderma",
        "neutrogena",
        "loreal",
        "simple",
        "th true milk",
        "vinamilk",
    ):
        return "cosmetics_fmcg"
    return "tech_appliance"


async def _refresh_gold_snapshots_for_canonical_change(
    session: AsyncSession,
    listing_id: int,
    canonical_ids: tuple[int | None, ...],
) -> None:
    """Recompute Gold sku_deal_snapshots for the listing and sibling SKUs in affected canonicals."""
    affected_cids = list(dict.fromkeys(int(cid) for cid in canonical_ids if cid is not None))
    where_clause = TrackedSku.listing_id == listing_id
    if affected_cids:
        where_clause = or_(where_clause, TrackedListing.canonical_product_id.in_(affected_cids))

    sku_rows = (
        await session.execute(
            select(
                TrackedSku.id.label("sku_id"),
                TrackedSku.listing_id,
                TrackedListing.canonical_product_id,
            )
            .join(TrackedListing, TrackedListing.id == TrackedSku.listing_id)
            .where(where_clause)
        )
    ).all()
    if not sku_rows:
        return

    sku_ids = [int(r.sku_id) for r in sku_rows]
    listing_ids = list(dict.fromkeys(int(r.listing_id) for r in sku_rows))
    all_cids = list(
        dict.fromkeys(
            [
                *affected_cids,
                *(int(r.canonical_product_id) for r in sku_rows if r.canonical_product_id is not None),
            ]
        )
    )

    obs_by_sku = await load_observations_for_skus(session, sku_ids)
    peers_by_listing = await load_peer_prices_for_listings(session, listing_ids)
    cross_by_canonical = await load_cross_shop_quotes_for_canonicals(session, all_cids)

    zero_obs_sku_ids: list[int] = []
    for r in sku_rows:
        sid = int(r.sku_id)
        lid = int(r.listing_id)
        cid = int(r.canonical_product_id) if r.canonical_product_id is not None else None
        history = obs_by_sku.get(sid, [])
        if not history:
            zero_obs_sku_ids.append(sid)
            continue
        current_obs, prior_obs, eval_ts = split_current_and_history(history)
        peers = [price for peer_sid, price in peers_by_listing.get(lid, {}).items() if peer_sid != sid]
        cross = (
            [quote for peer_lid, quote in cross_by_canonical.get(cid, []) if peer_lid != lid]
            if cid is not None
            else []
        )
        analysis = evaluate_sku_deal(
            current_obs,
            prior_obs,
            now_ts=eval_ts,
            listing_peer_selling_prices=peers,
            cross_shop_quotes=cross,
        )
        await upsert_sku_deal_snapshot(session, sid, analysis, eval_ts)

    if zero_obs_sku_ids:
        await session.execute(
            delete(SkuDealSnapshot).where(SkuDealSnapshot.sku_id.in_(zero_obs_sku_ids))
        )
        await session.flush()


async def resolve_listing_canonical(
    session: AsyncSession,
    listing_id: int,
) -> MatchCandidateScore | None:
    """Resolve a tracked listing against canonical products without overwriting sticky HITL decisions."""
    listing_row = (
        await session.execute(
            select(
                TrackedListing.id,
                TrackedListing.canonical_product_id,
                TrackedListing.title,
                TrackedListing.specs_json,
            ).where(TrackedListing.id == listing_id)
        )
    ).first()
    if listing_row is None:
        return None

    existing_candidates = (
        await session.execute(
            select(
                EntityMatchCandidate.id,
                EntityMatchCandidate.candidate_canonical_id,
                EntityMatchCandidate.match_score,
                EntityMatchCandidate.veto_reason,
                EntityMatchCandidate.feature_breakdown_json,
                EntityMatchCandidate.status,
                EntityMatchCandidate.reviewed_by,
            ).where(EntityMatchCandidate.listing_id == listing_id)
        )
    ).all()

    existing_by_cid = {int(r.candidate_canonical_id): r for r in existing_candidates}
    sticky_rejected_ids: set[int] = set()
    for row in existing_candidates:
        if row.status == "approved" and listing_row.canonical_product_id in (
            None,
            row.candidate_canonical_id,
        ):
            return MatchCandidateScore(
                candidate_canonical_id=row.candidate_canonical_id,
                match_score=float(row.match_score),
                veto_reason=row.veto_reason,
                decision="auto_approved",
                feature_breakdown=dict(row.feature_breakdown_json or {}),
            )
        if row.status == "rejected" and row.reviewed_by is not None:
            sticky_rejected_ids.add(int(row.candidate_canonical_id))

    if listing_row.canonical_product_id is not None:
        return MatchCandidateScore(
            candidate_canonical_id=int(listing_row.canonical_product_id),
            match_score=1.0,
            veto_reason=None,
            decision="auto_approved",
            feature_breakdown={},
        )

    latest_price = await session.scalar(
        select(PriceInterval.selling_price_vnd)
        .join(TrackedSku, TrackedSku.id == PriceInterval.sku_id)
        .where(TrackedSku.listing_id == listing_id, PriceInterval.selling_price_vnd > 0)
        .order_by(PriceInterval.last_confirmed_at.desc())
        .limit(1)
    )
    listing_specs = listing_row.specs_json if isinstance(listing_row.specs_json, list) else None
    category = _infer_listing_category(listing_row.title, listing_specs)
    listing_sig = extract_product_signature(
        listing_row.title,
        listing_specs,
        category,
        price_vnd=int(latest_price) if latest_price is not None else None,
    )

    now_utc = datetime.now(UTC)
    canonical_rows = await _load_blocked_canonicals(session, listing_sig, category)
    if not canonical_rows:
        await _close_unscored_pending_candidates(
            session, listing_id=listing_id, exclude_canonical_ids=set(), now_utc=now_utc
        )
        await session.flush()
        return None

    ref_prices = await _load_canonical_reference_prices(session, canonical_rows)
    scored_candidates: list[MatchCandidateScore] = []
    for row in canonical_rows:
        cid = int(row.id)
        if cid in sticky_rejected_ids:
            continue
        cand_sig = _build_canonical_signature(row, ref_prices.get(cid))
        res = score_canonical_match(listing_sig, cand_sig).model_copy(
            update={"candidate_canonical_id": cid}
        )
        scored_candidates.append(res)

    if not scored_candidates:
        await _close_unscored_pending_candidates(
            session, listing_id=listing_id, exclude_canonical_ids=set(), now_utc=now_utc
        )
        await session.flush()
        return None

    scored_cids = {
        int(item.candidate_canonical_id)
        for item in scored_candidates
        if item.candidate_canonical_id is not None
    }
    for res in scored_candidates:
        if (
            res.decision == "rejected"
            and res.candidate_canonical_id is not None
            and res.candidate_canonical_id in existing_by_cid
            and existing_by_cid[res.candidate_canonical_id].status == "pending_review"
        ):
            await _upsert_entity_match_candidate(
                session,
                listing_id=listing_id,
                candidate_canonical_id=res.candidate_canonical_id,
                scored=res,
                now_utc=now_utc,
            )

    decision_rank = {"auto_approved": 2, "pending_review": 1, "rejected": 0}
    best = max(
        scored_candidates,
        key=lambda item: (decision_rank[item.decision], item.match_score),
    )
    if best.candidate_canonical_id is None:
        return best

    if best.decision in ("auto_approved", "pending_review"):
        await _upsert_entity_match_candidate(
            session,
            listing_id=listing_id,
            candidate_canonical_id=best.candidate_canonical_id,
            scored=best,
            now_utc=now_utc,
        )
        if best.decision == "auto_approved":
            await _supersede_other_candidates(
                session,
                listing_id=listing_id,
                keep_canonical_id=best.candidate_canonical_id,
                now_utc=now_utc,
            )
            if listing_row.canonical_product_id is None:
                await session.execute(
                    update(TrackedListing)
                    .where(TrackedListing.id == listing_id)
                    .values(canonical_product_id=best.candidate_canonical_id)
                    .execution_options(synchronize_session="fetch")
                )
                await session.flush()
                await _refresh_gold_snapshots_for_canonical_change(
                    session,
                    listing_id,
                    (best.candidate_canonical_id,),
                )
        else:
            await _close_unscored_pending_candidates(
                session,
                listing_id=listing_id,
                exclude_canonical_ids=scored_cids,
                now_utc=now_utc,
            )
    else:
        await _close_unscored_pending_candidates(
            session,
            listing_id=listing_id,
            exclude_canonical_ids=scored_cids,
            now_utc=now_utc,
        )

    await session.flush()
    return best


async def apply_match_decision(
    session: AsyncSession,
    candidate_id: int,
    decision: Literal["approved", "rejected"],
    reviewed_by: str,
) -> dict[str, Any]:
    """Persist a sticky human approval or rejection for an entity match candidate."""
    if decision not in ("approved", "rejected"):
        raise ValueError(f"Unsupported entity match decision: {decision}")

    cand_row = (
        await session.execute(
            select(
                EntityMatchCandidate.id,
                EntityMatchCandidate.listing_id,
                EntityMatchCandidate.candidate_canonical_id,
                EntityMatchCandidate.match_score,
            ).where(EntityMatchCandidate.id == candidate_id)
        )
    ).first()
    if cand_row is None:
        raise LookupError(f"EntityMatchCandidate {candidate_id} not found")

    old_canonical_id = await session.scalar(
        select(TrackedListing.canonical_product_id).where(TrackedListing.id == cand_row.listing_id)
    )

    now_utc = datetime.now(UTC)
    clean_reviewer = reviewed_by.strip()[:64] or "ops"
    await session.execute(
        update(EntityMatchCandidate)
        .where(EntityMatchCandidate.id == candidate_id)
        .values(
            status=decision,
            reviewed_by=clean_reviewer,
            reviewed_at=now_utc,
            updated_at=now_utc,
        )
        .execution_options(synchronize_session="fetch")
    )

    assigned_canonical_id: int | None = None
    refresh_cids: tuple[int | None, ...] = ()
    if decision == "approved":
        assigned_canonical_id = int(cand_row.candidate_canonical_id)
        await _supersede_other_candidates(
            session,
            listing_id=int(cand_row.listing_id),
            keep_canonical_id=assigned_canonical_id,
            now_utc=now_utc,
        )
        await session.execute(
            update(TrackedListing)
            .where(TrackedListing.id == cand_row.listing_id)
            .values(canonical_product_id=assigned_canonical_id)
            .execution_options(synchronize_session="fetch")
        )
        refresh_cids = (old_canonical_id, assigned_canonical_id)
    else:
        await session.execute(
            update(TrackedListing)
            .where(
                TrackedListing.id == cand_row.listing_id,
                TrackedListing.canonical_product_id == cand_row.candidate_canonical_id,
            )
            .values(canonical_product_id=None)
            .execution_options(synchronize_session="fetch")
        )
        if old_canonical_id == cand_row.candidate_canonical_id:
            refresh_cids = (old_canonical_id,)

    await session.flush()
    if refresh_cids:
        await _refresh_gold_snapshots_for_canonical_change(
            session,
            int(cand_row.listing_id),
            refresh_cids,
        )
    return {
        "candidate_id": int(cand_row.id),
        "listing_id": int(cand_row.listing_id),
        "candidate_canonical_id": int(cand_row.candidate_canonical_id),
        "status": decision,
        "reviewed_by": clean_reviewer,
        "reviewed_at": now_utc.isoformat(),
        "canonical_product_id": assigned_canonical_id,
    }
