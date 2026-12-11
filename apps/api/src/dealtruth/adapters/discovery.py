"""Live product URL parsing, multi-platform catalog discovery, pack-unit parsing, and promo extraction."""

import asyncio
import re
import unicodedata
from dataclasses import dataclass, replace
from statistics import median
from urllib.parse import parse_qs, quote_plus, urlparse

import httpx
from bs4 import BeautifulSoup

from dealtruth.adapters.base import AdapterSkuPayload, FetchStatus
from dealtruth.adapters.retail_vn import RETAIL_HEADERS, _parse_vnd_digits
from dealtruth.adapters.tiki import TIKI_HEADERS, fetch_tiki_product
from dealtruth.engine.models import Platform


@dataclass(frozen=True)
class ParsedProductUrl:
    platform: Platform
    platform_item_id: str
    platform_sku_id: str | None
    normalized_url: str
    poll_mode: str


@dataclass(frozen=True)
class DiscoveredProduct:
    platform: Platform
    platform_item_id: str
    title: str
    url: str
    shop_name: str
    is_official_mall: bool
    selling_price_vnd: int
    original_price_vnd: int
    discount_rate_pct: int
    rating_average: float
    quantity_sold: int
    thumbnail_url: str
    category: str
    promo_badges: tuple[str, ...] = ()
    voucher_discount_vnd: int = 0
    effective_price_vnd: int = 0
    has_freeship: bool = False
    pack_quantity: float = 1.0
    unit_label: str = "sản phẩm"
    unit_price_vnd: int | None = None

    def __post_init__(self) -> None:
        eff = self.effective_price_vnd
        if eff <= 0 and self.selling_price_vnd > 0:
            eff = max(0, self.selling_price_vnd - max(0, self.voucher_discount_vnd))
            object.__setattr__(self, "effective_price_vnd", eff)
        if self.unit_price_vnd is None and eff > 0 and self.pack_quantity > 0:
            object.__setattr__(self, "unit_price_vnd", round(eff / self.pack_quantity))


_DOMAIN_PLATFORM_MAP: tuple[tuple[str, Platform, str], ...] = (
    ("tiki.vn", Platform.TIKI, "worker_24x7"),
    ("cellphones.com.vn", Platform.CELLPHONES, "worker_24x7"),
    ("thegioididong.com", Platform.TGDD, "worker_24x7"),
    ("fptshop.com.vn", Platform.FPTSHOP, "worker_24x7"),
    ("shopee.vn", Platform.SHOPEE, "extension_only"),
    ("lazada.vn", Platform.LAZADA, "extension_only"),
    ("tiktok.com", Platform.TIKTOK_SHOP, "extension_only"),
)

_FMCG_QUERY_KEYWORDS: tuple[str, ...] = (
    "sữa",
    "sua ",
    "milk",
    "th true",
    "vinamilk",
    "kem chống nắng",
    "kem chong nang",
    "chong nang",
    "tẩy trang",
    "tay trang",
    "serum",
    "sữa rửa mặt",
    "sua rua mat",
    "dầu gội",
    "dau goi",
    "tã ",
    "bỉm",
    "nước giặt",
    "mỹ phẩm",
    "my pham",
    "kem dưỡng",
    "kem duong",
    "laroche",
    "la roche",
    "anessa",
    "cerave",
    "bioderma",
    "neutrogena",
    "loreal",
    "simple",
)


