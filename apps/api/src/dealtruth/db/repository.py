"""Repository operations with explicit column projections and idempotent intervals."""

import hashlib
import re
import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

from sqlalchemy import Float, case, cast, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from dealtruth.adapters.base import clean_product_description, normalize_product_specs
from dealtruth.config import Settings
from dealtruth.db.schema import (
    AffiliateCampaign,
    AffiliateClick,
    AlertEvent,
    CanonicalProduct,
    IngestDeadLetter,
    PriceInterval,
    SkuDealSnapshot,
    TrackedListing,
    TrackedSku,
    VoucherOffer,
)
from dealtruth.engine.models import (
    ConditionalOffer,
    CrossShopQuote,
    DealAnalysisResult,
    Platform,
    PriceObservation,
    SourceType,
    VoucherItem,
)
from dealtruth.engine.voucher import calculate_price_layers, compute_gift_signature


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def normalize_domain_host(url: str) -> str:
    """Extract normalized lowercase hostname without leading 'www.' or trailing dot."""
    raw = (url or "").strip()
    if not raw:
        return ""
    try:
        parsed = urlparse(raw)
        if parsed.scheme and not parsed.netloc:
            return ""
        if not parsed.scheme and not parsed.netloc:
            parsed = urlparse(f"//{raw}")
        host = (parsed.hostname or "").lower().rstrip(".")
    except ValueError:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host[:128]


def _state_fingerprint(
    original_price_vnd: int,
    selling_price_vnd: int,
    effective_public_price_vnd: int,
    conditional_promo_price_vnd: int,
    pack_quantity: float,
    gift_signature: str,
    stock_status: str,
) -> tuple:
    return (
        original_price_vnd,
        selling_price_vnd,
        effective_public_price_vnd,
        conditional_promo_price_vnd,
        round(pack_quantity, 4),
        gift_signature,
        stock_status,
    )


async def upsert_canonical_product(
    session: AsyncSession,
    slug: str,
    name: str,
    brand: str,
    model_code: str,
    category: str = "tech_appliance",
    standard_unit: str = "sản phẩm",
) -> int:
    row_id = await session.scalar(
        select(CanonicalProduct.id).where(CanonicalProduct.slug == slug)
    )
    if row_id is not None:
        return row_id
    obj = CanonicalProduct(
        slug=slug,
        name=name,
        brand=brand,
        model_code=model_code,
        category=category,
        standard_unit=standard_unit,
    )
    session.add(obj)
    await session.flush()
    return obj.id


async def upsert_listing_and_sku(
    session: AsyncSession,
    *,
    platform: str,
    platform_item_id: str,
    url: str,
    thumbnail_url: str = "",
    description: str = "",
    specs_json: list[dict[str, str]] | None = None,
    title: str = "",
    shop_id: str = "",
    shop_name: str = "",
    is_official_mall: bool = False,
    poll_mode: str | None = None,
    canonical_product_id: int | None = None,
    platform_sku_id: str = "default",
    sku_name: str = "Mặc định",
    attributes_json: dict | None = None,
    pack_quantity: float = 1.0,
    unit_label: str = "sản phẩm",
    target_price_vnd: int | None = None,
    alert_min_discount_pct: float | None = None,
) -> tuple[int, int]:
    raw_thumb = (thumbnail_url or "").strip()
    clean_thumb = raw_thumb[:1024] if raw_thumb.startswith(("http://", "https://")) else ""
    clean_desc = clean_product_description(description)
    clean_specs = normalize_product_specs(specs_json)
    listing_row = (
        await session.execute(
            select(TrackedListing.id)
            .where(
                TrackedListing.platform == platform,
                TrackedListing.platform_item_id == platform_item_id,
            )
        )
    ).first()

    resolved_host = normalize_domain_host(url)
    if listing_row is None:
        listing = TrackedListing(
            canonical_product_id=canonical_product_id,
            platform=platform,
            platform_item_id=platform_item_id,
            shop_id=shop_id,
            shop_name=shop_name,
            is_official_mall=is_official_mall,
            title=title or platform_item_id,
            url=url,
            domain_host=resolved_host,
            thumbnail_url=clean_thumb,
            description=clean_desc,
            specs_json=clean_specs,
            poll_mode=poll_mode or "extension_only",
        )
        session.add(listing)
        await session.flush()
        listing_id = listing.id
    else:
        listing_id = listing_row.id
        listing_obj = await session.get(TrackedListing, listing_id)
        if listing_obj is not None:
            if url and url != listing_obj.url:
                listing_obj.url = url
                if resolved_host:
                    listing_obj.domain_host = resolved_host
            elif resolved_host and not listing_obj.domain_host:
                listing_obj.domain_host = resolved_host
            if clean_thumb and clean_thumb != listing_obj.thumbnail_url:
                listing_obj.thumbnail_url = clean_thumb
            if clean_desc and clean_desc != listing_obj.description:
                listing_obj.description = clean_desc
            if clean_specs and clean_specs != (listing_obj.specs_json or []):
                listing_obj.specs_json = clean_specs
            if title and (not listing_obj.title or listing_obj.title == listing_obj.platform_item_id):
                listing_obj.title = title
            if shop_name and not listing_obj.shop_name:
                listing_obj.shop_name = shop_name
            if canonical_product_id is not None and listing_obj.canonical_product_id is None:
                listing_obj.canonical_product_id = canonical_product_id
            if poll_mode is not None and listing_obj.poll_mode == "needs_extension_capture":
                listing_obj.poll_mode = poll_mode
                listing_obj.last_error_code = None

    sku_id = await session.scalar(
        select(TrackedSku.id).where(
            TrackedSku.listing_id == listing_id,
            TrackedSku.platform_sku_id == platform_sku_id,
        )
    )
    if sku_id is None:
        sku = TrackedSku(
            listing_id=listing_id,
            platform_sku_id=platform_sku_id,
            sku_name=sku_name,
            attributes_json=attributes_json or {},
            pack_quantity=pack_quantity,
            unit_label=unit_label,
            target_price_vnd=target_price_vnd,
            alert_min_discount_pct=8.0 if alert_min_discount_pct is None else alert_min_discount_pct,
        )
        session.add(sku)
        await session.flush()
        sku_id = sku.id
    else:
        sku_obj = await session.get(TrackedSku, sku_id)
        if sku_obj is not None:
            if target_price_vnd is not None:
                sku_obj.target_price_vnd = target_price_vnd
            if alert_min_discount_pct is not None:
                sku_obj.alert_min_discount_pct = alert_min_discount_pct
    return listing_id, sku_id


