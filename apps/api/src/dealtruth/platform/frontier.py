"""Tiered crawl frontier scheduler, due-listing enqueueing, and robots-compliant discovery feeder."""

import hashlib
import logging
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx
from sqlalchemy import case, exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from dealtruth.adapters.discovery import parse_product_url, search_tiki_catalog
from dealtruth.adapters.retail_vn import RETAIL_HEADERS
from dealtruth.adapters.shopee_graphql import fetch_shopee_xtra_offers
from dealtruth.adapters.tiki import TIKI_HEADERS
from dealtruth.db.repository import _ensure_utc, normalize_domain_host
from dealtruth.db.schema import (
    AffiliateClick,
    PriceInterval,
    SkuDealSnapshot,
    TrackedListing,
    TrackedSku,
)
from dealtruth.engine.models import Platform
from dealtruth.platform.queue import CrawlJobSpec, JobQueueBackend, PostgresCrawlQueue
from dealtruth.vn_sale_calendar import is_campaign_day, to_vn_time

logger = logging.getLogger("dealtruth.platform.frontier")

_DISALLOWED_WORKER_PLATFORMS: frozenset[str] = frozenset(
    {Platform.SHOPEE.value, Platform.LAZADA.value, Platform.TIKTOK_SHOP.value}
)
_ALLOWED_WORKER_PLATFORMS: frozenset[str] = frozenset(
    {Platform.TIKI.value, Platform.TGDD.value, Platform.CELLPHONES.value, Platform.FPTSHOP.value}
)


class CrawlTier(StrEnum):
    HOT = "hot"
    WARM = "warm"
    COLD = "cold"


TIER_PRIORITY: dict[CrawlTier, int] = {
    CrawlTier.HOT: 10,
    CrawlTier.WARM: 50,
    CrawlTier.COLD: 90,
}


def classify_listing_tier(
    has_target_price: bool,
    is_campaign: bool,
    recent_clicks_7d: int,
    clean_observed_days: float,
    days_since_price_change: float,
) -> CrawlTier:
    """Classify a listing into HOT, WARM, or COLD crawl tiers per Spec §3.2."""
    if has_target_price or is_campaign or recent_clicks_7d >= 3:
        return CrawlTier.HOT
    if clean_observed_days < 21.0 or days_since_price_change <= 14.0:
        return CrawlTier.WARM
    return CrawlTier.COLD


def compute_next_poll_at(tier: CrawlTier, now_utc: datetime) -> datetime:
    """Compute the next scheduled UTC poll time based on tier and VN campaign calendar."""
    ref_utc = _ensure_utc(now_utc)
    norm_tier = CrawlTier(tier)
    vn_dt = to_vn_time(ref_utc)
    campaign = is_campaign_day(ref_utc)

    if norm_tier == CrawlTier.HOT:
        if campaign:
            delta = timedelta(minutes=15) if vn_dt.hour in (0, 12, 20) else timedelta(minutes=30)
        else:
            delta = timedelta(minutes=60)
    elif norm_tier == CrawlTier.WARM:
        delta = timedelta(hours=4) if campaign else timedelta(hours=6)
    else:
        delta = timedelta(hours=24)

    return ref_utc + delta


