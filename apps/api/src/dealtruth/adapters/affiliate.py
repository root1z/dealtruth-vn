"""AccessTrade Vietnam Affiliate API wrapper, deep-linker, shortlink resolver, and order stats."""

import asyncio
import contextlib
import ipaddress
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qsl, quote, unquote, urlencode, urljoin, urlparse, urlunparse

import httpx

from dealtruth.engine.models import Platform

ACCESSTRADE_CAMPAIGNS_URL = "https://api.accesstrade.vn/v1/campaigns"
ACCESSTRADE_PRODUCT_LINK_URL = "https://api.accesstrade.vn/v1/product_link/create"
ACCESSTRADE_ORDER_LIST_URL = "https://api.accesstrade.vn/v1/order-list"

_SAFE_REDIRECT_HOSTS: frozenset[str] = frozenset(
    {
        "shopee.vn",
        "shope.ee",
        "s.shopee.vn",
        "vn.shp.ee",
        "shp.ee",
        "tiki.vn",
        "ti.ki",
        "lazada.vn",
        "s.lazada.vn",
        "c.lazada.vn",
        "tiktok.com",
        "shop.tiktok.com",
        "vt.tiktok.com",
        "vm.tiktok.com",
        "cellphones.com.vn",
        "fptshop.com.vn",
        "thegioididong.com",
        "shorten.asia",
    }
)

_SHORTLINK_HOSTS: frozenset[str] = frozenset(
    {
        "shope.ee",
        "s.shopee.vn",
        "vn.shp.ee",
        "shp.ee",
        "s.lazada.vn",
        "c.lazada.vn",
        "ti.ki",
        "vt.tiktok.com",
        "vm.tiktok.com",
        "shorten.asia",
    }
)


@dataclass(frozen=True)
class AffiliateLinkResult:
    affiliate_url: str
    short_link: str
    tracking_mode: str
    campaign_id: str
    campaign_approved: bool
    warning_vi: str


def is_allowed_commerce_host(hostname: str) -> bool:
    """Validate hostname belongs strictly to allowed Vietnamese e-commerce/shortlink domains."""
    host = (hostname or "").strip().lower().rstrip(".")
    if not host or host == "localhost" or host.endswith(".local"):
        return False
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        pass
    return any(host == allowed or host.endswith(f".{allowed}") for allowed in _SAFE_REDIRECT_HOSTS)


def detect_platform_from_host(url: str) -> str | None:
    """Detect Platform value from any marketplace URL, falling back beyond strict product PDP slugs."""
    host = (urlparse(url).hostname or "").strip().lower()
    if not host:
        return None
    if host.endswith("tiki.vn") or host == "ti.ki":
        return Platform.TIKI.value
    if host.endswith("shopee.vn") or host in {"shope.ee", "s.shopee.vn", "vn.shp.ee", "shp.ee"}:
        return Platform.SHOPEE.value
    if host.endswith("lazada.vn") or host in {"s.lazada.vn", "c.lazada.vn"}:
        return Platform.LAZADA.value
    if host.endswith("tiktok.com"):
        return Platform.TIKTOK_SHOP.value
    if host.endswith("cellphones.com.vn"):
        return Platform.CELLPHONES.value
    if host.endswith("fptshop.com.vn"):
        return Platform.FPTSHOP.value
    if host.endswith("thegioididong.com"):
        return Platform.TGDD.value
    return None


async def resolve_commerce_url(
    raw_url: str, client: httpx.AsyncClient | None = None
) -> str:
    """Validate commerce URL and safely expand shortlinks with per-hop host allowlisting."""
    cleaned = (raw_url or "").strip()
    if (
        cleaned
        and "://" not in cleaned
        and re.match(r"^[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?:[/?#:]|$)", cleaned)
    ):
        cleaned = f"https://{cleaned}"
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        raise ValueError("URL không hợp lệ: chỉ hỗ trợ liên kết http/https.")
    if not is_allowed_commerce_host(parsed.hostname):
        raise ValueError(
            f"Tên miền '{parsed.hostname}' không nằm trong danh sách sàn TMĐT được hỗ trợ."
        )

    host = parsed.hostname.lower().rstrip(".")
    if host not in _SHORTLINK_HOSTS:
        return cleaned

    owns_client = client is None
    http = client or httpx.AsyncClient(
        timeout=10.0,
        follow_redirects=False,
        headers={"User-Agent": "Mozilla/5.0 DealTruthVN/1.0"},
    )
    current = cleaned
    try:
        for _ in range(5):
            cur_host = (urlparse(current).hostname or "").lower().rstrip(".")
            if cur_host not in _SHORTLINK_HOSTS:
                break
            resp = await http.head(current)
            if resp.status_code in (403, 405, 501):
                resp = await http.get(current)
            if resp.status_code not in (301, 302, 303, 307, 308):
                break
            loc = resp.headers.get("location") or resp.headers.get("Location")
            if not loc:
                break
            next_url = urljoin(current, loc.strip())
            next_parsed = urlparse(next_url)
            if next_parsed.scheme.lower() not in ("http", "https") or not is_allowed_commerce_host(
                next_parsed.hostname or ""
            ):
                raise ValueError("Liên kết rút gọn chuyển hướng tới tên miền không được phép.")
            current = next_url
    finally:
        if owns_client:
            await http.aclose()
    return current


