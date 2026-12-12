"""AccessTrade Vietnam API client, Vietnamese voucher text parser, and product-voucher matcher."""

import asyncio
import contextlib
import hashlib
import re
import unicodedata
from dataclasses import dataclass

import httpx

from dealtruth.db.schema import VoucherOffer
from dealtruth.engine.models import Platform

ACCESSTRADE_OFFERS_URL = "https://api.accesstrade.vn/v1/offers_informations"

_MERCHANT_TO_PLATFORM: dict[str, str] = {
    "shopee": Platform.SHOPEE.value,
    "tikivn": Platform.TIKI.value,
    "tiki": Platform.TIKI.value,
    "lazada": Platform.LAZADA.value,
    "lazadavn": Platform.LAZADA.value,
    "fptshop": Platform.FPTSHOP.value,
    "thegioididong": Platform.TGDD.value,
    "tgdd": Platform.TGDD.value,
    "cellphones": Platform.CELLPHONES.value,
    "tiktok": Platform.TIKTOK_SHOP.value,
}

_PLATFORM_SCOPE_NAMES = {"shopee", "tiki", "lazada", "toan san", "mall", "tiktok shop", "fpt shop"}


@dataclass(frozen=True)
class ParsedVoucherTerms:
    scope: str
    shop_name: str
    shop_name_norm: str
    discount_type: str
    discount_value: float
    max_discount_vnd: int | None
    min_spend_vnd: int
    category_hint: str


def normalize_shop_name(name: str) -> str:
    """Fold Vietnamese accents and punctuation for resilient shop matching."""
    txt = (name or "").replace("đ", "d").replace("Đ", "D")
    txt = unicodedata.normalize("NFKD", txt)
    txt = "".join(ch for ch in txt if not unicodedata.combining(ch))
    txt = re.sub(r"[^a-zA-Z0-9]+", " ", txt.lower()).strip()
    return txt


def parse_money_vnd(token: str) -> int:
    """Parse Vietnamese money tokens such as '50K', '1.5tr', '899,000 VNĐ', '499.000đ'."""
    s = (token or "").strip().lower()
    if not s:
        return 0
    s = s.replace("vnđ", "").replace("vnd", "").replace("đ", "").strip()
    if s.endswith(("triệu", "trieu", "tr")):
        num = re.sub(r"[^\d.,]", "", s)
        if not num:
            return 0
        return max(0, round(float(num.replace(",", ".")) * 1_000_000))
    if s.endswith("k"):
        num = re.sub(r"[^\d.,]", "", s)
        if not num:
            return 0
        # Handles '50k' and '1.5k'; '1,000k' -> 1_000_000
        cleaned = num.replace(",", "") if re.fullmatch(r"\d{1,3}(?:,\d{3})+", num) else num.replace(",", ".")
        return max(0, round(float(cleaned) * 1_000))

    digits = re.sub(r"[^\d]", "", s)
    return int(digits) if digits else 0


def _infer_voucher_category(text: str) -> str:
    low = normalize_shop_name(text)
    if any(k in low for k in ("my pham", "fmcg", "sac dep", "tieu dung", "bach hoa", "sua", "me be")):
        return "cosmetics_fmcg"
    if any(k in low for k in ("dien tu", "cong nghe", "dien thoai", "phu kien", "gia dung", "laptop")):
        return "tech_appliance"
    return "all"