LIVE_CROSS_RETAILER_GROUPS: tuple[dict, ...] = (
    {
        "slug": "apple-airpods-5",
        "name": "Tai nghe Apple AirPods 5",
        "brand": "Apple",
        "model_code": "AIRPODS-5",
        "category": "tech_appliance",
        "standard_unit": "chiếc",
        "urls": (
            "https://www.thegioididong.com/tai-nghe/airpods-5",
            "https://cellphones.com.vn/apple-airpods-5.html",
            "https://fptshop.com.vn/phu-kien/tai-nghe-airpods-5",
        ),
        "tiki_query": "Apple AirPods 5",
    },
    {
        "slug": "apple-airpods-pro-3",
        "name": "Tai nghe Apple AirPods Pro 3",
        "brand": "Apple",
        "model_code": "AIRPODS-PRO-3",
        "category": "tech_appliance",
        "standard_unit": "chiếc",
        "urls": (
            "https://www.thegioididong.com/tai-nghe/tai-nghe-bluetooth-apple-airpods-pro-3-trang-mfhp4",
            "https://fptshop.com.vn/phu-kien/tai-nghe-airpods-pro-3-2025-usb-c",
        ),
        "tiki_query": "Apple AirPods Pro 3",
    },
    {
        "slug": "apple-iphone-18-pro-max",
        "name": "iPhone 18 Pro Max 256GB",
        "brand": "Apple",
        "model_code": "IPHONE-18-PRO-MAX",
        "category": "tech_appliance",
        "standard_unit": "chiếc",
        "urls": (
            "https://cellphones.com.vn/iphone-18-pro-max.html",
            "https://fptshop.com.vn/dien-thoai/iphone-18-pro-max",
        ),
        "tiki_query": None,
    },
)


LIVE_TIKI_QUERIES: tuple[tuple[str, str, int], ...] = (
    ("tai nghe sony wh-1000xm5", "tech_appliance", 2),
    ("pin sac du phong anker 20000mah", "tech_appliance", 2),
    ("loa bluetooth marshall", "tech_appliance", 2),
    ("noi chien khong dau philips", "tech_appliance", 2),
    ("may loc khong khi xiaomi", "tech_appliance", 2),
    ("ban chai dien oral-b", "tech_appliance", 2),
    ("kem chong nang la roche posay", "cosmetics_fmcg", 2),
    ("kem chong nang anessa", "cosmetics_fmcg", 2),
    ("nuoc tay trang bioderma", "cosmetics_fmcg", 2),
    ("sua rua mat cerave", "cosmetics_fmcg", 2),
    ("serum b5 la roche posay", "cosmetics_fmcg", 2),
    ("kem duong am neutrogena", "cosmetics_fmcg", 2),
)


def infer_category_from_query(query: str) -> str:
    """Infer tech_appliance vs cosmetics_fmcg from Vietnamese/English query text."""
    low = f" {(query or '').lower().strip()} "
    if any(kw in low for kw in _FMCG_QUERY_KEYWORDS):
        return "cosmetics_fmcg"
    return "tech_appliance"


def extract_pack_info(title: str) -> tuple[float, str]:
    """Extract multi-pack quantity and normalized unit label (e.g. '48 hộp (180ml)') from title."""
    txt = title or ""
    low = txt.lower()
    vol_match = re.search(r"\b(\d+(?:[.,]\d+)?)\s*(ml|lít|lit|l)\b", low)
    vol_suffix = ""
    if vol_match:
        num = vol_match.group(1).replace(",", ".")
        unit_v = vol_match.group(2)
        norm_v = "L" if unit_v in ("l", "lít", "lit") else "ml"
        vol_suffix = f" ({num}{norm_v})"

    patterns = (
        r"(?:thùng|thung)\s+(\d+)\s*(hộp|hop|lon|chai|gói|goi|bịch|bich|túi|tui)?\b",
        r"(?:lốc|loc)\s+(\d+)\s*(hộp|hop|lon|chai|gói|goi)?\b",
        r"\b(\d+)\s*(hộp|lon|chai|gói|túi|bịch|tuýp|miếng)\b",
        r"(?:combo|set)\s+(\d+)\b",
    )
    noun_map = {
        "hop": "hộp",
        "goi": "gói",
        "bich": "bịch",
        "tui": "túi",
    }
    for pat in patterns:
        m = re.search(pat, low)
        if not m:
            continue
        count = int(m.group(1))
        if not (2 <= count <= 200):
            continue
        raw_noun = (m.group(2) if m.lastindex and m.lastindex >= 2 and m.group(2) else "hộp")
        noun = noun_map.get(raw_noun, raw_noun)
        return float(count), f"{noun}{vol_suffix}"

    return 1.0, "sản phẩm"


