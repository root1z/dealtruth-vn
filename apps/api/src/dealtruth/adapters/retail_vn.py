"""Polite HTML/JSON-LD/Next.js adapter for VN official retail chains (TGDD, CellphoneS, FPTShop)."""

import json
import re
from datetime import UTC, datetime

import httpx
from bs4 import BeautifulSoup

from dealtruth.adapters.base import (
    AdapterFetchResult,
    AdapterSkuPayload,
    FetchStatus,
    clean_product_description,
    is_waf_challenge,
    normalize_product_specs,
)
from dealtruth.engine.models import ConditionalOffer, Platform, PriceObservation, SourceType
from dealtruth.engine.voucher import detect_conditional_keywords

RETAIL_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8",
}

SHOP_DISPLAY_NAMES = {
    Platform.TGDD: "Thế Giới Di Động",
    Platform.CELLPHONES: "CellphoneS",
    Platform.FPTSHOP: "FPT Shop",
}


def _parse_vnd_digits(text: str) -> int:
    digits = re.sub(r"[^\d]", "", text or "")
    return int(digits) if digits else 0


def _parse_json_price(val: object) -> int:
    """Parse numeric or string JSON prices, preserving decimal strings like '26990000.00'."""
    if val is None or isinstance(val, (bool, dict, list)):
        return 0
    if isinstance(val, (int, float)):
        return max(0, round(float(val)))
    s = str(val).strip()
    if not s:
        return 0
    if re.fullmatch(r"\d+(?:\.\d{1,2})?", s):
        return max(0, round(float(s)))
    if re.fullmatch(r"\d+,\d{1,2}", s):
        return max(0, round(float(s.replace(",", "."))))
    return _parse_vnd_digits(s)


def _extract_money_token(text: str) -> int:
    m_full = re.search(r"(\d{1,3}(?:[.,]\d{3})+)\s*(?:đ|d|vnđ|vnd)?", text, re.IGNORECASE)
    if m_full:
        return _parse_vnd_digits(m_full.group(1))
    m_k = re.search(r"(\d+)\s*k\b", text, re.IGNORECASE)
    if m_k:
        return int(m_k.group(1)) * 1000
    return 0