def parse_voucher_terms(title: str, desc: str = "") -> ParsedVoucherTerms:
    """Extract shop scope, discount mechanics, max cap, and minimum spend from Vietnamese voucher text."""
    title_clean = (title or "").strip()
    combined = f"{title_clean} {(desc or '').strip()}".strip()

    shop_name = ""
    scope = "platform_public"
    bracket_m = re.match(r"^\[([^\]]+)\]", title_clean)
    if bracket_m:
        cand_shop = bracket_m.group(1).strip()
        cand_norm = normalize_shop_name(cand_shop)
        if cand_norm and cand_norm not in _PLATFORM_SCOPE_NAMES:
            shop_name = cand_shop
            scope = "shop_public"

    low = combined.lower()
    min_spend_vnd = 0
    min_m = re.search(
        r"(?:đơn(?:\s+hàng)?(?:\s+tối\s+thiểu|\s+từ)?|tối\s+thiểu|cho\s+đơn|từ)\s*"
        r"([0-9][0-9.,]*(?:\s*(?:k|tr|triệu|trieu|vnđ|vnd|đ))?)",
        low,
    )
    if min_m:
        min_spend_vnd = parse_money_vnd(min_m.group(1))

    max_discount_vnd: int | None = None
    cap_m = re.search(
        r"(?:tối\s+đa|max)\s*([0-9][0-9.,]*\s*(?:k|tr|triệu|trieu|vnđ|vnd|đ)|[0-9]{4,9})\b",
        low,
    )
    if cap_m:
        parsed_cap = parse_money_vnd(cap_m.group(1))
        if parsed_cap >= 1_000:
            max_discount_vnd = parsed_cap

    discount_type = "fixed_vnd"
    discount_value = 0.0

    pct_m = re.search(r"(?:giảm|off|hoàn)?\s*(\d+(?:[.,]\d+)?)\s*%", low)
    xu_m = re.search(r"(?:giảm|hoàn)\s*([0-9][0-9.,]*\s*k?)\s*xu\b", low)
    fix_m = re.search(
        r"(?:giảm(?:\s+ngay|\s+thêm)?|off)\s*([0-9][0-9.,]*\s*(?:k|tr|triệu|trieu|vnđ|vnd|đ))",
        low,
    )

    if pct_m:
        discount_type = "percent"
        discount_value = float(pct_m.group(1).replace(",", "."))
    elif xu_m:
        discount_type = "coins"
        discount_value = float(parse_money_vnd(xu_m.group(1)))
        max_discount_vnd = None
    elif fix_m:
        discount_type = "fixed_vnd"
        discount_value = float(parse_money_vnd(fix_m.group(1)))
        max_discount_vnd = None
    else:
        plain_m = re.search(r"(?:giảm|off)\s*([0-9]{4,9})\b", low)
        if plain_m:
            discount_value = float(int(plain_m.group(1)))
        max_discount_vnd = None

    return ParsedVoucherTerms(
        scope=scope,
        shop_name=shop_name,
        shop_name_norm=normalize_shop_name(shop_name),
        discount_type=discount_type,
        discount_value=discount_value,
        max_discount_vnd=max_discount_vnd,
        min_spend_vnd=min_spend_vnd,
        category_hint=_infer_voucher_category(combined),
    )