async def record_observation_interval(
    session: AsyncSession,
    sku_id: int,
    obs: PriceObservation,
) -> int:
    """Persist an observation using lossless state-interval compression with idempotency."""
    if session.bind and session.bind.dialect.name == "postgresql":
        await session.execute(select(TrackedSku.id).where(TrackedSku.id == sku_id).with_for_update())

    ts = _ensure_utc(obs.valid_from)
    ts_end = _ensure_utc(obs.valid_to) if obs.valid_to is not None else ts
    bd = calculate_price_layers(obs)
    gift_sig = obs.gift_signature or compute_gift_signature(obs.gifts)
    gift_summary = ", ".join(obs.gifts)
    conf = (
        obs.source_confidence
        if obs.source_confidence is not None
        else (0.65 if obs.source_type == SourceType.BACKFILL_IMPORT else 1.0)
    )

    # Idempotent check on exact (sku_id, valid_from)
    existing_id = await session.scalar(
        select(PriceInterval.id).where(
            PriceInterval.sku_id == sku_id,
            PriceInterval.valid_from == ts,
        )
    )
    if existing_id is not None:
        return existing_id

    # Clamp valid_to so an inserted historical interval never overlaps the next interval
    next_valid_from = await session.scalar(
        select(PriceInterval.valid_from)
        .where(PriceInterval.sku_id == sku_id, PriceInterval.valid_from > ts)
        .order_by(PriceInterval.valid_from.asc())
        .limit(1)
    )
    if next_valid_from is not None:
        next_vf_utc = _ensure_utc(next_valid_from)
        if ts_end > next_vf_utc:
            ts_end = max(ts, next_vf_utc)

    # Check latest interval prior to or at ts
    latest_row = (
        await session.execute(
            select(
                PriceInterval.id,
                PriceInterval.valid_from,
                PriceInterval.valid_to,
                PriceInterval.original_price_vnd,
                PriceInterval.selling_price_vnd,
                PriceInterval.effective_public_price_vnd,
                PriceInterval.conditional_promo_price_vnd,
                PriceInterval.pack_quantity,
                PriceInterval.gift_signature,
                PriceInterval.stock_status,
                PriceInterval.source_type,
            )
            .where(PriceInterval.sku_id == sku_id, PriceInterval.valid_from <= ts)
            .order_by(PriceInterval.valid_from.desc())
            .limit(1)
        )
    ).first()

    new_fp = _state_fingerprint(
        bd.original_price_vnd,
        bd.selling_price_vnd,
        bd.effective_public_price_vnd,
        bd.conditional_promo_price_vnd,
        obs.pack_quantity,
        gift_sig,
        obs.stock_status,
    )

    if latest_row is not None:
        prev_fp = _state_fingerprint(
            latest_row.original_price_vnd,
            latest_row.selling_price_vnd,
            latest_row.effective_public_price_vnd,
            latest_row.conditional_promo_price_vnd,
            latest_row.pack_quantity,
            latest_row.gift_signature,
            latest_row.stock_status,
        )
        prev_obj = await session.get(PriceInterval, latest_row.id)
        if prev_obj is not None:
            prev_last_conf = _ensure_utc(prev_obj.last_confirmed_at)
            prev_valid_to = _ensure_utc(prev_obj.valid_to)
            gap_hours = (ts - prev_last_conf).total_seconds() / 3600.0
            if prev_fp == new_fp and prev_obj.source_type == obs.source_type.value:
                if 0.0 <= gap_hours <= 36.0:
                    if ts_end > prev_valid_to:
                        prev_obj.valid_to = ts_end
                    prev_obj.last_confirmed_at = ts
                    if conf > float(prev_obj.source_confidence):
                        prev_obj.source_confidence = conf
                    await session.flush()
                    return prev_obj.id
                if ts <= prev_valid_to:
                    return prev_obj.id
            if (prev_valid_to < ts and obs.valid_to is None and 0.0 <= gap_hours <= 48.0) or prev_valid_to > ts:
                prev_obj.valid_to = ts

    interval = PriceInterval(
        sku_id=sku_id,
        valid_from=ts,
        valid_to=ts_end,
        last_confirmed_at=ts,
        original_price_vnd=bd.original_price_vnd,
        selling_price_vnd=bd.selling_price_vnd,
        effective_public_price_vnd=bd.effective_public_price_vnd,
        conditional_promo_price_vnd=bd.conditional_promo_price_vnd,
        unit_effective_price_vnd=bd.unit_effective_price_vnd,
        shop_voucher_vnd=bd.shop_voucher_vnd,
        platform_public_voucher_vnd=bd.platform_public_voucher_vnd,
        est_shipping_vnd=bd.est_shipping_vnd,
        freeship_voucher_vnd=bd.freeship_voucher_vnd,
        public_vouchers_json=[v.model_dump(mode="json") for v in obs.public_vouchers],
        conditional_offers_json=[c.model_dump(mode="json") for c in obs.conditional_offers],
        pack_quantity=obs.pack_quantity,
        unit_label=obs.unit_label,
        gift_signature=gift_sig,
        gift_summary=gift_summary[:512],
        stock_status=obs.stock_status,
        source_type=obs.source_type.value,
        source_confidence=conf,
    )
    session.add(interval)
    await session.flush()
    return interval.id


async def record_dead_letter(
    session: AsyncSession,
    source: str,
    platform: str,
    error_reason: str,
    raw_payload: str,
    *,
    error_code: str = "UNKNOWN",
    schema_version: str = "1.0",
    job_id: int | None = None,
) -> None:
    session.add(
        IngestDeadLetter(
            source=source[:64],
            platform=platform[:32],
            error_reason=error_reason[:512],
            raw_payload=raw_payload[:50_000],
            error_code=(error_code or "UNKNOWN")[:64],
            schema_version=(schema_version or "1.0")[:16],
            job_id=job_id,
        )
    )
    await session.flush()


async def upsert_sku_deal_snapshot(
    session: AsyncSession,
    sku_id: int,
    analysis: DealAnalysisResult,
    observed_at: datetime,
) -> None:
    """Materialize the latest deal analysis into the Gold sku_deal_snapshots serving table."""
    now_utc = datetime.now(UTC)
    obs_utc = _ensure_utc(observed_at)
    baseline = analysis.baseline
    cross = analysis.cross_shop
    cb = analysis.current_breakdown
    payload = {
        "sku_id": sku_id,
        "verdict": analysis.verdict.value,
        "confidence": analysis.confidence.value,
        "effective_public_price_vnd": cb.effective_public_price_vnd,
        "selling_price_vnd": cb.selling_price_vnd,
        "original_price_vnd": cb.original_price_vnd,
        "conditional_promo_price_vnd": cb.conditional_promo_price_vnd,
        "old_normal_price_vnd": baseline.old_normal_price_vnd if baseline else None,
        "min_30d_price_vnd": baseline.min_30d_price_vnd if baseline else None,
        "min_90d_price_vnd": baseline.min_90d_price_vnd if baseline else None,
        "delta_vs_old_vnd": analysis.delta_vs_old_vnd,
        "delta_vs_old_pct": analysis.delta_vs_old_pct,
        "traps_json": [t.code.value for t in analysis.traps],
        "summary_vi": analysis.summary_vi,
        "clean_observed_days": float(baseline.clean_observed_days) if baseline else 0.0,
        "peer_count": cross.peer_count,
        "peer_min_price_vnd": cross.min_peer_price_vnd,
        "peer_min_shop": cross.min_peer_shop[:255] if cross.min_peer_shop else None,
        "last_observed_at": obs_utc,
        "computed_at": now_utc,
    }
    update_cols = {k: v for k, v in payload.items() if k != "sku_id"}
    dialect_name = session.bind.dialect.name if session.bind else ""
    if dialect_name == "postgresql":
        stmt = (
            pg_insert(SkuDealSnapshot)
            .values(**payload)
            .on_conflict_do_update(index_elements=[SkuDealSnapshot.sku_id], set_=update_cols)
        )
        await session.execute(stmt)
    elif dialect_name == "sqlite":
        stmt = (
            sqlite_insert(SkuDealSnapshot)
            .values(**payload)
            .on_conflict_do_update(index_elements=[SkuDealSnapshot.sku_id], set_=update_cols)
        )
        await session.execute(stmt)
    else:
        existing_id = await session.scalar(
            select(SkuDealSnapshot.sku_id).where(SkuDealSnapshot.sku_id == sku_id)
        )
        if existing_id is None:
            session.add(SkuDealSnapshot(**payload))
        else:
            await session.execute(
                update(SkuDealSnapshot).where(SkuDealSnapshot.sku_id == sku_id).values(**update_cols)
            )
    cached = session.identity_map.get((SkuDealSnapshot, (sku_id,), None))
    if cached is not None:
        session.expire(cached)
    await session.flush()