def build_platform_search_url(platform: Platform, query: str) -> str:
    """Return user-facing web search URL for a platform and query."""
    enc = quote_plus((query or "").strip())
    urls = {
        Platform.TIKI: f"https://tiki.vn/search?q={enc}",
        Platform.LAZADA: f"https://www.lazada.vn/catalog/?q={enc}",
        Platform.FPTSHOP: f"https://fptshop.com.vn/tim-kiem?s={enc}",
        Platform.SHOPEE: f"https://shopee.vn/search?keyword={enc}",
        Platform.TIKTOK_SHOP: f"https://shop.tiktok.com/search?q={enc}",
        Platform.TGDD: f"https://www.thegioididong.com/tim-kiem?key={enc}",
        Platform.CELLPHONES: f"https://cellphones.com.vn/catalogsearch/result?q={enc}",
    }
    return urls.get(platform, f"https://tiki.vn/search?q={enc}")


def _match_allowed_domain(hostname: str) -> tuple[Platform, str] | None:
    host = hostname.lower().rstrip(".")
    for domain, platform, poll_mode in _DOMAIN_PLATFORM_MAP:
        if host == domain or host.endswith(f".{domain}"):
            return platform, poll_mode
    return None


def _last_path_segment(path: str) -> str:
    parts = [p for p in path.split("/") if p]
    return parts[-1] if parts else ""


def _parse_numeric_price(raw: object) -> int:
    if raw is None or isinstance(raw, (bool, dict, list)):
        return 0
    if isinstance(raw, (int, float)):
        return max(0, round(float(raw)))
    s = str(raw).strip()
    if not s:
        return 0
    if re.fullmatch(r"\d+(?:\.\d{1,2})?", s):
        return max(0, round(float(s)))
    return _parse_vnd_digits(s)


def _parse_sold_count(raw: object) -> int:
    if raw is None:
        return 0
    if isinstance(raw, dict):
        return max(0, int(raw.get("value") or 0))
    if isinstance(raw, (int, float)):
        return max(0, int(raw))
    txt = str(raw).strip().lower()
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(k|tr)?", txt)
    if not m:
        return 0
    val = float(m.group(1).replace(",", "."))
    mult = 1_000 if m.group(2) == "k" else (1_000_000 if m.group(2) == "tr" else 1)
    return max(0, round(val * mult))


