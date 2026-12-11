"""Polite public adapter for Tiki v2 product detail JSON."""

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
from dealtruth.engine.models import (
    Platform,
    PriceObservation,
    SourceType,
    VoucherItem,
    VoucherScope,
)

TIKI_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://tiki.vn/",
}


def _extract_tiki_vouchers(payload: dict) -> list[VoucherItem]:
    vouchers: list[VoucherItem] = []
    for key in ("vouchers", "coupons", "badges_new"):
        items = payload.get(key)
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            code = str(item.get("coupon_code") or item.get("code") or "")
            title = str(item.get("short_description") or item.get("title") or item.get("text") or code)
            disc_val = item.get("discount_amount") or item.get("value") or 0
            min_spend = item.get("min_order_value") or item.get("min_spend") or 0
            if isinstance(disc_val, (int, float)) and disc_val > 0:
                vouchers.append(
                    VoucherItem(
                        code=code,
                        title=title or f"Giảm {int(disc_val)}đ",
                        scope=VoucherScope.SHOP_PUBLIC,
                        discount_type="fixed_vnd",
                        discount_value=float(disc_val),
                        min_spend_vnd=int(min_spend or 0),
                    )
                )
    return vouchers


def _extract_tiki_gifts(payload: dict) -> list[str]:
    gifts: list[str] = []
    for promo in payload.get("promotions", []) or []:
        if not isinstance(promo, dict):
            continue
        title = str(promo.get("title") or promo.get("description") or "").strip()
        if title and any(k in title.lower() for k in ("tặng", "quà", "kèm")):
            gifts.append(title)
    return gifts


def _extract_tiki_description(payload: dict) -> str:
    bullets: list[str] = []
    hl = payload.get("highlight")
    if isinstance(hl, dict) and isinstance(hl.get("items"), list):
        for raw_item in hl["items"]:
            if not isinstance(raw_item, str):
                continue
            item_txt = clean_product_description(
                BeautifulSoup(raw_item, "html.parser").get_text(" ", strip=True),
                max_len=240,
            )
            if item_txt:
                bullets.append(item_txt)
            if len(bullets) >= 6:
                break

    raw_html_desc = str(payload.get("description") or "")
    body_text = ""
    if raw_html_desc.strip():
        body_text = clean_product_description(
            BeautifulSoup(raw_html_desc, "html.parser").get_text("\n", strip=True),
            max_len=1400,
        )
    if not body_text:
        body_text = clean_product_description(str(payload.get("short_description") or ""), max_len=1400)

    if bullets and body_text:
        combined = "\n".join(f"• {b}" for b in bullets) + "\n\n" + body_text
        return clean_product_description(combined, max_len=1600)
    if bullets:
        return clean_product_description("\n".join(f"• {b}" for b in bullets), max_len=1600)
    return body_text


def _extract_tiki_specs(payload: dict) -> list[dict[str, str]]:
    raw_specs: list[dict] = []
    brand = payload.get("brand")
    if isinstance(brand, dict) and brand.get("name"):
        raw_specs.append({"label": "Thương hiệu", "value": str(brand["name"])})
    elif isinstance(brand, str) and brand.strip():
        raw_specs.append({"label": "Thương hiệu", "value": brand.strip()})

    for grp in payload.get("specifications", []) or []:
        if not isinstance(grp, dict):
            continue
        for attr in grp.get("attributes", []) or []:
            if not isinstance(attr, dict):
                continue
            raw_specs.append({"label": attr.get("name") or "", "value": attr.get("value") or ""})

    return normalize_product_specs(raw_specs, max_items=16)