def _row_to_observation(r) -> PriceObservation:
    vouchers = [VoucherItem.model_validate(v) for v in (r.public_vouchers_json or [])]
    conds = [ConditionalOffer.model_validate(c) for c in (r.conditional_offers_json or [])]
    gifts = [g.strip() for g in (r.gift_summary or "").split(",") if g.strip()]
    return PriceObservation(
        valid_from=_ensure_utc(r.valid_from),
        valid_to=_ensure_utc(r.valid_to),
        original_price_vnd=r.original_price_vnd,
        selling_price_vnd=r.selling_price_vnd,
        effective_public_price_vnd=r.effective_public_price_vnd,
        conditional_promo_price_vnd=r.conditional_promo_price_vnd,
        shop_voucher_vnd=r.shop_voucher_vnd,
        platform_public_voucher_vnd=r.platform_public_voucher_vnd,
        est_shipping_vnd=r.est_shipping_vnd,
        freeship_voucher_vnd=r.freeship_voucher_vnd,
        public_vouchers=vouchers,
        conditional_offers=conds,
        pack_quantity=r.pack_quantity,
        unit_label=r.unit_label,
        gifts=gifts,
        gift_signature=r.gift_signature,
        stock_status=r.stock_status,
        source_type=SourceType(r.source_type),
        source_confidence=r.source_confidence,
    )


def _interval_observation_columns():
    return (
        PriceInterval.valid_from,
        PriceInterval.valid_to,
        PriceInterval.original_price_vnd,
        PriceInterval.selling_price_vnd,
        PriceInterval.effective_public_price_vnd,
        PriceInterval.conditional_promo_price_vnd,
        PriceInterval.shop_voucher_vnd,
        PriceInterval.platform_public_voucher_vnd,
        PriceInterval.est_shipping_vnd,
        PriceInterval.freeship_voucher_vnd,
        PriceInterval.public_vouchers_json,
        PriceInterval.conditional_offers_json,
        PriceInterval.pack_quantity,
        PriceInterval.unit_label,
        PriceInterval.gift_signature,
        PriceInterval.gift_summary,
        PriceInterval.stock_status,
        PriceInterval.source_type,
        PriceInterval.source_confidence,
    )


async def load_sku_observations(
    session: AsyncSession, sku_id: int, days: int = 90
) -> list[PriceObservation]:
    latest_valid_to = await session.scalar(
        select(PriceInterval.valid_to)
        .where(PriceInterval.sku_id == sku_id)
        .order_by(PriceInterval.valid_to.desc())
        .limit(1)
    )
    anchor_ts = _ensure_utc(latest_valid_to) if latest_valid_to is not None else datetime.now(UTC)
    cutoff = anchor_ts - timedelta(days=days)
    rows = (
        await session.execute(
            select(*_interval_observation_columns())
            .where(PriceInterval.sku_id == sku_id, PriceInterval.valid_to >= cutoff)
            .order_by(PriceInterval.valid_from.asc())
        )
    ).all()

    return [_row_to_observation(r) for r in rows]


async def load_observations_for_skus(
    session: AsyncSession, sku_ids: list[int], days: int = 90
) -> dict[int, list[PriceObservation]]:
    """Batch-load 90-day observations for multiple SKUs using 2 queries instead of 2N."""
    clean_sku_ids = list(dict.fromkeys(sku_ids))
    if not clean_sku_ids:
        return {}

    vt_rows = (
        await session.execute(
            select(
                PriceInterval.sku_id,
                func.max(PriceInterval.valid_to).label("max_vt"),
            )
            .where(PriceInterval.sku_id.in_(clean_sku_ids))
            .group_by(PriceInterval.sku_id)
        )
    ).all()
    anchor_by_sku = {r.sku_id: _ensure_utc(r.max_vt) for r in vt_rows if r.max_vt is not None}
    if not anchor_by_sku:
        return {sid: [] for sid in clean_sku_ids}

    min_cutoff = min(anchor_by_sku.values()) - timedelta(days=days)
    rows = (
        await session.execute(
            select(PriceInterval.sku_id, *_interval_observation_columns())
            .where(
                PriceInterval.sku_id.in_(list(anchor_by_sku.keys())),
                PriceInterval.valid_to >= min_cutoff,
            )
            .order_by(PriceInterval.sku_id.asc(), PriceInterval.valid_from.asc())
        )
    ).all()

    out: dict[int, list[PriceObservation]] = {sid: [] for sid in clean_sku_ids}
    cutoff_by_sku = {sid: ts - timedelta(days=days) for sid, ts in anchor_by_sku.items()}
    for r in rows:
        if _ensure_utc(r.valid_to) >= cutoff_by_sku[r.sku_id]:
            out[r.sku_id].append(_row_to_observation(r))
    return out


async def load_peer_selling_prices(session: AsyncSession, listing_id: int, exclude_sku_id: int) -> list[int]:
    sku_ids = (
        await session.scalars(
            select(TrackedSku.id).where(
                TrackedSku.listing_id == listing_id,
                TrackedSku.id != exclude_sku_id,
            )
        )
    ).all()
    prices: list[int] = []
    for sid in sku_ids:
        latest_sell = await session.scalar(
            select(PriceInterval.selling_price_vnd)
            .where(PriceInterval.sku_id == sid)
            .order_by(PriceInterval.valid_from.desc())
            .limit(1)
        )
        if latest_sell is not None:
            prices.append(latest_sell)
    return prices