def _dedupe_badges(badges: list[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    out: list[str] = []
    for b in badges:
        cleaned = b.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            out.append(cleaned)
    return tuple(out)


def _fmt_vnd_badge(amount: int) -> str:
    return f"{amount:,.0f}đ".replace(",", ".")


def parse_product_url(url: str) -> ParsedProductUrl:
    """Validate an e-commerce URL against the platform allowlist and extract IDs."""
    cleaned = (url or "").strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("URL phải bắt đầu bằng http:// hoặc https:// và có tên miền hợp lệ.")

    matched = _match_allowed_domain(parsed.hostname)
    if matched is None:
        raise ValueError(
            "Tên miền chưa được hỗ trợ. Hỗ trợ: tiki.vn, thegioididong.com, "
            "cellphones.com.vn, fptshop.com.vn, shopee.vn, lazada.vn, tiktok.com."
        )

    platform, poll_mode = matched
    path = parsed.path or ""
    query_params = parse_qs(parsed.query or "")
    sku_id: str | None = None
    item_id = ""

    if platform == Platform.TIKI:
        m = re.search(r"(?:^|[/-])p(\d+)(?:\.html)?$", path) or re.search(r"/(?:p|products)/(\d+)", path)
        if not m:
            raise ValueError("Không tách được mã sản phẩm Tiki (dạng -p123456.html) từ URL.")
        item_id = m.group(1)
        spid_vals = query_params.get("spid") or []
        if spid_vals and spid_vals[0].strip().isdigit():
            sku_id = spid_vals[0].strip()
    elif platform == Platform.CELLPHONES:
        seg = _last_path_segment(path)
        item_id = seg[:-5] if seg.endswith(".html") else seg
        if not item_id:
            raise ValueError("URL CellphoneS không có slug sản phẩm.")
    elif platform in (Platform.TGDD, Platform.FPTSHOP):
        item_id = _last_path_segment(path)
        if not item_id:
            raise ValueError(f"URL {platform.value} không có slug sản phẩm.")
    elif platform == Platform.SHOPEE:
        m = re.search(r"-i\.(\d+)\.(\d+)", path) or re.search(r"/product/(\d+)/(\d+)", path)
        item_id = f"{m.group(1)}.{m.group(2)}" if m else _last_path_segment(path)
        if not item_id:
            raise ValueError("URL Shopee thiếu định danh sản phẩm.")
    elif platform == Platform.LAZADA:
        m = re.search(r"-i(\d+)", path)
        item_id = f"i{m.group(1)}" if m else _last_path_segment(path)
        if not item_id:
            raise ValueError("URL Lazada thiếu định danh sản phẩm.")
    elif platform == Platform.TIKTOK_SHOP:
        m = re.search(r"(?:product/|/p/|/)(\d{8,})", path)
        item_id = m.group(1) if m else _last_path_segment(path)
        if not item_id:
            raise ValueError("URL TikTok Shop thiếu định danh sản phẩm.")

    normalized_url = cleaned.split("#", 1)[0]
    return ParsedProductUrl(
        platform=platform,
        platform_item_id=item_id[:128],
        platform_sku_id=sku_id[:128] if sku_id else None,
        normalized_url=normalized_url[:1024],
        poll_mode=poll_mode,
    )


def parse_tiki_search_results(payload: dict, category: str = "tech_appliance") -> list[DiscoveredProduct]:
    """Convert Tiki /api/v2/products search JSON into normalized discovery items with promo/pack data."""
    raw_items = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(raw_items, list):
        return []

    results: list[DiscoveredProduct] = []
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        item_id = str(raw.get("id") or "").strip()
        title = str(raw.get("name") or "").strip()
        sell = _parse_numeric_price(raw.get("price"))
        if not item_id or not title or sell <= 0:
            continue

        orig = max(_parse_numeric_price(raw.get("original_price") or raw.get("list_price") or sell), sell)
        disc_rate = int(raw.get("discount_rate") or 0)
        if disc_rate <= 0 and orig > sell:
            disc_rate = round(((orig - sell) / orig) * 100)

        seller_name = str(raw.get("seller_name") or "Tiki").strip()
        is_mall = bool(
            raw.get("is_from_official_store")
            or raw.get("is_authentic")
            or "official" in seller_name.lower()
            or seller_name == "Tiki Trading"
        )
        url_path = str(raw.get("url_path") or "").lstrip("/")
        full_url = f"https://tiki.vn/{url_path}" if url_path else f"https://tiki.vn/p{item_id}.html"

        qty_sold = _parse_sold_count(raw.get("quantity_sold"))
        rating = float(raw.get("rating_average") or 0.0)
        thumb = str(raw.get("thumbnail_url") or "")

        badges: list[str] = []
        has_freeship = bool(raw.get("freeship_campaign"))
        if is_mall:
            badges.append("Tiki Official")
        if has_freeship:
            badges.append("Freeship")
        for b in (raw.get("badges_new") or []):
            if not isinstance(b, dict):
                continue
            b_text = str(b.get("text") or "").strip()
            b_code = str(b.get("code") or "").lower()
            if b.get("code") == "brand_name":
                continue
            if "freeship" in b_code or "freeship" in b_text.lower():
                has_freeship = True
                badges.append(b_text or "Freeship")
            elif b_text:
                badges.append(b_text)
        direct_disc = _parse_numeric_price(raw.get("discount"))
        if direct_disc > 0:
            badges.append(f"Giảm trực tiếp {_fmt_vnd_badge(direct_disc)}")
        if raw.get("isGiftAvailable"):
            badges.append("Có quà tặng kèm")

        pack_qty, unit_label = extract_pack_info(title)
        results.append(
            DiscoveredProduct(
                platform=Platform.TIKI,
                platform_item_id=item_id,
                title=title,
                url=full_url[:1024],
                shop_name=seller_name,
                is_official_mall=is_mall,
                selling_price_vnd=sell,
                original_price_vnd=orig,
                discount_rate_pct=max(0, disc_rate),
                rating_average=round(rating, 2),
                quantity_sold=qty_sold,
                thumbnail_url=thumb,
                category=category,
                promo_badges=_dedupe_badges(badges),
                voucher_discount_vnd=0,
                effective_price_vnd=sell,
                has_freeship=has_freeship,
                pack_quantity=pack_qty,
                unit_label=unit_label,
                unit_price_vnd=round(sell / pack_qty),
            )
        )
    return results


async def _enrich_tiki_item(
    item: DiscoveredProduct, client: httpx.AsyncClient, sem: asyncio.Semaphore
) -> DiscoveredProduct:
    async with sem:
        try:
            detail = await fetch_tiki_product(item.platform_item_id, url=item.url, client=client)
        except Exception:  # noqa: BLE001
            return item
    if detail.status != FetchStatus.OK or not detail.skus:
        return item

    chosen = select_primary_tiki_sku(detail.skus)
    obs = chosen.observation
    voucher_disc = sum(
        round(v.discount_value)
        for v in obs.public_vouchers
        if v.discount_type == "fixed_vnd" and v.discount_value > 0
    )
    eff = max(0, chosen.observation.selling_price_vnd - voucher_disc)
    extra_badges = list(item.promo_badges)
    for v in obs.public_vouchers:
        extra_badges.append(f"Voucher: {v.title or v.code}")
    for g in obs.gifts:
        extra_badges.append(f"Quà: {g}")

    sell = obs.selling_price_vnd or item.selling_price_vnd
    orig = max(obs.original_price_vnd or item.original_price_vnd, sell)
    disc_rate = round(((orig - sell) / orig) * 100) if orig > sell else item.discount_rate_pct
    return replace(
        item,
        shop_name=chosen.shop_name or item.shop_name,
        is_official_mall=item.is_official_mall or chosen.is_official_mall,
        selling_price_vnd=sell,
        original_price_vnd=orig,
        discount_rate_pct=disc_rate,
        voucher_discount_vnd=voucher_disc,
        effective_price_vnd=eff,
        promo_badges=_dedupe_badges(extra_badges),
        unit_price_vnd=round(eff / item.pack_quantity) if item.pack_quantity > 0 else eff,
    )


async def search_tiki_catalog(
    query: str,
    limit: int = 12,
    category: str = "tech_appliance",
    client: httpx.AsyncClient | None = None,
    enrich_top: int = 0,
) -> list[DiscoveredProduct]:
    """Search Tiki's public product catalog API and optionally enrich top items with detail promos."""
    cleaned = query.strip()
    if len(cleaned) < 2:
        raise ValueError("Từ khóa tìm kiếm cần ít nhất 2 ký tự.")

    capped_limit = max(1, min(limit, 24))
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=15.0, headers=TIKI_HEADERS, follow_redirects=True)
    try:
        resp = await http.get(
            "https://tiki.vn/api/v2/products",
            params={"limit": capped_limit, "q": cleaned},
        )
        resp.raise_for_status()
        items = parse_tiki_search_results(resp.json(), category=category)
        if enrich_top > 0 and items:
            sem = asyncio.Semaphore(4)
            head = await asyncio.gather(*(_enrich_tiki_item(it, http, sem) for it in items[:enrich_top]))
            return list(head) + items[enrich_top:]
        return items
    finally:
        if owns_client:
            await http.aclose()


def parse_lazada_search_results(
    payload: dict, category: str = "tech_appliance", limit: int = 12
) -> list[DiscoveredProduct]:
    """Parse Lazada /catalog/?ajax=true JSON into normalized discovery items."""
    mods = payload.get("mods") if isinstance(payload, dict) else None
    raw_items = mods.get("listItems") if isinstance(mods, dict) else None
    if not isinstance(raw_items, list):
        return []

    results: list[DiscoveredProduct] = []
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        item_id = str(raw.get("itemId") or "").strip()
        title = str(raw.get("name") or "").strip()
        sell = _parse_numeric_price(raw.get("price") or raw.get("priceShow"))
        if not item_id or not title or sell <= 0:
            continue

        orig = max(_parse_numeric_price(raw.get("originalPrice") or raw.get("originalPriceShow") or sell), sell)
        disc_match = re.search(r"(\d+)\s*%", str(raw.get("discount") or ""))
        disc_rate = int(disc_match.group(1)) if disc_match else (round(((orig - sell) / orig) * 100) if orig > sell else 0)

        raw_url = str(raw.get("itemUrl") or f"//www.lazada.vn/products/pdp-i{item_id}.html").strip()
        if raw_url.startswith("//"):
            full_url = f"https:{raw_url}"
        elif raw_url.startswith("/"):
            full_url = f"https://www.lazada.vn{raw_url}"
        else:
            full_url = raw_url
        full_url = full_url.split("?", 1)[0]

        seller_name = str(raw.get("sellerName") or "Lazada Seller").strip()
        is_mall = False
        has_freeship = False
        badges: list[str] = []
        voucher_disc = 0

        for ic in (raw.get("icons") or []):
            if not isinstance(ic, dict):
                continue
            biz = str(ic.get("bizType") or "").lower()
            ic_txt = str(ic.get("text") or "").strip()
            if biz == "lazmall":
                is_mall = True
                badges.append("LazMall")
            elif biz == "freeshipping":
                has_freeship = True
                badges.append("Freeship")
            elif biz == "campaign":
                badges.append("Đang chạy Campaign")
            elif biz == "lazpick":
                badges.append("LazPick")
            if ic_txt:
                badges.append(ic_txt)
                m_k = re.search(r"giảm\s+(\d+)\s*k\b", ic_txt.lower())
                if m_k:
                    voucher_disc = max(voucher_disc, int(m_k.group(1)) * 1000)

        if orig > sell:
            badges.append(f"Giảm {_fmt_vnd_badge(orig - sell)} trên giá gốc")

        rating = float(raw.get("ratingScore") or 0.0)
        qty_sold = _parse_sold_count(raw.get("itemSoldCntShow"))
        thumb = str(raw.get("image") or "")
        if thumb.startswith("//"):
            thumb = f"https:{thumb}"

        eff = max(0, sell - voucher_disc)
        pack_qty, unit_label = extract_pack_info(title)
        norm_id = item_id if item_id.startswith("i") else f"i{item_id}"

        results.append(
            DiscoveredProduct(
                platform=Platform.LAZADA,
                platform_item_id=norm_id,
                title=title,
                url=full_url[:1024],
                shop_name=seller_name,
                is_official_mall=is_mall,
                selling_price_vnd=sell,
                original_price_vnd=orig,
                discount_rate_pct=max(0, disc_rate),
                rating_average=round(rating, 2),
                quantity_sold=qty_sold,
                thumbnail_url=thumb,
                category=category,
                promo_badges=_dedupe_badges(badges),
                voucher_discount_vnd=voucher_disc,
                effective_price_vnd=eff,
                has_freeship=has_freeship,
                pack_quantity=pack_qty,
                unit_label=unit_label,
                unit_price_vnd=round(eff / pack_qty),
            )
        )
        if len(results) >= limit:
            break
    return results


async def search_lazada_catalog(
    query: str,
    limit: int = 12,
    category: str = "tech_appliance",
    client: httpx.AsyncClient | None = None,
) -> list[DiscoveredProduct]:
    """Fetch public Lazada search JSON via catalog ajax endpoint (no CAPTCHA bypass)."""
    cleaned = query.strip()
    if len(cleaned) < 2:
        raise ValueError("Từ khóa tìm kiếm cần ít nhất 2 ký tự.")

    capped_limit = max(1, min(limit, 24))
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=15.0, headers=RETAIL_HEADERS, follow_redirects=True)
    try:
        resp = await http.get(
            "https://www.lazada.vn/catalog/",
            params={"q": cleaned, "ajax": "true"},
        )
        resp.raise_for_status()
        ct = (resp.headers.get("content-type") or "").lower()
        text = resp.text or ""
        if "json" not in ct and not text.lstrip().startswith("{"):
            raise RuntimeError("Lazada đang yêu cầu xác minh trình duyệt — hãy dùng Chrome Extension.")
        return parse_lazada_search_results(resp.json(), category=category, limit=capped_limit)
    finally:
        if owns_client:
            await http.aclose()