def parse_tiki_product_json(
    payload: dict, url: str = "", now_ts: datetime | None = None
) -> AdapterFetchResult:
    """Parse Tiki /api/v2/products/{id} payload into SKU-level observations."""
    ts = now_ts or datetime.now(UTC)
    if not isinstance(payload, dict) or not payload.get("id"):
        return AdapterFetchResult(
            status=FetchStatus.PARSE_ERROR,
            error_message="Missing product id in Tiki JSON payload",
        )

    item_id = str(payload["id"])
    title = str(payload.get("name") or item_id)
    seller = payload.get("current_seller") or {}
    shop_id = str(seller.get("id") or "")
    shop_name = str(seller.get("name") or "Tiki")
    is_mall = bool(seller.get("is_best_store") or "official" in shop_name.lower() or shop_name == "Tiki Trading")
    item_url = url or f"https://tiki.vn/{payload.get('url_path') or f'p{item_id}.html'}"
    vouchers = _extract_tiki_vouchers(payload)
    gifts = _extract_tiki_gifts(payload)
    description = _extract_tiki_description(payload)
    specs = _extract_tiki_specs(payload)
    root_inv = str(payload.get("inventory_status") or "available")

    variants = payload.get("configurable_products") or []
    skus: list[AdapterSkuPayload] = []

    if variants:
        for var in variants:
            if not isinstance(var, dict):
                continue
            var_id = str(var.get("id") or var.get("sku") or item_id)
            raw_var_price = var.get("price")
            sell = int(raw_var_price if raw_var_price is not None else (payload.get("price") or 0))
            if sell <= 0:
                continue
            orig = int(var.get("list_price") or var.get("original_price") or payload.get("list_price") or sell)
            opts = var.get("option_attributes") or []
            opt_map = {str(o.get("code") or o.get("name") or idx): str(o.get("value") or "") for idx, o in enumerate(opts) if isinstance(o, dict)}
            sku_label = " / ".join(v for v in opt_map.values() if v) or str(var.get("name") or "Mặc định")
            inv = str(var.get("inventory_status") or root_inv)
            stock_status = "in_stock" if inv == "available" else "out_of_stock"
            var_thumb = str(var.get("thumbnail_url") or payload.get("thumbnail_url") or "")
            skus.append(
                AdapterSkuPayload(
                    platform=Platform.TIKI,
                    platform_item_id=item_id,
                    platform_sku_id=var_id,
                    sku_name=sku_label,
                    title=title,
                    shop_id=shop_id,
                    shop_name=shop_name,
                    is_official_mall=is_mall,
                    url=item_url,
                    thumbnail_url=var_thumb,
                    description=description,
                    specs=specs,
                    attributes_json=opt_map,
                    observation=PriceObservation(
                        valid_from=ts,
                        original_price_vnd=max(orig, sell),
                        selling_price_vnd=sell,
                        public_vouchers=vouchers,
                        gifts=gifts,
                        stock_status=stock_status,
                        source_type=SourceType.WORKER_API,
                    ),
                )
            )
    else:
        sell = int(payload.get("price") or 0)
        if sell > 0:
            orig = int(payload.get("list_price") or payload.get("market_price") or payload.get("original_price") or sell)
            sku_id = str(payload.get("sku") or item_id)
            stock_status = "in_stock" if root_inv == "available" else "out_of_stock"
            root_thumb = str(payload.get("thumbnail_url") or "")
            skus.append(
                AdapterSkuPayload(
                    platform=Platform.TIKI,
                    platform_item_id=item_id,
                    platform_sku_id=sku_id,
                    sku_name="Mặc định",
                    title=title,
                    shop_id=shop_id,
                    shop_name=shop_name,
                    is_official_mall=is_mall,
                    url=item_url,
                    thumbnail_url=root_thumb,
                    description=description,
                    specs=specs,
                    observation=PriceObservation(
                        valid_from=ts,
                        original_price_vnd=max(orig, sell),
                        selling_price_vnd=sell,
                        public_vouchers=vouchers,
                        gifts=gifts,
                        stock_status=stock_status,
                        source_type=SourceType.WORKER_API,
                    ),
                )
            )

    if not skus:
        return AdapterFetchResult(
            status=FetchStatus.PARSE_ERROR,
            error_message="No positive-price SKUs found in Tiki payload",
        )
    return AdapterFetchResult(status=FetchStatus.OK, skus=skus)


async def fetch_tiki_product(
    platform_item_id: str, url: str = "", client: httpx.AsyncClient | None = None
) -> AdapterFetchResult:
    """Fetch public Tiki v2 product detail endpoint politely."""
    api_url = f"https://tiki.vn/api/v2/products/{platform_item_id}"
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=15.0, headers=TIKI_HEADERS, follow_redirects=True)
    try:
        resp = await http.get(api_url)
        if is_waf_challenge(resp.status_code, resp.text):
            return AdapterFetchResult(
                status=FetchStatus.WAF_BLOCKED,
                error_message=f"Tiki returned HTTP {resp.status_code} / WAF challenge",
                raw_snippet=resp.text[:2000],
            )
        if resp.status_code >= 400:
            return AdapterFetchResult(
                status=FetchStatus.HTTP_ERROR,
                error_message=f"Tiki HTTP {resp.status_code}",
                raw_snippet=resp.text[:2000],
            )
        data = resp.json()
        return parse_tiki_product_json(data, url=url)
    except Exception as exc:  # noqa: BLE001
        return AdapterFetchResult(
            status=FetchStatus.PARSE_ERROR,
            error_message=str(exc),
        )
    finally:
        if owns_client:
            await http.aclose()