def map_campaign_to_platform(merchant: str, name: str = "", url: str = "") -> str:
    """Map AccessTrade campaign metadata to internal Platform identifier cleanly."""
    m_low = (merchant or "").strip().lower()
    n_low = (name or "").strip().lower()
    u_low = (url or "").strip().lower()

    if "shopeepay" in m_low or "shopeepay" in n_low or "motaikhoanspp" in u_low:
        return "other"

    if any(
        bad in m_low or bad in u_low
        for bad in (
            "lazada_ph",
            "lazada_th",
            "lazada_my",
            "lazada_sg",
            "lazada_id",
            "lazada.com.ph",
            "lazada.co.th",
            "lazada.com.my",
            "lazada.sg",
            "lazada.co.id",
        )
    ):
        return "other"

    if "tiktok" in m_low or "tiktok.com" in u_low:
        return Platform.TIKTOK_SHOP.value
    if "cellphones" in m_low or "cellphones.com.vn" in u_low:
        return Platform.CELLPHONES.value
    if "fptshop" in m_low or "fptshop.com.vn" in u_low:
        return Platform.FPTSHOP.value
    if "thegioididong" in m_low or "tgdd" in m_low or "thegioididong.com" in u_low:
        return Platform.TGDD.value
    if "tiki" in m_low or "tiki.vn" in u_low:
        return Platform.TIKI.value
    if "lazada" in m_low or "lazada.vn" in u_low:
        return Platform.LAZADA.value
    if "shopee" in m_low or "shopee.vn" in u_low:
        return Platform.SHOPEE.value
    return "other"


async def fetch_approved_campaigns(
    api_key: str,
    *,
    client: httpx.AsyncClient | None = None,
) -> list[dict]:
    """Fetch publisher's approved campaigns (approval=successful) from AccessTrade."""
    clean_key = api_key.strip()
    if not clean_key:
        raise ValueError("ACCESSTRADE_API_KEY chưa được cấu hình.")

    headers = {"Authorization": f"Token {clean_key}", "User-Agent": "DealTruthVN/1.0"}
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=15.0)
    results: list[dict] = []

    try:
        total_pages = 1
        for page in range(1, 6):
            if page > total_pages:
                break
            if page > 1:
                await asyncio.sleep(1.2)
            resp = await http.get(
                ACCESSTRADE_CAMPAIGNS_URL,
                params={"approval": "successful", "page": page},
                headers=headers,
            )
            if resp.status_code >= 400:
                raise RuntimeError(f"AccessTrade campaigns HTTP {resp.status_code}")
            payload = resp.json()
            if not isinstance(payload, dict):
                break
            with contextlib.suppress(TypeError, ValueError):
                total_pages = max(1, min(int(float(payload.get("total_page") or 1)), 5))
            raw_list = payload.get("data") or []
            if not isinstance(raw_list, list) or not raw_list:
                break
            for item in raw_list:
                if not isinstance(item, dict):
                    continue
                cid = str(item.get("id") or "").strip()
                merchant = str(item.get("merchant") or "").strip()
                name = str(item.get("name") or "").strip()
                domain = str(item.get("url") or "").strip()
                approval = str(item.get("approval") or "successful").strip() or "successful"
                if not cid:
                    continue
                results.append(
                    {
                        "campaign_id": cid,
                        "merchant": merchant,
                        "platform": map_campaign_to_platform(merchant, name, domain),
                        "name": name,
                        "domain": domain,
                        "approval": approval,
                    }
                )
    finally:
        if owns_client:
            await http.aclose()

    return results


def build_deeplink_url(
    target_url: str,
    pub_id: str,
    *,
    campaign_id: str = "",
    utm_source: str = "dealtruth",
    utm_medium: str = "web",
    utm_campaign: str = "",
    utm_content: str = "",
) -> str:
    """Build deterministic go.isclix.com AccessTrade deeplink URL without extra HTTP roundtrips."""
    clean_target = (target_url or "").strip()
    clean_pub = (pub_id or "").strip()
    if not clean_target or not clean_pub:
        return clean_target

    base = f"https://go.isclix.com/deep_link/{clean_pub}"
    if campaign_id.strip():
        base = f"{base}/{campaign_id.strip()}"

    params: list[tuple[str, str]] = [("url", clean_target)]
    if utm_source.strip():
        params.append(("utm_source", utm_source.strip()))
    if utm_medium.strip():
        params.append(("utm_medium", utm_medium.strip()))
    if utm_campaign.strip():
        params.append(("utm_campaign", utm_campaign.strip()))
    if utm_content.strip():
        params.append(("utm_content", utm_content.strip()))

    query_str = "&".join(f"{k}={quote(v, safe='')}" for k, v in params)
    return f"{base}?{query_str}"