async def enqueue_due_listings(
    session: AsyncSession,
    queue: JobQueueBackend,
    now_utc: datetime | None = None,
    limit: int = 500,
) -> int:
    """Select due worker_24x7 listings, classify tiers, enqueue refresh jobs, and advance next_poll_at."""
    now = _ensure_utc(now_utc) if now_utc is not None else datetime.now(UTC)
    cap = max(1, int(limit))

    tier_rank = case(
        (TrackedListing.crawl_tier == CrawlTier.HOT.value, 1),
        (TrackedListing.crawl_tier == CrawlTier.WARM.value, 2),
        else_=3,
    )
    active_sku_exists = exists(
        select(TrackedSku.id).where(
            TrackedSku.listing_id == TrackedListing.id,
            TrackedSku.watch_active.is_(True),
        )
    )
    due_rows = (
        await session.execute(
            select(
                TrackedListing.id,
                TrackedListing.platform,
                TrackedListing.platform_item_id,
                TrackedListing.url,
                TrackedListing.domain_host,
                TrackedListing.crawl_tier,
                TrackedListing.next_poll_at,
            )
            .where(
                TrackedListing.poll_mode == "worker_24x7",
                TrackedListing.platform.in_(sorted(_ALLOWED_WORKER_PLATFORMS)),
                active_sku_exists,
                or_(
                    TrackedListing.next_poll_at.is_(None),
                    TrackedListing.next_poll_at <= now,
                ),
            )
            .order_by(
                tier_rank.asc(),
                TrackedListing.next_poll_at.asc().nulls_first(),
                TrackedListing.id.asc(),
            )
            .limit(cap)
        )
    ).all()

    eligible_rows = [
        r
        for r in due_rows
        if r.platform not in _DISALLOWED_WORKER_PLATFORMS
        and (r.next_poll_at is None or _ensure_utc(r.next_poll_at) <= now)
    ]
    if not eligible_rows:
        return 0

    listing_ids = [r.id for r in eligible_rows]
    sku_rows = (
        await session.execute(
            select(
                TrackedSku.id,
                TrackedSku.listing_id,
                TrackedSku.target_price_vnd,
                TrackedSku.watch_active,
            ).where(TrackedSku.listing_id.in_(listing_ids))
        )
    ).all()

    sku_meta_by_listing: dict[int, list] = {}
    all_active_sku_ids: list[int] = []
    for sr in sku_rows:
        sku_meta_by_listing.setdefault(sr.listing_id, []).append(sr)
        if sr.watch_active:
            all_active_sku_ids.append(sr.id)

    clean_days_by_sku: dict[int, float] = {}
    last_change_by_sku: dict[int, datetime] = {}
    if all_active_sku_ids:
        snap_rows = (
            await session.execute(
                select(SkuDealSnapshot.sku_id, SkuDealSnapshot.clean_observed_days).where(
                    SkuDealSnapshot.sku_id.in_(all_active_sku_ids)
                )
            )
        ).all()
        clean_days_by_sku = {r.sku_id: float(r.clean_observed_days or 0.0) for r in snap_rows}

        iv_rows = (
            await session.execute(
                select(
                    PriceInterval.sku_id,
                    func.max(PriceInterval.valid_from).label("last_change"),
                )
                .where(PriceInterval.sku_id.in_(all_active_sku_ids))
                .group_by(PriceInterval.sku_id)
            )
        ).all()
        for ir in iv_rows:
            if ir.last_change is not None:
                val = ir.last_change
                last_change_by_sku[ir.sku_id] = (
                    _ensure_utc(datetime.fromisoformat(val)) if isinstance(val, str) else _ensure_utc(val)
                )

    urls = list({r.url for r in eligible_rows if r.url})
    clicks_by_url: dict[str, int] = {}
    if urls:
        click_rows = (
            await session.execute(
                select(
                    AffiliateClick.target_url,
                    func.coalesce(func.sum(AffiliateClick.click_count), 0).label("clicks"),
                )
                .where(
                    AffiliateClick.target_url.in_(urls),
                    AffiliateClick.last_clicked_at.is_not(None),
                    AffiliateClick.last_clicked_at >= now - timedelta(days=7),
                )
                .group_by(AffiliateClick.target_url)
            )
        ).all()
        clicks_by_url = {r.target_url: int(r.clicks or 0) for r in click_rows}

    is_campaign = is_campaign_day(now)
    bucket = f"{now.strftime('%Y%m%d%H')}{(now.minute // 5) * 5:02d}"
    job_specs: list[CrawlJobSpec] = []
    ids_by_tier: dict[CrawlTier, list[int]] = {}
    missing_host_by_host: dict[str, list[int]] = {}

    for r in eligible_rows:
        skus = sku_meta_by_listing.get(r.id, [])
        active_skus = [s for s in skus if s.watch_active]
        if not active_skus:
            continue

        host = normalize_domain_host(r.domain_host or r.url)
        if not host or not r.url:
            continue

        has_target_price = any(s.target_price_vnd is not None for s in active_skus)
        clicks_7d = clicks_by_url.get(r.url, 0)
        snapshot_days = [
            clean_days_by_sku[s.id] for s in active_skus if s.id in clean_days_by_sku
        ]
        change_times = [
            last_change_by_sku[s.id] for s in active_skus if s.id in last_change_by_sku
        ]

        if has_target_price or is_campaign or clicks_7d >= 3:
            tier = CrawlTier.HOT
        elif snapshot_days:
            max_clean_days = max(snapshot_days)
            if change_times:
                newest_change = max(change_times)
                days_since_change = max(0.0, (now - newest_change).total_seconds() / 86_400.0)
            else:
                days_since_change = 0.0
            tier = classify_listing_tier(
                has_target_price=False,
                is_campaign=False,
                recent_clicks_7d=clicks_7d,
                clean_observed_days=max_clean_days,
                days_since_price_change=days_since_change,
            )
        else:
            try:
                tier = CrawlTier(r.crawl_tier)
            except ValueError:
                tier = CrawlTier.WARM

        job_specs.append(
            CrawlJobSpec(
                job_type="sku_refresh",
                dedupe_key=f"sku_refresh:{r.id}:{bucket}"[:160],
                listing_id=r.id,
                platform=r.platform,
                domain_host=host,
                target_url=r.url,
                crawl_tier=tier.value,
                priority=TIER_PRIORITY[tier],
                scheduled_at=now,
                payload_json={"platform_item_id": r.platform_item_id},
            )
        )
        ids_by_tier.setdefault(tier, []).append(r.id)
        if not (r.domain_host or "").strip():
            missing_host_by_host.setdefault(host, []).append(r.id)

    if not job_specs:
        return 0

    for tier, tier_ids in ids_by_tier.items():
        next_poll = compute_next_poll_at(tier, now)
        await session.execute(
            update(TrackedListing)
            .where(TrackedListing.id.in_(tier_ids))
            .values(crawl_tier=tier.value, next_poll_at=next_poll)
            .execution_options(synchronize_session="fetch")
        )

    for host, host_ids in missing_host_by_host.items():
        await session.execute(
            update(TrackedListing)
            .where(TrackedListing.id.in_(host_ids))
            .values(domain_host=host)
            .execution_options(synchronize_session="fetch")
        )

    inserted = await queue.enqueue_batch(session, job_specs)
    await session.flush()
    return inserted