async def load_peer_prices_for_listings(
    session: AsyncSession, listing_ids: list[int]
) -> dict[int, dict[int, int]]:
    """Batch-load latest selling price per SKU grouped by listing_id."""
    clean_listing_ids = list(dict.fromkeys(listing_ids))
    if not clean_listing_ids:
        return {}

    sku_rows = (
        await session.execute(
            select(TrackedSku.id, TrackedSku.listing_id).where(
                TrackedSku.listing_id.in_(clean_listing_ids)
            )
        )
    ).all()
    listing_by_sku = {r.id: r.listing_id for r in sku_rows}
    if not listing_by_sku:
        return {}

    ranked = (
        select(
            PriceInterval.sku_id.label("sku_id"),
            PriceInterval.selling_price_vnd.label("selling_price_vnd"),
            func.row_number()
            .over(partition_by=PriceInterval.sku_id, order_by=PriceInterval.valid_from.desc())
            .label("rn"),
        )
        .where(PriceInterval.sku_id.in_(list(listing_by_sku.keys())))
        .subquery()
    )
    latest_rows = (
        await session.execute(
            select(ranked.c.sku_id, ranked.c.selling_price_vnd).where(ranked.c.rn == 1)
        )
    ).all()

    out: dict[int, dict[int, int]] = {}
    for r in latest_rows:
        lid = listing_by_sku.get(r.sku_id)
        if lid is not None:
            out.setdefault(lid, {})[r.sku_id] = int(r.selling_price_vnd)
    return out


async def load_cross_shop_quotes(
    session: AsyncSession, canonical_product_id: int | None, exclude_listing_id: int
) -> list[CrossShopQuote]:
    if canonical_product_id is None:
        return []
    peer_listings = (
        await session.execute(
            select(
                TrackedListing.id,
                TrackedListing.platform,
                TrackedListing.shop_name,
                TrackedListing.is_official_mall,
                TrackedListing.url,
            ).where(
                TrackedListing.canonical_product_id == canonical_product_id,
                TrackedListing.id != exclude_listing_id,
            )
        )
    ).all()
    quotes: list[CrossShopQuote] = []
    for pl in peer_listings:
        latest_row = (
            await session.execute(
                select(
                    PriceInterval.effective_public_price_vnd,
                    PriceInterval.selling_price_vnd,
                    PriceInterval.last_confirmed_at,
                )
                .join(TrackedSku, TrackedSku.id == PriceInterval.sku_id)
                .where(TrackedSku.listing_id == pl.id)
                .order_by(PriceInterval.last_confirmed_at.desc())
                .limit(1)
            )
        ).first()
        if latest_row is not None:
            quotes.append(
                CrossShopQuote(
                    platform=Platform(pl.platform),
                    shop_name=pl.shop_name or pl.platform,
                    is_official_mall=pl.is_official_mall,
                    effective_public_price_vnd=latest_row.effective_public_price_vnd,
                    selling_price_vnd=latest_row.selling_price_vnd,
                    observed_at=_ensure_utc(latest_row.last_confirmed_at),
                    url=pl.url,
                )
            )
    return quotes


async def load_cross_shop_quotes_for_canonicals(
    session: AsyncSession, canonical_ids: list[int | None]
) -> dict[int, list[tuple[int, CrossShopQuote]]]:
    """Batch-load cross-shop quotes indexed by canonical_product_id."""
    clean_cids = list(dict.fromkeys(cid for cid in canonical_ids if cid is not None))
    if not clean_cids:
        return {}

    peer_listings = (
        await session.execute(
            select(
                TrackedListing.id,
                TrackedListing.canonical_product_id,
                TrackedListing.platform,
                TrackedListing.shop_name,
                TrackedListing.is_official_mall,
                TrackedListing.url,
            ).where(TrackedListing.canonical_product_id.in_(clean_cids))
        )
    ).all()
    if not peer_listings:
        return {}

    peer_listing_ids = [pl.id for pl in peer_listings]
    ranked_cross = (
        select(
            TrackedSku.listing_id.label("listing_id"),
            PriceInterval.effective_public_price_vnd.label("effective_public_price_vnd"),
            PriceInterval.selling_price_vnd.label("selling_price_vnd"),
            PriceInterval.last_confirmed_at.label("last_confirmed_at"),
            func.row_number()
            .over(partition_by=TrackedSku.listing_id, order_by=PriceInterval.last_confirmed_at.desc())
            .label("rn"),
        )
        .join(TrackedSku, TrackedSku.id == PriceInterval.sku_id)
        .where(TrackedSku.listing_id.in_(peer_listing_ids))
        .subquery()
    )
    latest_cross_rows = (
        await session.execute(
            select(
                ranked_cross.c.listing_id,
                ranked_cross.c.effective_public_price_vnd,
                ranked_cross.c.selling_price_vnd,
                ranked_cross.c.last_confirmed_at,
            ).where(ranked_cross.c.rn == 1)
        )
    ).all()
    latest_by_listing = {r.listing_id: r for r in latest_cross_rows}

    out: dict[int, list[tuple[int, CrossShopQuote]]] = {}
    for pl in peer_listings:
        if pl.canonical_product_id is None:
            continue
        lr = latest_by_listing.get(pl.id)
        if lr is None:
            continue
        out.setdefault(pl.canonical_product_id, []).append(
            (
                pl.id,
                CrossShopQuote(
                    platform=Platform(pl.platform),
                    shop_name=pl.shop_name or pl.platform,
                    is_official_mall=pl.is_official_mall,
                    effective_public_price_vnd=lr.effective_public_price_vnd,
                    selling_price_vnd=lr.selling_price_vnd,
                    observed_at=_ensure_utc(lr.last_confirmed_at),
                    url=pl.url,
                ),
            )
        )
    return out


async def has_recent_alert(
    session: AsyncSession, sku_id: int, alert_kind: str, cooldown_hours: int = 6
) -> bool:
    cutoff = datetime.now(UTC) - timedelta(hours=cooldown_hours)
    recent_id = await session.scalar(
        select(AlertEvent.id)
        .where(
            AlertEvent.sku_id == sku_id,
            AlertEvent.alert_kind == alert_kind,
            AlertEvent.sent_at >= cutoff,
        )
        .limit(1)
    )
    return recent_id is not None


async def save_alert_event(
    session: AsyncSession,
    sku_id: int,
    alert_kind: str,
    verdict: str,
    effective_price_vnd: int,
    old_normal_vnd: int | None,
    message_text: str,
) -> int:
    ev = AlertEvent(
        sku_id=sku_id,
        alert_kind=alert_kind,
        verdict=verdict,
        effective_price_vnd=effective_price_vnd,
        old_normal_vnd=old_normal_vnd,
        message_text=message_text,
    )
    session.add(ev)
    await session.flush()
    return ev.id


def _today_vn_iso() -> str:
    return (datetime.now(UTC) + timedelta(hours=7)).date().isoformat()


def _not_expired_clause(today_iso: str):
    return (VoucherOffer.end_time == "") | (VoucherOffer.end_time >= today_iso)