async def create_accesstrade_product_link(
    api_key: str,
    campaign_id: str,
    target_url: str,
    *,
    utm_source: str = "dealtruth",
    utm_medium: str = "web",
    utm_campaign: str = "",
    utm_content: str = "",
    client: httpx.AsyncClient | None = None,
) -> tuple[str, str]:
    """Call POST /v1/product_link/create for an approved campaign; returns (aff_link, short_link)."""
    clean_key = api_key.strip()
    clean_cid = campaign_id.strip()
    if not clean_key or not clean_cid or not target_url.strip():
        return "", ""

    body: dict = {
        "campaign_id": clean_cid,
        "urls": [target_url.strip()],
        "utm_source": utm_source.strip() or "dealtruth",
        "utm_medium": utm_medium.strip() or "web",
    }
    if utm_campaign.strip():
        body["utm_campaign"] = utm_campaign.strip()
    if utm_content.strip():
        body["utm_content"] = utm_content.strip()

    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=15.0)
    try:
        resp = await http.post(
            ACCESSTRADE_PRODUCT_LINK_URL,
            json=body,
            headers={
                "Authorization": f"Token {clean_key}",
                "Content-Type": "application/json",
                "User-Agent": "DealTruthVN/1.0",
            },
        )
        if resp.status_code >= 400:
            return "", ""
        payload = resp.json()
        if not isinstance(payload, dict) or not payload.get("success"):
            return "", ""
        success_links = (payload.get("data") or {}).get("success_link") or []
        if isinstance(success_links, list) and success_links and isinstance(success_links[0], dict):
            aff = str(success_links[0].get("aff_link") or "").strip()
            short = str(success_links[0].get("short_link") or "").strip()
            return aff, short
    except Exception:  # noqa: BLE001
        return "", ""
    finally:
        if owns_client:
            await http.aclose()
    return "", ""


async def build_affiliate_link(
    target_url: str,
    *,
    platform: str,
    pub_id: str,
    api_key: str = "",
    approved_campaign_id: str = "",
    shopee_aff_app_id: str = "",
    shopee_aff_secret: str = "",
    utm_source: str = "dealtruth",
    utm_medium: str = "web",
    utm_campaign: str = "",
    utm_content: str = "",
    call_shortlink_api: bool = False,
    client: httpx.AsyncClient | None = None,
) -> AffiliateLinkResult:
    """Resolve the best available monetized link (Shopee Open GraphQL XTRA or AccessTrade)."""
    cid = approved_campaign_id.strip()
    clean_pub = pub_id.strip()

    if (
        platform == Platform.SHOPEE.value
        and shopee_aff_app_id.strip()
        and shopee_aff_secret.strip()
        and call_shortlink_api
    ):
        from dealtruth.adapters.shopee_graphql import generate_shopee_short_link

        s_short = await generate_shopee_short_link(
            shopee_aff_app_id,
            shopee_aff_secret,
            target_url,
            sub_ids=[utm_content, utm_medium, utm_campaign],
            client=client,
        )
        if s_short:
            return AffiliateLinkResult(
                affiliate_url=s_short,
                short_link=s_short,
                tracking_mode="shopee_direct_xtra_graphql",
                campaign_id="shopee_direct_xtra",
                campaign_approved=True,
                warning_vi="",
            )

    if cid and api_key.strip() and call_shortlink_api:
        aff_link, short_link = await create_accesstrade_product_link(
            api_key,
            cid,
            target_url,
            utm_source=utm_source,
            utm_medium=utm_medium,
            utm_campaign=utm_campaign,
            utm_content=utm_content,
            client=client,
        )
        if aff_link:
            return AffiliateLinkResult(
                affiliate_url=aff_link,
                short_link=short_link,
                tracking_mode="accesstrade_approved_shortlink",
                campaign_id=cid,
                campaign_approved=True,
                warning_vi="",
            )

    if cid and clean_pub:
        aff = build_deeplink_url(
            target_url,
            clean_pub,
            campaign_id=cid,
            utm_source=utm_source,
            utm_medium=utm_medium,
            utm_campaign=utm_campaign,
            utm_content=utm_content,
        )
        return AffiliateLinkResult(
            affiliate_url=aff,
            short_link="",
            tracking_mode="accesstrade_approved_deeplink",
            campaign_id=cid,
            campaign_approved=True,
            warning_vi="",
        )

    if clean_pub:
        aff = build_deeplink_url(
            target_url,
            clean_pub,
            utm_source=utm_source,
            utm_medium=utm_medium,
            utm_campaign=utm_campaign,
            utm_content=utm_content,
        )
        return AffiliateLinkResult(
            affiliate_url=aff,
            short_link="",
            tracking_mode="accesstrade_deeplink_fallback",
            campaign_id="",
            campaign_approved=False,
            warning_vi=(
                f"Chiến dịch '{platform}' chưa được duyệt trên AccessTrade — hãy vào pub2.accesstrade.vn/campaign đăng ký để được tính hoa hồng."
            ),
        )

    return AffiliateLinkResult(
        affiliate_url=target_url,
        short_link="",
        tracking_mode="direct_unmonetized",
        campaign_id="",
        campaign_approved=False,
        warning_vi="Chưa có ACCESSTRADE_PUB_ID hoặc chiến dịch nào được duyệt; link đang trỏ trực tiếp.",
    )