def parse_accesstrade_offers(raw_items: list[dict], default_merchant: str = "") -> list[dict]:
    """Normalize AccessTrade /v1/offers_informations records into VoucherOffer row dicts."""
    normalized: list[dict] = []
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        offer_id = str(raw.get("id") or "").strip()
        if not offer_id:
            continue

        merchant_raw = str(raw.get("merchant") or default_merchant).strip().lower()
        platform = _MERCHANT_TO_PLATFORM.get(merchant_raw, merchant_raw or Platform.SHOPEE.value)
        title = str(raw.get("name") or "").strip()
        content = str(raw.get("content") or "").strip()
        link = str(raw.get("link") or "").strip()
        aff_link = str(raw.get("aff_link") or link).strip()
        start_time = str(raw.get("start_time") or "").strip()[:32]
        end_time = str(raw.get("end_time") or "").strip()[:32]

        cats = " ".join(
            str(c.get("category_name_show") or c.get("category_name") or "")
            for c in (raw.get("categories") or [])
            if isinstance(c, dict)
        )

        coupons = raw.get("coupons") or []
        if not isinstance(coupons, list) or not coupons:
            terms = parse_voucher_terms(title, f"{content} {cats}")
            if terms.discount_value <= 0:
                continue
            normalized.append(
                {
                    "external_id": f"at:{offer_id}:0",
                    "source": "accesstrade",
                    "platform": platform,
                    "scope": terms.scope,
                    "shop_name": terms.shop_name,
                    "shop_name_norm": terms.shop_name_norm,
                    "coupon_code": "",
                    "title": title[:512],
                    "description": content,
                    "discount_type": terms.discount_type,
                    "discount_value": terms.discount_value,
                    "max_discount_vnd": terms.max_discount_vnd,
                    "min_spend_vnd": terms.min_spend_vnd,
                    "category_hint": terms.category_hint,
                    "link": link[:1024],
                    "aff_link": aff_link[:1024],
                    "start_time": start_time,
                    "end_time": end_time,
                }
            )
            continue

        for idx, cp in enumerate(coupons):
            if not isinstance(cp, dict):
                continue
            code = str(cp.get("coupon_code") or "").strip()[:64]
            c_desc = str(cp.get("coupon_desc") or "").strip()
            terms = parse_voucher_terms(title, f"{c_desc} {content} {cats}")
            if terms.discount_value <= 0:
                continue
            ext_suffix = code or str(idx)
            normalized.append(
                {
                    "external_id": f"at:{offer_id}:{ext_suffix}",
                    "source": "accesstrade",
                    "platform": platform,
                    "scope": terms.scope,
                    "shop_name": terms.shop_name,
                    "shop_name_norm": terms.shop_name_norm,
                    "coupon_code": code,
                    "title": (title or c_desc)[:512],
                    "description": c_desc or content,
                    "discount_type": terms.discount_type,
                    "discount_value": terms.discount_value,
                    "max_discount_vnd": terms.max_discount_vnd,
                    "min_spend_vnd": terms.min_spend_vnd,
                    "category_hint": terms.category_hint,
                    "link": link[:1024],
                    "aff_link": aff_link[:1024],
                    "start_time": start_time,
                    "end_time": end_time,
                }
            )
    return normalized


def _detect_line_platform(line: str, fallback: Platform) -> str:
    low = line.lower()
    if "shopee" in low:
        return Platform.SHOPEE.value
    if "tiki" in low:
        return Platform.TIKI.value
    if "lazada" in low:
        return Platform.LAZADA.value
    if "tiktok" in low:
        return Platform.TIKTOK_SHOP.value
    if "fpt" in low:
        return Platform.FPTSHOP.value
    return fallback.value


def parse_pasted_vouchers_text(
    raw_text: str,
    default_platform: Platform = Platform.SHOPEE,
    default_scope: str = "platform_public",
    default_category: str = "all",
) -> list[dict]:
    """Parse pasted multi-line Telegram/Facebook deal-hunting messages into VoucherOffer dicts."""
    items: list[dict] = []
    for raw_line in (raw_text or "").splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip(" -•*\t")
        if len(line) < 6:
            continue

        terms = parse_voucher_terms(line)
        if terms.discount_value <= 0:
            continue

        code = ""
        m_explicit = re.search(r"(?:mã|code)\s*[:：]?\s*([A-Z0-9_-]{4,20})\b", line, re.IGNORECASE)
        if m_explicit:
            code = m_explicit.group(1).upper()
        else:
            for tok in re.findall(r"\b([A-Z0-9]{4,18})\b", line):
                if any(c.isalpha() for c in tok) and any(c.isdigit() for c in tok) and not tok.endswith("K"):
                    code = tok
                    break

        platform = _detect_line_platform(line, default_platform)
        scope = terms.scope if terms.shop_name else default_scope
        cat = default_category if default_category in ("tech_appliance", "cosmetics_fmcg") else terms.category_hint
        digest = hashlib.sha1(f"{platform}|{code}|{line.lower()}".encode()).hexdigest()[:14]

        items.append(
            {
                "external_id": f"paste:{digest}",
                "source": "manual_paste",
                "platform": platform,
                "scope": scope,
                "shop_name": terms.shop_name,
                "shop_name_norm": terms.shop_name_norm,
                "coupon_code": code[:64],
                "title": line[:512],
                "description": line,
                "discount_type": terms.discount_type,
                "discount_value": terms.discount_value,
                "max_discount_vnd": terms.max_discount_vnd,
                "min_spend_vnd": terms.min_spend_vnd,
                "category_hint": cat,
                "link": "",
                "aff_link": "",
                "start_time": "",
                "end_time": "",
            }
        )
    return items


