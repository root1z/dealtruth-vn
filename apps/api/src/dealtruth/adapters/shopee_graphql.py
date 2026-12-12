"""Official Shopee Affiliate Open Platform Vietnam GraphQL client (Shopee XTRA & ShortLink)."""

import hashlib
import json
import logging
import time

import httpx

logger = logging.getLogger("dealtruth.shopee_graphql")

SHOPEE_AFFILIATE_GRAPHQL_VN_URL = "https://open-api.affiliate.shopee.vn/graphql"


def build_shopee_graphql_auth_header(
    app_id: str,
    secret: str,
    payload_json: str,
    timestamp: int | None = None,
) -> str:
    """Build Shopee Affiliate Open API SHA256 Authorization header without leaking secret."""
    clean_app = app_id.strip()
    clean_sec = secret.strip()
    ts = int(time.time()) if timestamp is None else int(timestamp)
    factor = f"{clean_app}{ts}{payload_json}{clean_sec}"
    sig = hashlib.sha256(factor.encode("utf-8")).hexdigest()
    return f"SHA256 Credential={clean_app}, Timestamp={ts}, Signature={sig}"


def _clean_sub_id(val: str) -> str:
    """Shopee subIds accept alphanumeric/underscore/hyphen tokens up to 50 chars."""
    cleaned = "".join(ch for ch in (val or "").strip() if ch.isalnum() or ch in ("_", "-"))
    return cleaned[:50]


async def generate_shopee_short_link(
    app_id: str,
    secret: str,
    origin_url: str,
    sub_ids: list[str] | None = None,
    *,
    client: httpx.AsyncClient | None = None,
) -> str:
    """Convert a Shopee URL into an official tracked s.shopee.vn shortlink supporting XTRA."""
    clean_app = app_id.strip()
    clean_sec = secret.strip()
    clean_url = origin_url.strip()
    if not clean_app or not clean_sec or not clean_url:
        return ""

    valid_subs = [s for s in (_clean_sub_id(x) for x in (sub_ids or [])) if s][:5]
    query = (
        "mutation($input: ShortLinkInput!) { "
        "generateShortLink(input: $input) { shortLink } "
        "}"
    )
    variables: dict = {"input": {"originUrl": clean_url}}
    if valid_subs:
        variables["input"]["subIds"] = valid_subs

    payload_json = json.dumps({"query": query, "variables": variables}, separators=(",", ":"), ensure_ascii=False)
    auth_header = build_shopee_graphql_auth_header(clean_app, clean_sec, payload_json)

    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=15.0)
    try:
        resp = await http.post(
            SHOPEE_AFFILIATE_GRAPHQL_VN_URL,
            content=payload_json.encode("utf-8"),
            headers={
                "Authorization": auth_header,
                "Content-Type": "application/json",
                "User-Agent": "DealTruthVN/1.0",
            },
        )
        if resp.status_code >= 400:
            logger.warning("Shopee GraphQL generateShortLink HTTP %s", resp.status_code)
            return ""
        data = resp.json()
        if not isinstance(data, dict) or data.get("errors"):
            return ""
        short_link = ((data.get("data") or {}).get("generateShortLink") or {}).get("shortLink")
        return str(short_link or "").strip()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Shopee GraphQL generateShortLink error: %s", type(exc).__name__)
        return ""
    finally:
        if owns_client:
            await http.aclose()