def _make_dedupe_key(prefix: str, platform: str, suffix: str) -> str:
    raw = f"{prefix}:{platform}:{suffix}"
    if len(raw) <= 160:
        return raw
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
    return f"{prefix}:{platform}:{digest}"[:160]


def _extract_sitemap_locs(xml_text: str) -> list[str]:
    if not (xml_text or "").strip():
        return []
    root = ET.fromstring(xml_text)
    seen: set[str] = set()
    locs: list[str] = []
    for elem in root.iter():
        if elem.tag.rsplit("}", 1)[-1].lower() == "url":
            for child in elem:
                if child.tag.rsplit("}", 1)[-1].lower() == "loc" and child.text:
                    loc = child.text.strip()
                    if loc and loc not in seen:
                        seen.add(loc)
                        locs.append(loc)
    if not locs and root.tag.rsplit("}", 1)[-1].lower() == "urlset":
        for elem in root.iter():
            if elem.tag.rsplit("}", 1)[-1].lower() == "loc" and elem.text:
                loc = elem.text.strip()
                if loc and loc not in seen:
                    seen.add(loc)
                    locs.append(loc)
    return locs


def _build_robots_parser(robots_txt: str) -> RobotFileParser:
    rp = RobotFileParser()
    rp.parse((robots_txt or "").splitlines())
    return rp