async def fetch_accesstrade_vouchers(
    api_key: str,
    merchants: tuple[str, ...] = ("tikivn", "shopee"),
    max_pages_per_merchant: int = 5,
    client: httpx.AsyncClient | None = None,
) -> tuple[list[dict], list[str]]:
    """Fetch live active offers from AccessTrade VN respecting ~1 req/s rate limit."""
    cleaned_key = (api_key or "").strip()
    if not cleaned_key:
        raise ValueError("ACCESSTRADE_API_KEY chưa được cấu hình trong .env.")

    headers = {
        "Authorization": f"Token {cleaned_key}",
        "Content-Type": "application/json",
    }
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=20.0, headers=headers)
    collected: list[dict] = []
    errors: list[str] = []

    try:
        first_request = True
        for merchant in merchants:
            m_clean = merchant.strip().lower()
            if not m_clean:
                continue
            for page in range(1, max(1, min(max_pages_per_merchant, 20)) + 1):
                if not first_request:
                    await asyncio.sleep(1.25)
                first_request = False

                resp = None
                for attempt in range(3):
                    resp = await http.get(
                        ACCESSTRADE_OFFERS_URL,
                        params={"merchant": m_clean, "status": 1, "limit": 100, "page": page},
                        headers=headers,
                    )
                    if resp.status_code != 429 or attempt == 2:
                        break
                    retry_after = 1.5
                    with contextlib.suppress(Exception):
                        retry_after = float(resp.json().get("retry_after") or 1.5)
                    await asyncio.sleep(min(max(retry_after, 1.0), 4.0) + 0.3)

                if resp is None:
                    break
                if resp.status_code >= 400:
                    errors.append(f"{m_clean} p{page}: HTTP {resp.status_code}")
                    break

                payload = resp.json()
                raw_list = payload.get("data") if isinstance(payload, dict) else None
                if not isinstance(raw_list, list) or not raw_list:
                    break

                collected.extend(parse_accesstrade_offers(raw_list, default_merchant=m_clean))
                if len(raw_list) < 100:
                    break
    finally:
        if owns_client:
            await http.aclose()

    return collected, errors


def _shop_matches(voucher_shop_norm: str, product_shop_norm: str) -> bool:
    if not voucher_shop_norm or not product_shop_norm:
        return False
    if voucher_shop_norm == product_shop_norm:
        return True
    if len(voucher_shop_norm) >= 4 and voucher_shop_norm in product_shop_norm:
        return True
    return len(product_shop_norm) >= 4 and product_shop_norm in voucher_shop_norm


def _evaluate_voucher_savings(voucher: VoucherOffer, order_vnd: int) -> int:
    if order_vnd <= 0 or voucher.discount_value <= 0:
        return 0
    if voucher.discount_type == "percent":
        raw = round(order_vnd * (voucher.discount_value / 100.0))
        if voucher.max_discount_vnd is not None and voucher.max_discount_vnd > 0:
            raw = min(raw, voucher.max_discount_vnd)
        return max(0, min(raw, order_vnd))
    if voucher.discount_type == "fixed_vnd":
        return max(0, min(round(voucher.discount_value), order_vnd))
    return 0


def _format_voucher_badge(v: VoucherOffer, disc_vnd: int, missing_vnd: int) -> str:
    code_part = f" [{v.coupon_code}]" if v.coupon_code else ""
    if v.discount_type == "coins":
        base = f"Hoàn {round(v.discount_value):,} Xu{code_part}".replace(",", ".")
    elif missing_vnd > 0:
        miss_s = f"{missing_vnd:,.0f}đ".replace(",", ".")
        disc_s = f"{disc_vnd:,.0f}đ".replace(",", ".")
        base = f"Mua thêm {miss_s} để giảm {disc_s}{code_part}"
    else:
        disc_s = f"{disc_vnd:,.0f}đ".replace(",", ".")
        prefix = "Shop" if v.scope == "shop_public" else "Sàn"
        base = f"{prefix} giảm -{disc_s}{code_part}"
    return base