async def fetch_accesstrade_orders(
    api_key: str,
    *,
    days: int = 14,
    client: httpx.AsyncClient | None = None,
) -> dict:
    """Query AccessTrade /v1/order-list within the strict <31 day API limit."""
    clean_key = api_key.strip()
    if not clean_key:
        raise ValueError("ACCESSTRADE_API_KEY chưa được cấu hình.")

    clamped_days = max(1, min(int(days), 29))
    until_dt = datetime.now(UTC)
    since_dt = until_dt - timedelta(days=clamped_days)

    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=20.0)
    try:
        resp = await http.get(
            ACCESSTRADE_ORDER_LIST_URL,
            params={
                "since": since_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "until": until_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "limit": 100,
            },
            headers={"Authorization": f"Token {clean_key}", "User-Agent": "DealTruthVN/1.0"},
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"AccessTrade order-list HTTP {resp.status_code}")
        payload = resp.json()
    finally:
        if owns_client:
            await http.aclose()

    raw_orders = payload.get("data") if isinstance(payload, dict) else []
    if not isinstance(raw_orders, list):
        raw_orders = []

    approved_orders = 0
    pending_orders = 0
    rejected_orders = 0
    total_gmv = 0
    approved_comm = 0
    pending_comm = 0
    by_source: dict[str, int] = defaultdict(int)
    by_experiment_orders: dict[str, dict[str, int]] = {}
    recent_orders: list[dict] = []

    for row in raw_orders:
        if not isinstance(row, dict):
            continue
        raw_status = row.get("status")
        status_str = str(raw_status).strip().lower()
        if status_str in ("1", "approved", "success"):
            norm_status = "approved"
        elif status_str in ("2", "rejected", "cancelled", "cancel"):
            norm_status = "rejected"
        else:
            norm_status = "pending"

        gmv = round(float(row.get("billing") or row.get("amount") or 0))
        pub_comm = round(float(row.get("pub_commission") or row.get("commission") or 0))
        total_gmv += gmv
        if norm_status == "approved":
            approved_orders += 1
            approved_comm += pub_comm
        elif norm_status == "rejected":
            rejected_orders += 1
        else:
            pending_orders += 1
            pending_comm += pub_comm

        utm_src = str(row.get("utm_source") or row.get("merchant") or "direct").strip() or "direct"
        utm_camp = str(row.get("utm_campaign") or "").strip()
        utm_cont = str(row.get("utm_content") or "").strip()
        by_source[utm_src] += 1

        if utm_cont.startswith("exp_") or utm_cont == "organic":
            exp_key = utm_cont
        elif utm_camp.startswith("exp_"):
            exp_key = utm_camp
        else:
            exp_key = "untagged"

        bucket = by_experiment_orders.setdefault(
            exp_key,
            {
                "total_orders": 0,
                "approved_orders": 0,
                "pending_orders": 0,
                "rejected_orders": 0,
                "approved_commission_vnd": 0,
                "pending_commission_vnd": 0,
                "gmv_vnd": 0,
            },
        )
        bucket["total_orders"] += 1
        bucket["gmv_vnd"] += gmv
        if norm_status == "approved":
            bucket["approved_orders"] += 1
            bucket["approved_commission_vnd"] += pub_comm
        elif norm_status == "rejected":
            bucket["rejected_orders"] += 1
        else:
            bucket["pending_orders"] += 1
            bucket["pending_commission_vnd"] += pub_comm

        if len(recent_orders) < 25:
            recent_orders.append(
                {
                    "order_id": str(row.get("order_id") or row.get("id") or ""),
                    "merchant": str(row.get("merchant") or ""),
                    "status": norm_status,
                    "billing_vnd": gmv,
                    "pub_commission_vnd": pub_comm,
                    "utm_source": utm_src,
                    "utm_campaign": utm_camp,
                    "utm_content": utm_cont,
                    "sales_time": str(row.get("sales_time") or row.get("click_time") or ""),
                }
            )

    return {
        "days": clamped_days,
        "total_orders": len(raw_orders),
        "approved_orders": approved_orders,
        "pending_orders": pending_orders,
        "rejected_orders": rejected_orders,
        "total_gmv_vnd": total_gmv,
        "approved_commission_vnd": approved_comm,
        "pending_commission_vnd": pending_comm,
        "by_source": dict(by_source),
        "by_experiment_orders": by_experiment_orders,
        "recent_orders": recent_orders,
    }


_TRACKING_QUERY_PARAMS: frozenset[str] = frozenset(
    {
        "d_id",
        "uls_trackid",
        "sp_atk",
        "xptdk",
        "mmp_pid",
        "gclid",
        "fbclid",
        "aff_sid",
        "share_channel_code",
    }
)
_GENERIC_SLUG_WORDS: frozenset[str] = frozenset({"product", "products", "item"})