def _extract_vnd_amount_from_promo(text: str) -> int:
    # Strip minimum-spend clauses ("đơn từ 3.000.000đ") so order thresholds aren't mistaken for discounts
    cleaned = re.sub(
        r"(?:cho\s+)?đơn(?:\s+hàng)?\s+từ\s+\d+(?:[.,]\d{3})*\s*(?:đ|d|vnđ|vnd|k)?\b",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    m_explicit = re.search(
        r"(?:giảm|trợ\s+giá)\b([^\n;]+)",
        cleaned,
        re.IGNORECASE,
    )
    if m_explicit:
        return _extract_money_token(m_explicit.group(1))
    low = text.lower()
    if _classify_promo_kind(text) == "installment" or "đơn từ" in low or "áp dụng đơn" in low:
        return 0
    return _extract_money_token(cleaned)


def _classify_promo_kind(text: str) -> str:
    low = text.lower()
    if "thu cũ" in low or "đổi mới" in low:
        return "trade_in"
    if "smember" in low or "svip" in low or "sinh viên" in low or "hssv" in low:
        return "member_tier"
    if "vnpay" in low or "momo" in low or "zalopay" in low or "kredivo" in low:
        return "ewallet"
    if "trả góp" in low:
        return "installment"
    return "bank_card"


def _extract_json_ld_products(soup: BeautifulSoup) -> list[dict]:
    products: list[dict] = []
    for tag in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = (tag.string or tag.get_text() or "").strip()
        if not raw:
            continue
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            continue
        nodes = parsed if isinstance(parsed, list) else [parsed]
        for node in nodes:
            if not isinstance(node, dict):
                continue
            if "@graph" in node and isinstance(node["@graph"], list):
                nodes.extend(node["@graph"])
            node_type = node.get("@type")
            if node_type == "Product" or (isinstance(node_type, list) and "Product" in node_type):
                products.append(node)
    return products


def _extract_next_data_price(soup: BeautifulSoup) -> tuple[str, int, int]:
    tag = soup.find("script", attrs={"id": "__NEXT_DATA__"})
    if not tag or not tag.string:
        return "", 0, 0
    try:
        data = json.loads(tag.string)
    except json.JSONDecodeError:
        return "", 0, 0

    page_props = data.get("props", {}).get("pageProps", {})
    for key in ("product", "productDetail", "initialProduct", "data"):
        candidate = page_props.get(key)
        if isinstance(candidate, dict):
            name = str(candidate.get("name") or candidate.get("title") or "")
            pricing = candidate.get("pricing") if isinstance(candidate.get("pricing"), dict) else candidate
            sell = _parse_json_price(
                pricing.get("sellingPrice")
                or pricing.get("currentPrice")
                or pricing.get("price")
            )
            orig = _parse_json_price(
                pricing.get("originalPrice")
                or pricing.get("marketPrice")
                or pricing.get("listPrice")
            ) or sell
            if sell > 0:
                return name, sell, max(orig, sell)
    return "", 0, 0


def parse_retail_html(
    platform: Platform,
    html: str,
    url: str,
    platform_item_id: str,
    now_ts: datetime | None = None,
) -> AdapterFetchResult:
    """Extract normalized cash price, original price, gifts, and conditional promos."""
    ts = now_ts or datetime.now(UTC)
    soup = BeautifulSoup(html, "html.parser")

    title = ""
    sku_id = platform_item_id
    selling_price = 0
    original_price = 0
    stock_status = "in_stock"
    thumbnail_url = ""
    description = ""
    raw_specs: list[dict[str, str]] = []

    og_img = soup.find("meta", attrs={"property": "og:image"})
    if og_img and og_img.get("content"):
        thumbnail_url = str(og_img.get("content") or "").strip()
    if "cellphones.com.vn/" in thumbnail_url and "/media//" in thumbnail_url:
        thumbnail_url = thumbnail_url.replace("/media//", "/media/catalog/product/", 1)

    # 1. Try JSON-LD Schema.org Product
    for prod in _extract_json_ld_products(soup):
        title = str(prod.get("name") or title)
        sku_id = str(prod.get("sku") or sku_id)
        if not thumbnail_url:
            raw_img = prod.get("image")
            if isinstance(raw_img, list) and raw_img:
                thumbnail_url = str(raw_img[0] or "").strip()
            elif isinstance(raw_img, str):
                thumbnail_url = raw_img.strip()
        if not description:
            raw_desc = str(prod.get("description") or "").strip()
            if raw_desc:
                desc_text = BeautifulSoup(raw_desc, "html.parser").get_text(" ", strip=True)
                description = clean_product_description(desc_text)
        if not raw_specs:
            raw_brand = prod.get("brand")
            brand_name = ""
            if isinstance(raw_brand, dict):
                brand_name = str(raw_brand.get("name") or "").strip()
            elif isinstance(raw_brand, str):
                brand_name = raw_brand.strip()
            if brand_name:
                raw_specs.append({"label": "Thương hiệu", "value": brand_name})
            ap_list = prod.get("additionalProperty")
            if isinstance(ap_list, list):
                for ap in ap_list:
                    if not isinstance(ap, dict):
                        continue
                    ap_name = str(ap.get("name") or "").strip()
                    ap_val = ap.get("value")
                    if ap_name and ap_val is not None:
                        raw_specs.append({"label": ap_name, "value": str(ap_val)})
        offers = prod.get("offers")
        offer_obj = offers[0] if isinstance(offers, list) and offers else offers
        if isinstance(offer_obj, dict):
            p_raw = offer_obj.get("price") or offer_obj.get("lowPrice") or 0
            selling_price = _parse_json_price(p_raw)
            high_raw = offer_obj.get("highPrice") or 0
            if high_raw:
                original_price = _parse_json_price(high_raw)
            avail = str(offer_obj.get("availability") or "")
            if "OutOfStock" in avail:
                stock_status = "out_of_stock"
        if selling_price > 0:
            break

    if not description:
        for meta_tag in (
            soup.find("meta", attrs={"name": "description"}),
            soup.find("meta", attrs={"property": "og:description"}),
        ):
            if meta_tag and meta_tag.get("content"):
                candidate = clean_product_description(str(meta_tag.get("content") or ""))
                if candidate:
                    description = candidate
                    break

    specs = normalize_product_specs(raw_specs, max_items=16)

    # 2. Try Next.js __NEXT_DATA__
    if selling_price == 0:
        n_title, n_sell, n_orig = _extract_next_data_price(soup)
        if n_sell > 0:
            title = title or n_title
            selling_price = n_sell
            original_price = max(original_price, n_orig)

    # 3. Fallback DOM selectors across TGDD / CellphoneS / FPTShop
    if not title:
        h1 = soup.find("h1")
        title = h1.get_text(" ", strip=True) if h1 else platform_item_id

    if selling_price == 0:
        for sel in (".box-price-present", ".product__price--show", ".st-price-main", "[data-price]"):
            el = soup.select_one(sel)
            if el:
                val = _parse_vnd_digits(el.get("data-price") or el.get_text(" ", strip=True))
                if val > 0:
                    selling_price = val
                    break

    for sel in (".box-price-old", ".product__price--through", ".st-price-sub"):
        el = soup.select_one(sel)
        if el:
            val = _parse_vnd_digits(el.get_text(" ", strip=True))
            if val > original_price:
                original_price = val

    if selling_price > 0 and original_price <= selling_price:
        max_plausible_orig = int(selling_price * 2.5)
        for el in soup.select("del, .line-through"):
            val = _parse_vnd_digits(el.get_text(" ", strip=True))
            if selling_price < val <= max_plausible_orig:
                original_price = val
                break

    if selling_price <= 0:
        return AdapterFetchResult(
            status=FetchStatus.PARSE_ERROR,
            error_message=f"Could not extract selling price from {platform.value} HTML",
            raw_snippet=html[:1500],
        )

    original_price = max(original_price, selling_price)

    # 4. Separate conditional promos (Trade-in, VNPay, Bank cards, Smember) vs Gifts
    conditional_offers: list[ConditionalOffer] = []
    gifts: list[str] = []
    for promo_el in soup.select(".promo-item, .box-promo-item, .promotion-item, [data-promo-item]"):
        text = promo_el.get_text(" ", strip=True)
        if not text:
            continue
        if detect_conditional_keywords(text):
            conditional_offers.append(
                ConditionalOffer(
                    title=text[:200],
                    kind=_classify_promo_kind(text),
                    estimated_discount_vnd=_extract_vnd_amount_from_promo(text),
                )
            )
        elif any(k in text.lower() for k in ("tặng", "quà", "phiếu mua hàng")):
            gifts.append(text[:180])

    sku_payload = AdapterSkuPayload(
        platform=platform,
        platform_item_id=platform_item_id,
        platform_sku_id=sku_id,
        sku_name="Tiêu chuẩn",
        title=title,
        shop_id=platform.value,
        shop_name=SHOP_DISPLAY_NAMES.get(platform, platform.value),
        is_official_mall=True,
        url=url,
        thumbnail_url=thumbnail_url,
        description=description,
        specs=specs,
        observation=PriceObservation(
            valid_from=ts,
            original_price_vnd=original_price,
            selling_price_vnd=selling_price,
            conditional_offers=conditional_offers,
            gifts=gifts,
            stock_status=stock_status,
            source_type=SourceType.WORKER_HTML,
        ),
    )
    return AdapterFetchResult(status=FetchStatus.OK, skus=[sku_payload])


async def fetch_retail_product(
    platform: Platform,
    platform_item_id: str,
    url: str,
    client: httpx.AsyncClient | None = None,
) -> AdapterFetchResult:
    """Fetch public HTML for TGDD, CellphoneS, or FPT Shop politely with WAF fallback."""
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=20.0, headers=RETAIL_HEADERS, follow_redirects=True)
    try:
        resp = await http.get(url)
        if is_waf_challenge(resp.status_code, resp.text):
            return AdapterFetchResult(
                status=FetchStatus.WAF_BLOCKED,
                error_message=f"{platform.value} returned HTTP {resp.status_code} / WAF challenge",
                raw_snippet=resp.text[:2000],
            )
        if resp.status_code >= 400:
            return AdapterFetchResult(
                status=FetchStatus.HTTP_ERROR,
                error_message=f"{platform.value} HTTP {resp.status_code}",
                raw_snippet=resp.text[:2000],
            )
        return parse_retail_html(platform, resp.text, url, platform_item_id)
    except Exception as exc:  # noqa: BLE001
        return AdapterFetchResult(status=FetchStatus.PARSE_ERROR, error_message=str(exc))
    finally:
        if owns_client:
            await http.aclose()