async def upsert_voucher_offers(
    session: AsyncSession, offers: list[dict]
) -> tuple[int, int]:
    """Idempotently upsert normalized voucher dicts by external_id."""
    if not offers:
        return 0, 0

    deduped: dict[str, dict] = {}
    for item in offers:
        ext_id = str(item.get("external_id") or "").strip()[:160]
        if ext_id:
            deduped[ext_id] = {**item, "external_id": ext_id}
    if not deduped:
        return 0, 0

    existing_rows = (
        await session.scalars(
            select(VoucherOffer).where(VoucherOffer.external_id.in_(list(deduped.keys())))
        )
    ).all()
    existing_map = {row.external_id: row for row in existing_rows}

    now_utc = datetime.now(UTC)
    inserted = 0
    updated = 0
    for ext_id, data in deduped.items():
        if ext_id in existing_map:
            row = existing_map[ext_id]
            row.source = str(data.get("source") or row.source)[:32]
            row.platform = str(data.get("platform") or row.platform)[:32]
            row.scope = str(data.get("scope") or row.scope)[:32]
            row.shop_name = str(data.get("shop_name") or "")[:255]
            row.shop_name_norm = str(data.get("shop_name_norm") or "")[:255]
            row.coupon_code = str(data.get("coupon_code") or "")[:64]
            row.title = str(data.get("title") or "")[:512]
            row.description = str(data.get("description") or "")
            row.discount_type = str(data.get("discount_type") or "fixed_vnd")[:24]
            row.discount_value = float(data.get("discount_value") or 0.0)
            row.max_discount_vnd = data.get("max_discount_vnd")
            row.min_spend_vnd = int(data.get("min_spend_vnd") or 0)
            row.category_hint = str(data.get("category_hint") or "all")[:32]
            row.link = str(data.get("link") or "")[:1024]
            row.aff_link = str(data.get("aff_link") or "")[:1024]
            row.start_time = str(data.get("start_time") or "")[:32]
            row.end_time = str(data.get("end_time") or "")[:32]
            row.active = True
            row.synced_at = now_utc
            updated += 1
        else:
            session.add(
                VoucherOffer(
                    external_id=ext_id,
                    source=str(data.get("source") or "accesstrade")[:32],
                    platform=str(data.get("platform") or "shopee")[:32],
                    scope=str(data.get("scope") or "shop_public")[:32],
                    shop_name=str(data.get("shop_name") or "")[:255],
                    shop_name_norm=str(data.get("shop_name_norm") or "")[:255],
                    coupon_code=str(data.get("coupon_code") or "")[:64],
                    title=str(data.get("title") or "")[:512],
                    description=str(data.get("description") or ""),
                    discount_type=str(data.get("discount_type") or "fixed_vnd")[:24],
                    discount_value=float(data.get("discount_value") or 0.0),
                    max_discount_vnd=data.get("max_discount_vnd"),
                    min_spend_vnd=int(data.get("min_spend_vnd") or 0),
                    category_hint=str(data.get("category_hint") or "all")[:32],
                    link=str(data.get("link") or "")[:1024],
                    aff_link=str(data.get("aff_link") or "")[:1024],
                    start_time=str(data.get("start_time") or "")[:32],
                    end_time=str(data.get("end_time") or "")[:32],
                    active=True,
                    synced_at=now_utc,
                )
            )
            inserted += 1

    await session.flush()
    return inserted, updated


_OFFICIAL_VOUCHER_MARKERS = ("official", "mall", "chính hãng", "trading", "flagship")


def _voucher_rank_order_clauses() -> tuple:
    official_cond = or_(
        *(
            or_(VoucherOffer.shop_name.ilike(f"%{kw}%"), VoucherOffer.title.ilike(f"%{kw}%"))
            for kw in _OFFICIAL_VOUCHER_MARKERS
        )
    )
    scope_rank = case(
        (VoucherOffer.scope == "platform_public", 0),
        (official_cond, 1),
        else_=2,
    )
    est_saving = case(
        (VoucherOffer.discount_type == "fixed_vnd", VoucherOffer.discount_value),
        (
            VoucherOffer.discount_type == "percent",
            func.coalesce(
                cast(VoucherOffer.max_discount_vnd, Float),
                VoucherOffer.discount_value * 1500.0,
            ),
        ),
        else_=VoucherOffer.discount_value * 0.2,
    )
    low_value_rank = case((est_saving >= 15000.0, 0), else_=1)
    return (
        scope_rank.asc(),
        low_value_rank.asc(),
        est_saving.desc(),
        VoucherOffer.synced_at.desc(),
        VoucherOffer.id.desc(),
    )


def _voucher_py_rank_key(v: VoucherOffer) -> tuple[int, int, float, float, int]:
    hay = f"{v.shop_name or ''} {v.title or ''}".lower()
    if v.scope == "platform_public":
        scope_rank = 0
    elif any(kw in hay for kw in _OFFICIAL_VOUCHER_MARKERS):
        scope_rank = 1
    else:
        scope_rank = 2

    if v.discount_type == "fixed_vnd":
        est_saving = float(v.discount_value or 0.0)
    elif v.discount_type == "percent":
        est_saving = float(
            v.max_discount_vnd if v.max_discount_vnd is not None else (v.discount_value or 0.0) * 1500.0
        )
    else:
        est_saving = float((v.discount_value or 0.0) * 0.2)

    low_value_rank = 0 if est_saving >= 15000.0 else 1
    synced_ts = v.synced_at.timestamp() if v.synced_at is not None else 0.0
    return (scope_rank, low_value_rank, -est_saving, -synced_ts, -int(v.id))