def parse_fptshop_search_html(
    html: str, category: str = "tech_appliance", limit: int = 12
) -> list[DiscoveredProduct]:
    """Extract live product cards, selling/original prices, and direct promo amounts from FPT Shop search HTML."""
    soup = BeautifulSoup(html or "", "html.parser")
    meta_by_href: dict[str, dict[str, str]] = {}

    for a in soup.find_all("a", href=True):
        href = a["href"].split("?", 1)[0].split("#", 1)[0]
        if not re.match(r"^(?:https://fptshop\.com\.vn)?/[a-z0-9-]+/[a-z0-9-]+", href):
            continue
        if any(skip in href for skip in ("/tin-tuc/", "/khuyen-mai/", "/tim-kiem", "/cua-hang", "/chinh-sach")):
            continue
        meta = meta_by_href.setdefault(href, {"title": "", "thumb": ""})
        cand_title = str(a.get("aria-label") or a.get("title") or "").strip()
        if cand_title and not meta["title"]:
            meta["title"] = cand_title
        img = a.find("img")
        if img:
            if not meta["title"] and img.get("alt"):
                meta["title"] = str(img.get("alt")).strip()
            if not meta["thumb"] and img.get("src"):
                meta["thumb"] = str(img.get("src")).strip()

    results: list[DiscoveredProduct] = []
    seen_hrefs: set[str] = set()
    for a in soup.find_all("a", href=True):
        href = a["href"].split("?", 1)[0].split("#", 1)[0]
        if href in seen_hrefs or href not in meta_by_href:
            continue
        raw_text = a.get_text(" ", strip=True)
        if not re.search(r"\d{1,3}(?:\.\d{3})+\s*đ", raw_text):
            continue

        seen_hrefs.add(href)
        badges: list[str] = ["FPT Shop Chính hãng"]
        promo_match = re.search(r"Giảm\s+(\d{1,3}(?:\.\d{3})+)\s*đ", raw_text, re.IGNORECASE)
        stripped_text = raw_text
        if promo_match:
            promo_amt = _parse_vnd_digits(promo_match.group(1))
            if promo_amt > 0:
                badges.append(f"Giảm trực tiếp {_fmt_vnd_badge(promo_amt)}")
            stripped_text = raw_text[: promo_match.start()] + " " + raw_text[promo_match.end() :]

        price_tokens = [
            _parse_vnd_digits(tok)
            for tok in re.findall(r"(\d{1,3}(?:\.\d{3})+)\s*đ", stripped_text, re.IGNORECASE)
        ]
        price_tokens = [p for p in price_tokens if p > 0]
        if not price_tokens:
            continue

        if len(price_tokens) >= 2 and price_tokens[0] > price_tokens[1]:
            orig, sell = price_tokens[0], price_tokens[1]
        else:
            orig = sell = price_tokens[0]

        disc_rate = round(((orig - sell) / orig) * 100) if orig > sell else 0
        title = meta_by_href[href]["title"]
        if not title:
            h = a.find(["h3", "h2", "h4"])
            title = h.get_text(" ", strip=True) if h else _last_path_segment(href).replace("-", " ").title()

        abs_url = href if href.startswith("http") else f"https://fptshop.com.vn{href}"
        item_id = _last_path_segment(href)
        pack_qty, unit_label = extract_pack_info(title)

        results.append(
            DiscoveredProduct(
                platform=Platform.FPTSHOP,
                platform_item_id=item_id,
                title=title,
                url=abs_url[:1024],
                shop_name="FPT Shop",
                is_official_mall=True,
                selling_price_vnd=sell,
                original_price_vnd=orig,
                discount_rate_pct=max(0, disc_rate),
                rating_average=0.0,
                quantity_sold=0,
                thumbnail_url=meta_by_href[href]["thumb"],
                category=category,
                promo_badges=_dedupe_badges(badges),
                voucher_discount_vnd=0,
                effective_price_vnd=sell,
                has_freeship=False,
                pack_quantity=pack_qty,
                unit_label=unit_label,
                unit_price_vnd=round(sell / pack_qty),
            )
        )
        if len(results) >= limit:
            break
    return results