async def fetch_shopee_xtra_offers(
    app_id: str,
    secret: str,
    keyword: str = "",
    limit: int = 10,
    *,
    client: httpx.AsyncClient | None = None,
) -> list[dict]:
    """Query official Shopee Affiliate GraphQL productOfferV2 for Seller XTRA / AMS offers."""
    clean_app = app_id.strip()
    clean_sec = secret.strip()
    if not clean_app or not clean_sec:
        return []

    capped_limit = max(1, min(int(limit), 30))
    query = """
    query($keyword: String, $limit: Int) {
      productOfferV2(keyword: $keyword, sortType: 2, page: 1, limit: $limit, isAMSOffer: true) {
        nodes {
          itemId
          productName
          shopName
          priceMin
          commissionRate
          sellerCommissionRate
          shopeeCommissionRate
          imageUrl
          productLink
          offerLink
        }
      }
    }
    """
    variables = {"keyword": keyword.strip(), "limit": capped_limit}
    payload_json = json.dumps({"query": query, "variables": variables}, separators=(",", ":"), ensure_ascii=False)
    auth_header = build_shopee_graphql_auth_header(clean_app, clean_sec, payload_json)

    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=15.0)
    try:
        resp = await http.post(
            SHOPEE_AFFILIATE_GRAPHQL_VN_URL,
            content=payload_json.encode("utf-8"),
            headers={
                "Authorization": auth_header,
                "Content-Type": "application/json",
                "User-Agent": "DealTruthVN/1.0",
            },
        )
        if resp.status_code >= 400:
            return []
        body = resp.json()
        nodes = (((body.get("data") or {}).get("productOfferV2") or {}).get("nodes")) if isinstance(body, dict) else []
        if not isinstance(nodes, list):
            return []
        out: list[dict] = []
        for n in nodes:
            if not isinstance(n, dict):
                continue
            try:
                price_vnd = round(float(n.get("priceMin") or 0))
                comm_rate = round(float(n.get("commissionRate") or 0) * 100.0, 2)
                seller_rate = round(float(n.get("sellerCommissionRate") or 0) * 100.0, 2)
                shopee_rate = round(float(n.get("shopeeCommissionRate") or 0) * 100.0, 2)
            except (TypeError, ValueError):
                price_vnd, comm_rate, seller_rate, shopee_rate = 0, 0.0, 0.0, 0.0
            out.append(
                {
                    "item_id": str(n.get("itemId") or ""),
                    "product_name": str(n.get("productName") or ""),
                    "shop_name": str(n.get("shopName") or "Shopee Mall / XTRA"),
                    "price_min_vnd": price_vnd,
                    "commission_rate_pct": comm_rate,
                    "seller_commission_rate_pct": seller_rate,
                    "shopee_commission_rate_pct": shopee_rate,
                    "image_url": str(n.get("imageUrl") or ""),
                    "product_link": str(n.get("productLink") or ""),
                    "offer_link": str(n.get("offerLink") or ""),
                }
            )
        return out
    except Exception:  # noqa: BLE001
        return []
    finally:
        if owns_client:
            await http.aclose()


async def fetch_shopee_offer_by_item(
    app_id: str,
    secret: str,
    platform_item_id: str,
    *,
    client: httpx.AsyncClient | None = None,
) -> dict | None:
    """Query official Shopee Affiliate GraphQL productOfferV2 for a specific shop/item ID."""
    clean_app = app_id.strip()
    clean_sec = secret.strip()
    raw_id = (platform_item_id or "").strip()
    if not clean_app or not clean_sec or not raw_id:
        return None

    if "." in raw_id:
        shop_str, item_str = raw_id.split(".", 1)
    else:
        shop_str, item_str = "", raw_id
    shop_str = shop_str.strip()
    item_str = item_str.strip()
    if not item_str.isdigit():
        return None

    variables: dict = {"itemId": int(item_str)}
    if shop_str.isdigit():
        variables["shopId"] = int(shop_str)
        query = """
        query($itemId: Int64, $shopId: Int64) {
          productOfferV2(itemId: $itemId, shopId: $shopId, page: 1, limit: 1) {
            nodes {
              itemId
              shopId
              productName
              shopName
              priceMin
              imageUrl
              productLink
              offerLink
            }
          }
        }
        """
    else:
        query = """
        query($itemId: Int64) {
          productOfferV2(itemId: $itemId, page: 1, limit: 1) {
            nodes {
              itemId
              shopId
              productName
              shopName
              priceMin
              imageUrl
              productLink
              offerLink
            }
          }
        }
        """

    payload_json = json.dumps(
        {"query": query, "variables": variables}, separators=(",", ":"), ensure_ascii=False
    )
    auth_header = build_shopee_graphql_auth_header(clean_app, clean_sec, payload_json)

    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=8.0)
    try:
        resp = await http.post(
            SHOPEE_AFFILIATE_GRAPHQL_VN_URL,
            content=payload_json.encode("utf-8"),
            headers={
                "Authorization": auth_header,
                "Content-Type": "application/json",
                "User-Agent": "DealTruthVN/1.0",
            },
        )
        if resp.status_code >= 400:
            return None
        body = resp.json()
        if not isinstance(body, dict) or body.get("errors"):
            return None
        nodes = ((body.get("data") or {}).get("productOfferV2") or {}).get("nodes") or []
        if not isinstance(nodes, list) or not nodes or not isinstance(nodes[0], dict):
            return None
        n = nodes[0]
        title = str(n.get("productName") or "").strip()
        if not title:
            return None
        try:
            price_vnd = round(float(n.get("priceMin") or 0))
        except (TypeError, ValueError):
            price_vnd = 0
        return {
            "item_id": str(n.get("itemId") or item_str),
            "shop_id": str(n.get("shopId") or shop_str),
            "product_name": title,
            "shop_name": str(n.get("shopName") or "Shopee").strip(),
            "price_min_vnd": max(0, price_vnd),
            "image_url": str(n.get("imageUrl") or "").strip(),
            "product_link": str(n.get("productLink") or "").strip(),
            "offer_link": str(n.get("offerLink") or "").strip(),
        }
    except Exception:  # noqa: BLE001
        return None
    finally:
        if owns_client:
            await http.aclose()