async def query_voucher_offers(
    session: AsyncSession,
    *,
    platform: str | None = None,
    q: str | None = None,
    scope: str | None = None,
    limit: int = 60,
    allowed_platforms: set[str] | None = None,
) -> list[VoucherOffer]:
    if allowed_platforms is not None and not allowed_platforms:
        return []
    if (
        platform
        and platform != "ALL"
        and allowed_platforms is not None
        and platform not in allowed_platforms
    ):
        return []
    today_iso = _today_vn_iso()
    capped_limit = max(1, min(limit, 200))
    order_clauses = _voucher_rank_order_clauses()
    base_filters = [VoucherOffer.active.is_(True), _not_expired_clause(today_iso)]
    if allowed_platforms is not None:
        base_filters.append(VoucherOffer.platform.in_(sorted(allowed_platforms)))
    if scope and scope != "ALL":
        base_filters.append(VoucherOffer.scope == scope)

    q_clean = (q or "").strip()
    if (not platform or platform == "ALL") and not q_clean and capped_limit >= 2:
        active_plats = list(
            (
                await session.scalars(
                    select(VoucherOffer.platform)
                    .where(*base_filters)
                    .distinct()
                    .order_by(VoucherOffer.platform.asc())
                )
            ).all()
        )
        if len(active_plats) > 1:
            per_plat = max(1, (capped_limit + len(active_plats) - 1) // len(active_plats))
            collected: list[VoucherOffer] = []
            seen_ids: set[int] = set()
            for plat in active_plats:
                rows = list(
                    (
                        await session.scalars(
                            select(VoucherOffer)
                            .where(*base_filters, VoucherOffer.platform == plat)
                            .order_by(*order_clauses)
                            .limit(per_plat)
                        )
                    ).all()
                )
                for r in rows:
                    if r.id not in seen_ids:
                        seen_ids.add(r.id)
                        collected.append(r)
            if len(collected) < capped_limit:
                extra_stmt = select(VoucherOffer).where(*base_filters)
                if seen_ids:
                    extra_stmt = extra_stmt.where(VoucherOffer.id.notin_(seen_ids))
                extra_rows = list(
                    (
                        await session.scalars(
                            extra_stmt.order_by(*order_clauses).limit(capped_limit - len(collected))
                        )
                    ).all()
                )
                collected.extend(extra_rows)
            collected.sort(key=_voucher_py_rank_key)
            return collected[:capped_limit]

    stmt = select(VoucherOffer).where(*base_filters).order_by(*order_clauses).limit(capped_limit)
    if platform and platform != "ALL":
        stmt = stmt.where(VoucherOffer.platform == platform)
    if q_clean:
        pat = f"%{q_clean}%"
        stmt = stmt.where(
            or_(
                VoucherOffer.title.ilike(pat),
                VoucherOffer.description.ilike(pat),
                VoucherOffer.coupon_code.ilike(pat),
                VoucherOffer.shop_name.ilike(pat),
            )
        )
    return list((await session.scalars(stmt)).all())


async def load_active_vouchers_for_platforms(
    session: AsyncSession,
    platforms: list[str],
    allowed_platforms: set[str] | None = None,
) -> list[VoucherOffer]:
    effective_platforms = (
        [p for p in platforms if p in allowed_platforms]
        if allowed_platforms is not None
        else list(platforms)
    )
    if not effective_platforms:
        return []
    today_iso = _today_vn_iso()
    rows = (
        await session.scalars(
            select(VoucherOffer).where(
                VoucherOffer.active.is_(True),
                VoucherOffer.platform.in_(effective_platforms),
                _not_expired_clause(today_iso),
            )
        )
    ).all()
    return list(rows)


async def count_active_vouchers_by_platform(
    session: AsyncSession,
    allowed_platforms: set[str] | None = None,
) -> tuple[dict[str, int], datetime | None]:
    if allowed_platforms is not None and not allowed_platforms:
        return {}, None
    today_iso = _today_vn_iso()
    filters = [VoucherOffer.active.is_(True), _not_expired_clause(today_iso)]
    if allowed_platforms is not None:
        filters.append(VoucherOffer.platform.in_(sorted(allowed_platforms)))
    rows = (
        await session.execute(
            select(
                VoucherOffer.platform,
                func.count(VoucherOffer.id).label("cnt"),
                func.max(VoucherOffer.synced_at).label("last_sync"),
            )
            .where(*filters)
            .group_by(VoucherOffer.platform)
        )
    ).all()
    counts: dict[str, int] = {}
    last_synced: datetime | None = None
    for r in rows:
        counts[r.platform] = int(r.cnt or 0)
        if r.last_sync is not None:
            sync_utc = _ensure_utc(r.last_sync)
            if last_synced is None or sync_utc > last_synced:
                last_synced = sync_utc
    return counts, last_synced


_ISCLIX_PUB_RE = re.compile(r"go\.isclix\.com/deep_link/(\d+)")


async def upsert_affiliate_campaigns(
    session: AsyncSession, campaigns: list[dict]
) -> tuple[int, int]:
    """Upsert approved AccessTrade campaigns; mark absent previously synced ones inactive."""
    now_utc = datetime.now(UTC)
    existing_rows = list((await session.scalars(select(AffiliateCampaign))).all())
    by_cid = {row.campaign_id: row for row in existing_rows}

    seen_cids: set[str] = set()
    inserted = 0
    updated = 0

    for item in campaigns:
        cid = str(item.get("campaign_id") or item.get("id") or "").strip()[:64]
        if not cid:
            continue
        seen_cids.add(cid)
        merchant = str(item.get("merchant") or "")[:128]
        platform = str(item.get("platform") or "other")[:32]
        name = str(item.get("name") or "")[:255]
        domain = str(item.get("domain") or item.get("url") or "")[:255]
        approval = str(item.get("approval") or "successful")[:32]

        existing = by_cid.get(cid)
        if existing is not None:
            existing.merchant = merchant
            existing.platform = platform
            existing.name = name
            existing.domain = domain
            existing.approval = approval
            existing.synced_at = now_utc
            updated += 1
        else:
            session.add(
                AffiliateCampaign(
                    campaign_id=cid,
                    merchant=merchant,
                    platform=platform,
                    name=name,
                    domain=domain,
                    approval=approval,
                    synced_at=now_utc,
                )
            )
            inserted += 1

    if seen_cids:
        for row in existing_rows:
            if row.campaign_id not in seen_cids and row.approval == "successful":
                row.approval = "inactive"
                row.synced_at = now_utc

    await session.flush()
    return inserted, updated


async def load_approved_campaigns(session: AsyncSession) -> list[AffiliateCampaign]:
    rows = (
        await session.scalars(
            select(AffiliateCampaign)
            .where(AffiliateCampaign.approval == "successful")
            .order_by(AffiliateCampaign.platform.asc(), AffiliateCampaign.name.asc())
        )
    ).all()
    return list(rows)


async def resolve_approved_voucher_platforms(
    session: AsyncSession, settings: Settings
) -> set[str]:
    """Return marketplace/retailer platforms approved for public voucher surfacing."""
    approved_campaigns = await load_approved_campaigns(session)
    approved = {c.platform for c in approved_campaigns if c.platform != "other"}
    if getattr(settings, "shopee_direct_configured", False):
        approved.add("shopee")
    return approved


async def discover_accesstrade_pub_id(
    session: AsyncSession, configured_pub_id: str = ""
) -> str:
    """Return configured PUB_ID or auto-discover numeric isclix PUB_ID from stored links."""
    cleaned = configured_pub_id.strip()
    if cleaned:
        return cleaned

    voucher_links = (
        await session.scalars(
            select(VoucherOffer.aff_link)
            .where(VoucherOffer.aff_link.contains("isclix.com"))
            .order_by(VoucherOffer.id.desc())
            .limit(20)
        )
    ).all()
    for url in voucher_links:
        m = _ISCLIX_PUB_RE.search(url or "")
        if m:
            return m.group(1)

    click_links = (
        await session.scalars(
            select(AffiliateClick.affiliate_url)
            .where(AffiliateClick.affiliate_url.contains("isclix.com"))
            .order_by(AffiliateClick.id.desc())
            .limit(20)
        )
    ).all()
    for url in click_links:
        m = _ISCLIX_PUB_RE.search(url or "")
        if m:
            return m.group(1)
    return ""


async def _generate_click_code(session: AsyncSession) -> str:
    for _ in range(5):
        raw = re.sub(r"[^A-Za-z0-9]", "", secrets.token_urlsafe(8))[:9]
        if len(raw) < 6:
            raw = secrets.token_hex(5)[:9]
        exists = await session.scalar(
            select(AffiliateClick.id).where(AffiliateClick.click_code == raw)
        )
        if exists is None:
            return raw
    return secrets.token_hex(6)[:12]


def _is_vn_golden_hour(now_utc: datetime | None = None) -> bool:
    vn_dt = (now_utc or datetime.now(UTC)) + timedelta(hours=7)
    return vn_dt.hour in {0, 8, 9, 11, 12, 19, 20, 23}


_TRACKING_MODE_RANK: dict[str, int] = {
    "direct_unmonetized": 0,
    "accesstrade_deeplink_fallback": 1,
    "accesstrade_deeplink": 1,
    "accesstrade_approved_deeplink": 2,
    "accesstrade_datafeed": 3,
    "accesstrade_approved_shortlink": 4,
    "shopee_direct_xtra_graphql": 5,
}


def compute_deterministic_click_code(
    platform: str,
    source_channel: str,
    experiment_group: str,
    target_url: str,
) -> str:
    """Compute deterministic 12-char SHA-256 click_code for idempotent /go/ attribution."""
    payload = (
        f"{(platform or '').strip().lower()}|"
        f"{(source_channel or '').strip().lower()}|"
        f"{(experiment_group or '').strip().lower()}|"
        f"{(target_url or '').strip()}"
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


async def batch_get_or_create_affiliate_clicks(
    session: AsyncSession,
    specs: list[dict],
) -> dict[str, AffiliateClick]:
    """Batch-lookup or race-safely upsert deterministic AffiliateClick rows in <=2 queries."""
    by_code: dict[str, dict] = {}
    for spec in specs:
        target_clean = str(spec.get("target_url") or "").strip()
        if not target_clean:
            continue
        plat_clean = str(spec.get("platform") or "").strip()[:32].strip() or "other"
        ch_clean = str(spec.get("source_channel") or "web").strip()[:32].strip() or "web"
        exp_clean = str(spec.get("experiment_group") or "organic").strip()[:64].strip() or "organic"
        code = compute_deterministic_click_code(plat_clean, ch_clean, exp_clean, target_clean)
        if code in by_code:
            continue
        aff_clean = (str(spec.get("affiliate_url") or "").strip() or target_clean)[:1536]
        short_clean = str(spec.get("short_link") or "").strip()[:512]
        mode_clean = str(spec.get("tracking_mode") or "direct_unmonetized").strip()[:48] or "direct_unmonetized"
        by_code[code] = {
            "platform": plat_clean,
            "source_channel": ch_clean,
            "experiment_group": exp_clean,
            "is_golden_hour": spec.get("is_golden_hour"),
            "title": str(spec.get("title") or "").strip()[:512],
            "target_url": target_clean,
            "affiliate_url": aff_clean,
            "short_link": short_clean,
            "tracking_mode": mode_clean,
            "voucher_code": str(spec.get("voucher_code") or "").strip()[:64],
            "utm_campaign": str(spec.get("utm_campaign") or "").strip()[:128],
        }

    if not by_code:
        return {}

    codes = list(by_code.keys())
    existing_rows = list(
        (
            await session.scalars(
                select(AffiliateClick).where(AffiliateClick.click_code.in_(codes))
            )
        ).all()
    )
    result_map: dict[str, AffiliateClick] = {row.click_code: row for row in existing_rows}
    modified = False

    for code, row in result_map.items():
        spec = by_code[code]
        new_aff = spec["affiliate_url"]
        new_rank = _TRACKING_MODE_RANK.get(spec["tracking_mode"], 0)
        cur_rank = _TRACKING_MODE_RANK.get(row.tracking_mode, 0)
        if new_rank > cur_rank or (new_rank == cur_rank and new_aff and new_aff != row.affiliate_url):
            if new_aff:
                row.affiliate_url = new_aff
            row.tracking_mode = spec["tracking_mode"]
            if spec["short_link"]:
                row.short_link = spec["short_link"]
            elif new_rank > cur_rank and row.short_link:
                row.short_link = ""
            if spec["title"] and not row.title:
                row.title = spec["title"]
            modified = True

    if modified:
        await session.flush()

    missing_codes = [c for c in codes if c not in result_map]
    if missing_codes:
        now_utc = datetime.now(UTC)
        golden_default = _is_vn_golden_hour(now_utc)
        values_list = [
            {
                "click_code": code,
                "platform": by_code[code]["platform"],
                "source_channel": by_code[code]["source_channel"],
                "experiment_group": by_code[code]["experiment_group"],
                "is_golden_hour": (
                    golden_default
                    if by_code[code]["is_golden_hour"] is None
                    else bool(by_code[code]["is_golden_hour"])
                ),
                "title": by_code[code]["title"],
                "target_url": by_code[code]["target_url"][:1024],
                "affiliate_url": by_code[code]["affiliate_url"],
                "short_link": by_code[code]["short_link"],
                "tracking_mode": by_code[code]["tracking_mode"],
                "voucher_code": by_code[code]["voucher_code"],
                "utm_campaign": by_code[code]["utm_campaign"],
                "click_count": 0,
                "created_at": now_utc,
            }
            for code in missing_codes
        ]
        dialect_name = session.bind.dialect.name if session.bind else ""
        if dialect_name in ("postgresql", "sqlite"):
            insert_fn = pg_insert if dialect_name == "postgresql" else sqlite_insert
            for idx in range(0, len(values_list), 50):
                chunk = values_list[idx : idx + 50]
                stmt = (
                    insert_fn(AffiliateClick)
                    .values(chunk)
                    .on_conflict_do_nothing(index_elements=[AffiliateClick.click_code])
                )
                res = await session.execute(stmt)
                if res.rowcount != 0:
                    modified = True
        else:
            for val in values_list:
                session.add(AffiliateClick(**val))
            await session.flush()
            modified = True

        fetched_rows = list(
            (
                await session.scalars(
                    select(AffiliateClick).where(AffiliateClick.click_code.in_(missing_codes))
                )
            ).all()
        )
        for row in fetched_rows:
            result_map[row.click_code] = row

    if modified:
        session.info["_aff_clicks_dirty"] = True

    return result_map


async def get_or_create_affiliate_click(
    session: AsyncSession,
    *,
    platform: str,
    source_channel: str,
    title: str,
    target_url: str,
    affiliate_url: str,
    short_link: str = "",
    tracking_mode: str = "direct_unmonetized",
    voucher_code: str = "",
    utm_campaign: str = "",
    experiment_group: str = "organic",
    is_golden_hour: bool | None = None,
) -> AffiliateClick:
    """Thin single-item wrapper around batch_get_or_create_affiliate_clicks."""
    plat_clean = (platform or "").strip()[:32] or "other"
    ch_clean = (source_channel or "web").strip()[:32] or "web"
    exp_clean = (experiment_group or "organic").strip()[:64] or "organic"
    target_clean = (target_url or "").strip()
    by_code = await batch_get_or_create_affiliate_clicks(
        session,
        [
            {
                "platform": plat_clean,
                "source_channel": ch_clean,
                "experiment_group": exp_clean,
                "title": title,
                "target_url": target_clean,
                "affiliate_url": affiliate_url,
                "short_link": short_link,
                "tracking_mode": tracking_mode,
                "voucher_code": voucher_code,
                "utm_campaign": utm_campaign,
                "is_golden_hour": is_golden_hour,
            }
        ],
    )
    code = compute_deterministic_click_code(plat_clean, ch_clean, exp_clean, target_clean)
    return by_code[code]


async def create_affiliate_click(
    session: AsyncSession,
    *,
    platform: str,
    source_channel: str,
    title: str,
    target_url: str,
    affiliate_url: str,
    short_link: str = "",
    tracking_mode: str = "direct_unmonetized",
    voucher_code: str = "",
    utm_campaign: str = "",
    experiment_group: str = "organic",
    is_golden_hour: bool | None = None,
) -> AffiliateClick:
    code = await _generate_click_code(session)
    exp_clean = (experiment_group or "organic").strip()[:64] or "organic"
    golden_flag = _is_vn_golden_hour() if is_golden_hour is None else bool(is_golden_hour)
    row = AffiliateClick(
        click_code=code,
        platform=platform[:32],
        source_channel=source_channel[:32] or "web",
        experiment_group=exp_clean,
        is_golden_hour=golden_flag,
        title=title[:512],
        target_url=target_url[:1024],
        affiliate_url=affiliate_url[:1536],
        short_link=short_link[:512],
        tracking_mode=tracking_mode[:48],
        voucher_code=voucher_code[:64],
        utm_campaign=utm_campaign[:128],
        click_count=0,
    )
    session.add(row)
    await session.flush()
    return row


async def record_click_hit(session: AsyncSession, click_code: str) -> AffiliateClick | None:
    cleaned = click_code.strip()
    if not cleaned:
        return None
    await session.execute(
        update(AffiliateClick)
        .where(AffiliateClick.click_code == cleaned)
        .values(click_count=AffiliateClick.click_count + 1, last_clicked_at=datetime.now(UTC))
    )
    row = await session.scalar(
        select(AffiliateClick).where(AffiliateClick.click_code == cleaned)
    )
    if row is not None:
        await session.refresh(row)
    return row


async def get_affiliate_click_stats(session: AsyncSession, recent_limit: int = 30) -> dict:
    totals = (
        await session.execute(
            select(
                func.count(AffiliateClick.id).label("cnt"),
                func.coalesce(func.sum(AffiliateClick.click_count), 0).label("clicks"),
            )
        )
    ).one()

    plat_rows = (
        await session.execute(
            select(
                AffiliateClick.platform,
                func.coalesce(func.sum(AffiliateClick.click_count), 0).label("clicks"),
            ).group_by(AffiliateClick.platform)
        )
    ).all()
    by_platform = {r.platform: int(r.clicks or 0) for r in plat_rows}

    ch_rows = (
        await session.execute(
            select(
                AffiliateClick.source_channel,
                func.coalesce(func.sum(AffiliateClick.click_count), 0).label("clicks"),
            ).group_by(AffiliateClick.source_channel)
        )
    ).all()
    by_channel = {r.source_channel: int(r.clicks or 0) for r in ch_rows}

    exp_rows = (
        await session.execute(
            select(
                AffiliateClick.experiment_group,
                func.count(AffiliateClick.id).label("links_count"),
                func.coalesce(func.sum(AffiliateClick.click_count), 0).label("click_count"),
                func.coalesce(
                    func.sum(
                        case(
                            (AffiliateClick.is_golden_hour.is_(True), AffiliateClick.click_count),
                            else_=0,
                        )
                    ),
                    0,
                ).label("golden_hour_clicks"),
            )
            .group_by(AffiliateClick.experiment_group)
            .order_by(
                func.coalesce(func.sum(AffiliateClick.click_count), 0).desc(),
                func.count(AffiliateClick.id).desc(),
            )
        )
    ).all()
    by_experiment = [
        {
            "experiment_group": r.experiment_group,
            "links_count": int(r.links_count or 0),
            "click_count": int(r.click_count or 0),
            "golden_hour_clicks": int(r.golden_hour_clicks or 0),
            "regular_clicks": max(0, int(r.click_count or 0) - int(r.golden_hour_clicks or 0)),
        }
        for r in exp_rows
    ]

    recent = list(
        (
            await session.scalars(
                select(AffiliateClick)
                .order_by(AffiliateClick.id.desc())
                .limit(max(1, min(recent_limit, 100)))
            )
        ).all()
    )
    return {
        "total_links": int(totals.cnt or 0),
        "total_clicks": int(totals.clicks or 0),
        "by_platform": by_platform,
        "by_channel": by_channel,
        "by_experiment": by_experiment,
        "recent_links": recent,
    }


def _voucher_rank_score(v: VoucherOffer) -> int:
    scope_bonus = 200_000 if v.scope == "platform_public" else 0
    code_bonus = 50_000 if v.coupon_code else 0
    if v.discount_type == "percent":
        val_score = round(v.max_discount_vnd or v.discount_value * 10_000)
    elif v.discount_type == "coins":
        val_score = round(v.discount_value * 0.2)
    else:
        val_score = round(v.discount_value)
    return scope_bonus + code_bonus + val_score


async def select_diverse_vouchers_for_roundup(
    session: AsyncSession,
    *,
    platform: str | None = None,
    limit: int = 6,
    max_per_shop: int = 1,
    allowed_platforms: set[str] | None = None,
) -> list[VoucherOffer]:
    """Select active high-value vouchers capped per shop so roundups stay diverse."""
    if allowed_platforms is not None and not allowed_platforms:
        return []
    if (
        platform
        and platform != "ALL"
        and allowed_platforms is not None
        and platform not in allowed_platforms
    ):
        return []
    today_iso = _today_vn_iso()
    filters = [VoucherOffer.active.is_(True), _not_expired_clause(today_iso)]
    if allowed_platforms is not None:
        filters.append(VoucherOffer.platform.in_(sorted(allowed_platforms)))
    stmt = (
        select(VoucherOffer)
        .where(*filters)
        .order_by(VoucherOffer.synced_at.desc(), VoucherOffer.id.desc())
        .limit(150)
    )
    if platform and platform != "ALL":
        stmt = stmt.where(VoucherOffer.platform == platform)

    candidates = list((await session.scalars(stmt)).all())
    ranked = sorted(candidates, key=_voucher_rank_score, reverse=True)

    cap = max(1, min(limit, 20))
    shop_counts: dict[tuple[str, str], int] = {}
    selected: list[VoucherOffer] = []
    selected_ids: set[int] = set()

    # Pass 1: diversify shops (max_per_shop per shop)
    for v in ranked:
        if len(selected) >= cap:
            break
        shop_key = (v.platform, v.shop_name_norm or f"__platform_{v.platform}")
        cur = shop_counts.get(shop_key, 0)
        if cur >= max_per_shop:
            continue
        shop_counts[shop_key] = cur + 1
        selected.append(v)
        selected_ids.add(v.id)

    # Pass 2: backfill remaining slots if fewer distinct shops existed
    if len(selected) < cap:
        for v in ranked:
            if len(selected) >= cap:
                break
            if v.id in selected_ids:
                continue
            selected.append(v)
            selected_ids.add(v.id)

    return selected