async def search_fptshop_catalog(
    query: str,
    limit: int = 12,
    category: str = "tech_appliance",
    client: httpx.AsyncClient | None = None,
) -> list[DiscoveredProduct]:
    """Search live products on FPT Shop SSR search page."""
    cleaned = query.strip()
    if len(cleaned) < 2:
        raise ValueError("Từ khóa tìm kiếm cần ít nhất 2 ký tự.")

    capped_limit = max(1, min(limit, 24))
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=15.0, headers=RETAIL_HEADERS, follow_redirects=True)
    try:
        resp = await http.get("https://fptshop.com.vn/tim-kiem", params={"s": cleaned})
        resp.raise_for_status()
        return parse_fptshop_search_html(resp.text, category=category, limit=capped_limit)
    finally:
        if owns_client:
            await http.aclose()


def select_primary_tiki_sku(
    skus: list[AdapterSkuPayload], preferred_sku_id: str | None = None
) -> AdapterSkuPayload:
    """Pick the spid-matched SKU, else first in-stock SKU, else first available SKU."""
    if preferred_sku_id:
        for sku in skus:
            if sku.platform_sku_id == preferred_sku_id:
                return sku
    for sku in skus:
        if sku.observation.stock_status == "in_stock":
            return sku
    return skus[0]