class DiscoveryFeeder:
    """Discover new product URLs from sitemaps, Tiki Search API, and Shopee Affiliate GraphQL."""

    def __init__(
        self,
        queue: JobQueueBackend | None = None,
        *,
        http_client: httpx.AsyncClient | None = None,
        user_agent: str = "DealTruthVN/1.0",
    ) -> None:
        self.queue: JobQueueBackend = queue or PostgresCrawlQueue()
        self.http_client = http_client
        self.user_agent = user_agent

    async def feed_tiki_queries(
        self,
        session: AsyncSession,
        queries: Sequence[tuple[str, str, int]],
        *,
        now_utc: datetime | None = None,
    ) -> int:
        """Search Tiki catalog API for configured queries and enqueue new crawl jobs."""
        if not queries:
            return 0
        ref_now = _ensure_utc(now_utc) if now_utc is not None else datetime.now(UTC)
        owns_client = self.http_client is None
        http = self.http_client or httpx.AsyncClient(
            timeout=15.0, headers=TIKI_HEADERS, follow_redirects=True
        )
        specs: list[CrawlJobSpec] = []
        try:
            for query, category, pick_count in queries:
                cap = max(1, int(pick_count))
                try:
                    found = await search_tiki_catalog(
                        query, limit=cap, category=category, client=http
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Discovery Tiki search failed for '%s': %s", query, exc)
                    continue
                for item in found[:cap]:
                    host = normalize_domain_host(item.url) or "tiki.vn"
                    specs.append(
                        CrawlJobSpec(
                            job_type="catalog_search",
                            dedupe_key=_make_dedupe_key(
                                "catalog_search", Platform.TIKI.value, item.platform_item_id
                            ),
                            listing_id=None,
                            platform=Platform.TIKI.value,
                            domain_host=host,
                            target_url=item.url,
                            crawl_tier=CrawlTier.WARM.value,
                            priority=TIER_PRIORITY[CrawlTier.WARM],
                            scheduled_at=ref_now,
                            payload_json={
                                "platform_item_id": item.platform_item_id,
                                "query": query,
                                "category": category,
                                "title": item.title,
                            },
                        )
                    )
        finally:
            if owns_client:
                await http.aclose()

        if not specs:
            return 0
        return await self.queue.enqueue_batch(session, specs)

    async def feed_sitemap_urls(
        self,
        session: AsyncSession,
        sitemap_url: str,
        platform: Platform,
        *,
        robots_txt: str | None = None,
        max_urls: int = 500,
        now_utc: datetime | None = None,
    ) -> int:
        """Fetch an XML sitemap, enforce robots.txt Disallow rules, and enqueue valid product jobs."""
        if platform.value in _DISALLOWED_WORKER_PLATFORMS:
            logger.warning("Refusing sitemap crawl for disallowed platform '%s'", platform.value)
            return 0

        cap = max(0, int(max_urls))
        if cap == 0:
            return 0

        ref_now = _ensure_utc(now_utc) if now_utc is not None else datetime.now(UTC)
        owns_client = self.http_client is None
        http = self.http_client or httpx.AsyncClient(
            timeout=15.0, headers=RETAIL_HEADERS, follow_redirects=True
        )
        try:
            if robots_txt is None:
                parsed_sm = urlparse(sitemap_url)
                if parsed_sm.scheme not in ("http", "https") or not parsed_sm.netloc:
                    return 0
                robots_url = f"{parsed_sm.scheme}://{parsed_sm.netloc}/robots.txt"
                try:
                    robots_resp = await http.get(robots_url)
                    if robots_resp.status_code == 200:
                        robots_body = robots_resp.text
                    elif robots_resp.status_code in (401, 403) or robots_resp.status_code >= 500:
                        logger.warning(
                            "robots.txt HTTP %s for %s; failing closed",
                            robots_resp.status_code,
                            robots_url,
                        )
                        return 0
                    else:
                        robots_body = ""
                except httpx.HTTPError as exc:
                    logger.warning("robots.txt fetch error for %s: %s; failing closed", robots_url, exc)
                    return 0
            else:
                robots_body = robots_txt

            rp = _build_robots_parser(robots_body)
            sm_resp = await http.get(sitemap_url)
            sm_resp.raise_for_status()
            locs = _extract_sitemap_locs(sm_resp.text)
        finally:
            if owns_client:
                await http.aclose()

        specs: list[CrawlJobSpec] = []
        for url in locs:
            if len(specs) >= cap:
                break
            if not rp.can_fetch(self.user_agent, url):
                continue
            try:
                parsed = parse_product_url(url)
            except ValueError:
                continue
            if parsed.platform != platform or parsed.platform.value in _DISALLOWED_WORKER_PLATFORMS:
                continue
            host = normalize_domain_host(parsed.normalized_url)
            if not host:
                continue
            specs.append(
                CrawlJobSpec(
                    job_type="catalog_sitemap",
                    dedupe_key=_make_dedupe_key(
                        "catalog_sitemap", platform.value, parsed.platform_item_id
                    ),
                    listing_id=None,
                    platform=platform.value,
                    domain_host=host,
                    target_url=parsed.normalized_url,
                    crawl_tier=CrawlTier.WARM.value,
                    priority=TIER_PRIORITY[CrawlTier.WARM],
                    scheduled_at=ref_now,
                    payload_json={
                        "platform_item_id": parsed.platform_item_id,
                        "sitemap_url": sitemap_url,
                    },
                )
            )

        if not specs:
            return 0
        return await self.queue.enqueue_batch(session, specs)

    async def feed_shopee_affiliate_offers(
        self,
        session: AsyncSession,
        app_id: str,
        secret: str,
        *,
        limit: int = 50,
        now_utc: datetime | None = None,
    ) -> int:
        """Fetch official Shopee Affiliate GraphQL XTRA offers and enqueue affiliate_feed jobs."""
        if not app_id.strip() or not secret.strip():
            return 0

        ref_now = _ensure_utc(now_utc) if now_utc is not None else datetime.now(UTC)
        offers = await fetch_shopee_xtra_offers(
            app_id, secret, limit=limit, client=self.http_client
        )
        specs: list[CrawlJobSpec] = []
        for offer in offers:
            item_id = str(offer.get("item_id") or "").strip()
            target_url = str(offer.get("product_link") or offer.get("offer_link") or "").strip()
            if not item_id or not target_url:
                continue
            specs.append(
                CrawlJobSpec(
                    job_type="affiliate_feed",
                    dedupe_key=_make_dedupe_key("affiliate_feed", Platform.SHOPEE.value, item_id),
                    listing_id=None,
                    platform=Platform.SHOPEE.value,
                    domain_host=normalize_domain_host("open-api.affiliate.shopee.vn"),
                    target_url=target_url[:1024],
                    crawl_tier=CrawlTier.WARM.value,
                    priority=TIER_PRIORITY[CrawlTier.WARM],
                    scheduled_at=ref_now,
                    payload_json=dict(offer),
                )
            )

        if not specs:
            return 0
        return await self.queue.enqueue_batch(session, specs)