def match_vouchers_for_product(
    platform: str,
    shop_name: str,
    selling_price_vnd: int,
    category: str,
    vouchers: list[VoucherOffer],
) -> tuple[list[dict], int]:
    """Match active Vault vouchers to a live crawled product and compute best eligible savings."""
    if selling_price_vnd <= 0 or not vouchers:
        return [], 0

    shop_norm = normalize_shop_name(shop_name)
    eligible: list[tuple[int, dict]] = []
    near_miss: list[tuple[int, int, dict]] = []
    near_cap = max(150_000, round(selling_price_vnd * 0.35))

    for v in vouchers:
        if v.platform != platform:
            continue
        if v.scope == "shop_public":
            if not _shop_matches(v.shop_name_norm, shop_norm):
                continue
        elif v.category_hint not in ("all", category):
            continue

        min_req = max(0, v.min_spend_vnd)
        eval_total = max(selling_price_vnd, min_req)
        cash_disc = _evaluate_voucher_savings(v, eval_total)
        is_coin = v.discount_type == "coins"
        if cash_disc <= 0 and not is_coin:
            continue

        missing = max(0, min_req - selling_price_vnd)
        hint = {
            "code": v.coupon_code,
            "scope": v.scope,
            "shop_name": v.shop_name,
            "discount_vnd": cash_disc if not is_coin else 0,
            "min_spend_vnd": min_req,
            "missing_vnd": missing,
            "label": _format_voucher_badge(v, cash_disc, missing),
            "aff_link": v.aff_link or v.link,
            "end_time": v.end_time,
        }
        if missing == 0:
            score = cash_disc if not is_coin else round(v.discount_value * 0.1)
            eligible.append((score, hint))
        elif missing <= near_cap and not is_coin:
            near_miss.append((missing, -cash_disc, hint))

    eligible.sort(key=lambda pair: pair[0], reverse=True)
    near_miss.sort(key=lambda tup: (tup[0], tup[1]))

    matched_hints: list[dict] = [h for _, h in eligible[:2]]
    if near_miss:
        matched_hints.append(near_miss[0][2])

    best_cash_disc = max((h["discount_vnd"] for _, h in eligible), default=0)
    return matched_hints[:4], best_cash_disc


async def fetch_accesstrade_shopee_datafeed_item(
    api_key: str,
    platform_item_id: str,
    *,
    client: httpx.AsyncClient | None = None,
) -> dict | None:
    """Look up Shopee item metadata/price from official AccessTrade /v1/datafeeds if indexed."""
    clean_key = api_key.strip()
    item_str = (platform_item_id or "").split(".")[-1].strip()
    if not clean_key or not item_str.isdigit():
        return None

    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=4.0)
    try:
        resp = await http.get(
            "https://api.accesstrade.vn/v1/datafeeds",
            params={"domain": "shopee.vn", "product_id": f"322_{item_str}", "limit": 1},
            headers={
                "Authorization": f"Token {clean_key}",
                "User-Agent": "DealTruthVN/1.0",
            },
        )
        if resp.status_code != 200:
            return None
        body = resp.json()
        rows = body.get("data") if isinstance(body, dict) else None
        if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
            return None
        row = rows[0]
        if not str(row.get("product_id") or "").endswith(f"_{item_str}"):
            return None
        name = str(row.get("name") or "").strip()
        if not name:
            return None
        try:
            sell = max(0, round(float(row.get("price") or 0)))
        except (TypeError, ValueError):
            sell = 0
        try:
            disc_amt = max(0, round(float(row.get("discount_amount") or 0)))
        except (TypeError, ValueError):
            disc_amt = 0
        orig = max(sell, sell + disc_amt) if sell > 0 else 0
        return {
            "title": name,
            "selling_price_vnd": sell,
            "original_price_vnd": orig,
            "thumbnail_url": str(row.get("image") or "").strip(),
            "aff_link": str(row.get("aff_link") or "").strip(),
        }
    except Exception:  # noqa: BLE001
        return None
    finally:
        if owns_client:
            await http.aclose()