_ACCESSORY_QUERY_TERMS: tuple[str, ...] = (
    "op lung",
    "op ",
    "bao da",
    "mieng dan",
    "cuong luc",
    "nut tai",
    "day deo",
    "tui chong soc",
    "tui dung",
    "balo",
    "ban phim",
    "dock",
    "hub",
    "cap sac",
    "cap chuyen",
    "cu sac",
    "sac du phong",
    "pin thay",
    "pin dung cho",
    "case",
    "sleeve",
    "skin",
    "eartip",
    "gia do",
    "de tan nhiet",
    "chuot",
    "lot chuot",
    "bo dan",
    "thay the",
)

_ACCESSORY_TITLE_RE = re.compile(
    r"\b("
    r"op lung|bao da|mieng dan|kinh cuong luc|cuong luc|nut tai nghe|nut cao su|"
    r"eartip|day deo|tui chong soc|tui dung|pin dung cho|pin danh cho|pin thay the|"
    r"ban phim dung cho|ban phim danh cho|ban phim thay|man hinh thay|sac danh cho|"
    r"cap chuyen|bo dan|dan man hinh|dan full|hard shell|shell case|laptop sleeve|"
    r"hop dung|vo bao|de tan nhiet|gia do"
    r")\b"
)

_DEVICE_PRICE_FLOORS: tuple[tuple[re.Pattern[str], int], ...] = (
    (re.compile(r"\bmacbook\b"), 10_000_000),
    (re.compile(r"\b(?:laptop|ultrabook)\b"), 6_000_000),
    (re.compile(r"\biphone\s*1[3-8]\b|\bgalaxy\s*s2[2-6]\b"), 5_000_000),
    (re.compile(r"\bipad\b"), 4_500_000),
    (re.compile(r"\b(?:airpods|wh-?1000xm\d*|sony\s*xm\d*)\b"), 1_000_000),
    (re.compile(r"\bmarshall\s*(?:emberton|stanmore|acton|woburn|kilburn)\b"), 1_200_000),
)