def strip_tracking_query_params(url: str) -> str:
    """Remove marketing/share tracking query parameters while keeping functional params (e.g. spid)."""
    raw = (url or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw)
    if not parsed.query:
        return raw.split("#", 1)[0]
    kept = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_QUERY_PARAMS
    ]
    return urlunparse(parsed._replace(query=urlencode(kept, doseq=True), fragment=""))


def extract_product_slug_query(url: str) -> str:
    """Extract readable alphabetic product keywords from URL slug, returning '' for ID-only paths."""
    parsed = urlparse((url or "").strip())
    path = unquote(parsed.path or "").strip("/")
    if not path:
        return ""

    segment = path.split("/")[-1]
    segment = re.sub(r"\.html?$", "", segment, flags=re.IGNORECASE)
    segment = re.sub(r"(?:^|-)i\.\d+\.\d+$", "", segment, flags=re.IGNORECASE)
    segment = re.sub(r"(?:^|-)i\d+(?:-s\d+)?$", "", segment, flags=re.IGNORECASE)
    segment = re.sub(r"(?:^|-)p\d+$", "", segment, flags=re.IGNORECASE)
    cleaned = re.sub(r"[-_]+", " ", segment).strip()
    if (
        len(cleaned) < 4
        or not any(ch.isalpha() for ch in cleaned)
        or cleaned.lower() in _GENERIC_SLUG_WORDS
    ):
        return ""
    return cleaned


def extract_title_from_url_slug(url: str) -> str:
    """Extract clean readable product title from marketplace URL slug when server fetch is blocked."""
    cleaned = extract_product_slug_query(url)
    if not cleaned:
        parsed = urlparse(url)
        return parsed.hostname or "Sản phẩm sàn TMĐT"
    return cleaned[:1].upper() + cleaned[1:]


def select_best_campaigns_by_platform(campaigns: list) -> dict[str, object]:
    """Pick the primary approved campaign row per platform (prefer main mall/marketplace campaign)."""
    _PREFERRED_MERCHANTS = {
        "shopee",
        "shopee_cps",
        "tikivn",
        "tiki",
        "tiki_creator",
        "lazada",
        "lazada_cps",
        "tiktok_cps",
        "cellphones_cps",
        "fptshop",
        "tgdd",
    }
    best: dict[str, object] = {}
    for camp in campaigns:
        plat = getattr(camp, "platform", "other")
        if plat == "other":
            continue
        merchant = (getattr(camp, "merchant", "") or "").strip().lower()
        existing = best.get(plat)
        if existing is None or (
            merchant in _PREFERRED_MERCHANTS
            and (getattr(existing, "merchant", "") or "").lower() not in _PREFERRED_MERCHANTS
        ):
            best[plat] = camp
    return best


def build_platform_readiness(campaigns: list, *, shopee_direct_configured: bool = False) -> list[dict]:
    """Build actionable registration/approval status cards for the key VN commerce platforms."""
    specs = [
        ("shopee", "Shopee", "https://affiliate.shopee.vn"),
        ("tiki", "Tiki", "https://pub2.accesstrade.vn/campaign?q=tiki"),
        ("lazada", "Lazada", "https://pub2.accesstrade.vn/campaign?q=lazada"),
        ("tiktok_shop", "TikTok Shop", "https://pub2.accesstrade.vn/campaign?q=tiktok"),
        ("cellphones", "CellphoneS", "https://pub2.accesstrade.vn/campaign?q=cellphones"),
        ("fptshop", "FPT Shop", "https://pub2.accesstrade.vn/campaign?q=fptshop"),
    ]
    best = select_best_campaigns_by_platform(campaigns)
    out: list[dict] = []
    for plat_key, label, reg_url in specs:
        if plat_key == "shopee" and shopee_direct_configured:
            out.append(
                {
                    "platform": plat_key,
                    "label": label,
                    "approved": True,
                    "campaign_id": "shopee_direct_xtra",
                    "campaign_name": "Shopee Affiliate Direct (Open GraphQL XTRA)",
                    "status_vi": "Đã kết nối trực tiếp Shopee Affiliate Open GraphQL API — mở khóa Hoa hồng XTRA không trần.",
                    "register_url": reg_url,
                }
            )
            continue
        camp = best.get(plat_key)
        if camp is not None:
            out.append(
                {
                    "platform": plat_key,
                    "label": label,
                    "approved": True,
                    "campaign_id": str(getattr(camp, "campaign_id", "") or ""),
                    "campaign_name": str(getattr(camp, "name", "") or label),
                    "status_vi": "Đã duyệt — đủ điều kiện ghi nhận hoa hồng & rút gọn link.",
                    "register_url": reg_url,
                }
            )
        else:
            status_msg = (
                "Chưa duyệt — đăng ký affiliate.shopee.vn (để mở XTRA không trần) hoặc pub2.accesstrade.vn."
                if plat_key == "shopee"
                else "Chưa duyệt trên AccessTrade — vào pub2 đăng ký chiến dịch để tính hoa hồng."
            )
            out.append(
                {
                    "platform": plat_key,
                    "label": label,
                    "approved": False,
                    "campaign_id": "",
                    "campaign_name": "",
                    "status_vi": status_msg,
                    "register_url": reg_url,
                }
            )
    return out


def select_vouchers_without_price(
    platform: str,
    shop_name: str,
    category: str,
    vouchers: list,
    limit: int = 5,
) -> list[dict]:
    """Pick representative active vouchers for a platform when item price cannot be fetched (e.g. Shopee)."""
    from dealtruth.adapters.accesstrade import _shop_matches, normalize_shop_name

    shop_norm = normalize_shop_name(shop_name)
    official_markers = ("official", "mall", "chính hãng", "trading", "flagship")
    scored: list[tuple[int, int, int, int, int, dict]] = []

    for v in vouchers:
        if v.platform != platform or v.discount_value <= 0:
            continue
        is_shop_hit = bool(shop_norm and v.scope == "shop_public" and _shop_matches(v.shop_name_norm, shop_norm))
        if v.scope == "shop_public" and not is_shop_hit and shop_norm:
            continue
        v_cat = (getattr(v, "category_hint", "") or "all").strip() or "all"
        if not is_shop_hit and category not in ("", "all") and v_cat not in ("all", category):
            continue

        min_s = f"{v.min_spend_vnd:,.0f}đ".replace(",", ".")
        code_part = f" [{v.coupon_code}]" if v.coupon_code else ""
        if v.discount_type == "percent":
            cap = f" tối đa {v.max_discount_vnd:,.0f}đ".replace(",", ".") if v.max_discount_vnd else ""
            label = f"Giảm {v.discount_value:g}%{cap} (đơn từ {min_s}){code_part}"
            est_val = round(v.max_discount_vnd or v.discount_value * 1_500)
        elif v.discount_type == "coins":
            xu_s = f"{round(v.discount_value):,}".replace(",", ".")
            label = f"Hoàn {xu_s} Xu (đơn từ {min_s}){code_part}"
            est_val = round(v.discount_value * 0.2)
        else:
            disc_s = f"{round(v.discount_value):,}".replace(",", ".")
            label = f"Giảm {disc_s}đ (đơn từ {min_s}){code_part}"
            est_val = round(v.discount_value)

        clean_shop = (getattr(v, "shop_name", "") or "").strip()
        if v.scope == "shop_public" and clean_shop and not label.startswith("["):
            label = f"[{clean_shop}] {label}"

        scope_rank = 3 if is_shop_hit else (2 if v.scope == "platform_public" else 1)
        hay_lower = f"{clean_shop} {getattr(v, 'title', '') or ''}".lower()
        shop_quality = (
            2
            if v.scope == "platform_public"
            else (1 if any(m in hay_lower for m in official_markers) else 0)
        )
        high_value_flag = 1 if est_val >= 15_000 else 0
        cat_match = 1 if (category not in ("", "all") and v_cat == category) else 0
        hint = {
            "code": v.coupon_code,
            "scope": v.scope,
            "shop_name": v.shop_name,
            "discount_vnd": round(v.discount_value) if v.discount_type == "fixed_vnd" else (v.max_discount_vnd or 0),
            "min_spend_vnd": max(0, v.min_spend_vnd),
            "missing_vnd": 0,
            "label": label,
            "aff_link": v.aff_link or v.link,
            "end_time": v.end_time,
        }
        scored.append((scope_rank, shop_quality, high_value_flag, cat_match, est_val, hint))

    scored.sort(key=lambda item: item[:5], reverse=True)
    return [item[5] for item in scored[:limit]]