def normalize_vi_ascii(text: str) -> str:
    """Fold Vietnamese diacritics and punctuation spacing for reliable matching."""
    raw = (text or "").replace("đ", "d").replace("Đ", "D")
    stripped = "".join(
        ch for ch in unicodedata.normalize("NFD", raw) if unicodedata.category(ch) != "Mn"
    )
    return re.sub(r"\s+", " ", stripped).strip().lower()


def filter_relevant_compare_items(
    query: str, items: list[DiscoveredProduct]
) -> tuple[list[DiscoveredProduct], int]:
    """Filter out cheap accessories and hardware price outliers unless the query asks for them."""
    if not items:
        return [], 0

    q_norm = normalize_vi_ascii(query)
    if any(term in q_norm for term in _ACCESSORY_QUERY_TERMS):
        return items, 0

    price_floor = 0
    for pat, floor in _DEVICE_PRICE_FLOORS:
        if pat.search(q_norm):
            price_floor = max(price_floor, floor)

    candidates: list[DiscoveredProduct] = []
    for item in items:
        title_norm = normalize_vi_ascii(item.title)
        if _ACCESSORY_TITLE_RE.search(title_norm):
            continue
        if price_floor > 0 and (item.effective_price_vnd or item.selling_price_vnd) < price_floor:
            continue
        candidates.append(item)

    if len(candidates) >= 2:
        med = median(it.effective_price_vnd or it.selling_price_vnd for it in candidates)
        if med >= 3_000_000:
            outlier_floor = round(0.25 * med)
            candidates = [
                it
                for it in candidates
                if (it.effective_price_vnd or it.selling_price_vnd) >= outlier_floor
            ]

    dropped = len(items) - len(candidates)
    return candidates, dropped