async def convert_product_link_core(
    session,
    settings,
    *,
    url: str,
    title: str = "",
    shop_name: str = "",
    price_vnd: int | None = None,
    thumbnail_url: str = "",
    source_channel: str = "link_converter",
    utm_campaign: str = "",
    experiment_group: str = "organic",
    create_short_link: bool = True,
    allowed_voucher_platforms: set[str] | None = None,
    tiki_fetcher=None,
    retail_fetcher=None,
) -> dict:
    """Resolve URL, fetch public price if available, match vouchers, wrap affiliate link, and log click row."""
    from dealtruth.adapters.accesstrade import match_vouchers_for_product
    from dealtruth.adapters.base import FetchStatus
    from dealtruth.adapters.discovery import infer_category_from_query, parse_product_url
    from dealtruth.adapters.retail_vn import fetch_retail_product
    from dealtruth.adapters.tiki import fetch_tiki_product
    from dealtruth.db.repository import (
        create_affiliate_click,
        discover_accesstrade_pub_id,
        load_active_vouchers_for_platforms,
        load_approved_campaigns,
    )

    resolved_url = await resolve_commerce_url(url)

    parsed_url = None
    try:
        parsed_url = parse_product_url(resolved_url)
        plat = parsed_url.platform.value
    except ValueError:
        detected = detect_platform_from_host(resolved_url)
        if not detected:
            raise ValueError("Liên kết không thuộc các sàn Shopee, Tiki, Lazada, TikTok, FPT, TGDĐ, CellphoneS.") from None
        plat = detected

    resolved_title = title.strip()
    resolved_shop = shop_name.strip()
    resolved_thumb = thumbnail_url.strip()
    selling_price = price_vnd if (price_vnd is not None and price_vnd > 0) else None
    original_price: int | None = None

    if parsed_url is not None and (selling_price is None or not resolved_thumb):
        with contextlib.suppress(Exception):
            t_fetch = tiki_fetcher or fetch_tiki_product
            r_fetch = retail_fetcher or fetch_retail_product
            fetch_res = None
            if parsed_url.platform == Platform.TIKI:
                fetch_res = await t_fetch(
                    parsed_url.platform_item_id,
                    url=resolved_url,
                )
            elif parsed_url.platform in (Platform.FPTSHOP, Platform.CELLPHONES, Platform.TGDD):
                fetch_res = await r_fetch(
                    parsed_url.platform,
                    parsed_url.platform_item_id,
                    url=resolved_url,
                )
            if fetch_res is not None and fetch_res.status == FetchStatus.OK and fetch_res.skus:
                sku = fetch_res.skus[0]
                if parsed_url.platform_sku_id:
                    for candidate in fetch_res.skus:
                        if candidate.platform_sku_id == parsed_url.platform_sku_id:
                            sku = candidate
                            break
                if not resolved_title:
                    resolved_title = sku.title
                if not resolved_shop:
                    resolved_shop = sku.shop_name
                if not resolved_thumb:
                    resolved_thumb = sku.thumbnail_url
                if selling_price is None:
                    selling_price = sku.observation.selling_price_vnd
                    original_price = sku.observation.original_price_vnd

    if not resolved_title:
        resolved_title = extract_title_from_url_slug(resolved_url)
    shop_lookup = resolved_shop
    if not resolved_shop:
        resolved_shop = plat.upper()

    category = infer_category_from_query(resolved_title)
    vouchers = await load_active_vouchers_for_platforms(
        session, [plat], allowed_platforms=allowed_voucher_platforms
    )

    best_disc = 0
    matched_hints: list[dict] = []
    if selling_price and selling_price > 0:
        matched_hints, best_disc = match_vouchers_for_product(
            plat, shop_lookup, selling_price, category, vouchers
        )
    else:
        matched_hints = select_vouchers_without_price(plat, shop_lookup, category, vouchers, limit=5)

    eff_price = max(0, selling_price - best_disc) if selling_price else None

    campaigns = await load_approved_campaigns(session)
    best_by_plat = select_best_campaigns_by_platform(campaigns)
    matched_camp = best_by_plat.get(plat)
    camp_id = str(getattr(matched_camp, "campaign_id", "") or "")

    exp_grp = (experiment_group or "organic").strip()[:64] or "organic"
    pub_id = await discover_accesstrade_pub_id(session, settings.accesstrade_pub_id)
    link_res = await build_affiliate_link(
        resolved_url,
        platform=plat,
        pub_id=pub_id,
        api_key=settings.accesstrade_api_key,
        approved_campaign_id=camp_id,
        shopee_aff_app_id=getattr(settings, "shopee_aff_app_id", ""),
        shopee_aff_secret=getattr(settings, "shopee_aff_secret", ""),
        utm_source="dealtruth",
        utm_medium=source_channel or "link_converter",
        utm_campaign=utm_campaign or exp_grp,
        utm_content=exp_grp,
        call_shortlink_api=create_short_link,
    )

    top_code = next((str(h.get("code") or "") for h in matched_hints if h.get("code")), "")
    click_row = await create_affiliate_click(
        session,
        platform=plat,
        source_channel=source_channel or "link_converter",
        title=resolved_title,
        target_url=resolved_url,
        affiliate_url=link_res.affiliate_url,
        short_link=link_res.short_link,
        tracking_mode=link_res.tracking_mode,
        voucher_code=top_code,
        utm_campaign=utm_campaign or exp_grp,
        experiment_group=exp_grp,
    )

    return {
        "platform": plat,
        "resolved_url": resolved_url,
        "thumbnail_url": resolved_thumb,
        "title": resolved_title,
        "shop_name": resolved_shop,
        "selling_price_vnd": selling_price,
        "original_price_vnd": original_price,
        "voucher_discount_vnd": best_disc,
        "effective_price_vnd": eff_price,
        "affiliate_url": link_res.affiliate_url,
        "short_link": link_res.short_link,
        "click_code": click_row.click_code,
        "tracked_go_path": f"/go/{click_row.click_code}",
        "tracking_mode": link_res.tracking_mode,
        "experiment_group": click_row.experiment_group,
        "campaign_approved": link_res.campaign_approved,
        "warning_vi": link_res.warning_vi,
        "matched_vouchers": matched_hints,
    }


def resolve_tracked_buy_link(
    public_base_url: str,
    *,
    tracked_go_path: str,
    short_link: str,
    affiliate_url: str,
) -> str:
    """Route outbound buy links through /go/{click_code} whenever PUBLIC_BASE_URL is configured."""
    base = (public_base_url or "").strip().rstrip("/")
    go_path = (tracked_go_path or "").strip()
    if base.lower().startswith(("http://", "https://")) and go_path:
        if not go_path.startswith("/"):
            go_path = f"/{go_path}"
        return f"{base}{go_path}"
    return (short_link or "").strip() or (affiliate_url or "").strip()


def decorate_affiliate_url(
    target_url: str,
    platform: str,
    pub_id: str,
    best_camps: dict[str, object],
    medium: str,
    utm_campaign: str = "",
    utm_content: str = "",
) -> str:
    """Build deterministic AccessTrade deep link URL for an outbound product or search target."""
    if not pub_id or not target_url:
        return ""
    camp = best_camps.get(platform)
    cid = str(getattr(camp, "campaign_id", "") or "")
    return build_deeplink_url(
        target_url,
        pub_id,
        campaign_id=cid,
        utm_source="dealtruth",
        utm_medium=medium,
        utm_campaign=utm_campaign or platform,
        utm_content=utm_content,
    )


def format_tracked_outbound_url(
    public_base_url: str,
    click_row,
    *,
    absolute_required: bool = False,
) -> str:
    """Format /go/{click_code} link (relative for Web/SSR, absolute for Telegram/broadcast)."""
    go_path = f"/go/{click_row.click_code}"
    if absolute_required:
        return resolve_tracked_buy_link(
            public_base_url,
            tracked_go_path=go_path,
            short_link=click_row.short_link,
            affiliate_url=click_row.affiliate_url,
        )
    base = (public_base_url or "").strip().rstrip("/")
    if base.lower().startswith(("http://", "https://")):
        return f"{base}{go_path}"
    return go_path


def _normalize_click_identity(
    platform: str,
    source_channel: str,
    experiment_group: str,
    target_url: str,
) -> tuple[str, str, str, str]:
    return (
        (platform or "").strip()[:32].strip() or "other",
        (source_channel or "web").strip()[:32].strip() or "web",
        (experiment_group or "organic").strip()[:64].strip() or "organic",
        (target_url or "").strip(),
    )


def build_tracked_click_spec(
    *,
    key: str,
    target_url: str,
    platform: str,
    pub_id: str,
    best_camps: dict[str, object],
    source_channel: str,
    medium: str = "",
    experiment_group: str = "organic",
    title: str = "",
    utm_campaign: str = "",
    utm_content: str = "",
    voucher_code: str = "",
) -> dict | None:
    """Build normalized click-tracking spec with underlying monetized URL and tracking_mode."""
    plat_clean, ch_clean, exp_clean, target_clean = _normalize_click_identity(
        platform, source_channel, experiment_group, target_url
    )
    if not target_clean:
        return None
    clean_pub = (pub_id or "").strip()
    camp = best_camps.get(plat_clean)
    has_camp = bool(camp is not None and str(getattr(camp, "campaign_id", "") or "").strip())
    raw_aff = decorate_affiliate_url(
        target_clean,
        plat_clean,
        clean_pub,
        best_camps,
        medium or ch_clean,
        utm_campaign=utm_campaign,
        utm_content=utm_content,
    )
    if clean_pub and has_camp:
        tracking_mode = "accesstrade_approved_deeplink"
    elif clean_pub:
        tracking_mode = "accesstrade_deeplink"
    else:
        tracking_mode = "direct_unmonetized"
    return {
        "key": key,
        "platform": plat_clean,
        "source_channel": ch_clean,
        "experiment_group": exp_clean,
        "title": (title or "").strip()[:512],
        "target_url": target_clean,
        "affiliate_url": (raw_aff or target_clean)[:1536],
        "short_link": "",
        "tracking_mode": tracking_mode,
        "voucher_code": (voucher_code or "").strip()[:64],
        "utm_campaign": (utm_campaign or plat_clean).strip()[:128],
    }


async def batch_tracked_affiliate_urls(
    session,
    items_specs: list[dict],
    *,
    public_base_url: str,
    absolute_required: bool = False,
) -> dict[str, str]:
    """Batch-persist deterministic AffiliateClick specs, commit once if dirty, and return tracked URLs."""
    from dealtruth.db.repository import (
        batch_get_or_create_affiliate_clicks,
        compute_deterministic_click_code,
    )

    valid_specs = [s for s in items_specs if s and str(s.get("target_url") or "").strip()]
    if not valid_specs:
        return {}
    code_by_key: dict[str, str] = {}
    for spec in valid_specs:
        plat_clean, ch_clean, exp_clean, target_clean = _normalize_click_identity(
            str(spec.get("platform") or ""),
            str(spec.get("source_channel") or "web"),
            str(spec.get("experiment_group") or "organic"),
            str(spec.get("target_url") or ""),
        )
        code_by_key[str(spec["key"])] = compute_deterministic_click_code(
            plat_clean, ch_clean, exp_clean, target_clean
        )
    rows_by_code = await batch_get_or_create_affiliate_clicks(session, valid_specs)
    if session.info.pop("_aff_clicks_dirty", False):
        await session.commit()
    return {
        key: format_tracked_outbound_url(
            public_base_url,
            rows_by_code[code],
            absolute_required=absolute_required,
        )
        for key, code in code_by_key.items()
        if code in rows_by_code
    }

